import unittest
from importlib.util import find_spec

from modeling.baseline import detect
from modeling.ner import load_detector


@unittest.skipUnless(find_spec("ru_core_news_sm"), "Install the ner extra to test B1")
class NerContractTests(unittest.TestCase):
    def test_offsets_and_non_person_rules(self):
        score, meta = load_detector("ru_core_news_sm")
        text = "Александр Пушкин посетил Москву. Почта: demo@example.test"
        spans = score(text)
        self.assertIn(
            "Александр Пушкин",
            [text[s.start : s.end] for s in spans if s.type == "PERSON"],
        )
        self.assertEqual(
            [span for span in spans if span.type != "PERSON"],
            [span for span in detect(text) if span.type != "PERSON"],
        )
        self.assertEqual(meta["version"], "3.8.0")


class RequiredReleaseTests(unittest.TestCase):
    def test_missing_manifest_refused_before_loading_spacy(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "Missing release"):
                load_detector(folder, require_release=True)

    def test_wrong_version_refused(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from unittest.mock import patch

        with (
            TemporaryDirectory() as folder,
            patch("modeling.release.verify", return_value={"version": "other"}),
        ):
            (Path(folder) / "release.json").touch()
            with self.assertRaisesRegex(ValueError, "Unexpected release"):
                load_detector(folder, expected_version="expected")
