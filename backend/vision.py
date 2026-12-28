"""Optional page transcription through the local vLLM server."""

import base64
import io
import time
from http.client import HTTPException
from pathlib import Path

from PIL import Image, ImageOps

from backend.extract import ExtractionError
from backend.inference import LOCK, TruncatedResponse, chat, vision_enabled

PROMPT = Path(__file__).with_name("prompts") / "transcribe-v1.txt"


def recognize_vision(image, deadline):
    if not vision_enabled():
        raise ExtractionError(503, "vlm_unavailable")
    if not LOCK.acquire(blocking=False):
        raise ExtractionError(503, "vlm_busy")
    try:
        rgb = ImageOps.exif_transpose(image).convert("RGB")
        rgb.thumbnail((1536, 1536), Image.Resampling.LANCZOS)
        rgb.info.clear()
        buf = io.BytesIO()
        rgb.save(buf, format="PNG")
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
        raise ExtractionError(503, "vlm_unavailable") from None
    finally:
        LOCK.release()
