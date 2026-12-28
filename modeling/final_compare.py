"""Compare serving variants on paired synthetic scans with shared inputs."""

import argparse
import hashlib
import json
import math
import os
import platform
import statistics
import subprocess
import time
import tomllib
from collections import Counter
from functools import partial
from pathlib import Path
from uuid import uuid4

from backend.extract import ExtractionError, extract, tesseract_languages
from modeling.baseline import detect, merge
from modeling.clinical_rules import detect_clinical
from modeling.clinical_test import alignment, field_outcome, residual_counts
from modeling.meddies import records
from modeling.ner import load_detector
from modeling.release import verify


def redaction_map(text, spans):
    """Return redacted text and its character positions in the OCR transcript."""
    chunks, mapping, cursor = [], [], 0
    for span in merge(spans):
        chunks.append(text[cursor : span.start])
        mapping.extend(range(cursor, span.start))
        replacement = f"[{span.type}]"
        chunks.append(replacement)
        mapping.extend([None] * len(replacement))
        cursor = span.end
    chunks.append(text[cursor:])
    mapping.extend(range(cursor, len(text)))
    return "".join(chunks), mapping


def quality(reference, transcript, gold, masked, per_category=None):
    matched = alignment(reference, transcript)
    counts = residual_counts(reference, transcript, gold, matched, masked)
    counts["gold"] = len(gold)
    sensitive = {index for span in gold for index in range(span.start, span.end)}
    for span in gold:
        outcome = field_outcome(reference, span, matched, masked)
        counts[outcome] += 1
        if per_category is not None:
            per_category.setdefault(span.type, Counter())[outcome] += 1
    aligned_sensitive = {
        i for i in sensitive if i in matched and not reference[i].isspace()
    }
    counts["aligned_sensitive_chars"] = len(aligned_sensitive)
    counts["masked_sensitive_chars"] = sum(
        matched[i] in masked for i in aligned_sensitive
    )
    non_personal = {
        i for i, char in enumerate(reference) if not char.isspace()
    } - sensitive
    counts["non_personal_chars"] = len(non_personal)
    counts["extra_hidden_chars"] = sum(
        i in matched and matched[i] in masked for i in non_personal
    )
    counts["non_personal_lost_chars"] = sum(
        i not in matched or matched[i] in masked for i in non_personal
    )
    return counts


def timed(call):
    started = time.monotonic()
    value = call()
    return value, time.monotonic() - started


def run(config_path, output, limit=None):
    import mlflow
    from backend.review import PROMPTS, review

    config = tomllib.loads(config_path.read_text())
    os.environ["DEID_PPOCR_MODEL"] = config["ppocr_model"]
    os.environ.setdefault("DEID_LLM_MODEL", config["llm_model"])
    root = Path(config["dataset"])
    selected = set(sorted(config["case_ids"])[:limit])
    model = Path(config["model"])
    release = verify(model)
    detector, _ = load_detector(str(model))
    detectors = {
        "b0": partial(detect_clinical, detector=detect),
        "h1": partial(detect_clinical, detector=detector),
    }
    mlflow.set_tracking_uri(
        os.getenv("MLFLOW_TRACKING_URI", "sqlite:///artifacts/mlflow/tracking.db")
    )
    output.mkdir(parents=True, exist_ok=False)
    (output / "config.toml").write_text(config_path.read_text())
    variants = [
        ("b0_tesseract", "b0", "tesseract", False, False),
        ("h1_tesseract", "h1", "tesseract", False, False),
        ("h1_ppocr", "h1", "ppocr", False, False),
        ("h1_ppocr_normalize", "h1", "ppocr", True, False),
        ("h1_ppocr_review", "h1", "ppocr", False, True),
        ("h1_ppocr_normalize_review", "h1", "ppocr", True, True),
    ]
    metadata = {
        "config": config,
        "llm_model": os.environ["DEID_LLM_MODEL"],
        "ppocr_sha256": hashlib.sha256(
            Path(config["ppocr_model"]).read_bytes()
        ).hexdigest(),
        "effective_case_ids": sorted(selected),
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "git_dirty": bool(
            subprocess.check_output(["git", "status", "--porcelain"], text=True).strip()
        ),
        "dataset_sha256": hashlib.sha256(
            (root / "test.jsonl").read_bytes()
        ).hexdigest(),
        "release_version": release["version"],
        "tesseract_languages": tesseract_languages(),
        "platform": platform.platform(),
        "tesseract": subprocess.check_output(
            ["tesseract", "--version"], text=True
        ).splitlines()[0],
        "prompt_sha256": {
            p.stem: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in PROMPTS.glob("*.txt")
        },
        "mode": "accept_all_valid_proposals",
        "notes": "Development corpus reused for error analysis. Not an independent clinical validation.",
    }
    cases = []
    summary = {}
    started = time.monotonic()
    try:
        # Keep model-loading latency outside the warm-service comparison.
        review("Глюкоза 5,4 ммоль/л.", uuid4().hex)
        for doc_id, reference, gold in records(root / "test.jsonl"):
            if int(doc_id.rsplit("-", 1)[1]) not in selected:
                continue
            for image_variant, suffix in (
                ("clean", ".png"),
                ("degraded", "-degraded.jpg"),
            ):
                image = root / "scans" / (doc_id + suffix)
                payload = image.read_bytes()
                transcripts = {}
                for engine in ("tesseract", "ppocr"):

                    def read_image():
                        try:
                            return extract(
                                payload,
                                image.suffix,
                                config["tessdata"],
                                ocr_engine=engine,
                            )[0]
                        except ExtractionError as exc:
                            if exc.code != "empty_document":
                                raise
                            return ""

                    transcripts[engine] = timed(read_image)
                source, ocr_seconds = transcripts["ppocr"]
                normalized, normalization_seconds, normalization_failed = (
                    source,
                    0,
                    False,
                )
                normalization_started = time.monotonic()
                try:
                    result, normalization_seconds = timed(
                        lambda: review(source, uuid4().hex, task="normalize")
                    )
                    normalized = result["normalized_text"]
                except ValueError:
                    normalization_failed = True
                    normalization_seconds = time.monotonic() - normalization_started
                # Review is cached per transcript so ablations share the same LLM answer.
                review_cache = {}
                for name, model_name, engine, normalize, use_review in variants:
                    transcript, seconds = transcripts[engine]
                    errors = Counter()
                    if normalize:
                        transcript = normalized
                        seconds += normalization_seconds
                        errors["normalization_failures"] += normalization_failed
                    spans, detect_seconds = timed(
                        lambda: detectors[model_name](transcript)
                    )
                    seconds += detect_seconds
                    masked = {
                        i for span in merge(spans) for i in range(span.start, span.end)
                    }
                    if use_review:
                        redacted, mapping = redaction_map(transcript, spans)
                        if redacted not in review_cache:
                            call_started = time.monotonic()
                            try:
                                result = review(redacted, uuid4().hex)
                                findings, failed = result["findings"], False
                            except ValueError:
                                findings, failed = [], True
                            review_cache[redacted] = (
                                findings,
                                failed,
                                time.monotonic() - call_started,
                            )
                        findings, failed, review_seconds = review_cache[redacted]
                        seconds += review_seconds
                        errors["review_failures"] += failed
                        masked.update(
                            mapping[i]
                            for span in findings
                            for i in range(span["start"], span["end"])
                            if mapping[i] is not None
                        )
                    counts = quality(reference, transcript, gold, masked)
                    counts.update(errors)
                    key = f"{image_variant}/{name}"
                    entry = summary.setdefault(
                        key, {"totals": Counter(), "seconds": []}
                    )
                    entry["totals"].update(counts)
                    entry["seconds"].append(seconds)
                    cases.append(
                        {
                            "id": doc_id,
                            "image_variant": image_variant,
                            "pipeline": name,
                            "image_sha256": hashlib.sha256(payload).hexdigest(),
                            "seconds": seconds,
                            **counts,
                        }
                    )
                print(doc_id, image_variant, "checked", flush=True)
                (output / "progress.json").write_text(
                    json.dumps({"completed_images": len(cases) // len(variants)})
                )
    finally:
        result = {}
        for key, entry in summary.items():
            totals = entry["totals"]
            values = sorted(entry["seconds"])
            result[key] = {
                **totals,
                "images": len(values),
                "full_mask_recall": totals["fully_hidden"] / totals["gold"]
                if totals["gold"]
                else None,
                "aligned_sensitive_masking": totals["masked_sensitive_chars"]
                / totals["aligned_sensitive_chars"]
                if totals["aligned_sensitive_chars"]
                else None,
                "extra_redaction": totals["extra_hidden_chars"]
                / totals["non_personal_chars"],
                "non_personal_loss": totals["non_personal_lost_chars"]
                / totals["non_personal_chars"],
                "median_seconds": statistics.median(values),
                "p95_seconds": values[math.ceil(0.95 * len(values)) - 1],
            }
        report = {
            "metadata": metadata,
            "elapsed_seconds": time.monotonic() - started,
            "summary": result,
            "cases": cases,
            "completed": len(cases) == len(selected) * 2 * len(variants),
        }
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(output / "report.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path, default=Path("configs/experiments/final.toml")
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    run(args.config, args.output, args.limit)


if __name__ == "__main__":
    main()
