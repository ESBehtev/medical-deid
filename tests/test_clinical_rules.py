import unittest

from modeling.baseline import detect, redact
from modeling.clinical_rules import detect_clinical


class ClinicalRulesTests(unittest.TestCase):
    def test_explicit_passport_labels_and_negative_controls(self):
        examples = (
            ("Паспорт гражданина РФ: ", "00 00 000812"),
            ("Паспорт России № ", "0000-000623"),
            ("Паспортные данные: ", "0000000715"),
            ("Серия / номер паспорта: ", "00 00 000921"),
            ("Серия и номер паспорта: ", "00 00 000124"),
        )
        clinical = "\nСерия и номер: 00 00 000536\nНомер исследования: 0000000333"
        for label, number in examples:
            with self.subTest(label=label):
                source = label + number + clinical
                spans = detect_clinical(source, detect)
                self.assertEqual(len(spans), 1)
                span = spans[0]
                self.assertEqual(span.type, "PASSPORT")
                self.assertEqual(source[span.start : span.end], number)
                self.assertEqual(redact(source, spans), label + "[PASSPORT]" + clinical)

    def test_ocr_email_with_parenthesis_before_at(self):
        source = "Ответ направить на case0001 (@Фехатрle.test. Глюкоза 5,4."
        self.assertEqual(
            redact(source, detect_clinical(source, detect)),
            "Ответ направить на [EMAIL]. Глюкоза 5,4.",
        )
