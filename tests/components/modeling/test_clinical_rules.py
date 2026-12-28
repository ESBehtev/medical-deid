import unittest

from modeling.baseline import Entity, detect, redact
from modeling.clinical_rules import detect_clinical
from modeling.clinical_test import fixture


class ClinicalRulesTests(unittest.TestCase):
    def test_unlabelled_initials_in_ocr_prose(self):
        for gap in ("", " ", "\n", "\r\n", "\u00a0"):
            text = f"Творчество М.Ю.{gap}Лермонтова. В. А.\nСаушкин пишет."
            self.assertEqual(
                redact(text, detect_clinical(text, lambda _: [])),
                "Творчество [PERSON]. [PERSON] пишет.",
            )
        text = "Ф.И.О.: Тестов А. М.\nКонтроль через 5 дней. 5 мг. В/в."
        self.assertEqual(
            redact(text, detect_clinical(text, detect)),
            "Ф.И.О.: [PERSON]\nКонтроль через 5 дней. 5 мг. В/в.",
        )

    def test_oms_handles_ocr_label_without_changing_numbers_in_other_fields(self):
        number = "0000 0000 0000 0042"
        for label in ("OMC Ne ", "OMC № ", "ОMС: ", "Полис OМС No. "):
            with self.subTest(label=label):
                original = label + number + "\nКод исследования: " + number
                self.assertEqual(
                    redact(original, detect_clinical(original, detect)),
                    label + "[OMS]\nКод исследования: " + number,
                )
        for line in ("TOMC № " + number, "OMC 00000000000000000", "OMC: 1234"):
            self.assertEqual(detect_clinical(line, detect), [])

    def test_explicit_name_completes_partial_ner_span(self):
        text = "ФИО пациента: Тестов А. М.\nКонтроль через 5 дней."
        start = text.index("Тестов")
        spans = detect_clinical(text, lambda _: [Entity(start, start + 6, "PERSON")])
        self.assertEqual(len(spans), 1)
        self.assertEqual(
            redact(text, spans), "ФИО пациента: [PERSON]\nКонтроль через 5 дней."
        )

    def test_regression_on_synthetic_names_even_if_ner_misses(self):
        for case in (18, 42, 66, 106, 114, 138, 154, 162, 181, 186):
            with self.subTest(case=case):
                text, gold = fixture(case)
                name = next(Entity(*span) for span in gold if span[2] == "PERSON")
                self.assertIn(name, detect_clinical(text, lambda _: []))

    def test_labelled_uppercase_name_and_compact_snils(self):
        source = "Пациент: ТЕСТОВ ИВАН ПАВЛОВИЧ\nСНИЛС № 80000000000\nКод: 00000000000"
        self.assertEqual(
            redact(source, detect_clinical(source, detect)),
            "Пациент: [PERSON]\nСНИЛС № [SNILS]\nКод: 00000000000",
        )

    def test_clinical_negative_controls(self):
        text = "Заключение передано: Городская Клиническая Больница.\nДля пациента назначено 10 мг."
        self.assertEqual(detect_clinical(text, detect), [])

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

    def test_next_column_is_not_part_of_the_name(self):
        text = "ФИО: Тестов Иван Дата рождения: 12.01.2012"
        self.assertEqual(
            redact(text, detect_clinical(text, detect)),
            "ФИО: [PERSON] Дата рождения: [BIRTH_DATE]",
        )
