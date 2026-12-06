"""Log local experiment results to MLflow."""

import json
import os
from pathlib import Path


def tracked_run(config, output):
    import mlflow

    from modeling.experiment import run

    store = Path("artifacts/mlflow")
    store.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(
        os.getenv("MLFLOW_TRACKING_URI", f"sqlite:///{store / 'tracking.db'}")
    )
    name = os.getenv("MLFLOW_EXPERIMENT_NAME", "medical-deid")
    experiment = mlflow.get_experiment_by_name(name)
    if experiment is None:
        mlflow.create_experiment(
            name, artifact_location=(store / "artifacts").resolve().as_uri()
        )
    mlflow.set_experiment(name)
    with mlflow.start_run(run_name=output.name) as active:
        try:
            run(config, output)
            metadata = json.loads((output / "run.json").read_text())
            mlflow.log_params(metadata["config"]["training"])
            mlflow.set_tags(
                {
                    "git_commit": metadata["git_commit"],
                    "git_dirty": str(metadata["git_dirty"]),
                    **{
                        f"data_sha256.{k}": v
                        for k, v in metadata["data_sha256"].items()
                    },
                }
            )
            scores = json.loads((output / "validation.json").read_text())
            mlflow.log_metrics(
                {
                    f"validation.{key}": value
                    for key, value in scores["strict_micro"].items()
                }
            )
            for category, values in scores["per_category"].items():
                mlflow.log_metrics(
                    {
                        f"validation.{category}.{key}": value
                        for key, value in values.items()
                    }
                )
            training = json.loads((output / "model" / "experiment.json").read_text())
            for step, losses in enumerate(training["losses"]):
                mlflow.log_metrics(
                    {f"train.loss.{key}": value for key, value in losses.items()},
                    step=step,
                )
            mlflow.log_artifacts(str(output / "model"), artifact_path="model")
        finally:
            # Preserve diagnostics for failed training and evaluation runs too.
            for name in (
                "config.toml",
                "run.json",
                "train.log",
                "validation.log",
                "validation.json",
            ):
                path = output / name
                if path.is_file():
                    mlflow.log_artifact(str(path))
            if output.is_dir():
                (output / "mlflow.json").write_text(
                    json.dumps(
                        {
                            "run_id": active.info.run_id,
                            "experiment_id": active.info.experiment_id,
                            "tracking_uri": mlflow.get_tracking_uri(),
                        },
                        indent=2,
                    )
                    + "\n"
                )
