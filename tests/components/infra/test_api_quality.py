import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import app
from infra.api_quality import measure, run
from modeling.control_forms import records


class LiveReportTests(unittest.TestCase):
    def test_synthetic_text_report_contains_aggregates_only(self):
        with (
            patch.dict(os.environ, {"DEID_MODEL": "", "DEID_LLM_URL": ""}),
            patch("backend.app.has_russian_ocr", return_value=True),
            self.assertLogs("uvicorn.error", level="INFO") as logs,
            TestClient(app) as client,
        ):
            report = run(client, 0, "tesseract", None)
        self.assertEqual(report["clinical_txt"]["documents"], 200)
        self.assertEqual(report["control-forms-v1"]["gold"], 261)
        self.assertNotIn("example.test", json.dumps(report))
        self.assertNotIn("example.test", "\n".join(logs.output))

    def test_unstable_model_invalidates_report(self):
        with (
            patch.dict(os.environ, {"DEID_MODEL": "", "DEID_LLM_URL": ""}),
            TestClient(app) as client,
        ):
            with self.assertRaisesRegex(RuntimeError, "Model changed"):
                measure(client, records(), "different")
