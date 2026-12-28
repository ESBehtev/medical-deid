import json
import os
import tempfile
import unittest
from unittest.mock import patch

import mlflow

from backend.review import review


class ReviewTests(unittest.TestCase):
    def test_normalization_rejects_changes_to_units_negation_and_decimals(self):
        for source, changed in (
            ("Доза 10 мг.", "Доза 10 г."),
            ("Боль не отмечена.", "Боль отмечена."),
            ("Показатель 5,4.", "Показатель 5-4."),
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.call(source, {"text": changed}, task="normalize")
        source = "Oсмотр  10 мг."
        fixed = "Осмотр 10 мг."
        self.assertEqual(
            self.call(source, {"text": fixed}, task="normalize")["normalized_text"],
            fixed,
        )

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
        with (
            patch.dict(
                os.environ,
                {
                    "DEID_LLM_URL": "http://localhost:18088/v1",
                    "DEID_LLM_ARTIFACTS": self.temporary.name + "/artifacts",
                },
            ),
            patch(
                "backend.review.chat",
                return_value=(
                    json.dumps(answer),
                    {"input_tokens": 10, "output_tokens": 5},
                ),
            ),
        ):
            return review(source, "a" * 32, task)

    def test_normalize_v2_selects_only_existing_edits(self):
        with patch.dict(os.environ, {"DEID_NORMALIZE_PROMPT": "normalize-v2"}):
            source = "Oсмотр  пациента\nпродолжается. Доза 10 мг. [PERSON]"
            result = self.call(
                source, {"accept": [3, 1, 2, 2, 0, 500]}, task="normalize"
            )
            self.assertEqual(
                result["normalized_text"],
                "Осмотр пациента продолжается. Доза 10 мг. [PERSON]",
            )
            self.assertEqual(
                self.call(source, {"accept": []}, task="normalize")["normalized_text"],
                source,
            )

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
