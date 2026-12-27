import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import app
from frontend.app import request_anonymization


class CorrelationTests(unittest.TestCase):
    def test_frontend_and_api_share_identifier_without_document_logs(self):
        with (
            patch("backend.app.has_russian_ocr", return_value=True),
            TestClient(app) as client,
        ):

            def post(url, **kwargs):
                self.assertIs(kwargs.pop("trust_env"), False)
                return client.post("/api/v1/anonymize", **kwargs)

            with (
                self.assertLogs("uvicorn.error", level="INFO") as api_logs,
                self.assertLogs("medical_deid", level="INFO") as ui_logs,
                patch("frontend.app.httpx.post", side_effect=post),
            ):
                result = request_anonymization(
                    ("private-name.txt", "Телефон: +7 (000) 000-00-01".encode())
                )
        request_id = result["request_id"]
        events = [
            json.loads(record.getMessage())
            for record in api_logs.records + ui_logs.records
        ]
        self.assertTrue(all(event["request_id"] == request_id for event in events))
        self.assertIn("request_sent", {event["event"] for event in events})
        self.assertIn("request_finished", {event["event"] for event in events})
        serialized = json.dumps(events)
        self.assertNotIn("private-name", serialized)
        self.assertNotIn("+7 (000)", serialized)

    def test_error_paths_and_untrusted_identifier(self):
        with (
            patch("backend.app.has_russian_ocr", return_value=True),
            TestClient(app) as client,
        ):
            request_id = "a" * 32
            response = client.post(
                "/api/v1/anonymize", headers={"X-Request-ID": request_id}
            )
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.headers["X-Request-ID"], request_id)
            self.assertEqual(response.json()["request_id"], request_id)
            response = client.post(
                "/api/v1/anonymize",
                headers={"X-Request-ID": "unsafe-value"},
                files={"file": ("sample.txt", b"sample")},
            )
            self.assertRegex(response.headers["X-Request-ID"], "^[a-f0-9]{32}$")
            with patch(
                "backend.app.extract", side_effect=RuntimeError("private content")
            ):
                response = client.post(
                    "/api/v1/anonymize",
                    headers={"X-Request-ID": request_id},
                    files={"file": ("sample.txt", b"sample")},
                )
            self.assertEqual(response.status_code, 500)
            self.assertEqual(
                response.json(), {"request_id": request_id, "code": "internal_error"}
            )
