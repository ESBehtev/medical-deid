import io
import unittest
import zipfile
from unittest.mock import patch
from xml.sax.saxutils import escape

from fastapi.testclient import TestClient
from PIL import Image

from backend.app import app


def docx(value):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        )
        z.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>'
            + escape(value)
            + "</w:t></w:r></w:p></w:body></w:document>",
        )
    return buf.getvalue()


class ApiTests(unittest.TestCase):
    def test_explicit_fields_and_clinical_negatives(self):
        name = "Учебнов Павел Олегович"
        cases = [
            ("name", "Пациент: " + name, name, "PERSON"),
            ("initials", "Ф.И.О.: Учебнов П. О.", "Учебнов П. О.", "PERSON"),
            (
                "lowercase",
                "ФИО: учебнов павел олегович",
                "учебнов павел олегович",
                "PERSON",
            ),
            ("newline", "ФИО:\n" + name, name, "PERSON"),
            (
                "multi",
                "Пациент: УЧЕБНОВ ПАВЕЛ ОЛЕГОВИЧ   Дата рождения: 12.01.2012",
                "УЧЕБНОВ ПАВЕЛ ОЛЕГОВИЧ",
                "PERSON",
            ),
            ("dob", "Дата рождения: 12.01.2012", "12.01.2012", "BIRTH_DATE"),
            ("dob_alt", "Дата рожд.: 12.01.2012", "12.01.2012", "BIRTH_DATE"),
            ("dob_short", "ДР: 12.01.2012", "12.01.2012", "BIRTH_DATE"),
            (
                "dob_spaces",
                "Дата рождения:\u00a012.01.2012",
                "12.01.2012",
                "BIRTH_DATE",
            ),
            (
                "docx_dob_spaces",
                "Дата рождения:\u00a012.01.2012",
                "12.01.2012",
                "BIRTH_DATE",
            ),
            ("oms", "Полис ОМС № 0000 0000 0000 0000", "0000 0000 0000 0000", "OMS"),
            (
                "docx_oms_spaces",
                "Полис ОМС № 0000\u00a00000\u00a00000\u00a00000",
                "0000\u00a00000\u00a00000\u00a00000",
                "OMS",
            ),
            ("snils", "СНИЛС: 000-000-000 00", "000-000-000 00", "SNILS"),
            ("snils_spaces", "СНИЛС: 000 000 000 00", "000 000 000 00", "SNILS"),
            ("passport", "Паспорт: 00 00 000000", "00 00 000000", "PASSPORT"),
            ("passport_sign", "Паспорт: 00 00 № 000000", "00 00 № 000000", "PASSPORT"),
            ("phone", "Телефон: +7 (000) 000-00-00", "+7 (000) 000-00-00", "PHONE"),
            ("phone_no_prefix", "Телефон: 70000000000", "70000000000", "PHONE"),
            (
                "email",
                "E-mail: a.b+demo@example.test",
                "a.b+demo@example.test",
                "EMAIL",
            ),
            ("email_russian", "Почта: тест@пример.рф", "тест@пример.рф", "EMAIL"),
            (
                "email_spaced",
                "Почта: sample @ example . test",
                "sample @ example . test",
                "EMAIL",
            ),
            ("date_neg", "Дата исследования: 12.01.2012", None, None),
            ("number_neg", "Код исследования: 80000000000", None, None),
            ("another_neg", "Исследование № 0000 0000 0000 0000", None, None),
            ("units_neg", "Доза 5 мг. Вес 70 кг. Глюкоза 5,6 ммоль/л.", None, None),
            ("copy_neg", "Рост 170\u00a0см. Глюкоза 5,6 ммоль/л.", None, None),
        ]
        with TestClient(app) as client:
            for key, source, want, kind in cases:
                with self.subTest(case=key):
                    file = (
                        ("form.docx", docx(source))
                        if key.startswith("docx")
                        else ("form.txt", source.encode())
                    )
                    data = (
                        client.post("/api/v1/anonymize", files={"file": file})
                        .raise_for_status()
                        .json()
                    )
                    self.assertEqual(data["extracted_text"], source)
                    expected = source.replace(want, f"[{kind}]") if want else source
                    if key == "multi":
                        expected = expected.replace("12.01.2012", "[BIRTH_DATE]")
                    self.assertEqual(data["anonymized_text"], expected)

    def test_word_spacing_keeps_offsets_in_both_formats(self):
        with TestClient(app) as client:
            for ch in (" ", "\u00a0", "\u202f", "\u2007"):
                number = ch.join(["0000"] * 4)
                source = f"Дата{ch}рождения:{ch}12.01.2012 Полис ОМС №{ch}{number}"
                for file in (("x.txt", source.encode()), ("x.docx", docx(source))):
                    with self.subTest(space=ord(ch), file=file[0]):
                        data = (
                            client.post("/api/v1/anonymize", files={"file": file})
                            .raise_for_status()
                            .json()
                        )
                        self.assertEqual(data["extracted_text"], source)
                        self.assertEqual(
                            [source[e["start"] : e["end"]] for e in data["entities"]],
                            ["12.01.2012", number],
                        )

    def test_docx_body_table_and_header(self):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr(
                "[Content_Types].xml",
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
            )
            archive.writestr(
                "word/document.xml",
                """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><w:body>
                <w:p><w:r><w:t>Пациент: Учебнов Павел</w:t></w:r></w:p>
                <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Почта:</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>doc@example.test</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
                <w:p><w:r><w:t>Контроль через 14 дней.</w:t><w:drawing/></w:r></w:p>
                <w:sectPr><w:headerReference r:id="header"/></w:sectPr></w:body></w:document>""",
            )
            archive.writestr(
                "word/_rels/document.xml.rels",
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="header" Target="header1.xml"/></Relationships>',
            )
            archive.writestr(
                "word/header1.xml",
                '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>Дата рождения: 01.02.1990</w:t></w:r></w:p></w:hdr>',
            )
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/anonymize", files={"file": ("sample.docx", payload.getvalue())}
            )
            self.assertEqual(response.status_code, 200, response.text)
            data = response.json()
            self.assertEqual(
                data["anonymized_text"],
                "Пациент: [PERSON]\nПочта:\t[EMAIL]\nКонтроль через 14 дней.\n\nДата рождения: [BIRTH_DATE]",
            )
            self.assertIn("docx_unsupported_content", data["warnings"])
            with patch("backend.docx_text.MAX_UNPACKED", 100):
                response = client.post(
                    "/api/v1/anonymize",
                    files={"file": ("sample.docx", payload.getvalue())},
                )
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["code"], "docx_unpacked_too_large")

    def test_scanned_pdf_uses_ocr(self):
        Image.init()
        payload = io.BytesIO()
        Image.new("RGB", (200, 200), "white").save(payload, format="PDF")
        with (
            TestClient(app) as client,
            patch(
                "backend.extract.recognize", return_value="Пациент: Примеров Олег."
            ) as ocr,
        ):
            response = client.post(
                "/api/v1/anonymize",
                files={"file": ("sample.pdf", payload.getvalue())},
            )
        self.assertEqual(response.status_code, 200)
        ocr.assert_called_once()
        self.assertEqual(response.json()["anonymized_text"], "Пациент: [PERSON].")
        self.assertIn("ocr_may_miss_text", response.json()["warnings"])

    def test_txt_end_to_end_and_context(self):
        source = (
            "Пациент: Примеров Олег.\nРодилась 09.04.1981.\n"
            "Серия и номер паспорта 00 00 000099.\n"
            "Номер медицинского полиса: 0000 0000 0000 0099.\n"
            "Исследование от 15.10.2026. Доза: 10 мг."
        )
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/anonymize", files={"file": ("sample.txt", source.encode())}
            )
            self.assertEqual(client.get("/healthz").status_code, 200)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        data = response.json()
        self.assertEqual(data["extracted_text"], source)
        self.assertEqual(
            {span["type"] for span in data["entities"]},
            {"PERSON", "BIRTH_DATE", "PASSPORT", "OMS"},
        )
        self.assertIn(
            "Исследование от 15.10.2026. Доза: 10 мг.", data["anonymized_text"]
        )
        self.assertNotIn("09.04.1981", data["anonymized_text"])

    def test_json_errors_and_body_limit(self):
        with TestClient(app) as client:
            for name, body, status in (
                ("file.doc", b"", 415),
                ("file.docx", b"", 422),
                ("file.pdf", b"invalid", 422),
                ("file.png", b"invalid", 422),
                ("file.txt", b"\xff", 422),
            ):
                response = client.post(
                    "/api/v1/anonymize", files={"file": (name, body)}
                )
                self.assertEqual(response.status_code, status, response.text)
                self.assertIn("request_id", response.json())
            with patch("backend.app.MAX_REQUEST", 500):
                response = client.post(
                    "/api/v1/anonymize", files={"file": ("big.txt", b"x" * 1000)}
                )
                self.assertEqual(response.status_code, 413, response.text)
