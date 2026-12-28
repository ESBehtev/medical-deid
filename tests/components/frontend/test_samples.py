import os
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(find_spec("streamlit"), "Install UI dependencies")
class SampleTests(unittest.TestCase):
    def test_select_process_and_replace_sample(self):
        import httpx
        from streamlit.testing.v1 import AppTest

        path = Path(__file__).resolve().parents[3] / "frontend/app.py"
        data = {
            "model_version": "B0",
            "request_id": "a" * 32,
            "entities": [],
            "extracted_text": "Учебный бланк",
            "anonymized_text": "Учебный бланк",
            "warnings": ["ocr_may_miss_text"],
        }
        with (
            patch.dict(os.environ, {"DEID_API_URL": "http://sample-test"}),
            patch(
                "httpx.get",
                return_value=httpx.Response(200, json={"ppocr_configured": True}),
            ),
            patch("httpx.post", return_value=httpx.Response(200, json=data)) as post,
        ):
            ui = AppTest.from_file(str(path), default_timeout=10).run()
            ui.radio[0].set_value("Тестовые сканы").run()
            first = ui.session_state["sample_path"]
            self.assertEqual(first.parent.name, "hwr")
            self.assertEqual(len(ui.radio), 2)
            next(
                b for b in ui.button if b.label == "Случайное изображение"
            ).click().run()
            self.assertNotEqual(first, ui.session_state["sample_path"])
            ui.radio[1].set_value("Учебные медбланки").run()
            for level, folder in zip(
                ("Лёгкий", "Средний", "Сложный"),
                ("easy", "medium", "hard"),
                strict=True,
            ):
                ui.radio[2].set_value(level).run()
                self.assertFalse(ui.exception)
                first = ui.session_state["sample_path"]
                self.assertEqual(first.parent.name, folder)
                next(b for b in ui.button if b.label == "Обезличить").click().run()
                self.assertEqual(
                    post.call_args.kwargs["files"]["file"],
                    (first.name, first.read_bytes()),
                )
                ui.checkbox(key="confirmed").check().run()
                next(
                    b for b in ui.button if b.label == "Случайное изображение"
                ).click().run()
                self.assertNotIn("result", ui.session_state)
                self.assertNotEqual(first, ui.session_state["sample_path"])
            last = ui.session_state["sample_path"]
            ui.selectbox[0].select("ppocr").run()
            self.assertEqual(last, ui.session_state["sample_path"])
            ui.radio[1].set_value("Учебные медбланки").run()
            self.assertTrue(
                ui.session_state["sample_path"].name.startswith("clinical-")
            )
            next(b for b in ui.button if b.label == "Очистить сеанс").click().run()
            self.assertNotIn("sample_path", ui.session_state)
            self.assertFalse(ui.exception)
