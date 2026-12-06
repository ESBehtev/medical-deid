"""Run training and validation from a TOML experiment configuration."""

import argparse
import hashlib
import json
import subprocess
import sys
import tomllib
from datetime import datetime, timezone
from pathlib import Path


def run(config_path, output):
    config = tomllib.loads(config_path.read_text(encoding="utf-8"))
    if set(config) != {"data", "training"}:
        raise ValueError("Expected data and training sections")
    data, training = config["data"], config["training"]
    if set(data) != {"train", "validation"} or set(training) != {
        "base_model",
        "seed",
        "epochs",
        "limit",
    }:
        raise ValueError("Unexpected configuration fields")
    for key in ("seed", "epochs", "limit"):
        if type(training[key]) is not int:
            raise ValueError(f"{key} must be an integer")
    if min(training["epochs"], training["limit"]) < 1:
        raise ValueError("epochs and limit must be positive")
    if not isinstance(training["base_model"], str) or not training["base_model"]:
        raise ValueError("base_model must be a nonempty string")
    paths = {key: Path(value) for key, value in data.items()}
    for key, path in paths.items():
        expected = "train.jsonl" if key == "train" else "validation.jsonl"
        if path.name != expected or not path.is_file():
            raise ValueError(f"{key} must point to prepared {expected}")
    if not paths["train"].with_name("manifest.json").is_file():
        raise ValueError("Prepared data manifest is missing")
    hashes = {
        key: hashlib.sha256(path.read_bytes()).hexdigest()
        for key, path in paths.items()
    }
    output.mkdir(parents=True, exist_ok=False)
    (output / "config.toml").write_text(config_path.read_text(encoding="utf-8"))
    metadata = {
        "config": config,
        "data_sha256": hashes,
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "git_dirty": bool(
            subprocess.check_output(["git", "status", "--porcelain"], text=True).strip()
        ),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "status": "running",
    }
    manifest = output / "run.json"
    manifest.write_text(json.dumps(metadata, indent=2) + "\n")
    model = output / "model"
    command = [
        sys.executable,
        "-m",
        "modeling.train",
        "--input",
        str(paths["train"]),
        "--output",
        str(model),
    ]
    for key, value in training.items():
        command.extend(["--" + key.replace("_", "-"), str(value)])
    try:
        for name, args in (
            ("train", command),
            (
                "validation",
                [
                    sys.executable,
                    "-m",
                    "modeling.meddies",
                    "evaluate",
                    "--input",
                    str(paths["validation"]),
                    "--model",
                    str(model),
                    "--output",
                    str(output / "validation.json"),
                ],
            ),
        ):
            with (output / f"{name}.log").open("w") as log:
                subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, check=True)
    except BaseException:
        metadata["status"] = "failed"
        raise
    else:
        metadata["status"] = "completed"
    finally:
        metadata["finished_at"] = datetime.now(timezone.utc).isoformat()
        manifest.write_text(json.dumps(metadata, indent=2) + "\n")
    print(manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--track", action="store_true", help="Log the run to MLflow")
    args = parser.parse_args()
    if args.track:
        from modeling.tracking import tracked_run

        tracked_run(args.config, args.output)
    else:
        run(args.config, args.output)


if __name__ == "__main__":
    main()
