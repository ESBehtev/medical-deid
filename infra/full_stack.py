"""Start Compose and its two local Metal workers on Apple Silicon."""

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
BASE = [
    "docker",
    "compose",
    "-f",
    "compose.yaml",
    "-f",
    "compose.ocr.yaml",
    "-f",
    "compose.llm.yaml",
    "-f",
    "compose.full.yaml",
]
WORKERS = {
    "qwen": (
        "http://127.0.0.1:18088/v1/models",
        ["sh", "infra/serve_vllm_metal.sh"],
        "Qwen3.5-4B-MLX-4bit",
    ),
    "glm": (
        "http://127.0.0.1:18089/health",
        [str(PY), "-m", "infra.glm_server"],
        "infra.glm_server",
    ),
}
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
            if url == WORKERS["glm"][0]:
                return response.read(16) == b"glm-ocr"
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
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError(
            "Full Metal mode requires Apple Silicon. Use docker compose up --build -d for CPU."
        )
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
    if not PY.with_name("vllm").is_file():
        run("sh", "infra/setup_vllm_metal.sh")
    run("sh", "infra/download_vlm.sh")
    run("sh", "infra/download_glm_ocr.sh")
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
    run(str(PY), "-m", "infra.full_stack", "config")


def config():
    import yaml

    for doc in yaml.safe_load_all(Path("infra/monitoring/app.yaml").read_text()):
        if doc["kind"] == "ConfigMap":
            folder = STATE / doc["metadata"]["name"]
            folder.mkdir(exist_ok=True)
            for name, data in doc["data"].items():
                (folder / name).write_text(data)


def main():
    os.chdir(ROOT)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("up", "down", "config"))
    action = parser.parse_args().action
    STATE.mkdir(parents=True, exist_ok=True)
    if action == "config":
        config()
        return
    with (STATE / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == "down":
            for name in WORKERS:
                stop_worker(name)
            run(*BASE, "down")
            return
        run("docker", "info", "--format", "Docker {{.ServerVersion}}")
        prepare()
        compose = BASE + ["-f", "compose.release.yaml"]
        run(*compose, "build", "api", "frontend")
        started = []
        try:
            for name in WORKERS:
                start_worker(name, started)
            run(*compose, "up", "--no-build", "-d", "--wait", "--wait-timeout", "480")
            for url in [
                "http://127.0.0.1:5002/health",
                "http://127.0.0.1:9090/-/ready",
                "http://127.0.0.1:3000/api/health",
            ]:
                for _ in range(300):
                    if ready(url):
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError("Unavailable " + url)
            run(*compose, "exec", "-T", "frontend", "python", "-c", CHECK)
        except BaseException:
            for name in started:
                stop_worker(name)
            raise
        print(
            "Medical De-ID:",
            subprocess.check_output(
                [*compose, "port", "frontend", "8501"], text=True
            ).strip(),
        )


CHECK = """
import httpx
with httpx.Client(base_url='http://api:8000',trust_env=False,timeout=15) as c:
    d=c.get('/readyz?probe_inference=true').raise_for_status().json()
    print(d)
    if not all(d.get(k) for k in ['ocr','ppocr_configured','vlm_configured','inference_available','glm_available']) or not d['model'].startswith('release:'):
        raise RuntimeError('Incomplete stack')
    r=c.post('/api/v1/anonymize',files={'file':('check.txt','Пациент: Учебнов Павел'.encode())}).raise_for_status()
    assert '[PERSON]' in r.json()['anonymized_text']
"""

if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
