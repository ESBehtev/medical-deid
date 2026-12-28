"""Launch medical-deid in a dedicated local kind cluster. Qwen stays on the host."""

import argparse
import fcntl
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import time
from http.client import HTTPException
from pathlib import Path
from urllib.request import build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "artifacts/stack"
PY = ROOT / "artifacts/tooling/vllm-metal/bin/python"
CLUSTER = "medical-deid"
CONFIG = ROOT / "artifacts/tooling/kubeconfig"
KIND = (
    str(ROOT / "artifacts/tooling/kind")
    if (ROOT / "artifacts/tooling/kind").exists()
    else "kind"
)
KUBE = ["kubectl", "--kubeconfig", str(CONFIG), "--context", "kind-" + CLUSTER]
NS = [*KUBE, "-n", CLUSTER]
PORTS = {
    "frontend": (8501, 8501, "/_stcore/health"),
    "llmflow": (5002, 5000, "/health"),
    "prometheus": (9090, 9090, "/-/ready"),
    "grafana": (3000, 3000, "/api/health"),
}
WORKERS = {
    "qwen": (
        "http://127.0.0.1:18088/v1/models",
        ["sh", "infra/serve_vllm_metal.sh"],
        "Qwen3.5-4B-MLX-4bit",
    ),
}
for service, (local, remote, path) in PORTS.items():
    WORKERS[service] = (
        f"http://127.0.0.1:{local}{path}",
        [
            *NS,
            "port-forward",
            f"service/{service}",
            f"{local}:{remote}",
            "--address=127.0.0.1",
        ],
        f"port-forward service/{service} {local}:{remote}",
    )
HTTP = build_opener(ProxyHandler({}))


def run(*args):
    subprocess.run(args, check=True)


def ready(url):
    try:
        with HTTP.open(url, timeout=2) as response:
            if response.url != url:
                return False
            if url == WORKERS["qwen"][0]:
                return any(
                    item["id"] == "qwen3.5-4b-mlx-4bit"
                    for item in json.load(response)["data"]
                )
            return response.status == 200
    except (OSError, ValueError, KeyError, TypeError, HTTPException):
        return False


def stop_worker(name):
    file = STATE / (name + ".pid")
    if not file.exists():
        return
    pid = int(file.read_text())
    command = subprocess.run(
        ["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True
    ).stdout
    if pid > 1 and WORKERS[name][2] in command and os.getpgid(pid) == pid:
        os.kill(pid, signal.SIGTERM)
        for _ in range(60):
            try:
                try:
                    if os.waitpid(pid, os.WNOHANG)[0]:
                        break
                except ChildProcessError:
                    pass
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.25)
        else:
            raise RuntimeError(f"{name} still shutting down, retry make down")
    file.unlink(missing_ok=True)


def start_worker(name, started):
    url, cmd, _ = WORKERS[name]
    if ready(url):
        print(name, "already available")
        return
    log = STATE / (name + ".log")
    with log.open("wb") as stream:
        process = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=stream,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    (STATE / (name + ".pid")).write_text(str(process.pid))
    started.append(name)
    for _ in range(180):
        if process.poll() is not None:
            break
        if ready(url):
            print(name, "ready")
            return
        time.sleep(1)
    raise RuntimeError(f"{name} failed to start, see {log}")


def prepare():
    release = os.environ.get("DEID_RELEASE") or "h1-20261206"
    if not release or "/" in release or release in (".", ".."):
        raise ValueError("Invalid DEID_RELEASE")
    manifest = ROOT / "artifacts/releases" / release / "release.json"
    if (
        not manifest.is_file()
        and (ROOT / ".dvc/config.local").exists()
        and release == "h1-20261206"
    ):
        dvc = ROOT / ".venv/bin/dvc"
        if dvc.exists() or shutil.which("dvc"):
            run(str(dvc) if dvc.exists() else "dvc", "pull", "versions/h1-20261206.dvc")
    if not manifest.is_file():
        raise RuntimeError(
            f"Missing {manifest}. Restore H1 from DVC (README) or use docker compose up --build -d."
        )
    os.environ.update(
        DEID_RELEASE=release,
        DEID_VLM_ENABLED="1",
        DEID_LLM_MODEL="qwen3.5-4b-mlx-4bit",
        DEID_LLM_URL="http://host.docker.internal:18088/v1",
        HF_HUB_OFFLINE="1",
        DO_NOT_TRACK="1",
        MLFLOW_DISABLE_TELEMETRY="true",
    )
    if metal():
        if not PY.with_name("vllm").is_file():
            run("sh", "infra/setup_vllm_metal.sh")
        run("sh", "infra/download_vlm.sh")
    pp = ROOT / "artifacts/ocr/ppocrv6-tiny-cyrillic.onnx"
    if not pp.exists():
        pp.parent.mkdir(exist_ok=True, parents=True)
        run(
            "curl",
            "-fsSL",
            "--retry",
            "3",
            "https://huggingface.co/metrika-labs/PP-OCRv6_tiny_rec_cyrillic_onnx/resolve/97605e1/inference.onnx",
            "-o",
            str(pp) + ".part",
        )
    import hashlib

    candidate = pp if pp.exists() else Path(str(pp) + ".part")
    if (
        hashlib.sha256(candidate.read_bytes()).hexdigest()
        != "d804d23767efd82e188f591d77589d213d102a759785436c89ae6afb88721d05"
    ):
        raise RuntimeError("Unexpected PP-OCR weights")
    if candidate != pp:
        candidate.replace(pp)


def metal():
    return platform.system() == "Darwin" and platform.machine() == "arm64"


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def cluster_exists():
    return CLUSTER in output(KIND, "get", "clusters").splitlines()


def ensure_cluster():
    if not cluster_exists():
        run(
            KIND,
            "create",
            "cluster",
            "--name",
            CLUSTER,
            "--config",
            "infra/k8s/kind.yaml",
            "--kubeconfig",
            str(CONFIG),
            "--wait",
            "300s",
        )
    else:
        run(
            KIND, "export", "kubeconfig", "--name", CLUSTER, "--kubeconfig", str(CONFIG)
        )
    run(*KUBE, "wait", "--for=condition=Ready", "node", "--all", "--timeout=180s")


def deploy():
    import hashlib

    os.environ.update(
        PYTHON=sys.executable, KIND_CLUSTER=CLUSTER, KIND=KIND, IMAGE_TAG="k8s"
    )
    run("sh", "infra/k8s/build.sh")
    monitors = ["prom/prometheus:v3.5.0", "grafana/grafana:12.1.0"]
    for image in monitors:
        if subprocess.run(
            ["docker", "image", "inspect", image],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode:
            run("docker", "pull", image)
    run(KIND, "load", "docker-image", "--name", CLUSTER, *monitors)
    for service in PORTS:
        stop_worker(service)
    manifests = ["infra/k8s/app.yaml", "infra/monitoring/app.yaml"]
    images = output(
        "docker",
        "image",
        "inspect",
        "--format",
        "{{.Id}}",
        "medical-deid-api:k8s",
        "medical-deid-frontend:k8s",
    )
    revision = hashlib.sha256(
        images.encode() + b"".join(Path(m).read_bytes() for m in manifests)
    ).hexdigest()
    # Set the revision before creation to avoid launching duplicate API/MLflow pods.
    target = STATE / "manifests"
    target.mkdir(exist_ok=True)
    for name, manifest in zip(("app.yaml", "monitoring.yaml"), manifests):
        shutil.copyfile(manifest, target / name)
    (target / "kustomization.yaml").write_text(
        json.dumps(
            {
                "apiVersion": "kustomize.config.k8s.io/v1beta1",
                "kind": "Kustomization",
                "resources": ["app.yaml", "monitoring.yaml"],
                "commonAnnotations": {"medical-deid/revision": revision},
            }
        )
    )
    run(*KUBE, "apply", "-k", str(target))
    for name in ["api", *PORTS]:
        run(*NS, "rollout", "status", "deployment/" + name, "--timeout=480s")


def main():
    os.chdir(ROOT)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("up", "down", "status", "logs"))
    action = parser.parse_args().action
    STATE.mkdir(parents=True, exist_ok=True)
    if action == "status":
        run(*NS, "get", "pods,svc,pvc")
        print("Qwen:", ready(WORKERS["qwen"][0]))
        return
    if action == "logs":
        run(*NS, "logs", "-l", "app", "--prefix", "--tail=40")
        return
    with (STATE / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == "down":
            for name in WORKERS:
                stop_worker(name)
            if cluster_exists() and output(
                *KUBE, "get", "ns", CLUSTER, "--ignore-not-found", "-o", "name"
            ):
                run(*NS, "scale", "deployment", "api", *PORTS, "--replicas=0")
            return
        run("docker", "info", "--format", "Docker {{.ServerVersion}}")
        for tool in (KIND, "kubectl"):
            if not shutil.which(tool):
                raise RuntimeError(f"Install {tool} first (README)")
        prepare()
        ensure_cluster()
        deploy()
        started = []
        try:
            if metal():
                start_worker("qwen", started)
            for service in PORTS:
                if ready(WORKERS[service][0]):
                    raise RuntimeError("Port already occupied: " + WORKERS[service][0])
                start_worker(service, started)
            run(
                *NS,
                "exec",
                "deployment/frontend",
                "--",
                "python",
                "-c",
                CHECK,
                "metal" if metal() else "cpu",
            )
        except BaseException:
            for name in started:
                stop_worker(name)
            raise
        print("Medical De-ID: http://127.0.0.1:8501")


CHECK = """
import httpx,sys
with httpx.Client(base_url='http://api:8000',trust_env=False,timeout=30) as c:
    d=c.get('/readyz?probe_inference=true').raise_for_status().json()
    print(d)
    if not d['ocr'] or not d['ppocr_configured'] or not d['model'].startswith('release:'):
        raise RuntimeError('Incomplete stack')
    if sys.argv[1]=='metal' and not d.get('inference_available'):
        raise RuntimeError('Qwen unavailable from API pod')
    r=c.post('/api/v1/anonymize',files={'file':('check.txt','Пациент: Учебнов Павел'.encode())}).raise_for_status()
    assert '[PERSON]' in r.json()['anonymized_text']
"""


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
