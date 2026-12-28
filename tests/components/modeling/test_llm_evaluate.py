import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modeling.llm_evaluate import main


class StrictEvaluationTests(unittest.TestCase):
    def test_strict_failure_saves_report_without_exception_details(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "result.json"
            with (
                patch("sys.argv", ["evaluate", "--strict", "--output", str(path)]),
                patch(
                    "modeling.llm_evaluate.review",
                    side_effect=ValueError("private-text"),
                ),
                patch("modeling.llm_evaluate.model_available", return_value=False),
                patch("modeling.llm_evaluate.mlflow.set_tracking_uri"),
                patch("builtins.print"),
            ):
                with self.assertRaises(SystemExit):
                    main()
            result = json.loads(path.read_text())
            self.assertEqual(result["passed"], 0)
            self.assertGreater(result["total"], 0)
            self.assertEqual(
                {row["error"] for row in result["cases"]}, {"review_unavailable"}
            )
            self.assertNotIn("private-text", path.read_text())
