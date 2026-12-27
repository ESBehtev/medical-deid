import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import spacy

from modeling import train


class FakeToken:
    def __init__(self, is_space):
        self.is_space = is_space


class FakeSpan:
    def __init__(self, text, start, end, label):
        self.start_char = start
        self.end_char = end
        self.start = start
        self.end = end
        self.label_ = label
        self.first = FakeToken(text[start].isspace())
        self.last = FakeToken(text[end - 1].isspace())

    def __getitem__(self, index):
        if index == 0:
            return self.first
        if index == -1:
            return self.last
        raise IndexError(index)


class FakeDoc:
    def __init__(self, text):
        self.text = text

    def char_span(self, start, end, label):
        if not (0 <= start < end <= len(self.text)):
            return None
        return FakeSpan(self.text, start, end, label)


class FakeExample:
    calls = []

    @classmethod
    def from_dict(cls, doc, annotations):
        cls.calls.append((doc, annotations))
        return {"doc": doc, "annotations": annotations}


class NoopContext:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeNlp:
    def __init__(self):
        self.meta = {}
        self.selected = None
        self.batches = []
        self.resumed = 0
        self.disk = None

    def make_doc(self, text):
        return FakeDoc(text)

    def select_pipes(self, enable=None):
        self.selected = enable
        return NoopContext()

    def resume_training(self):
        self.resumed += 1
        return "optimizer"

    def update(self, batch, sgd, drop, losses):
        self.batches.append((list(batch), sgd, drop))
        losses["ner"] = losses.get("ner", 0.0) + 0.25

    def to_disk(self, path):
        self.disk = path
        Path(path).mkdir(parents=True, exist_ok=True)
        (Path(path) / "weights.bin").write_bytes(b"model")


def record(identifier, text, spans):
    return {"id": identifier, "text": text, "entities": spans}


class TrainTests(unittest.TestCase):
    def setUp(self):
        FakeExample.calls = []
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.input = self.root / "train.jsonl"
        self.output = self.root / "output"

    def write(self, records):
        self.input.write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records),
            encoding="utf-8",
        )

    def args(self, **overrides):
        values = {
            "input": self.input,
            "output": self.output,
            "base_model": "ru_core_news_sm",
            "seed": 7,
            "epochs": 2,
            "limit": 10,
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    def run_train(self, args):
        nlp = FakeNlp()
        stdout = io.StringIO()
        with (
            patch.object(train.spacy, "load", return_value=nlp) as load,
            patch.object(train, "fix_random_seed") as fix_seed,
            patch.object(train, "Example", FakeExample),
            redirect_stdout(stdout),
        ):
            train.train(args)
        return nlp, load, fix_seed, stdout.getvalue()

    def test_builds_examples_skips_invalid_spans_and_writes_metadata(self):
        first = "Пациент: Тестов Иван. Почта: demo@example.test."
        second = "Тестов Иван и Петров Пётр."
        no_person = "Глюкоза 5,4 ммоль/л."
        records = [
            record(
                "a",
                first,
                [
                    [
                        first.index("Тестов Иван"),
                        first.index("Тестов Иван") + len("Тестов Иван"),
                        "PERSON",
                    ],
                    [
                        first.index("demo@example.test"),
                        first.index("demo@example.test") + len("demo@example.test"),
                        "EMAIL",
                    ],
                ],
            ),
            record(
                "b",
                second,
                [
                    [
                        second.index("Петров Пётр"),
                        second.index("Петров Пётр") + len("Петров Пётр"),
                        "PERSON",
                    ],
                    [
                        second.index("Тестов Иван"),
                        second.index("Тестов Иван") + len("Тестов Иван"),
                        "PERSON",
                    ],
                ],
            ),
            record("c", no_person, []),
            record("d", first, [[50, 60, "PERSON"]]),
            record("e", " Тестов Иван", [[0, 7, "PERSON"]]),
            record(
                "f",
                "Иванов Иван",
                [[0, 6, "PERSON"], [3, 10, "PERSON"]],
            ),
        ]
        self.write(records)
        args = self.args()
        nlp, load, fix_seed, printed = self.run_train(args)

        fix_seed.assert_called_once_with(7)
        load.assert_called_once_with("ru_core_news_sm")
        self.assertEqual(nlp.selected, ["tok2vec", "ner"])
        self.assertEqual(nlp.resumed, 1)
        self.assertEqual(len(nlp.batches), 2)
        for batch, sgd, drop in nlp.batches:
            self.assertEqual(len(batch), 3)
            self.assertEqual(sgd, "optimizer")
            self.assertEqual(drop, 0.1)
        self.assertEqual(nlp.meta["version"], "0.1.0")
        self.assertEqual(nlp.disk, args.output)

        by_text = {
            doc.text: annotations["entities"] for doc, annotations in FakeExample.calls
        }
        self.assertEqual(len(by_text), 3)
        start = first.index("Тестов Иван")
        self.assertEqual(by_text[first], [(start, start + len("Тестов Иван"), "PER")])
        self.assertEqual(
            by_text[second],
            [
                (
                    second.index("Тестов Иван"),
                    second.index("Тестов Иван") + len("Тестов Иван"),
                    "PER",
                ),
                (
                    second.index("Петров Пётр"),
                    second.index("Петров Пётр") + len("Петров Пётр"),
                    "PER",
                ),
            ],
        )
        self.assertEqual(by_text[no_person], [])

        metadata = json.loads(
            (args.output / "experiment.json").read_text(encoding="utf-8")
        )
        self.assertEqual(metadata["base_model"], "ru_core_news_sm")
        self.assertEqual(metadata["seed"], 7)
        self.assertEqual(metadata["epochs"], 2)
        self.assertEqual(metadata["limit"], 10)
        self.assertEqual(metadata["documents"], 3)
        self.assertEqual(metadata["invalid_training_spans"], 3)
        self.assertEqual(
            metadata["input_sha256"],
            hashlib.sha256(self.input.read_bytes()).hexdigest(),
        )
        self.assertEqual(metadata["losses"], [{"ner": 0.25}, {"ner": 0.25}])
        self.assertEqual(metadata["spacy"], spacy.__version__)
        self.assertEqual(json.loads(printed), metadata)
        self.assertTrue((args.output / "weights.bin").is_file())

    def test_limit_caps_number_of_examples(self):
        self.write(
            [
                record("a", "Тестов Иван", [[0, 11, "PERSON"]]),
                record("b", "Петров Пётр", [[0, 11, "PERSON"]]),
                record("c", "Иванов Иван", [[0, 11, "PERSON"]]),
                record("d", "Сидоров Олег", [[0, 12, "PERSON"]]),
            ]
        )
        args = self.args(limit=2, epochs=1)
        nlp, _, _, _ = self.run_train(args)
        metadata = json.loads(
            (args.output / "experiment.json").read_text(encoding="utf-8")
        )
        self.assertEqual(metadata["documents"], 2)
        self.assertEqual(metadata["invalid_training_spans"], 0)
        self.assertEqual(len(FakeExample.calls), 2)
        self.assertEqual(len(nlp.batches), 1)

    def test_no_usable_examples_raises(self):
        self.write([record("a", "Иванов Иван", [[0, 6, "PERSON"], [3, 10, "PERSON"]])])
        nlp = FakeNlp()
        with (
            patch.object(train.spacy, "load", return_value=nlp),
            patch.object(train, "fix_random_seed"),
            patch.object(train, "Example", FakeExample),
        ):
            with self.assertRaisesRegex(ValueError, "No usable training examples"):
                train.train(self.args())
        self.assertIsNone(nlp.disk)
        self.assertFalse((self.output / "experiment.json").exists())


class TrainMainTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.input = self.data / "train.jsonl"
        self.input.write_text(
            '{"id":"a","text":"Текст","entities":[]}\n', encoding="utf-8"
        )
        self.manifest = self.data / "manifest.json"
        self.manifest.write_text("{}\n", encoding="utf-8")
        self.output = self.root / "model"

    def run_main(self, extra):
        stderr = io.StringIO()
        with patch.object(
            sys,
            "argv",
            ["train", "--input", str(self.input), "--output", str(self.output), *extra],
        ):
            with redirect_stderr(stderr):
                train.main()
        return stderr.getvalue()

    def test_default_arguments_are_passed_to_train(self):
        with patch.object(train, "train") as run:
            self.run_main([])
        args = run.call_args.args[0]
        self.assertEqual(args.input, self.input)
        self.assertEqual(args.output, self.output)
        self.assertEqual(args.base_model, "ru_core_news_sm")
        self.assertEqual(args.seed, 42)
        self.assertEqual(args.epochs, 1)
        self.assertEqual(args.limit, 800)

    def test_custom_arguments_are_passed_to_train(self):
        with patch.object(train, "train") as run:
            self.run_main(
                [
                    "--base-model",
                    "custom-model",
                    "--seed",
                    "3",
                    "--epochs",
                    "2",
                    "--limit",
                    "5",
                ]
            )
        args = run.call_args.args[0]
        self.assertEqual(args.base_model, "custom-model")
        self.assertEqual(args.seed, 3)
        self.assertEqual(args.epochs, 2)
        self.assertEqual(args.limit, 5)

    def test_invalid_arguments_are_rejected(self):
        cases = [
            (["--epochs", "0"], "epochs and limit must be positive"),
            (["--limit", "0"], "epochs and limit must be positive"),
        ]
        for extra, message in cases:
            with self.subTest(extra=extra), patch.object(train, "train") as run:
                with self.assertRaises(SystemExit) as caught:
                    self.run_main(extra)
                self.assertEqual(caught.exception.code, 2)
                run.assert_not_called()

    def test_nonempty_output_and_bad_input_are_rejected(self):
        self.output.mkdir()
        (self.output / "existing.txt").write_text("x", encoding="utf-8")
        with patch.object(train, "train") as run:
            with self.assertRaises(SystemExit):
                self.run_main([])
            run.assert_not_called()
        (self.output / "existing.txt").unlink()
        self.output.rmdir()

        wrong = self.data / "data.jsonl"
        wrong.write_text("", encoding="utf-8")
        self.input = wrong
        with patch.object(train, "train") as run:
            with self.assertRaises(SystemExit):
                self.run_main([])
            run.assert_not_called()

        self.input = self.data / "train.jsonl"
        self.manifest.unlink()
        with patch.object(train, "train") as run:
            with self.assertRaises(SystemExit):
                self.run_main([])
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
