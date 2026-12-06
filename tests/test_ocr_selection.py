import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import app
from modeling.baseline import detect, redact
from modeling.clinical_rules import detect_clinical


class OCRSelectionTests(unittest.TestCase):
    def test_mixed_script_email_preserves_surrounding_text(self):
        source = "Почта: сase001 @ехample.test\nГлюкоза 5,4 ммоль/л."
        result = redact(source, detect_clinical(source, detect))
        self.assertEqual(result, "Почта: [EMAIL]\nГлюкоза 5,4 ммоль/л.")

    def test_ambiguous_series_requires_form_context(self):
        field = "Серия и номер: 00 00 000003"
        self.assertEqual(detect_clinical(field, detect), [])
        text = "РЕЗУЛЬТАТ ЛАБОРАТОРИИ\n" + field
        self.assertEqual(
            redact(text, detect_clinical(text, detect)),
            "РЕЗУЛЬТАТ ЛАБОРАТОРИИ\nСерия и номер: [PASSPORT]",
        )

    def test_api_passes_selected_engine_and_rejects_unknown(self):
        with patch("backend.app.has_russian_ocr", return_value=True):
            with TestClient(app) as client:
                with patch(
                    "backend.app.extract", return_value=("Текст", [])
                ) as extract:
                    response = client.post(
                        "/api/v1/anonymize?ocr_engine=ppocr",
                        files={"file": ("sample.png", b"sample")},
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(extract.call_args.kwargs["ocr_engine"], "ppocr")
                response = client.post(
                    "/api/v1/anonymize?ocr_engine=unknown",
                    files={"file": ("sample.txt", b"sample")},
                )
                self.assertEqual(response.status_code, 422)
