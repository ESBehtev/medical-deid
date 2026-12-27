"""Check the running API against labelled synthetic forms, without logging text."""

import argparse
import json
import re
import statistics
from collections import Counter
from pathlib import Path

import httpx
from rapidfuzz.distance import Levenshtein

from modeling.baseline import Entity, redact
from modeling.clinical_test import fixture
from modeling.control_forms import VERSION, fingerprint, records
from modeling.final_compare import quality


def measure(client, rows, model, engine="tesseract", suffix=".txt", scans=None):
    counts = Counter()
    per_category = {}
    durations = []
    for doc_id, source, gold in rows:
        filename = doc_id + suffix
        payload = source.encode() if scans is None else (scans / filename).read_bytes()
        response = client.post(
            "/api/v1/anonymize",
            params={"ocr_engine": engine},
            files={"file": (filename, payload)},
        )
        response.raise_for_status()
        data = response.json()
        if data["model_version"] != model:
            raise RuntimeError("Model changed during evaluation")
        transcript = data["extracted_text"]
        if scans is None and transcript != source:
            raise RuntimeError(f"Unexpected TXT extraction for {doc_id}")
        if scans is not None and "ocr_may_miss_text" not in data["warnings"]:
            raise RuntimeError(f"OCR not confirmed for {doc_id}")
        if (
            scans is not None
            and engine == "vlm"
            and "vlm_verify_transcription" not in data["warnings"]
        ):
            raise RuntimeError(f"VLM not confirmed for {doc_id}")
        durations.append(data["processing_ms"])
        ref = " ".join(source.split())
        counts["edits"] += Levenshtein.distance(ref, " ".join(transcript.split()))
        counts["characters"] += len(ref)
        counts["documents_with_number_changes"] += re.findall(
            r"\d+", source
        ) != re.findall(r"\d+", transcript)
        spans = [Entity(**item) for item in data["entities"]]
        if redact(transcript, spans) != data["anonymized_text"]:
            raise RuntimeError(f"Mismatch between spans and redacted text for {doc_id}")
        masked = {i for span in spans for i in range(span.start, span.end)}
        scores = quality(source, transcript, gold, masked, per_category)
        counts.update(scores)
        counts["documents"] += 1
        counts["incomplete_documents"] += scores["gold"] != scores["fully_hidden"]
    if not counts["gold"]:
        raise ValueError("No labelled identifiers in sample")
    return {
        **counts,
        "per_category": dict(sorted(per_category.items())),
        "median_processing_ms": statistics.median(durations),
        "cer": counts["edits"] / counts["characters"],
        "full_mask_recall": counts["fully_hidden"] / counts["gold"],
    }


def run(client, pages, engine, scans):
    ready = client.get("/readyz").raise_for_status().json()
    model = ready["model"]
    controls = list(records())
    result = {
        "model": model,
        "engine": engine,
        "vision_model": ready.get("inference_model") if engine == "vlm" else None,
        "languages": ready.get("tesseract_languages")
        if engine == "tesseract"
        else None,
        "control_sha256": fingerprint(controls),
        VERSION: measure(client, controls, model),
    }
    forms = []
    for index in range(1, 201):
        text, spans = fixture(index)
        forms.append((f"clinical-{index:03d}", text, {Entity(*s) for s in spans}))
    result["clinical_txt"] = measure(client, forms, model)
    if pages:
        for key, suffix in (("png", ".png"), ("jpeg", "-degraded.jpg")):
            result[key] = measure(client, forms[:pages], model, engine, suffix, scans)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18512)
    parser.add_argument(
        "--pages", type=int, choices=range(101), default=0, metavar="0..100"
    )
    parser.add_argument(
        "--engine", choices=["tesseract", "ppocr", "vlm"], default="tesseract"
    )
    parser.add_argument("--scans", type=Path, default=Path("artifacts/clinical/scans"))
    args = parser.parse_args()
    with httpx.Client(
        base_url=f"http://127.0.0.1:{args.port}",
        trust_env=False,
        timeout=135 if args.engine == "vlm" else 45,
    ) as client:
        print(json.dumps(run(client, args.pages, args.engine, args.scans), indent=2))


if __name__ == "__main__":
    main()
