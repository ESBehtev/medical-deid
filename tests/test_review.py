import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import mlflow

from backend.review import review


class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.trace_env = patch.dict(
            os.environ, {"MLFLOW_ENABLE_ASYNC_TRACE_LOGGING": "false"}
        )
        cls.trace_env.start()
        cls.old_uri = mlflow.get_tracking_uri()
        mlflow.set_tracking_uri("sqlite:///" + cls.temporary.name + "/tracking.db")

    @classmethod
    def tearDownClass(cls):
        mlflow.set_tracking_uri(cls.old_uri)
        cls.temporary.cleanup()
        cls.trace_env.stop()

    def call(self, source, answer, task="review"):
        response = io.BytesIO(
            json.dumps(
                {
                    "done": True,
                    "message": {"content": json.dumps(answer)},
                    "prompt_eval_count": 10,
                    "eval_count": 5,
                }
            ).encode()
        )
        with (
            patch.dict(
                os.environ,
                {
                    "DEID_LLM_URL": "http://localhost:11434",
                    "DEID_LLM_ARTIFACTS": self.temporary.name + "/artifacts",
                },
            ),
            patch("backend.review.build_opener") as opener,
        ):
            opener.return_value.open.return_value = response
            return review(source, "a" * 32, task)

    def test_exact_quote_and_telemetry(self):
        result = self.call(
            "Получатель Иванов Иван Иванович.",
            {"findings": [{"text": "Иванов Иван Иванович", "type": "PERSON"}]},
        )
        self.assertEqual(
            result["findings"][0], {"start": 11, "end": 31, "type": "PERSON"}
        )
        self.assertEqual(result["usage"]["output_tokens"], 5)

    def test_existing_markers_are_ignored_and_real_finding_is_preserved(self):
        source = "Пациент: [PERSON]. Документ: 000 000001."
        result = self.call(
            source,
            {
                "findings": [
                    {"text": "[PERSON]", "type": "PERSON"},
                    {"text": "000 000001", "type": "PASSPORT"},
                ]
            },
        )
        self.assertEqual(len(result["findings"]), 1)
        self.assertEqual(result["findings"][0]["type"], "PASSPORT")
        empty = self.call(
            "Пациент: [PERSON]", {"findings": [{"text": "[PERSON]", "type": "PERSON"}]}
        )
        self.assertEqual(empty["findings"], [])

    def test_invented_quote_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "^review_failed$"):
            self.call(
                "PrivatePatientSentinel",
                {"findings": [{"text": "Несуществующая цитата", "type": "PERSON"}]},
            )
        with open(self.temporary.name + "/tracking.db", "rb") as database:
            self.assertNotIn(b"PrivatePatientSentinel", database.read())

    def test_normalization_preserves_numbers_and_markers(self):
        source = "Доза 10 мг. [PERSON]"
        for unsafe in ("Доза 20 мг. [PERSON]", "Доза 10 мг. Иванов"):
            with self.subTest(unsafe=unsafe), self.assertRaises(ValueError):
                self.call(source, {"text": unsafe}, task="normalize")
        self.assertEqual(
            self.call(source, {"text": source}, task="normalize")["normalized_text"],
            source,
        )
