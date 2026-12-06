import io
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from backend.app import app


class ApiTests(unittest.TestCase):
    def test_scanned_pdf_uses_ocr(self):
        Image.init()
        payload = io.BytesIO()
        Image.new("RGB", (200, 200), "white").save(payload, format="PDF")
        with (
            TestClient(app) as client,
            patch(
                "backend.extract.recognize", return_value="Пациент: Примеров Олег."
            ) as ocr,
        ):
            response = client.post(
                "/api/v1/anonymize",
                files={"file": ("sample.pdf", payload.getvalue())},
            )
        self.assertEqual(response.status_code, 200)
        ocr.assert_called_once()
        self.assertEqual(response.json()["anonymized_text"], "Пациент: [PERSON].")
        self.assertIn("ocr_may_miss_text", response.json()["warnings"])

    def test_txt_end_to_end_and_context(self):
        source = (
            "Пациент: Примеров Олег.\nРодилась 09.04.1981.\n"
            "Серия и номер паспорта 00 00 000099.\n"
            "Номер медицинского полиса: 0000 0000 0000 0099.\n"
            "Исследование от 15.10.2026. Доза: 10 мг."
        )
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/anonymize", files={"file": ("sample.txt", source.encode())}
            )
            self.assertEqual(client.get("/healthz").status_code, 200)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        data = response.json()
        self.assertEqual(data["extracted_text"], source)
        self.assertEqual(
            {span["type"] for span in data["entities"]},
            {"PERSON", "BIRTH_DATE", "PASSPORT", "OMS"},
        )
        self.assertIn(
            "Исследование от 15.10.2026. Доза: 10 мг.", data["anonymized_text"]
        )
        self.assertNotIn("09.04.1981", data["anonymized_text"])

    def test_json_errors_and_body_limit(self):
        with TestClient(app) as client:
            for name, body, status in (
                ("file.docx", b"", 415),
                ("file.pdf", b"invalid", 422),
                ("file.png", b"invalid", 422),
                ("file.txt", b"\xff", 422),
            ):
                response = client.post(
                    "/api/v1/anonymize", files={"file": (name, body)}
                )
                self.assertEqual(response.status_code, status, response.text)
                self.assertIn("request_id", response.json())
            with patch("backend.app.MAX_REQUEST", 500):
                response = client.post(
                    "/api/v1/anonymize", files={"file": ("big.txt", b"x" * 1000)}
                )
                self.assertEqual(response.status_code, 413, response.text)
