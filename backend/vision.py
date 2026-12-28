"""Optional page transcription through the local vLLM server."""

import base64
import io
import os
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from PIL import Image, ImageOps

from backend.extract import ExtractionError
from backend.inference import LOCK, TruncatedResponse, chat, vision_enabled

PROMPT = Path(__file__).with_name("prompts") / "transcribe-v1.txt"


def glm_enabled():
    return os.getenv("DEID_GLM_ENABLED") == "1"


def glm_request(payload=None, timeout=0.6):
    host = os.getenv("DEID_GLM_HOST", "127.0.0.1")
    if host not in {"127.0.0.1", "host.docker.internal"}:
        raise ValueError("Invalid GLM host")
    conn = HTTPConnection(host, 18089, timeout=timeout)
    try:
        if payload is None:
            conn.request("GET", "/health")
        else:
            conn.request(
                "POST", "/ocr", body=payload, headers={"Content-Type": "image/png"}
            )
        response = conn.getresponse()
        if response.status == 422:
            raise TruncatedResponse
        if response.status != 200:
            raise ValueError
        raw = response.read(128001)
        if len(raw) > 128000:
            raise ValueError
        return raw.decode().strip()
    finally:
        conn.close()


def glm_available():
    try:
        return glm_enabled() and glm_request() == "glm-ocr"
    except (HTTPException, OSError, ValueError, TruncatedResponse):
        return False


def recognize_vision(image, deadline, *, glm=False):
    if not (glm_enabled() if glm else vision_enabled()):
        raise ExtractionError(503, "glm_unavailable" if glm else "vlm_unavailable")
    if not LOCK.acquire(blocking=False):
        raise ExtractionError(503, "vlm_busy")
    try:
        rgb = ImageOps.exif_transpose(image).convert("RGB")
        rgb.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
        rgb.info.clear()
        buf = io.BytesIO()
        rgb.save(buf, format="PNG")
        if glm:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            text = glm_request(buf.getvalue(), remaining)
            if time.monotonic() > deadline:
                raise TimeoutError
            if not text:
                raise ExtractionError(422, "empty_document")
            return text
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        messages = [
            {"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": "data:image/png;base64," + encoded},
                    },
                    {"type": "text", "text": "Перепиши текст этой страницы построчно."},
                ],
            },
        ]
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        text, _ = chat(messages, max_tokens=2048, timeout=remaining)
        if time.monotonic() > deadline:
            raise TimeoutError
        if text == "<EMPTY>":
            raise ExtractionError(422, "empty_document")
        return text
    except TruncatedResponse:
        raise ExtractionError(422, "vlm_truncated") from None
    except TimeoutError:
        raise ExtractionError(504, "ocr_timeout") from None
    except (HTTPException, OSError, ValueError):
        raise ExtractionError(
            503, "glm_unavailable" if glm else "vlm_unavailable"
        ) from None
    finally:
        LOCK.release()
