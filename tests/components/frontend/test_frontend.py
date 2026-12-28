import base64
import os
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(find_spec("streamlit"), "Install the ui extra to test Streamlit")
class FrontendTests(unittest.TestCase):
    def test_selecting_vlm_sets_engine_and_warns_before_download(self):
        import httpx
        from streamlit.testing.v1 import AppTest

        app_path = Path(__file__).resolve().parents[3] / "frontend/app.py"
        features = {
            "ppocr_configured": True,
            "vlm_configured": True,
            "inference_model": "local-model",
        }
        data = {
            "model_version": "B0",
            "request_id": "1" * 32,
            "entities": [],
            "anonymized_text": "Контроль через 14 дней.",
            "extracted_text": "Контроль через 14 дней.",
            "warnings": ["ocr_may_miss_text", "vlm_verify_transcription"],
        }
        with (
            patch.dict(os.environ, {"DEID_API_URL": "http://vlm-test"}),
            patch("httpx.get", return_value=httpx.Response(200, json=features)),
            patch("httpx.post", return_value=httpx.Response(200, json=data)) as post,
        ):
            ui = AppTest.from_file(str(app_path), default_timeout=10).run()
            self.assertIn("VLM · local-model", ui.selectbox[0].options)
            ui.selectbox[0].select("vlm").run()
            ui.file_uploader[0].upload("form.png", b"fixture", "image/png").run()
            next(b for b in ui.button if b.label == "Обезличить").click().run()
            self.assertFalse(ui.exception)
            self.assertEqual(post.call_args.kwargs["params"]["ocr_engine"], "vlm")
            self.assertGreater(post.call_args.kwargs["timeout"].read, 120)
            self.assertTrue(any("VLM" in item.value for item in ui.warning))
            self.assertTrue(ui.get("download_button")[0].proto.disabled)
            ui.checkbox(key="confirmed").check().run()
            ui.selectbox[0].select("tesseract").run()
            self.assertFalse(ui.get("download_button"))
            self.assertNotIn("result", ui.session_state)

    def test_editing_and_changing_the_upload_invalidate_confirmation(self):
        from fastapi.testclient import TestClient
        from streamlit.testing.v1 import AppTest

        from backend.app import app

        path = Path(__file__).resolve().parents[3] / "frontend/app.py"
        with (
            patch.dict(
                os.environ,
                {
                    "DEID_API_URL": "http://testserver",
                    "DEID_MODEL": "",
                    "DEID_LLM_URL": "",
                },
            ),
            patch("backend.app.has_russian_ocr", return_value=True),
            TestClient(app) as client,
        ):

            def post(url, **kwargs):
                kwargs.pop("trust_env")
                kwargs.pop("timeout")
                return client.post(url, **kwargs)

            with (
                patch("httpx.get", return_value=client.get("/readyz")),
                patch("httpx.post", side_effect=post),
            ):
                ui = AppTest.from_file(str(path), default_timeout=10).run()
                ui.file_uploader[0].upload(
                    "first.txt", "Пациент: Учебнов Павел".encode(), "text/plain"
                ).run()
                next(
                    btn for btn in ui.button if btn.label == "Обезличить"
                ).click().run()
                self.assertFalse(ui.exception)
                self.assertEqual(ui.text_area(key="edited").value, "Пациент: [PERSON]")
                self.assertTrue(ui.get("download_button")[0].proto.disabled)
                ui.checkbox(key="confirmed").check().run()
                self.assertFalse(ui.get("download_button")[0].proto.disabled)
                ui.text_area(key="edited").set_value("Текст изменён").run()
                self.assertTrue(ui.get("download_button")[0].proto.disabled)
                ui.checkbox(key="confirmed").check().run()
                ui.file_uploader[0].set_value(
                    ("second.txt", "Врач: Тестов Иван".encode(), "text/plain")
                ).run()
                self.assertFalse(ui.exception)
                self.assertFalse(ui.get("download_button"))
                self.assertNotIn("result", ui.session_state)
                next(
                    btn for btn in ui.button if btn.label == "Очистить сеанс"
                ).click().run()
                self.assertIsNone(ui.file_uploader[0].value)

    def test_paste_serialization(self):
        from frontend.app import pasted_upload

        self.assertEqual(
            pasted_upload({"type": "text/plain", "content": "Пример"}),
            ("clipboard.txt", "Пример".encode()),
        )
        self.assertEqual(
            pasted_upload(
                {"type": "image/png", "content": base64.b64encode(b"image").decode()}
            ),
            ("clipboard.png", b"image"),
        )
        with patch("frontend.app.MAX_BYTES", 3), self.assertRaises(ValueError):
            pasted_upload({"type": "text/plain", "content": "Пример"})

    def test_app_starts_and_waits_for_document(self):
        from streamlit.testing.v1 import AppTest

        app_path = Path(__file__).resolve().parents[3] / "frontend/app.py"
        with patch("httpx.get") as get:
            get.return_value.status_code = 200
            get.return_value.json.return_value = {"ppocr_configured": False}
            run = AppTest.from_file(str(app_path)).run()
        self.assertFalse(run.exception)
        self.assertEqual(run.selectbox[0].options, ["Tesseract"])
        process = next(button for button in run.button if button.label == "Обезличить")
        self.assertTrue(process.proto.disabled)

    def test_changing_document_discards_all_review_state(self):
        from frontend.app import reset_result

        state = dict.fromkeys(
            [
                "edited",
                "confirmed",
                "normalization",
                "ocr_original",
                "result",
                "pending_edit",
                "llm_review",
                "source_id",
            ],
            "previous",
        )
        with patch("frontend.app.st.session_state", state):
            reset_result()
        self.assertEqual(state, {"source_id": "previous"})

    def test_unavailable_model_keeps_tesseract(self):
        import httpx
        from streamlit.testing.v1 import AppTest

        flags = {
            "vlm_configured": True,
            "llm_configured": True,
            "inference_available": False,
        }
        with (
            patch.dict(os.environ, {"DEID_API_URL": "http://offline-test"}),
            patch("httpx.get", return_value=httpx.Response(200, json=flags)),
        ):
            ui = AppTest.from_file(str(Path("frontend/app.py").resolve())).run()
            self.assertEqual(ui.selectbox[0].options, ["Tesseract"])
            self.assertTrue(any("недоступна" in item.value for item in ui.caption))

    def test_original_and_vlm_warning_survive_normalization(self):
        import httpx
        from streamlit.testing.v1 import AppTest

        features = {
            "vlm_configured": True,
            "llm_configured": True,
            "inference_model": "qwen-3.5",
            "llm_max_chars": 4000,
        }
        first = "Дата рождения:  12.01.2012"
        second = "Дата рождения: 12.01.2012"

        def mock(url, **kw):
            req = httpx.Request("POST", url)
            if url.endswith("/normalize"):
                return httpx.Response(
                    200, json={"normalized_text": second}, request=req
                )
            initial = kw["files"]["file"][0].endswith("png")
            return httpx.Response(
                200,
                request=req,
                json={
                    "model_version": "demo",
                    "request_id": ("0" if initial else "1") * 32,
                    "entities": [],
                    "anonymized_text": "Дата рождения: [BIRTH_DATE]",
                    "extracted_text": first if initial else second,
                    "warnings": ["manual_review_required"]
                    + (
                        ["ocr_may_miss_text", "vlm_verify_transcription"]
                        if initial
                        else []
                    ),
                },
            )

        def click(ui, text):
            next(b for b in ui.button if b.label.startswith(text)).click().run()
            assert not ui.exception

        with (
            patch.dict(os.environ, {"DEID_API_URL": "http://normalize-test"}),
            patch("httpx.get", return_value=httpx.Response(200, json=features)),
            patch("httpx.post", side_effect=mock),
        ):
            ui = AppTest.from_file(
                str(Path("frontend/app.py").resolve()), default_timeout=12
            ).run()
            ui.selectbox[0].select("vlm").run()
            ui.file_uploader[0].upload("form.png", b"fixture", "image/png").run()
            click(ui, "Обезличить")
            ui.checkbox(key="confirmed").check().run()
            click(ui, "Предложить нормализацию")
            click(ui, "Применить нормализацию")
            assert any("VLM" in item.value for item in ui.warning)
            assert any(
                t.label == "Исходный OCR до нормализации"
                and t.value == first
                and t.disabled
                for t in ui.text_area
            )
            assert not ui.checkbox(key="confirmed").value
            assert ui.get("download_button")[0].proto.disabled
