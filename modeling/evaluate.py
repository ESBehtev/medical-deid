"""Score the baseline on the hand-labelled development examples."""

import json
from collections import Counter

from modeling.baseline import Entity, detect, merge
from modeling.examples import EXAMPLES


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def example_records():
    for case, (text, labels) in enumerate(EXAMPLES, 1):
        gold = set()
        for label, value in labels:
            assert text.count(value) == 1, (case, label)
            start = text.index(value)
            gold.add(Entity(start, start + len(value), label))
        yield case, text, gold


def evaluate(records=None, target_types=None, detector=detect):
    totals = Counter()
    categories = {}
    errors = []
    if records is None:
        records = example_records()
    for case, text, gold in records:
        totals["documents"] += 1
        predicted = {
            span
            for span in detector(text)
            if target_types is None or span.type in target_types
        }
        masked = {
            i for span in merge(list(predicted)) for i in range(span.start, span.end)
        }
        sensitive = {i for span in gold for i in range(span.start, span.end)}
        totals["documents_with_gold"] += bool(gold)
        totals["documents_with_residual"] += bool(sensitive - masked)
        for span in gold:
            covered = all(i in masked for i in range(span.start, span.end))
            totals["fully_hidden"] += covered
            categories.setdefault(span.type, Counter())["fully_hidden"] += covered
        totals["gold"] += len(gold)
        totals["extra_hidden_chars"] += len(masked - sensitive)
        totals["non_personal_chars"] += len(text) - len(sensitive)
        for key, spans in (
            ("tp", gold & predicted),
            ("fp", predicted - gold),
            ("fn", gold - predicted),
        ):
            totals[key] += len(spans)
            for span in sorted(spans):
                categories.setdefault(span.type, Counter())[key] += 1
                if key != "tp":
                    errors.append({"case": case, "kind": key, "type": span.type})

    def scores(counts):
        tp, fp, fn = (counts[key] for key in ("tp", "fp", "fn"))
        return {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": ratio(tp, tp + fp),
            "recall": ratio(tp, tp + fn),
            "f1": ratio(2 * tp, 2 * tp + fp + fn),
        }

    return {
        "documents": totals["documents"],
        "documents_with_gold": totals["documents_with_gold"],
        "documents_with_residual": totals["documents_with_residual"],
        "document_residual_rate": ratio(
            totals["documents_with_residual"], totals["documents"]
        ),
        "strict_micro": scores(totals),
        "per_category": {
            label: {
                **scores(counts),
                "redaction_recall": ratio(
                    counts["fully_hidden"], counts["tp"] + counts["fn"]
                ),
            }
            for label, counts in sorted(categories.items())
        },
        "redaction_recall": ratio(totals["fully_hidden"], totals["gold"]),
        "extra_redaction": ratio(
            totals["extra_hidden_chars"], totals["non_personal_chars"]
        ),
        "errors": errors,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
