"""One local vLLM chat endpoint for the vision and text tasks."""

import json
import os
from http.client import HTTPConnection, HTTPException
from threading import Lock
from urllib.parse import urlsplit

DEFAULT_MODEL = "qwen3.5-4b-mlx-4bit"
LOCK = Lock()
MAX_RESPONSE = 128_000


class TruncatedResponse(RuntimeError):
    """The local model exhausted the response budget before finishing."""


def model_name():
    return os.getenv("DEID_LLM_MODEL") or DEFAULT_MODEL


def vision_enabled():
    return bool(os.getenv("DEID_LLM_URL")) and os.getenv("DEID_VLM_ENABLED") == "1"


def endpoint():
    url = urlsplit(os.getenv("DEID_LLM_URL", ""))
    if (
        url.scheme != "http"
        or url.hostname not in {"127.0.0.1", "localhost", "::1", "host.docker.internal"}
        or url.username is not None
        or url.query
        or url.fragment
        or url.path.rstrip("/") not in {"", "/v1"}
    ):
        raise ValueError("invalid_local_vllm_url")
    return url.hostname, url.port or 80


def model_available():
    """Probe only the configured local server, without sending a document."""
    try:
        conn = HTTPConnection(*endpoint(), timeout=0.6)
        try:
            conn.request("GET", "/v1/models")
            response = conn.getresponse()
            if response.status != 200:
                return False
            raw = response.read(MAX_RESPONSE + 1)
        finally:
            conn.close()
        if len(raw) > MAX_RESPONSE:
            return False
        models = json.loads(raw)["data"]
        return isinstance(models, list) and any(
            isinstance(item, dict) and item.get("id") == model_name() for item in models
        )
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return False


def chat(messages, *, max_tokens, timeout, schema=None):
    """Use a direct connection. No ambient proxies, redirects or response logging."""
    payload = {
        "model": model_name(),
        "messages": messages,
        "temperature": 0,
        "max_tokens": max_tokens,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if schema is not None:
        payload["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "document_result", "schema": schema},
        }
    conn = HTTPConnection(*endpoint(), timeout=timeout)
    try:
        conn.request(
            "POST",
            "/v1/chat/completions",
            body=json.dumps(payload, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("vllm_unavailable")
        raw = response.read(MAX_RESPONSE + 1)
    finally:
        conn.close()
    if len(raw) > MAX_RESPONSE:
        raise ValueError("vllm_invalid_response")
    try:
        data = json.loads(raw)
        choice = data["choices"][0]
        if choice["finish_reason"] == "length":
            raise TruncatedResponse
        text = choice["message"]["content"]
        if (
            choice["finish_reason"] != "stop"
            or not isinstance(text, str)
            or not text.strip()
        ):
            raise ValueError
        usage = data.get("usage") or {}
        return text.strip(), {
            "input_tokens": int(usage.get("prompt_tokens", 0)),
            "output_tokens": int(usage.get("completion_tokens", 0)),
        }
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        raise ValueError("vllm_invalid_response") from None
