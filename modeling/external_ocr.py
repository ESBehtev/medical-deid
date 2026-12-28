"""Paired OCR on public Russian printed pages and human-labelled HWR200 pages.

Run from the repository root. Images and transcripts stay out of reports.
"""

import argparse
import csv
import hashlib
import io
import json
import os
import platform
import random
import re
import statistics
import subprocess
import time
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from urllib.request import urlopen

from PIL import Image, ImageOps
from rapidfuzz.distance import Levenshtein

from backend.extract import (
    ExtractionError,
    check_pixels,
    recognize,
    tesseract_languages,
)
from backend.inference import model_name, vision_enabled
from modeling.ocr_benchmark import image_bytes, normalize

HWR_REVISION = "6cc8ed1c3345db0874e27944c8d3d034fd342bd0"
HWR_URL = f"https://huggingface.co/datasets/Omar-2002/ru_benchmark_data/resolve/{HWR_REVISION}/handwritten_real_data/"
HWR_CSV_SHA = "e852c4934379c196937b5d1547d1e7a712e590f0f3c201cdf4e23de8dbebd4a9"
PARQUET_URL = "https://huggingface.co/datasets/metrika-labs/ru-ocr-benchmark-hard/resolve/refs%2Fconvert%2Fparquet/pages/test/0000.parquet"
SAMPLE_SHA = "e36bbb1c744efbfcb1146416d1fb726582f796a1a06bc4fd19d7c12f7e725d86"
ENGINES = ("tesseract", "ppocr", "vlm")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def ensure(path, url, download):
    if not path.is_file():
        if not download:
            raise FileNotFoundError(f"{path}: run prepare --download first")
        path.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(url, timeout=90) as response:
            data = response.read()
        path.write_bytes(data)


def choose_printed(rows):
    originals = sorted(
        (r for r in rows if r["variant"] == "originals"),
        key=lambda r: (len(normalize(r["text"])), r["id"]),
    )
    if len(originals) != 29:
        raise ValueError("Expected 29 original pages")
    # Midpoints of 12 equal intervals in the sorted list.
    return [originals[(2 * i + 1) * len(originals) // 24] for i in range(12)]


def choose_handwriting(rows):
    used = set()
    ranked = sorted(rows, key=lambda x: digest(("deid-v1:" + x["image_path"]).encode()))
    for condition in ("scan", "light", "dark"):
        count = 0
        for row in ranked:
            path = row["image_path"]
            match = re.fullmatch(
                r"images/(w\d+)_[A-Za-z0-9]+_(scan|dark|light)_p\d+\.jpg", path
            )
            if not match:
                raise ValueError("Unexpected HWR path")
            writer, capture = match.groups()
            if writer in used or capture != condition:
                continue
            used.add(writer)
            yield row, condition
            count += 1
            if count == 4:
                break
        if count != 4:
            raise ValueError("Need four distinct writers per capture group")


def pages(root, download=False):
    from pyarrow.parquet import ParquetFile

    source = root / "pages.parquet"
    cache = root / "images"
    hwr = root / "handwritten_real_data"
    ensure(source, PARQUET_URL, download)
    ensure(hwr / "data.csv", HWR_URL + "data.csv", download)
    if digest((hwr / "data.csv").read_bytes()) != HWR_CSV_SHA:
        raise ValueError("HWR reference file changed")
    if download:
        cache.mkdir(exist_ok=True)
    records = (
        ParquetFile(source).read(columns=["id", "variant", "text", "image"]).to_pylist()
    )
    for row in choose_printed(records):
        payload = image_bytes(row["image"], cache, download)
        yield "printed", row["id"], normalize(row["text"]), payload
    with (hwr / "data.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row, capture in choose_handwriting(csv.DictReader(stream)):
            rel = row["image_path"]
            path = hwr / rel
            ensure(path, HWR_URL + rel, download)
            yield capture, path.stem, normalize(row["text"]), path.read_bytes()


def fingerprint(items):
    return digest(
        json.dumps(
            [
                [group, key, digest(ref.encode()), digest(payload)]
                for group, key, ref, payload in items
            ],
            separators=(",", ":"),
        ).encode()
    )


def score(ref, prediction, failure=None):
    if not ref.strip():
        raise ValueError("Empty reference")
    text = normalize(prediction) if not failure else ""
    if not text:
        failure = failure or "empty"
    return {
        "error": failure,
        "characters": len(ref),
        "edits": Levenshtein.distance(ref, text),
        "words": len(ref.split()),
        "word_edits": Levenshtein.distance(ref.split(), text.split()),
        "length": len(text),
    }


def summarize(rows):
    if not rows:
        raise ValueError("No pages")
    return {
        "pages": len(rows),
        "errors": dict(Counter(r["error"] for r in rows if r["error"])),
        "cer": sum(r["edits"] for r in rows) / sum(r["characters"] for r in rows),
        "wer": sum(r["word_edits"] for r in rows) / sum(r["words"] for r in rows),
        "mean_capped_cer": statistics.mean(
            min(1, r["edits"] / r["characters"]) for r in rows
        ),
        "median_ms": statistics.median(r["ms"] for r in rows),
        "over_reference_length_in_edits": sum(
            r["edits"] > r["characters"] for r in rows
        ),
    }


def engine_info(engine, tessdata):
    if engine == "vlm":
        if not vision_enabled():
            raise ValueError("Set DEID_VLM_ENABLED=1 and DEID_LLM_URL")
        return {
            "model": model_name(),
            "prompt_sha256": digest(
                Path("backend/prompts/transcribe-v1.txt").read_bytes()
            ),
        }
    if engine == "tesseract":
        return {
            "version": subprocess.check_output(
                ["tesseract", "--version"], text=True
            ).splitlines()[0],
            "languages": tesseract_languages(),
            "weights": {
                lang: digest((tessdata / f"{lang}.traineddata").read_bytes())
                for lang in tesseract_languages().split("+")
            },
        }
    return {
        "rapidocr": version("rapidocr"),
        "onnxruntime": version("onnxruntime"),
        "model_sha256": digest(Path(os.environ["DEID_PPOCR_MODEL"]).read_bytes()),
    }


def run(items, engine, tessdata, output):
    output.mkdir(parents=True, exist_ok=True)
    target = output / (engine + ".json")
    if target.exists():
        raise FileExistsError("Use a new report directory")
    report = {
        "engine": engine,
        "sample": fingerprint(items),
        "platform": platform.platform(),
        "settings": engine_info(engine, tessdata),
        "rows": [],
    }
    rows = report["rows"]
    for group, key, ref, payload in items:
        with Image.open(io.BytesIO(payload)) as source:
            check_pixels(*source.size)
            rgb = ImageOps.exif_transpose(source).convert("RGB")
            rgb.info.clear()
        start = time.monotonic()
        try:
            text = recognize(
                rgb, str(tessdata), start + (120 if engine == "vlm" else 30), engine
            )
            failure = None
        except ExtractionError as exc:
            text, failure = "", exc.code
        elapsed = round(1000 * (time.monotonic() - start))
        metrics = score(ref, text, failure)
        rows.append(dict(group=group, id=key, ms=elapsed, **metrics))
        partial = target.with_suffix(".partial")
        partial.write_text(json.dumps(report, indent=2) + "\n")
        print(engine, len(rows), key, elapsed, metrics["error"] or "ok", flush=True)
    report["summary"] = {
        label: summarize([r for r in rows if (r["group"] == "printed") == printed])
        for label, printed in [("printed", True), ("handwritten", False)]
    }
    partial.write_text(json.dumps(report, indent=2) + "\n")
    partial.replace(target)
    print(json.dumps(report["summary"], indent=2))
    if all(row["error"] for row in rows):
        raise SystemExit("All requests failed")


def paired_cer(rows, baseline, *, draws=5000):
    """Descriptive VLM minus comparator CER, resampling whole page pairs per group."""
    groups = {}
    for a, b in zip(rows, baseline, strict=True):
        if (a["group"], a["id"], a["characters"]) != (
            b["group"],
            b["id"],
            b["characters"],
        ):
            raise ValueError("Unpaired pages")
        groups.setdefault(a["group"], []).append(
            (a["edits"] - b["edits"], a["characters"])
        )
    rng = random.Random(42)
    deltas = []
    for _ in range(draws):
        errors = chars = 0
        for group in groups.values():
            for err, size in rng.choices(group, k=len(group)):
                errors += err
                chars += size
        deltas.append(errors / chars)
    deltas.sort()
    return [deltas[int(q * draws)] for q in (0.025, 0.975)]


def compare(items, output):
    """Refuse to compare incomplete runs or different selections."""
    sample = fingerprint(items)
    expected = [
        (group, key, len(ref), len(ref.split())) for group, key, ref, _ in items
    ]
    if not expected or len({(g, k) for g, k, _, _ in expected}) != len(expected):
        raise ValueError("Empty or duplicate sample")
    results = {}
    for engine in ENGINES:
        report = json.loads((output / (engine + ".json")).read_text())
        rows = report["rows"]
        actual = [
            (row["group"], row["id"], row["characters"], row["words"]) for row in rows
        ]
        if (
            report["engine"] != engine
            or report["sample"] != sample
            or actual != expected
        ):
            raise ValueError(f"{engine}: benchmark inputs do not match")
        results[engine] = rows
    table = {}
    for name in ("printed", "handwritten", "scan", "light", "dark"):
        indices = [
            i
            for i, (group, *_) in enumerate(expected)
            if group == name or (name == "handwritten" and group != "printed")
        ]
        if not indices:
            continue
        table[name] = {}
        for engine, rows in results.items():
            summary = summarize([rows[i] for i in indices])
            summary["outright_wins"] = sum(
                all(
                    rows[i]["edits"] < other_rows[i]["edits"]
                    for other, other_rows in results.items()
                    if other != engine
                )
                for i in indices
            )
            table[name][engine] = summary
        if name in {"printed", "handwritten"}:
            vlm = [results["vlm"][i] for i in indices]
            alternate = "tesseract" if name == "printed" else "ppocr"
            cpu = [results[alternate][i] for i in indices]
            table[name]["vlm"]["paired_delta_cer_95_vs_" + alternate] = paired_cer(
                vlm, cpu
            )
            if name == "handwritten":
                # Post-hoc sensitivity only. Production never switches OCR silently.
                table[name]["vlm"]["simulated_cer_ppocr_on_failure"] = summarize(
                    [b if a["error"] else a for a, b in zip(vlm, cpu, strict=True)]
                )["cer"]
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("prepare", "compare", *ENGINES))
    parser.add_argument("--root", type=Path, default=Path("artifacts/ocr"))
    parser.add_argument(
        "--output", type=Path, default=Path("artifacts/comparison/external")
    )
    parser.add_argument("--tessdata", type=Path, default=Path("artifacts/ocr/tessdata"))
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    items = list(pages(args.root, args.download))
    if fingerprint(items) != SAMPLE_SHA:
        raise ValueError("Unexpected benchmark sample or reference")
    if args.engine == "compare":
        print(json.dumps(compare(items, args.output), indent=2))
        return
    print("Sample", len(items), SAMPLE_SHA, flush=True)
    if args.engine != "prepare":
        run(items, args.engine, args.tessdata, args.output)


if __name__ == "__main__":
    main()
