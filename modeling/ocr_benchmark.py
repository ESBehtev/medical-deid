"""Evaluate Tesseract on the full-page Russian OCR benchmark."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen

from pyarrow.parquet import ParquetFile
from rapidfuzz.distance import Levenshtein


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def image_bytes(image: dict, cache: Path, download: bool) -> bytes:
    if image["bytes"] is not None:
        return image["bytes"]
    prefix = "hf://datasets/metrika-labs/ru-ocr-benchmark-hard@"
    path = image["path"]
    if not path.startswith(prefix):
        raise ValueError(f"Unexpected image path: {path}")
    revision, relative = path[len(prefix) :].split("/", 1)
    if not relative.startswith("pages/images/"):
        raise ValueError(f"Unexpected page path: {relative}")
    target = cache / f"{revision}-{Path(relative).name}"
    if target.exists():
        return target.read_bytes()
    if not download:
        raise FileNotFoundError(f"{target}. Run again with --download-images")
    url = f"https://huggingface.co/datasets/metrika-labs/ru-ocr-benchmark-hard/resolve/{revision}/{relative}"
    with urlopen(url, timeout=30) as response:
        payload = response.read()
    target.write_bytes(payload)
    return payload


def run(args: argparse.Namespace) -> dict:
    corpus = ParquetFile(args.dataset)
    if not {"image", "text", "variant"} <= set(corpus.schema_arrow.names):
        raise ValueError(
            f"Expected image, text and variant, got {corpus.schema_arrow.names}"
        )
    version = subprocess.check_output(
        ["tesseract", "--version"], text=True
    ).splitlines()[0]
    started = time.monotonic()
    stats = {}
    cache = args.dataset.parent / "images"
    if args.download_images:
        cache.mkdir(exist_ok=True)

    def score(record):
        payload = image_bytes(record["image"], cache, args.download_images)
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = Path(temp_dir) / "page"
            image_path.write_bytes(payload)
            result = subprocess.run(
                [
                    "tesseract",
                    str(image_path),
                    "stdout",
                    "--tessdata-dir",
                    str(args.tessdata),
                    "-l",
                    "rus",
                    "--psm",
                    str(args.psm),
                ],
                capture_output=True,
                text=True,
                check=True,
                timeout=60,
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            )
        reference = normalize(record["text"])
        return (
            record["variant"],
            Levenshtein.distance(reference, normalize(result.stdout)),
            len(reference),
        )

    records = corpus.read(columns=["image", "text", "variant"]).to_pylist()
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for variant, edits, length in executor.map(
            score, records[: args.limit or None]
        ):
            totals = stats.setdefault(
                variant, {"pages": 0, "edits": 0, "reference_characters": 0}
            )
            totals["pages"] += 1
            totals["edits"] += edits
            totals["reference_characters"] += length
    pages = sum(x["pages"] for x in stats.values())
    errors = sum(x["edits"] for x in stats.values())
    size = sum(x["reference_characters"] for x in stats.values())
    if not size:
        raise ValueError("The benchmark has no reference characters")
    return {
        "dataset": "metrika-labs/ru-ocr-benchmark-hard/pages/test",
        "dataset_sha256": hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        "language_model_sha256": hashlib.sha256(
            (args.tessdata / "rus.traineddata").read_bytes()
        ).hexdigest(),
        "engine": version,
        "language": "rus",
        "psm": args.psm,
        "pages": pages,
        "edits": errors,
        "reference_characters": size,
        "cer": errors / size,
        "by_variant": {
            key: {**value, "cer": value["edits"] / value["reference_characters"]}
            for key, value in stats.items()
        },
        "elapsed_seconds": round(time.monotonic() - started, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset", type=Path, default=Path("artifacts/ocr/pages.parquet")
    )
    parser.add_argument("--tessdata", type=Path, default=Path("artifacts/ocr/tessdata"))
    parser.add_argument("--psm", type=int, default=3)
    parser.add_argument(
        "--limit", type=int, default=0, help="Number of pages; 0 means all"
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--download-images", action="store_true")
    args = parser.parse_args()
    if args.limit < 0 or args.workers < 1:
        parser.error("--limit must be nonnegative and --workers must be positive")
    print(json.dumps(run(args), indent=2))


if __name__ == "__main__":
    main()
