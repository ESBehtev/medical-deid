import base64
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(find_spec("streamlit"), "Install the ui extra to test Streamlit")
class FrontendTests(unittest.TestCase):
    def test_paste_serialization(self):
        from frontend.app import pasted_upload

        self.assertEqual(
            pasted_upload({"type": "text/plain", "content": "Пример"}),
            ("clipboard.txt", "Пример".encode()),
        )
        self.assertEqual(
            pasted_upload(
                {"type": "image/png", "content": base64.b64encode(b"image").decode()}
            ),
            ("clipboard.png", b"image"),
        )
        with patch("frontend.app.MAX_BYTES", 3), self.assertRaises(ValueError):
            pasted_upload({"type": "text/plain", "content": "Пример"})

    def test_app_starts_and_waits_for_document(self):
        from streamlit.testing.v1 import AppTest

        app_path = Path(__file__).resolve().parents[1] / "frontend/app.py"
        run = AppTest.from_file(str(app_path)).run()
        self.assertFalse(run.exception)
        process = next(button for button in run.button if button.label == "Обезличить")
        self.assertTrue(process.proto.disabled)
