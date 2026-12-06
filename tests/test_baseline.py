import unittest

from modeling.baseline import Entity, detect, redact
from modeling.evaluate import evaluate


class BaselineTests(unittest.TestCase):
    def test_scoped_evaluation_ignores_outside_types(self):
        text = "Почта: demo@example.test"
        result = evaluate([("case", text, set())], {"PERSON"})
        self.assertEqual(result["documents"], 1)
        self.assertEqual(result["strict_micro"]["fp"], 0)

    def test_offsets_and_replacement(self):
        text = "Пациент: Тестов Иван. Лечение продолжается."
        spans = detect(text)
        self.assertEqual(len(spans), 1)
        self.assertEqual(text[spans[0].start : spans[0].end], "Тестов Иван")
        self.assertEqual(
            redact(text, spans), "Пациент: [PERSON]. Лечение продолжается."
        )

    def test_overlapping_detections_mask_the_union(self):
        spans = [Entity(2, 6, "PERSON"), Entity(4, 8, "PHONE")]
        self.assertEqual(redact("0123456789", spans), "01[PERSON]89")

    def test_clinical_dates_and_doses_are_preserved(self):
        text = "Дата исследования: 12.11.2026. Принимать по 10 мг."
        self.assertEqual(redact(text, detect(text)), text)

    def test_eval_reports_known_miss(self):
        result = evaluate()
        self.assertEqual(result["strict_micro"]["fn"], 1)
        self.assertEqual(
            result["errors"], [{"case": 4, "kind": "fn", "type": "PERSON"}]
        )
