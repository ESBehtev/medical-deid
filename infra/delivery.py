"""Local delivery and rollback using Terraform and kind."""

import argparse
import fcntl
import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "artifacts/terraform"
TF = [str(ROOT / "artifacts/tooling/terraform"), "-chdir=infra/terraform"]
KUBE = ["kubectl", "--kubeconfig", "artifacts/tooling/kubeconfig", "-n", "medical-deid"]


def command(args, **kwargs):
    return subprocess.run(args, cwd=ROOT, check=True, **kwargs)


def variables_for(release):
    # Older local releases stored just the image tags.
    values = dict(release["images"])
    if "app_config" in release:
        values["app_config"] = release["app_config"]
    return values


def manifest_config():
    import yaml

    docs = yaml.safe_load_all((ROOT / "infra/k8s/app.yaml").read_text())
    return next(
        d["data"]
        for d in docs
        if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "medical-deid"
    )


def apply(variables_for_release):
    variables = STORE / "apply.tfvars.json"
    variables.write_text(json.dumps(variables_for_release))
    command(TF + ["apply", "-auto-approve", f"-var-file={variables}"])
    for service in ("api", "frontend", "prometheus", "grafana", "llmflow"):
        command(KUBE + ["rollout", "status", f"deployment/{service}", "--timeout=180s"])
    for attempt in range(3):
        try:
            command(
                KUBE
                + [
                    "exec",
                    "deployment/frontend",
                    "--",
                    "python",
                    "-c",
                    'import httpx; httpx.get("http://api:8000/readyz").raise_for_status(); '
                    'r=httpx.post("http://api:8000/api/v1/anonymize",files={"file":'  # gitleaks:allow -- internal service URL
                    '("smoke.txt","Пациент: Орехов Матвей Олегович".encode())}); '
                    'r.raise_for_status(); assert "[PERSON]" in r.json()["anonymized_text"]',
                ]
            )
            break
        except subprocess.CalledProcessError:
            if attempt == 2:
                raise
            time.sleep(2)


def save(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def adopt():
    import yaml

    images = {}
    for name in ("api", "frontend"):
        deployed = json.loads(
            command(
                KUBE + ["get", "deployment", name, "-o", "json"],
                capture_output=True,
                text=True,
            ).stdout
        )["spec"]["template"]["spec"]["containers"][0]["image"]
        image_id = command(
            ["docker", "image", "inspect", deployed, "--format", "{{.Id}}"],
            capture_output=True,
            text=True,
        ).stdout.strip()
        pinned = f"medical-deid-{name}:adopt-{image_id.split(':')[1][:12]}"
        command(["docker", "tag", deployed, pinned])
        images[f"{name}_image"] = pinned
    command(
        [
            "./artifacts/tooling/kind",
            "load",
            "docker-image",
            "--name",
            os.getenv("KIND_CLUSTER", "medical-deid"),
            *images.values(),
        ]
    )
    tracked = []
    if (STORE / "terraform.tfstate").is_file():
        tracked = command(
            TF + ["state", "list"], capture_output=True, text=True
        ).stdout.splitlines()
    for document in yaml.safe_load_all((ROOT / "infra/k8s/app.yaml").read_text()):
        kind, meta = document["kind"], document["metadata"]
        address = (
            "kubernetes_manifest.namespace"
            if kind == "Namespace"
            else (f'kubernetes_manifest.app["{kind}-{meta["name"]}"]')
        )
        if address not in tracked:
            identity = (
                f"apiVersion={document['apiVersion']},kind={kind},name={meta['name']}"
            )
            if "namespace" in meta:
                identity += f",namespace={meta['namespace']}"
            command(TF + ["import", address, identity])
    live_config = json.loads(
        command(
            KUBE + ["get", "configmap", "medical-deid", "-o", "json"],
            capture_output=True,
            text=True,
        ).stdout
    )["data"]
    adopted = {
        "images": images,
        "git_commit": None,
        "model_release": "adopted",
        "app_config": live_config,
    }
    apply(variables_for(adopted))
    return adopted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["adopt", "deploy", "rollback"])
    args = parser.parse_args()
    STORE.mkdir(parents=True, exist_ok=True)
    with (STORE / "delivery.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current_path = STORE / "current.json"
        previous_path = STORE / "previous.json"
        current = (
            json.loads(current_path.read_text()) if current_path.exists() else None
        )
        if args.action == "adopt":
            if current:
                raise ValueError("Delivery is already initialized")
            save(current_path, adopt())
            return
        if not current:
            raise ValueError("Run adopt for the existing deployment first")
        if args.action == "rollback":
            target = json.loads(previous_path.read_text())
        else:
            if command(
                ["git", "status", "--porcelain"], capture_output=True, text=True
            ).stdout:
                raise ValueError("Commit changes before delivery")
            commit = command(
                ["git", "rev-parse", "HEAD"], capture_output=True, text=True
            ).stdout.strip()
            release = os.getenv("DEID_RELEASE", "h1-20261206")
            from modeling.release import verify
            import hashlib

            manifest = verify(ROOT / "artifacts/releases" / release)
            if manifest["version"] != release:
                raise ValueError("Unexpected release version")
            model_hash = hashlib.sha256(
                (
                    json.dumps(manifest, sort_keys=True)
                    + hashlib.sha256(
                        (ROOT / "artifacts/ocr/ppocrv6-tiny-cyrillic.onnx").read_bytes()
                    ).hexdigest()
                ).encode()
            ).hexdigest()[:12]
            tag = f"{commit[:12]}-{model_hash}"
            images = {
                f"{name}_image": f"medical-deid-{name}:{tag}"
                for name in ("api", "frontend")
            }
            existing = (
                subprocess.run(
                    ["docker", "image", "inspect", *images.values()],
                    cwd=ROOT,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                ).returncode
                == 0
            )
            if existing:
                command(
                    [
                        "./artifacts/tooling/kind",
                        "load",
                        "docker-image",
                        "--name",
                        os.getenv("KIND_CLUSTER", "medical-deid"),
                        *images.values(),
                    ]
                )
            else:
                command(
                    ["sh", "infra/k8s/build.sh"], env={**os.environ, "IMAGE_TAG": tag}
                )
            target = {
                "images": images,
                "git_commit": commit,
                "model_release": release,
                "app_config": manifest_config(),
            }
        try:
            apply(variables_for(target))
        except BaseException:
            if current:
                apply(variables_for(current))
            raise
        if current and current != target:
            save(previous_path, current)
        save(current_path, target)


if __name__ == "__main__":
    main()
