import json
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from modeling import tracking


@contextmanager
def without_env(*names):
    saved = {name: os.environ.pop(name) for name in names if name in os.environ}
    try:
        yield
    finally:
        for name in names:
            os.environ.pop(name, None)
        os.environ.update(saved)


class FakeInfo:
    def __init__(self):
        self.run_id = "run-1"
        self.experiment_id = "exp-1"


class FakeActive:
    def __init__(self):
        self.info = FakeInfo()


class FakeMlflow:
    def __init__(self, existing=None):
        self.existing = existing
        self.tracking_uri = None
        self.lookup_name = None
        self.created = None
        self.selected = None
        self.run_name = None
        self.params = None
        self.tags = None
        self.metrics = []
        self.artifacts = []
        self.single_artifacts = []
        self.closed = False

    def set_tracking_uri(self, uri):
        self.tracking_uri = uri

    def get_tracking_uri(self):
        return self.tracking_uri

    def get_experiment_by_name(self, name):
        self.lookup_name = name
        return self.existing

    def create_experiment(self, name, artifact_location=None):
        self.created = (name, artifact_location)
        return "exp-1"

    def set_experiment(self, name):
        self.selected = name

    def start_run(self, run_name=None):
        self.run_name = run_name
        return FakeRun(self)

    def log_params(self, params):
        self.params = dict(params)

    def set_tags(self, tags):
        self.tags = dict(tags)

    def log_metrics(self, metrics, step=None):
        self.metrics.append((dict(metrics), step))

    def log_artifacts(self, path, artifact_path=None):
        self.artifacts.append((path, artifact_path))

    def log_artifact(self, path):
        self.single_artifacts.append(path)


class FakeRun:
    def __init__(self, owner):
        self.owner = owner
        self.info = FakeInfo()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.owner.closed = True
        return False


TRAINING = {"base_model": "ru_core_news_sm", "seed": 42, "epochs": 2, "limit": 10}


def write_run_output(output):
    output.mkdir(parents=True, exist_ok=True)
    metadata = {
        "config": {"training": TRAINING},
        "git_commit": "abc123",
        "git_dirty": False,
        "data_sha256": {"train": "hash-train", "validation": "hash-val"},
    }
    (output / "run.json").write_text(json.dumps(metadata), encoding="utf-8")
    scores = {
        "strict_micro": {"tp": 5, "fp": 1, "fn": 0},
        "per_category": {"PERSON": {"tp": 3}, "EMAIL": {"tp": 2}},
    }
    (output / "validation.json").write_text(json.dumps(scores), encoding="utf-8")
    model = output / "model"
    model.mkdir()
    losses = {"losses": [{"ner": 0.5, "tok2vec": 0.1}, {"ner": 0.4}]}
    (model / "experiment.json").write_text(json.dumps(losses), encoding="utf-8")
    for name in ("config.toml", "train.log", "validation.log"):
        (output / name).write_text(name, encoding="utf-8")


class TrackingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.old_cwd = os.getcwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.old_cwd)
        self.output = self.root / "runs" / "h1-seed42"

    def tracked(self, fake_mlflow, run_side_effect):
        with (
            patch.dict(sys.modules, {"mlflow": fake_mlflow}),
            patch(
                "modeling.experiment.run",
                side_effect=lambda config, output: run_side_effect(output),
            ) as run,
            without_env("MLFLOW_TRACKING_URI", "MLFLOW_EXPERIMENT_NAME"),
        ):
            tracking.tracked_run(self.root / "config.toml", self.output)
        return run

    def test_logs_params_tags_metrics_losses_and_artifacts(self):
        fake = FakeMlflow()
        run = self.tracked(fake, write_run_output)
        run.assert_called_once_with(self.root / "config.toml", self.output)

        self.assertEqual(fake.tracking_uri, "sqlite:///artifacts/mlflow/tracking.db")
        self.assertEqual(
            fake.created,
            (
                "medical-deid",
                (self.root / "artifacts/mlflow/artifacts").resolve().as_uri(),
            ),
        )
        self.assertEqual(fake.selected, "medical-deid")
        self.assertEqual(fake.run_name, "h1-seed42")
        self.assertEqual(fake.params, TRAINING)
        self.assertEqual(
            fake.tags,
            {
                "git_commit": "abc123",
                "git_dirty": "False",
                "data_sha256.train": "hash-train",
                "data_sha256.validation": "hash-val",
            },
        )
        self.assertEqual(
            [(metrics, step) for metrics, step in fake.metrics],
            [
                ({"validation.tp": 5, "validation.fp": 1, "validation.fn": 0}, None),
                ({"validation.PERSON.tp": 3}, None),
                ({"validation.EMAIL.tp": 2}, None),
                ({"train.loss.ner": 0.5, "train.loss.tok2vec": 0.1}, 0),
                ({"train.loss.ner": 0.4}, 1),
            ],
        )
        self.assertEqual(
            fake.artifacts,
            [(str(self.output / "model"), "model")],
        )
        logged = {Path(path).name for path in fake.single_artifacts}
        self.assertEqual(
            logged,
            {
                "config.toml",
                "run.json",
                "train.log",
                "validation.log",
                "validation.json",
            },
        )
        saved = json.loads((self.output / "mlflow.json").read_text(encoding="utf-8"))
        self.assertEqual(
            saved,
            {
                "run_id": "run-1",
                "experiment_id": "exp-1",
                "tracking_uri": "sqlite:///artifacts/mlflow/tracking.db",
            },
        )
        self.assertTrue(fake.closed)

    def test_existing_experiment_and_environment_overrides_are_used(self):
        fake = FakeMlflow(existing=object())
        with (
            patch.dict(
                os.environ,
                {
                    "MLFLOW_TRACKING_URI": "sqlite:///custom.db",
                    "MLFLOW_EXPERIMENT_NAME": "custom-experiment",
                },
            ),
            patch.dict(sys.modules, {"mlflow": fake}),
            patch(
                "modeling.experiment.run",
                side_effect=lambda config, output: write_run_output(output),
            ),
        ):
            tracking.tracked_run(self.root / "config.toml", self.output)
        self.assertIsNone(fake.created)
        self.assertEqual(fake.lookup_name, "custom-experiment")
        self.assertEqual(fake.selected, "custom-experiment")
        self.assertEqual(fake.tracking_uri, "sqlite:///custom.db")
        saved = json.loads((self.output / "mlflow.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["tracking_uri"], "sqlite:///custom.db")

    def test_failed_run_keeps_diagnostics_when_output_exists(self):
        fake = FakeMlflow()

        def failing(output):
            output.mkdir(parents=True)
            (output / "config.toml").write_text("cfg", encoding="utf-8")
            (output / "run.json").write_text("{}", encoding="utf-8")
            raise RuntimeError("training failed")

        with self.assertRaisesRegex(RuntimeError, "training failed"):
            self.tracked(fake, failing)
        self.assertEqual(
            {Path(path).name for path in fake.single_artifacts},
            {"config.toml", "run.json"},
        )
        saved = json.loads((self.output / "mlflow.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["run_id"], "run-1")
        self.assertTrue(fake.closed)

    def test_failed_run_without_output_skips_artifact_logging(self):
        fake = FakeMlflow()

        def failing(output):
            raise RuntimeError("failed before output")

        with self.assertRaisesRegex(RuntimeError, "failed before output"):
            self.tracked(fake, failing)
        self.assertEqual(fake.single_artifacts, [])
        self.assertFalse((self.output / "mlflow.json").exists())
        self.assertTrue(fake.closed)


if __name__ == "__main__":
    unittest.main()
