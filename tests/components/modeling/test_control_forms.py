import unittest
from collections import Counter

from modeling.control_forms import fingerprint, records
from modeling.clinical_test import fixture


class ControlFormsTests(unittest.TestCase):
    def test_control_v1_has_fixed_labels_and_distinct_texts(self):
        rows = list(records())
        self.assertEqual(
            fingerprint(rows),
            "8e685c77d11bd5433326f7071de8bf0fd53003cf4dece0efd2de7a8d2aaf7e91",
        )
        self.assertEqual(len(rows), 40)
        texts = {text for _, text, _ in rows}
        self.assertEqual(len(texts), 40)
        self.assertTrue(texts.isdisjoint(fixture(i)[0] for i in range(1, 201)))
        self.assertEqual(sum(not gold for _, _, gold in rows), 4)
        counts = Counter(span.type for _, _, gold in rows for span in gold)
        self.assertEqual(len(counts), 7)
        self.assertGreaterEqual(min(counts.values()), 30)

    def test_repeated_values_have_distinct_offsets(self):
        _, text, gold = next(row for row in records() if row[0] == "control-400")
        emails = sorted(s for s in gold if s.type == "EMAIL")
        self.assertEqual(
            [text[s.start : s.end] for s in emails], ["control400@example.test"] * 2
        )
        self.assertLess(emails[0].end, emails[1].start)
