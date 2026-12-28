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

    def test_duplicate_unmasked_copy_survives_perfect_recall(self):
        ref = "Дата рождения: 12.01.2012"
        field = Entity(ref.index("12"), len(ref), "BIRTH_DATE")
        text = ref + "\n12.01.2012"
        result = score_ocr(ref, text, [field], lambda _: [field])
        self.assertEqual(result["fully_hidden"], 1)
        self.assertEqual(result["exposed_occurrences"], 1)
        self.assertEqual(result["documents_with_exact_residual"], 1)
        both = [field, Entity(len(ref) + 1, len(text), "BIRTH_DATE")]
        self.assertEqual(
            score_ocr(text, text, both, lambda _: both)[
                "documents_with_residual_signal"
            ],
            0,
        )
        self.assertEqual(
            score_ocr(text, text, both, lambda _: [])["exposed_occurrences"], 2
        )

    def test_ocr_loss_can_leave_visible_digits(self):
        field = Entity(0, 11, "PHONE")
        for hidden in (True, False):
            result = score_ocr(
                "70000001234",
                "70000001239",
                [field],
                lambda _: [field] if hidden else [],
            )
            self.assertEqual(result["ocr_loss"], 1)
            self.assertEqual(result["documents_with_exact_residual"], 0)
            self.assertEqual(result["documents_with_fragment"], int(not hidden))
            self.assertEqual(result["documents_with_residual_signal"], int(not hidden))

    def test_mask_is_a_boundary(self):
        result = score_ocr(
            "1234", "12 x 34", [Entity(0, 4, "OMS")], lambda _: [Entity(3, 4, "PERSON")]
        )
        self.assertEqual(result["documents_with_residual_signal"], 0)

    def test_removed_line_is_a_loss_not_a_visible_value(self):
        ref = "Осмотр\nСНИЛС: 000-000-000 00"
        field = Entity(ref.index("000"), len(ref), "SNILS")
        scores = score_ocr(ref, "Осмотр", [field], lambda _: [])
        self.assertEqual(scores["ocr_loss"], 1)
        self.assertEqual(scores["documents_with_residual_signal"], 0)

    def test_same_value_in_two_fields_is_matched_once_per_visible_copy(self):
        source = "80000000000 80000000000"
        fields = [Entity(0, 11, "SNILS"), Entity(12, 23, "PHONE")]
        scores = score_ocr(source, source, fields, lambda _: fields[:1])
        self.assertEqual(scores["exposed_occurrences"], 1)
        self.assertEqual(scores["documents_with_exact_residual"], 1)
        self.assertEqual(scores["detector_miss"], 1)
