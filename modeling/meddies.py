"""Prepare and score the Russian Meddies development corpus."""

import argparse
import hashlib
import json
import re
import shutil
import time
from collections import Counter
from pathlib import Path
from urllib.request import urlopen

from pyarrow.parquet import ParquetFile

from modeling.baseline import Entity
from modeling.evaluate import evaluate

DATASET = "Meddies/meddies-pii-v2"
REVISION = "5dbe7cde649446028f628820c204bf53bb296894"
URL = (
    f"https://huggingface.co/datasets/{DATASET}/resolve/{REVISION}"
    "/russian/train-00000-of-00001.parquet"
)
SOURCE_SHA256 = "f5fe0ed335c133e77eabd5ac3a9a025c90d188c4f1d0b4a607ad1799ef3bf793"
LABELS = {"human_name": "PERSON", "phone_number": "PHONE", "email_address": "EMAIL"}


def download(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        temporary = path.with_suffix(".part")
        with urlopen(URL, timeout=60) as source, temporary.open("wb") as target:
            shutil.copyfileobj(source, target)
        temporary.replace(path)


def prepare(path, output):
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    if checksum != SOURCE_SHA256:
        raise ValueError(f"Unexpected checksum for {path}")
    source = ParquetFile(path)
    manifest = {
        "source": DATASET,
        "revision": REVISION,
        "config": "russian",
        "source_split": "train",
        "license": "CC-BY-NC-4.0",
        "source_sha256": checksum,
        "labels": LABELS,
        "split_method": "sha256 of normalized document type, modulo 5",
        "source_rows": source.metadata.num_rows,
        "duplicates": 0,
        "invalid_annotation_rows": 0,
    }
    counts = {"train": Counter(), "validation": Counter()}
    groups = {"train": set(), "validation": set()}
    seen = set()
    output.mkdir(parents=True, exist_ok=True)
    with (
        (output / "train.jsonl.part").open("w", encoding="utf-8") as train,
        (output / "validation.jsonl.part").open("w", encoding="utf-8") as val,
    ):
        for batch in source.iter_batches(
            batch_size=256, columns=["text", "label", "info"]
        ):
            for row in batch.to_pylist():
                text = row["text"]
                digest = hashlib.sha256(text.encode()).hexdigest()
                gold = set()
                spans = row["label"]
                if any(
                    not (
                        0 <= s["start"] < s["end"] <= len(text)
                        and text[s["start"] : s["end"]] == s["text"]
                    )
                    for s in spans
                ):
                    manifest["invalid_annotation_rows"] += 1
                    continue
                for span in spans:
                    start, end = span["start"], span["end"]
                    if label := LABELS.get(span["category"]):
                        gold.add(Entity(start, end, label))
                if digest in seen:
                    manifest["duplicates"] += 1
                    continue
                seen.add(digest)
                group = re.sub(
                    r"[\W_]+", " ", row["info"]["document_type"].casefold()
                ).strip()
                group_hash = int(hashlib.sha256(group.encode()).hexdigest(), 16)
                split = "validation" if group_hash % 5 == 0 else "train"
                groups[split].add(group)
                counts[split]["documents"] += 1
                counts[split].update(span.type for span in gold)
                record = {
                    "id": digest,
                    "text": text,
                    "entities": [
                        [span.start, span.end, span.type] for span in sorted(gold)
                    ],
                    "group": group,
                }
                (val if split == "validation" else train).write(
                    json.dumps(record, ensure_ascii=False) + "\n"
                )
    for split, count in counts.items():
        if not count["documents"] or any(not count[label] for label in LABELS.values()):
            raise ValueError(f"Missing documents or entities in {split}")
        (output / f"{split}.jsonl.part").replace(output / f"{split}.jsonl")
    manifest["counts"] = counts
    manifest["groups"] = {name: sorted(values) for name, values in groups.items()}
    (output / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def records(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            yield row["id"], row["text"], {Entity(*span) for span in row["entities"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser("download")
    fetch.add_argument("--source", type=Path, required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--source", type=Path, required=True)
    prep.add_argument("--output", type=Path, required=True)
    score = commands.add_parser("evaluate")
    score.add_argument("--input", type=Path, required=True)
    score.add_argument("--output", type=Path, required=True)
    score.add_argument("--model", help="spaCy package or local pipeline path for B1/H1")
    args = parser.parse_args()
    if args.command == "download":
        download(args.source)
    elif args.command == "prepare":
        print(json.dumps(prepare(args.source, args.output), indent=2))
    else:
        options = {}
        model = None
        if args.model:
            from modeling.ner import load_detector

            options["detector"], model = load_detector(args.model)
        started = time.monotonic()
        result = evaluate(records(args.input), set(LABELS.values()), **options)
        result["model"] = model
        result["input_sha256"] = hashlib.sha256(args.input.read_bytes()).hexdigest()
        result["evaluation_seconds"] = round(time.monotonic() - started, 3)
        # The corpus annotates other identifiers outside our three-class scope.
        del result["extra_redaction"]
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(
            json.dumps(
                {key: value for key, value in result.items() if key != "errors"},
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
