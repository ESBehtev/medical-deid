import json
import tempfile
import unittest
from pathlib import Path

from modeling.external_ocr import (
    ENGINES,
    SAMPLE_SHA,
    compare,
    fingerprint,
    choose_handwriting,
    choose_printed,
    score,
    summarize,
)


class ExternalOcrTests(unittest.TestCase):
    def test_stratified_selection_is_order_independent(self):
        rows = [
            {"variant": "originals", "id": i, "text": "x" * i} for i in range(1, 30)
        ]
        self.assertEqual(choose_printed(rows), choose_printed(reversed(rows)))
        self.assertEqual(len({r["id"] for r in choose_printed(rows)}), 12)
        items = [
            {"image_path": f"images/w{i}_A_{c}_p1.jpg"}
            for i in range(15)
            for c in ("light", "dark", "scan")
        ]
        chosen = list(choose_handwriting(items))
        self.assertEqual(chosen, list(choose_handwriting(reversed(items))))
        self.assertEqual(len({r["image_path"].split("_")[0] for r, c in chosen}), 12)
        for group in ("light", "dark", "scan"):
            self.assertEqual(sum(c == group for r, c in chosen), 4)

    def test_missing_pages_and_hallucinations_are_penalized(self):
        rows = [
            score("аб вг", "аБ  вг"),
            score("аб", "discard", "ocr_timeout"),
            score("д", ""),
            score("е", "еее"),
        ]
        metrics = summarize([dict(row, ms=50) for row in rows])
        self.assertEqual(metrics["pages"], 4)
        self.assertEqual(metrics["errors"], {"ocr_timeout": 1, "empty": 1})
        self.assertAlmostEqual(metrics["cer"], 6 / 9)
        self.assertEqual(metrics["over_reference_length_in_edits"], 1)
        self.assertEqual(metrics["wer"], 4 / 5)
        self.assertNotIn("discard", str(rows))

    def test_comparison_requires_identical_input_and_counts_ties_separately(self):
        items = [("printed", "one", "ab", b"page"), ("light", "two", "cd", b"page2")]
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for engine in ENGINES:
                rows = [
                    dict(score(ref, ref), id=key, group=group, ms=1)
                    for group, key, ref, _ in items
                ]
                report = dict(engine=engine, sample=fingerprint(items), rows=rows)
                (folder / (engine + ".json")).write_text(json.dumps(report))
            scores = compare(items, folder)
            self.assertEqual(scores["handwritten"]["vlm"]["outright_wins"], 0)
            self.assertEqual(
                scores["handwritten"]["vlm"]["paired_delta_cer_95_vs_ppocr"], [0, 0]
            )
            self.assertEqual(
                scores["handwritten"]["vlm"]["simulated_cer_ppocr_on_failure"], 0
            )
            rows.pop()
            (folder / "vlm.json").write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "do not match"):
                compare(items, folder)

    def test_published_results_have_only_metrics_on_the_same_24_pages(self):
        folder = Path(__file__).resolve().parents[3] / "docs/benchmarks/ocr-real-v1"
        pages = None
        for engine in ENGINES:
            data = json.loads((folder / (engine + ".json")).read_text())
            self.assertEqual(data["sample"], SAMPLE_SHA)
            self.assertEqual(data["engine"], engine)
            rows = data["rows"]
            ids = [
                (row["id"], row["group"], row["characters"], row["words"])
                for row in rows
            ]
            self.assertEqual(len(set(ids)), 24)
            if pages is not None:
                self.assertEqual(ids, pages)
            pages = ids
            for row in rows:
                self.assertEqual(
                    set(row),
                    set(
                        "id group characters words edits word_edits ms length error".split()
                    ),
                )
                if row["error"]:
                    self.assertEqual(row["length"], 0)
                    self.assertEqual(row["characters"], row["edits"])
            for name, part in (("printed", rows[:12]), ("handwritten", rows[12:])):
                self.assertEqual(summarize(part), data["summary"][name])
