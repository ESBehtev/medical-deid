"""Optional local LLM review with validated quotes and content-free telemetry."""

from contextlib import contextmanager
import hashlib
import json
import os
import re
import time
from pathlib import Path
from threading import Lock
from urllib.request import ProxyHandler, Request, build_opener

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

TYPES = Literal["PERSON", "EMAIL", "PHONE", "PASSPORT", "OMS", "SNILS", "BIRTH_DATE"]
LOCK = Lock()
PROMPTS = Path(__file__).with_name("prompts")


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=2, max_length=120)
    type: TYPES


class Findings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    findings: list[Finding] = Field(max_length=10)


class ReviewInput(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def register_prompts():
    from mlflow.genai import load_prompt, register_prompt

    for path in sorted(PROMPTS.glob("*-v*.txt")):
        family, version = path.stem.rsplit("-v", 1)
        name = "deid-" + family
        template = path.read_text()
        stored = load_prompt(name, version=int(version), allow_missing=True)
        if stored is None:
            stored = register_prompt(
                name=name,
                template=template,
                commit_message=path.stem,
                tags={
                    "file_version": path.stem,
                    "sha256": hashlib.sha256(template.encode()).hexdigest(),
                },
            )
        if str(stored.version) != version or stored.template != template:
            raise ValueError("prompt_version_conflict")


@contextmanager
def safe_span():
    import mlflow

    with mlflow.start_span(name="review", span_type="LLM") as span:
        try:
            yield span
        except Exception:
            raise ValueError("review_failed") from None


class Normalized(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=5000)


def review(text, request_id, task="review"):
    import mlflow
    from mlflow import MlflowClient

    if not os.getenv("DEID_LLM_URL"):
        raise ValueError("review_unavailable")
    prompt_version = os.getenv(
        "DEID_NORMALIZE_PROMPT" if task == "normalize" else "DEID_REVIEW_PROMPT",
        "normalize-v1" if task == "normalize" else "review-v3",
    )
    allowed = (
        {"normalize-v1"}
        if task == "normalize"
        else {"review-v1", "review-v2", "review-v3"}
    )
    if prompt_version not in allowed:
        raise ValueError("review_unavailable")
    prompt = PROMPTS / (prompt_version + ".txt")
    prompt_text = prompt.read_text()
    prompt_sha256 = hashlib.sha256(prompt_text.encode()).hexdigest()
    schema = Normalized if task == "normalize" else Findings
    response_schema = schema.model_json_schema()
    if task == "normalize":
        response_schema["properties"]["text"].pop("maxLength", None)
    if not LOCK.acquire(blocking=False):
        raise ValueError("review_busy")
    started = time.monotonic()
    try:
        register_prompts()
        client = MlflowClient()
        experiment = client.get_experiment_by_name("deid-llm")
        experiment_id = (
            experiment.experiment_id
            if experiment
            else client.create_experiment(
                "deid-llm",
                artifact_location=Path(
                    os.getenv("DEID_LLM_ARTIFACTS", "/tmp/deid-llm-artifacts")
                )
                .resolve()
                .as_uri(),
            )
        )
        with mlflow.start_run(experiment_id=experiment_id) as run:
            mlflow.set_tags(
                {
                    "component": "llm-" + task,
                    "request_id": request_id,
                    "prompt_version": prompt_version,
                    "prompt_sha256": prompt_sha256,
                    "prompt_uri": "prompts:/deid-" + prompt_version.replace("-v", "/"),
                }
            )
            model = os.getenv("DEID_LLM_MODEL", "qwen3:8b")
            mlflow.log_params(
                {
                    "model": model,
                    "temperature": 0,
                    "max_output_tokens": 2048 if task == "normalize" else 512,
                }
            )
            mlflow.log_text(prompt_text, "prompt.txt")
            with safe_span() as span:
                span.set_inputs(
                    {"characters": len(text), "prompt_version": prompt_version}
                )
                span.set_attributes(
                    {
                        "request_id": request_id,
                        "model": model,
                        "prompt_version": prompt_version,
                        "prompt_sha256": prompt_sha256,
                        "prompt_uri": "prompts:/deid-"
                        + prompt_version.replace("-v", "/"),
                    }
                )
                payload = {
                    "model": model,
                    "stream": False,
                    "think": False,
                    "messages": [
                        {"role": "system", "content": prompt_text},
                        {
                            "role": "user",
                            "content": json.dumps(
                                {"document": text}, ensure_ascii=False
                            ),
                        },
                    ],
                    "format": response_schema,
                    "options": {
                        "temperature": 0,
                        "num_predict": 2048 if task == "normalize" else 512,
                        "num_ctx": 4096,
                    },
                }
                opener = build_opener(ProxyHandler({}))
                with opener.open(
                    Request(
                        os.environ["DEID_LLM_URL"].rstrip("/") + "/api/chat",
                        data=json.dumps(payload).encode(),
                        headers={"Content-Type": "application/json"},
                    ),
                    timeout=float(os.getenv("DEID_LLM_TIMEOUT", "90")),
                ) as response:
                    raw = response.read(128_001)
                if len(raw) > 128_000:
                    raise ValueError("review_invalid_response")
                data = json.loads(raw)
                if not data.get("done") or data.get("done_reason") == "length":
                    raise ValueError("review_invalid_response")
                parsed = schema.model_validate_json(data["message"]["content"])
                if task == "normalize":
                    if re.findall(r"\d+", text) != re.findall(r"\d+", parsed.text):
                        raise ValueError("normalization_changed_numbers")
                    if re.findall(r"\[[^\]]+\]", text) != re.findall(
                        r"\[[^\]]+\]", parsed.text
                    ):
                        raise ValueError("normalization_changed_markers")
                    if not 0.75 <= len(parsed.text) / len(text) <= 1.25:
                        raise ValueError("normalization_changed_length")
                findings = []
                for item in parsed.findings if task == "review" else []:
                    if re.fullmatch(
                        r"\[(?:PERSON|EMAIL|PHONE|PASSPORT|OMS|SNILS|BIRTH_DATE)\]",
                        item.text,
                    ):
                        continue
                    if (
                        text.count(item.text) != 1
                        or "[" in item.text
                        or "]" in item.text
                    ):
                        raise ValueError("review_invalid_response")
                    start = text.index(item.text)
                    findings.append(
                        {
                            "start": start,
                            "end": start + len(item.text),
                            "type": item.type,
                        }
                    )
                ordered = sorted(findings, key=lambda span: span["start"])
                if any(
                    left["end"] > right["start"]
                    for left, right in zip(ordered, ordered[1:])
                ):
                    raise ValueError("overlapping_findings")
                usage = {
                    "input_tokens": data.get("prompt_eval_count", 0),
                    "output_tokens": data.get("eval_count", 0),
                    "latency_seconds": time.monotonic() - started,
                    "findings": len(findings),
                    "external_api_cost": 0,
                }
                mlflow.log_metrics(usage)
                span.set_attributes(usage)
                span.set_attribute(
                    "mlflow.chat.tokenUsage",
                    {
                        "input_tokens": usage["input_tokens"],
                        "output_tokens": usage["output_tokens"],
                        "total_tokens": usage["input_tokens"] + usage["output_tokens"],
                    },
                )
                span.set_outputs({"finding_count": len(findings)})
            result = {
                "request_id": request_id,
                "run_id": run.info.run_id,
                "findings": findings,
                "model": model,
                "prompt_version": prompt_version,
                "prompt_sha256": prompt_sha256,
                "prompt_uri": "prompts:/deid-" + prompt_version.replace("-v", "/"),
                "usage": usage,
            }
            if task == "normalize":
                result["normalized_text"] = parsed.text
            return result
    except Exception:
        # Never pass runtime responses or document-containing exceptions to logs.
        raise ValueError("review_failed") from None
    finally:
        LOCK.release()


def feedback(run_id, accepted):
    from mlflow import MlflowClient

    client = MlflowClient()
    run = client.get_run(run_id)
    if run.data.tags.get("component") not in {"llm-review", "llm-normalize"}:
        raise ValueError("invalid_review")
    client.set_tag(run_id, "user_feedback", "accepted" if accepted else "rejected")
