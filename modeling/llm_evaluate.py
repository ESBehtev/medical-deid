"""Evaluate optional review and normalization on versioned synthetic cases."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

import mlflow

from backend.inference import model_name
from backend.review import PROMPTS, review


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=Path("artifacts/llm/evaluation.json")
    )
    args = parser.parse_args()
    source = Path("configs/llm/evaluation.json")
    mlflow.set_tracking_uri(
        os.getenv("MLFLOW_TRACKING_URI", "sqlite:///artifacts/mlflow/tracking.db")
    )
    rows = []
    for case in json.loads(source.read_text()):
        try:
            result = review(case["text"], uuid4().hex, task=case["task"])
            if case["task"] == "review":
                actual = {
                    (case["text"][s["start"] : s["end"]], s["type"])
                    for s in result["findings"]
                }
                expected = {(s["text"], s["type"]) for s in case["expected"]}
                passed = actual == expected
            else:
                passed = result["normalized_text"] == case["expected_text"]
            rows.append(
                {
                    "id": case["id"],
                    "passed": passed,
                    "run_id": result["run_id"],
                    "usage": result["usage"],
                }
            )
        except ValueError:
            rows.append(
                {"id": case["id"], "passed": False, "error": "invalid_or_unavailable"}
            )
        print(rows[-1], flush=True)
    report = {
        "dataset_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "prompt_versions": {
            "review": os.getenv("DEID_REVIEW_PROMPT", "review-v3"),
            "normalize": os.getenv("DEID_NORMALIZE_PROMPT", "normalize-v1"),
        },
        "model": model_name(),
        "cases": rows,
        "passed": sum(row["passed"] for row in rows),
        "total": len(rows),
    }
    report["prompt_sha256"] = {
        name: hashlib.sha256((PROMPTS / (name + ".txt")).read_bytes()).hexdigest()
        for name in report["prompt_versions"].values()
    }
    output = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
