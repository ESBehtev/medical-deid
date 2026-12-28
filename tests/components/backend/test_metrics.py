import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import app


class MetricsTests(unittest.TestCase):
    def test_requests_and_sensitive_paths_are_bounded(self):
        with (
            patch("backend.app.has_russian_ocr", return_value=True),
            TestClient(app) as client,
        ):
            client.get("/private-patient-name")
            client.post(
                "/api/v1/anonymize",
                files={"file": ("sample.txt", "Телефон: +7 (000) 000-00-01".encode())},
            )
            response = client.get("/metrics")
        self.assertEqual(response.status_code, 200)
        text = response.text
        self.assertIn('route="other",status="404"', text)
        self.assertIn(
            'deid_http_duration_seconds_count{mode="text",route="/api/v1/anonymize"}',
            text,
        )
        self.assertIn('deid_entities_total{type="PHONE"}', text)
        self.assertNotIn("private-patient-name", text)
        self.assertNotIn("+7 (000)", text)
