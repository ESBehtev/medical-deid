import io
import os
import subprocess
import time
from contextlib import closing
from threading import Lock

import pypdfium2 as pdfium
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PAGES = 5
MAX_PIXELS = 20_000_000
MAX_CHARS = 20_000
PDF_LOCK = Lock()


class ExtractionError(Exception):
    def __init__(self, status, code):
        self.status = status
        self.code = code


def check_pixels(width, height):
    if width * height > MAX_PIXELS:
        raise ExtractionError(422, "image_too_large")


def recognize(image, tessdata_dir, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ExtractionError(504, "ocr_timeout")
    png = io.BytesIO()
    ImageOps.exif_transpose(image).convert("RGB").save(png, format="PNG")
    cmd = ["tesseract", "stdin", "stdout", "-l", "rus", "--psm", "3"]
    if tessdata_dir:
        cmd += ["--tessdata-dir", tessdata_dir]
    try:
        process = subprocess.run(
            cmd,
            input=png.getvalue(),
            capture_output=True,
            check=True,
            timeout=remaining,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
    except subprocess.TimeoutExpired as exc:
        raise ExtractionError(504, "ocr_timeout") from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ExtractionError(503, "ocr_unavailable") from exc
    return process.stdout.decode("utf-8").strip()


def extract_pdf(payload, tessdata_dir, deadline):
    pages = []
    used_ocr = False
    # PDFium calls must be serialized. Run OCR outside the PDFium lock.
    with PDF_LOCK:
        try:
            with pdfium.PdfDocument(payload) as document:
                if len(document) > MAX_PAGES:
                    raise ExtractionError(422, "too_many_pages")
                for page in document:
                    try:
                        with closing(page.get_textpage()) as textpage:
                            text = textpage.get_text_bounded().strip()
                        if text and not any(
                            page.get_objects(
                                filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=3
                            )
                        ):
                            pages.append(text)
                            continue
                        width, height = page.get_size()
                        scale = 200 / 72
                        check_pixels(width * scale + 1, height * scale + 1)
                        with closing(page.render(scale=scale)) as bitmap:
                            pages.append(bitmap.to_pil().copy())
                    finally:
                        page.close()
        except pdfium.PdfiumError as exc:
            raise ExtractionError(422, "invalid_pdf") from exc
    texts = []
    for page in pages:
        if isinstance(page, str):
            texts.append(page)
        else:
            used_ocr = True
            text = recognize(page, tessdata_dir, deadline)
            if not text:
                raise ExtractionError(422, "empty_pdf_page")
            texts.append(text)
    return "\n\n".join(texts), used_ocr


def extract(payload, kind, tessdata_dir=None, timeout=30):
    deadline = time.monotonic() + timeout
    try:
        if kind == ".txt":
            text = payload.decode("utf-8-sig")
            used_ocr = False
            if any(not char.isprintable() and char not in "\r\n\t" for char in text):
                raise ExtractionError(422, "invalid_text")
        elif kind == ".pdf":
            text, used_ocr = extract_pdf(payload, tessdata_dir, deadline)
        else:
            with Image.open(
                io.BytesIO(payload),
                formats=[{".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}[kind]],
            ) as image:
                check_pixels(*image.size)
                text = recognize(image, tessdata_dir, deadline)
                used_ocr = True
    except (
        UnicodeError,
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
    ) as exc:
        raise ExtractionError(422, "invalid_document") from exc
    text = text.strip()
    if not text:
        raise ExtractionError(422, "empty_document")
    if len(text) > MAX_CHARS:
        raise ExtractionError(422, "text_too_long")
    return text, used_ocr
