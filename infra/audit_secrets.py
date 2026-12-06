"""Scan reachable Git history and current tracked files with redacted reports."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path


def main():
    scanner = str(Path("artifacts/tooling/gitleaks").resolve())
    output = Path("artifacts/tooling")
    subprocess.run(
        [
            scanner,
            "git",
            "--redact",
            "--no-banner",
            "--log-opts=--all",
            "--report-format=json",
            f"--report-path={output / 'secrets-history.json'}",
        ],
        check=True,
    )
    names = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    with tempfile.TemporaryDirectory(prefix="deid-secrets-") as directory:
        root = Path(directory)
        for name in filter(None, names):
            source = Path(name)
            if source.is_file():
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
        subprocess.run(
            [
                scanner,
                "dir",
                str(root),
                "--redact",
                "--no-banner",
                "--report-format=json",
                f"--report-path={output / 'secrets-current.json'}",
            ],
            check=True,
        )
    sensitive = [
        ".env",
        ".env.local",
        ".dvc/config.local",
        "artifacts/tooling/kubeconfig",
        "artifacts/terraform/terraform.tfstate",
    ]
    tracked = set(filter(None, names))
    if tracked.intersection(sensitive):
        raise ValueError("Sensitive local files must not be tracked")
    subprocess.run(["git", "check-ignore", *sensitive], check=True)
    summary = {
        "git_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "scanner": subprocess.check_output([scanner, "version"], text=True).strip(),
        "reachable_commits": int(
            subprocess.check_output(["git", "rev-list", "--count", "--all"])
        ),
        "tracked_files": len(tracked),
        "history_findings": 0,
        "current_findings": 0,
    }
    (output / "secrets-audit.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
