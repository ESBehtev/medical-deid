import unittest

from modeling.baseline import Entity
from modeling.clinical_test import fixture, score_ocr


class ClinicalChallengeTests(unittest.TestCase):
    def test_category_breakdown_separates_detector_and_ocr(self):
        by_type = {}
        gold = [Entity(0, 3, "OMS"), Entity(4, 7, "PHONE"), Entity(8, 11, "SNILS")]
        scores = score_ocr(
            "123 456 789", "123 456 7X9", gold, lambda _: gold[:1], by_type
        )
        self.assertEqual(scores["gold"], 3)
        self.assertEqual(by_type["OMS"], {"fully_hidden": 1})
        self.assertEqual(by_type["PHONE"], {"detector_miss": 1})
        self.assertEqual(by_type["SNILS"], {"ocr_loss": 1})

    def test_annotations_have_all_seven_classes(self):
        text, spans = fixture(1)
        self.assertEqual(len({span[2] for span in spans}), 7)
        self.assertIn("case0001@example.test", [text[a:b] for a, b, _ in spans])
        self.assertEqual(fixture(10)[1], [])

    def test_ocr_loss_and_detector_miss_are_distinct(self):
        text = "Код 1234."
        spans = {Entity(4, 8, "OMS")}
        self.assertEqual(
            score_ocr(text, "Код 124.", spans, lambda _: [])["ocr_loss"], 1
        )
        self.assertEqual(score_ocr(text, text, spans, lambda _: [])["detector_miss"], 1)
        self.assertEqual(
            score_ocr(text, "Код\n1234.", spans, lambda _: spans)["fully_hidden"], 1
        )
