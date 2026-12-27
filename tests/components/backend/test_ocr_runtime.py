import os
import subprocess
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from backend.app import app, has_russian_ocr
from backend.extract import ExtractionError
from backend.rapid_ocr import recognize_rapid


class OCRRuntimeTests(unittest.TestCase):
    def test_ready_distinguishes_optional_features(self):
        with (
            patch.dict(os.environ, {"DEID_LLM_URL": "", "DEID_PPOCR_MODEL": ""}),
            patch("backend.app.has_russian_ocr", return_value=True),
            TestClient(app) as client,
        ):
            data = client.get("/readyz").json()
            self.assertTrue(data["ocr"])
            self.assertFalse(data["llm_configured"])
            self.assertFalse(data["ppocr_configured"])
            self.assertEqual(data["llm_max_chars"], 4000)

    def test_bilingual_mode_requires_both_languages(self):
        with (
            patch.dict(os.environ, {"DEID_TESS_LANG": "rus+eng"}),
            patch("backend.app.shutil.which", return_value="tesseract"),
            patch(
                "backend.app.subprocess.check_output",
                side_effect=["rus\n", "eng\nrus\n"],
            ),
        ):
            self.assertFalse(has_russian_ocr(None))
            self.assertTrue(has_russian_ocr(None))

    def test_rapid_converts_to_png_and_returns_text(self):
        with patch("backend.rapid_ocr.subprocess.run") as run:
            run.return_value.stdout = " Пример\n".encode()
            self.assertEqual(recognize_rapid(Image.new("L", (16, 16)), 4), "Пример")
            self.assertTrue(run.call_args.kwargs["input"].startswith(b"\x89PNG"))
            self.assertEqual(run.call_args.kwargs["timeout"], 4)

    def test_rapid_process_errors(self):
        for failure, status in (
            (OSError(), 503),
            (subprocess.CalledProcessError(1, "ocr"), 503),
            (subprocess.TimeoutExpired("ocr", 1), 504),
        ):
            with (
                self.subTest(status=status),
                patch("backend.rapid_ocr.subprocess.run", side_effect=failure),
            ):
                with self.assertRaises(ExtractionError) as caught:
                    recognize_rapid(Image.new("RGB", (4, 4)), 1)
                self.assertEqual(caught.exception.status, status)
