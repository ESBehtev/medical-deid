import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import call as mock_call, patch

from modeling import experiment


def toml_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return json.dumps(value)


def write_config(path, data, training):
    lines = ["[data]"]
    lines.extend(f"{key} = {toml_value(value)}" for key, value in data.items())
    lines.append("")
    lines.append("[training]")
    lines.extend(f"{key} = {toml_value(value)}" for key, value in training.items())
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class ExperimentFixture(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        self.train = self.data_dir / "train.jsonl"
        self.validation = self.data_dir / "validation.jsonl"
        self.train.write_text(
            '{"id":"a","text":"Тестов Иван","entities":[]}\n', encoding="utf-8"
        )
        self.validation.write_text(
            '{"id":"b","text":"Петров Иван","entities":[]}\n', encoding="utf-8"
        )
        (self.data_dir / "manifest.json").write_text("{}\n", encoding="utf-8")
        self.training = {
            "base_model": "ru_core_news_sm",
            "seed": 42,
            "epochs": 2,
            "limit": 10,
        }
        self.config = self.root / "config.toml"
        write_config(
            self.config,
            {"train": str(self.train), "validation": str(self.validation)},
            self.training,
        )
        self.output = self.root / "run"

    def run_with(self, data=None, training=None, config_path=None):
        path = config_path or self.config
        if data is not None or training is not None:
            write_config(
                path,
                data
                if data is not None
                else {"train": str(self.train), "validation": str(self.validation)},
                training if training is not None else self.training,
            )
        return experiment.run(path, self.output)


class ExperimentValidationTests(ExperimentFixture):
    def assert_config_error(self, message, data=None, training=None):
        with self.assertRaisesRegex(ValueError, message):
            self.run_with(data=data, training=training)

    def test_requires_exact_sections(self):
        path = self.root / "extra.toml"
        path.write_text(
            self.config.read_text(encoding="utf-8") + "\n[extra]\nvalue = 1\n",
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "Expected data and training sections"):
            experiment.run(path, self.output)
        path.write_text("[data]\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Expected data and training sections"):
            experiment.run(path, self.output)

    def test_requires_exact_fields(self):
        self.assert_config_error(
            "Unexpected configuration fields",
            data={"train": str(self.train)},
        )
        self.assert_config_error(
            "Unexpected configuration fields",
            training={**self.training, "extra": 1},
        )

    def test_requires_integer_training_parameters(self):
        for key in ("seed", "epochs", "limit"):
            with self.subTest(key=key):
                self.assert_config_error(
                    f"{key} must be an integer",
                    training={**self.training, key: "1"},
                )
        self.assert_config_error(
            "seed must be an integer",
            training={**self.training, "seed": True},
        )

    def test_requires_positive_epochs_and_limit(self):
        self.assert_config_error(
            "epochs and limit must be positive",
            training={**self.training, "epochs": 0},
        )
        self.assert_config_error(
            "epochs and limit must be positive",
            training={**self.training, "limit": 0},
        )

    def test_requires_nonempty_base_model(self):
        self.assert_config_error(
            "base_model must be a nonempty string",
            training={**self.training, "base_model": ""},
        )
        self.assert_config_error(
            "base_model must be a nonempty string",
            training={**self.training, "base_model": 1},
        )

    def test_requires_prepared_data_files(self):
        wrong_train = self.root / "train.csv"
        wrong_train.write_text("", encoding="utf-8")
        self.assert_config_error(
            "train must point to prepared train.jsonl",
            data={"train": str(wrong_train), "validation": str(self.validation)},
        )
        self.assert_config_error(
            "train must point to prepared train.jsonl",
            data={
                "train": str(self.root / "missing" / "train.jsonl"),
                "validation": str(self.validation),
            },
        )
        wrong_validation = self.data_dir / "validation.csv"
        wrong_validation.write_text("", encoding="utf-8")
        self.assert_config_error(
            "validation must point to prepared validation.jsonl",
            data={"train": str(self.train), "validation": str(wrong_validation)},
        )
        (self.data_dir / "manifest.json").unlink()
        self.assert_config_error(
            "Prepared data manifest is missing",
            data={"train": str(self.train), "validation": str(self.validation)},
        )

    def test_existing_output_directory_is_rejected(self):
        self.output.mkdir()
        (self.output / "keep.txt").write_text("keep", encoding="utf-8")
        with patch("modeling.experiment.subprocess.check_output") as check_output:
            with self.assertRaises(FileExistsError):
                experiment.run(self.config, self.output)
            check_output.assert_not_called()


class ExperimentRunTests(ExperimentFixture):
    def run_successfully(self, git_status=" M file\n"):
        calls = []
        output = io.StringIO()
        with (
            patch(
                "modeling.experiment.subprocess.check_output",
                side_effect=["deadbeef\n", git_status],
            ) as check_output,
            patch("modeling.experiment.subprocess.run") as run,
            redirect_stdout(output),
        ):
            run.side_effect = lambda args, **kwargs: calls.append(
                SimpleNamespace(args=(args,), kwargs=kwargs)
            )
            experiment.run(self.config, self.output)
        return calls, output.getvalue(), check_output

    def test_success_writes_manifest_and_runs_train_and_validation(self):
        calls, printed, check_output = self.run_successfully()
        self.assertEqual(
            check_output.call_args_list,
            [
                mock_call(["git", "rev-parse", "HEAD"], text=True),
                mock_call(["git", "status", "--porcelain"], text=True),
            ],
        )
        self.assertEqual(len(calls), 2)
        train_args = calls[0].args[0]
        self.assertEqual(
            train_args,
            [
                sys.executable,
                "-m",
                "modeling.train",
                "--input",
                str(self.train),
                "--output",
                str(self.output / "model"),
                "--base-model",
                "ru_core_news_sm",
                "--seed",
                "42",
                "--epochs",
                "2",
                "--limit",
                "10",
            ],
        )
        self.assertEqual(
            calls[1].args[0],
            [
                sys.executable,
                "-m",
                "modeling.meddies",
                "evaluate",
                "--input",
                str(self.validation),
                "--model",
                str(self.output / "model"),
                "--output",
                str(self.output / "validation.json"),
            ],
        )
        for call in calls:
            self.assertTrue(call.kwargs["check"])
            self.assertEqual(call.kwargs["stderr"], subprocess.STDOUT)
        manifest = json.loads((self.output / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "completed")
        self.assertEqual(manifest["git_commit"], "deadbeef")
        self.assertIs(manifest["git_dirty"], True)
        self.assertEqual(manifest["config"]["training"], self.training)
        self.assertEqual(
            manifest["data_sha256"],
            {
                "train": hashlib.sha256(self.train.read_bytes()).hexdigest(),
                "validation": hashlib.sha256(self.validation.read_bytes()).hexdigest(),
            },
        )
        self.assertIn("started_at", manifest)
        self.assertIn("finished_at", manifest)
        self.assertEqual(
            (self.output / "config.toml").read_text(encoding="utf-8"),
            self.config.read_text(encoding="utf-8"),
        )
        self.assertTrue((self.output / "train.log").is_file())
        self.assertTrue((self.output / "validation.log").is_file())
        self.assertIn(str(self.output / "run.json"), printed)

    def test_clean_git_status_is_recorded_as_false(self):
        self.run_successfully(git_status="")
        manifest = json.loads((self.output / "run.json").read_text(encoding="utf-8"))
        self.assertIs(manifest["git_dirty"], False)

    def test_failed_step_marks_run_failed_and_propagates(self):
        error = subprocess.CalledProcessError(1, ["train"])
        with (
            patch(
                "modeling.experiment.subprocess.check_output",
                side_effect=["deadbeef\n", " M file\n"],
            ),
            patch("modeling.experiment.subprocess.run", side_effect=error),
            redirect_stdout(io.StringIO()),
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                experiment.run(self.config, self.output)
        manifest = json.loads((self.output / "run.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["status"], "failed")
        self.assertIn("finished_at", manifest)
        self.assertTrue((self.output / "train.log").is_file())


class ExperimentMainTests(unittest.TestCase):
    def test_runs_without_tracking(self):
        with (
            patch.object(
                sys, "argv", ["experiment", "--config", "c.toml", "--output", "out"]
            ),
            patch("modeling.experiment.run") as run,
            patch("modeling.tracking.tracked_run") as tracked_run,
        ):
            experiment.main()
        run.assert_called_once_with(Path("c.toml"), Path("out"))
        tracked_run.assert_not_called()

    def test_track_flag_delegates_to_mlflow_wrapper(self):
        with (
            patch.object(
                sys,
                "argv",
                ["experiment", "--config", "c.toml", "--output", "out", "--track"],
            ),
            patch("modeling.experiment.run") as run,
            patch("modeling.tracking.tracked_run") as tracked_run,
        ):
            experiment.main()
        tracked_run.assert_called_once_with(Path("c.toml"), Path("out"))
        run.assert_not_called()

    def test_missing_arguments_are_rejected(self):
        with (
            patch.object(sys, "argv", ["experiment"]),
            redirect_stderr(io.StringIO()),
        ):
            with self.assertRaises(SystemExit) as caught:
                experiment.main()
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
