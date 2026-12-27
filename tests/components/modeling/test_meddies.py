import hashlib
import io
import json
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from modeling import meddies


class FakeResponse:
    def __init__(self, payload):
        self.stream = io.BytesIO(payload)

    def read(self, size=-1):
        return self.stream.read(size)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeParquet:
    rows = []

    def __init__(self, path):
        self.metadata = types.SimpleNamespace(num_rows=len(type(self).rows))

    def iter_batches(self, batch_size, columns):
        self.assert_options(batch_size, columns)
        yield types.SimpleNamespace(to_pylist=lambda: list(type(self).rows))

    @staticmethod
    def assert_options(batch_size, columns):
        assert batch_size == 256
        assert columns == ["text", "label", "info"]


def document_group(name):
    return " ".join(name.casefold().replace("-", " ").replace("_", " ").split())


def doc_type(remainder):
    for index in range(1000):
        name = f"type{index}"
        group = document_group(name)
        if int(hashlib.sha256(group.encode()).hexdigest(), 16) % 5 == remainder:
            return name
    raise AssertionError("no matching document type")


def spans_for(text, suffix=""):
    name = text.index("Тестов Иван")
    email = text.index("demo@example.test")
    phone = text.index("+7 000 000-00-01")
    return [
        {
            "start": name,
            "end": name + len("Тестов Иван"),
            "text": "Тестов Иван",
            "category": "human_name",
        },
        {
            "start": email,
            "end": email + len("demo@example.test"),
            "text": "demo@example.test",
            "category": "email_address",
        },
        {
            "start": phone,
            "end": phone + len("+7 000 000-00-01"),
            "text": "+7 000 000-00-01",
            "category": "phone_number",
        },
        {"start": 0, "end": 7, "text": "Пациент", "category": "medical_organization"},
    ]


def row(text, category):
    return {
        "text": text,
        "label": spans_for(text),
        "info": {"document_type": category},
    }


class MeddiesRecordsTests(unittest.TestCase):
    def test_records_reads_entities_as_set(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "train.jsonl"
            path.write_text(
                json.dumps(
                    {
                        "id": "a",
                        "text": "Тестов Иван",
                        "entities": [[0, 5, "PERSON"], [0, 5, "PERSON"]],
                    }
                )
                + "\n"
                + json.dumps({"id": "b", "text": "Почта", "entities": []})
                + "\n",
                encoding="utf-8",
            )
            rows = list(meddies.records(path))
        self.assertEqual(rows[0][0], "a")
        self.assertEqual(rows[0][1], "Тестов Иван")
        self.assertEqual(len(rows[0][2]), 1)
        self.assertEqual(rows[1][2], set())


class MeddiesDownloadTests(unittest.TestCase):
    def test_download_skips_existing_file(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(meddies, "urlopen") as urlopen,
        ):
            path = Path(temp) / "nested" / "source.parquet"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"cached")
            meddies.download(path)
            urlopen.assert_not_called()
            self.assertEqual(path.read_bytes(), b"cached")

    def test_download_writes_to_part_then_replaces(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.object(
                meddies, "urlopen", return_value=FakeResponse(b"fresh data")
            ) as urlopen,
        ):
            path = Path(temp) / "a" / "b" / "source.parquet"
            meddies.download(path)
            urlopen.assert_called_once_with(meddies.URL, timeout=60)
            self.assertEqual(path.read_bytes(), b"fresh data")
            self.assertFalse(path.with_suffix(".part").exists())


class MeddiesPrepareTests(unittest.TestCase):
    def prepare_fixture(self, rows, checksum=None):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        source = root / "source.parquet"
        payload = b"synthetic parquet placeholder"
        source.write_bytes(payload)
        output = root / "prepared"
        fake = type("PreparedParquet", (FakeParquet,), {"rows": rows})
        expected = hashlib.sha256(payload).hexdigest() if checksum is None else checksum
        return source, output, fake, expected

    def test_prepare_splits_deduplicates_and_skips_invalid_annotations(self):
        train_text = (
            "Пациент: Тестов Иван. Почта: demo@example.test. Телефон: +7 000 000-00-01."
        )
        validation_text = "Пациент: Тестов Иван. Почта: demo@example.test. Телефон: +7 000 000-00-01. Контроль."
        invalid_row = {
            "text": "Пациент: Тестов Иван.",
            "label": [
                {"start": 0, "end": 7, "text": "Другой", "category": "human_name"}
            ],
            "info": {"document_type": doc_type(1)},
        }
        rows = [
            row(train_text, doc_type(1)),
            {
                **row(train_text, doc_type(1)),
                "text": train_text,
                "label": spans_for(train_text),
            },
            invalid_row,
            row(validation_text, doc_type(0)),
            {
                "text": "Пациент: Тестов Иван. Почта: demo@example.test. Телефон: +7 000 000-00-01. Справочно.",
                "label": [
                    s
                    for s in spans_for(
                        "Пациент: Тестов Иван. Почта: demo@example.test. Телефон: +7 000 000-00-01."
                    )
                    if s["category"] == "human_name"
                ],
                "info": {"document_type": doc_type(1)},
            },
        ]
        source, output, fake, expected = self.prepare_fixture(rows)
        with (
            patch.object(meddies, "SOURCE_SHA256", expected),
            patch.object(meddies, "ParquetFile", fake),
        ):
            manifest = meddies.prepare(source, output)

        self.assertEqual(manifest["source"], meddies.DATASET)
        self.assertEqual(manifest["revision"], meddies.REVISION)
        self.assertEqual(manifest["source_sha256"], expected)
        self.assertEqual(manifest["source_rows"], 5)
        self.assertEqual(manifest["duplicates"], 1)
        self.assertEqual(manifest["invalid_annotation_rows"], 1)
        self.assertEqual(manifest["counts"]["train"]["documents"], 2)
        self.assertEqual(manifest["counts"]["validation"]["documents"], 1)
        for split in ("train", "validation"):
            for label in ("PERSON", "PHONE", "EMAIL"):
                self.assertGreaterEqual(
                    manifest["counts"][split][label], 1, (split, label)
                )
        self.assertEqual(manifest["groups"]["train"], [document_group(doc_type(1))])
        self.assertEqual(
            manifest["groups"]["validation"], [document_group(doc_type(0))]
        )
        saved = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["source_rows"], 5)
        self.assertFalse(list(output.glob("*.part")))
        train_records = list(meddies.records(output / "train.jsonl"))
        validation_records = list(meddies.records(output / "validation.jsonl"))
        self.assertEqual(len(train_records), 2)
        self.assertEqual(len(validation_records), 1)
        stored = json.loads((output / "train.jsonl").read_text().splitlines()[0])
        self.assertEqual(
            stored["entities"],
            sorted(
                [s["start"], s["end"], label]
                for s in spans_for(train_text)
                if (label := meddies.LABELS.get(s["category"]))
            ),
        )

    def test_prepare_rejects_bad_checksum(self):
        source, output, fake, _ = self.prepare_fixture([], checksum="0" * 64)
        with (
            patch.object(meddies, "SOURCE_SHA256", "0" * 64),
            patch.object(meddies, "ParquetFile") as parquet,
        ):
            source.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "Unexpected checksum"):
                meddies.prepare(source, output)
            parquet.assert_not_called()

    def test_prepare_requires_documents_and_all_labels_in_both_splits(self):
        text = (
            "Пациент: Тестов Иван. Почта: demo@example.test. Телефон: +7 000 000-00-01."
        )
        no_email = {
            "text": text,
            "label": [s for s in spans_for(text) if s["category"] != "email_address"],
            "info": {"document_type": doc_type(0)},
        }
        source, output, fake, expected = self.prepare_fixture(
            [row(text, doc_type(1)), no_email]
        )
        with (
            patch.object(meddies, "SOURCE_SHA256", expected),
            patch.object(meddies, "ParquetFile", fake),
        ):
            with self.assertRaisesRegex(ValueError, "validation"):
                meddies.prepare(source, output)

        source, output, fake, expected = self.prepare_fixture([row(text, doc_type(1))])
        with (
            patch.object(meddies, "SOURCE_SHA256", expected),
            patch.object(meddies, "ParquetFile", fake),
        ):
            with self.assertRaisesRegex(ValueError, "validation"):
                meddies.prepare(source, output)


class MeddiesMainTests(unittest.TestCase):
    def run_main(self, argv):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            patch.object(sys, "argv", ["meddies", *argv]),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            meddies.main()
        return stdout.getvalue(), stderr.getvalue()

    def test_download_command(self):
        with patch.object(meddies, "download") as download:
            self.run_main(["download", "--source", "data/source.parquet"])
        download.assert_called_once_with(Path("data/source.parquet"))

    def test_prepare_command_prints_manifest(self):
        with patch.object(meddies, "prepare", return_value={"rows": 2}) as prepare:
            stdout, _ = self.run_main(
                ["prepare", "--source", "source.parquet", "--output", "prepared"]
            )
        prepare.assert_called_once_with(Path("source.parquet"), Path("prepared"))
        self.assertEqual(json.loads(stdout), {"rows": 2})

    def test_evaluate_command_writes_sanitized_result(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "validation.jsonl"
            source.write_text(
                '{"id":"x","text":"Текст","entities":[]}' + "\n", encoding="utf-8"
            )
            output = root / "reports" / "nested" / "metrics.json"
            result = {
                "documents": 1,
                "strict_micro": {"tp": 1},
                "per_category": {},
                "extra_redaction": 0.25,
                "errors": [{"case": "x"}],
            }
            with (
                patch.object(
                    meddies, "evaluate", return_value=dict(result)
                ) as evaluate,
                patch.object(
                    meddies, "records", return_value=iter([("x", "Текст", set())])
                ) as records,
            ):
                stdout, _ = self.run_main(
                    ["evaluate", "--input", str(source), "--output", str(output)]
                )
            evaluate.assert_called_once_with(
                records.return_value, set(meddies.LABELS.values())
            )
            saved = json.loads(output.read_text(encoding="utf-8"))
            self.assertNotIn("extra_redaction", saved)
            self.assertIsNone(saved["model"])
            self.assertEqual(
                saved["input_sha256"], hashlib.sha256(source.read_bytes()).hexdigest()
            )
            self.assertIsInstance(saved["evaluation_seconds"], float)
            printed = json.loads(stdout)
            self.assertNotIn("errors", printed)
            self.assertEqual(printed["documents"], 1)

    def test_evaluate_command_uses_selected_model(self):
        detector = Mock()
        meta = {"name": "model", "version": "0.1.0"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "validation.jsonl"
            source.write_text(
                '{"id":"x","text":"Текст","entities":[]}' + "\n", encoding="utf-8"
            )
            output = root / "metrics.json"
            result = {
                "documents": 0,
                "strict_micro": {},
                "per_category": {},
                "extra_redaction": 0.0,
                "errors": [],
            }
            with (
                patch.object(
                    meddies, "evaluate", return_value=dict(result)
                ) as evaluate,
                patch.object(meddies, "records", return_value=iter([])),
                patch(
                    "modeling.ner.load_detector", return_value=(detector, meta)
                ) as load_detector,
            ):
                self.run_main(
                    [
                        "evaluate",
                        "--input",
                        str(source),
                        "--output",
                        str(output),
                        "--model",
                        "models/m",
                    ]
                )
            load_detector.assert_called_once_with("models/m")
            evaluate.assert_called_once()
            self.assertEqual(evaluate.call_args.kwargs, {"detector": detector})
            saved = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(saved["model"], meta)

    def test_missing_command_is_rejected(self):
        with self.assertRaises(SystemExit) as caught:
            self.run_main([])
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
