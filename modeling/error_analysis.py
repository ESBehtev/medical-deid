"""Summarize strict detection errors without publishing document text."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def summarize(report, corpus):
    groups = {}
    with corpus.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            groups[row["id"]] = row["group"]
    counts = defaultdict(Counter)
    with report.open(encoding="utf-8") as stream:
        for error in json.load(stream)["errors"]:
            group = groups[error["case"]]
            counts[group][f"{error['type']}_{error['kind']}"] += 1
    return dict(sorted(counts.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(summarize(args.report, args.input), indent=2))


if __name__ == "__main__":
    main()
