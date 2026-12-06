"""Publish an experiment model as an immutable, verified serving artifact."""

import argparse
import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path


def checksums(root):
    paths = sorted(root.rglob("*"))
    if any(path.is_symlink() for path in paths):
        raise ValueError("Model symlinks are unsupported")
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
        if path.is_file() and path != root / "release.json"
    }


def verify(root):
    manifest = json.loads((root / "release.json").read_text())
    if not manifest["files"] or checksums(root) != manifest["files"]:
        raise ValueError("Model release integrity check failed")
    return manifest


def publish(experiment, destination, version):
    from modeling.ner import load_detector

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", version):
        raise ValueError("Invalid release version")
    run = json.loads((experiment / "run.json").read_text())
    if run["status"] != "completed":
        raise ValueError("Only completed experiments can be released")
    metrics = json.loads((experiment / "validation.json").read_text())
    source = experiment / "model"
    checksums(source)
    detector, _ = load_detector(str(source))
    detector("Пациент: Орехов Матвей Олегович")
    target = destination / version
    destination.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory(dir=destination) as temporary:
        staged = Path(temporary) / "model"
        shutil.copytree(source, staged)
        manifest = {
            "version": version,
            "source_run": run,
            "validation": metrics["strict_micro"],
            "files": checksums(staged),
        }
        tracking = experiment / "mlflow.json"
        if tracking.is_file():
            manifest["mlflow"] = json.loads(tracking.read_text())
        (staged / "release.json").write_text(json.dumps(manifest, indent=2) + "\n")
        verify(staged)
        staged.rename(target)
    print(target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment", type=Path, required=True)
    parser.add_argument("--destination", type=Path, default=Path("artifacts/releases"))
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    publish(args.experiment, args.destination, args.version)


if __name__ == "__main__":
    main()
