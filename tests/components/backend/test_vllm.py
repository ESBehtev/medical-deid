import base64
import io
import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

from backend.app import app
from backend.extract import ExtractionError, extract
from backend.inference import LOCK, chat, endpoint

CONFIG = {
    "DEID_LLM_URL": "http://127.0.0.1:18088/v1",
    "DEID_VLM_ENABLED": "1",
    "DEID_MODEL": "",
}


def scan():
    buf = io.BytesIO()
    Image.new("RGB", (80, 60), "white").save(buf, "PNG")
    return buf.getvalue()


def completion(content, reason="stop"):
    return json.dumps(
        {
            "choices": [{"finish_reason": reason, "message": {"content": content}}],
            "usage": {"prompt_tokens": 76, "completion_tokens": 19},
        }
    ).encode()


@patch.dict(os.environ, CONFIG)
class VllmTests(unittest.TestCase):
    def test_optional_probe_checks_the_model_without_changing_readiness(self):
        with (
            patch("backend.app.has_russian_ocr", return_value=True),
            patch("backend.inference.HTTPConnection") as factory,
            TestClient(app) as client,
        ):
            response = factory.return_value.getresponse.return_value
            response.status = 200
            ready = client.get("/readyz").json()
            factory.assert_not_called()
            for model, expected in [
                (ready["inference_model"], True),
                ("unknown", False),
            ]:
                response.read.return_value = json.dumps(
                    {"data": [{"id": model}]}
                ).encode()
                result = client.get("/readyz?probe_inference=true").json()
                self.assertEqual(result["inference_available"], expected)
                self.assertEqual(result["status"], "ready")
                factory.return_value.request.assert_called_with("GET", "/v1/models")
            factory.return_value.request.side_effect = ConnectionRefusedError()
            self.assertFalse(
                client.get("/readyz?probe_inference=true").json()["inference_available"]
            )

    def test_glm_is_independent_from_qwen_and_keeps_warnings(self):
        with (
            patch.dict(os.environ, {"DEID_GLM_ENABLED": "1", "DEID_LLM_URL": ""}),
            patch(
                "backend.vision.glm_request",
                side_effect=["glm-ocr", "Пациент: Учебнов Павел"],
            ) as glm,
            patch("backend.vision.chat") as qwen,
            TestClient(app) as client,
        ):
            self.assertTrue(
                client.get("/readyz?probe_inference=true").json()["glm_available"]
            )
            result = (
                client.post(
                    "/api/v1/anonymize?ocr_engine=glm",
                    files={"file": ("page.png", scan())},
                )
                .raise_for_status()
                .json()
            )
            self.assertEqual(result["anonymized_text"], "Пациент: [PERSON]")
            self.assertIn("vlm_verify_transcription", result["warnings"])
            self.assertTrue(glm.call_args.args[0].startswith(b"\x89PNG"))
            qwen.assert_not_called()

    def test_glm_rejects_non_local_target(self):
        from backend.vision import glm_request

        with (
            patch.dict(os.environ, {"DEID_GLM_HOST": "example.org"}),
            patch("backend.vision.HTTPConnection") as factory,
        ):
            with self.assertRaises(ValueError):
                glm_request()
            factory.assert_not_called()

    def test_text_schema_and_usage(self):
        with patch("backend.inference.HTTPConnection") as factory:
            response = factory.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = completion('{"findings":[]}')
            text, tokens = chat([], schema={"type": "object"}, max_tokens=50, timeout=1)
            self.assertEqual(json.loads(text), {"findings": []})
            self.assertEqual(tokens, {"input_tokens": 76, "output_tokens": 19})
            call = factory.return_value.request.call_args
            self.assertEqual(call.args, ("POST", "/v1/chat/completions"))
            payload = json.loads(call.kwargs["body"])
            self.assertEqual(payload["response_format"]["type"], "json_schema")
            self.assertFalse(payload["chat_template_kwargs"]["enable_thinking"])
            factory.return_value.close.assert_called_once()

    def test_vlm_transcript_uses_ordinary_redaction(self):
        with (
            patch("backend.inference.HTTPConnection") as factory,
            patch("backend.app.has_russian_ocr", return_value=True),
            TestClient(app) as client,
        ):
            self.assertTrue(client.get("/readyz").json()["vlm_configured"])
            response = factory.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = completion(
                "Пациент: Учебнов Павел. Контроль через 14 дней."
            )
            result = client.post(
                "/api/v1/anonymize?ocr_engine=vlm",
                files={"file": ("sample.png", scan())},
            )
            self.assertEqual(result.status_code, 200)
            self.assertEqual(
                result.json()["anonymized_text"],
                "Пациент: [PERSON]. Контроль через 14 дней.",
            )
            self.assertIn("vlm_verify_transcription", result.json()["warnings"])
            payload = json.loads(factory.return_value.request.call_args.kwargs["body"])
            url = payload["messages"][1]["content"][0]["image_url"]["url"]
            self.assertTrue(url.startswith("data:image/png;base64,"))
            self.assertTrue(base64.b64decode(url.split(",")[1]).startswith(b"\x89PNG"))
            self.assertNotIn("response_format", payload)

    def test_no_remote_endpoint_or_redirect(self):
        for url in (
            "https://example.test",
            "http://example.test/v1",
            "http://user@localhost:8000",
            "http://localhost:8000/other",
        ):
            with self.subTest(url=url), patch.dict(os.environ, {"DEID_LLM_URL": url}):
                with self.assertRaises(ValueError):
                    endpoint()
        with patch("backend.inference.HTTPConnection") as factory:
            factory.return_value.getresponse.return_value.status = 307
            with self.assertRaises(ValueError):
                chat([], max_tokens=5, timeout=1)
            factory.return_value.request.assert_called_once()

    def test_truncation_cannot_pass_as_a_complete_page_or_server_outage(self):
        with (
            patch("backend.inference.HTTPConnection") as factory,
            TestClient(app) as client,
        ):
            response = factory.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = completion("незавершённый текст", "length")
            result = client.post(
                "/api/v1/anonymize?ocr_engine=vlm", files={"file": ("page.png", scan())}
            )
            self.assertEqual(result.status_code, 422)
            self.assertEqual(result.json()["code"], "vlm_truncated")
            self.assertNotIn("незавершённый", result.text)
            self.assertNotIn("anonymized_text", result.json())
            self.assertFalse(LOCK.locked())

    def test_malformed_response_is_rejected(self):
        for raw in (
            completion(""),
            b"{}",
            b"x" * 128001,
            b"not-json",
        ):
            with (
                self.subTest(size=len(raw)),
                patch("backend.inference.HTTPConnection") as factory,
            ):
                response = factory.return_value.getresponse.return_value
                response.status = 200
                response.read.return_value = raw
                with self.assertRaises(ExtractionError) as error:
                    extract(scan(), ".png", ocr_engine="vlm")
                self.assertEqual(error.exception.code, "vlm_unavailable")
                self.assertFalse(LOCK.locked())

    def test_no_fallback_on_disabled_busy_timeout_or_empty(self):
        with patch("backend.vision.chat") as mocked:
            with patch.dict(os.environ, {"DEID_VLM_ENABLED": "0"}):
                with self.assertRaises(ExtractionError) as error:
                    extract(scan(), ".png", ocr_engine="vlm")
                self.assertEqual(error.exception.status, 503)
            with LOCK, self.assertRaises(ExtractionError) as error:
                extract(scan(), ".png", ocr_engine="vlm")
            self.assertEqual(error.exception.code, "vlm_busy")
            self.assertEqual(extract(b"Text", ".txt", ocr_engine="vlm"), ("Text", []))
            mocked.assert_not_called()
            mocked.side_effect = TimeoutError
            with self.assertRaises(ExtractionError) as error:
                extract(scan(), ".png", ocr_engine="vlm")
            self.assertEqual(error.exception.status, 504)
            mocked.side_effect = None
            mocked.return_value = ("<EMPTY>", {})
            with self.assertRaises(ExtractionError) as error:
                extract(scan(), ".png", ocr_engine="vlm")
            self.assertEqual(error.exception.status, 422)
