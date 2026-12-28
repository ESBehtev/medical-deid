import difflib
import base64
import hashlib
import random
import re
import json
import logging
import time
import os
from pathlib import Path
from uuid import uuid4

import httpx
import streamlit as st
from streamlit.logger import get_logger

LOGGER = get_logger("medical_deid")
LOGGER.setLevel(logging.INFO)

MAX_BYTES = 10 * 1024 * 1024
API_URL = os.getenv("DEID_API_URL", "http://127.0.0.1:8000").rstrip("/")
IMAGE_TYPES = {"image/png": "clipboard.png", "image/jpeg": "clipboard.jpg"}
ERRORS = {
    "upload_too_large": "Файл больше 10 МиБ.",
    "unsupported_format": "Этот формат пока не поддерживается.",
    "invalid_document": "Файл не удалось прочитать.",
    "invalid_pdf": "PDF повреждён или защищён паролем.",
    "invalid_docx": "DOCX повреждён или защищён паролем.",
    "docx_unpacked_too_large": "Содержимое DOCX превышает лимит обработки.",
    "empty_document": "В документе не найден читаемый текст.",
    "empty_pdf_page": "На одной из страниц PDF не найден текст.",
    "too_many_pages": "В PDF должно быть не больше пяти страниц.",
    "text_too_long": "После извлечения получилось больше 20 000 символов.",
    "image_too_large": "Изображение больше 20 мегапикселей.",
    "vlm_unavailable": "Не удалось получить полный ответ vLLM. Проверь сервер модели или выбери Tesseract.",
    "vlm_truncated": "Ответ VLM оборвался из-за ограничения длины. Попробуй PP-OCR для рукописи или Tesseract для печатного текста. Сверь результат с оригиналом.",
    "vlm_busy": "Модель занята. Повтори попытку после завершения предыдущего запроса.",
    "ocr_unavailable": "На сервере недоступен OCR.",
    "ocr_timeout": "Распознавание заняло слишком много времени.",
}


def pasted_upload(payload):
    if payload.get("error"):
        raise ValueError("Invalid paste")
    kind, content = payload["type"], payload["content"]
    if kind == "text/plain":
        name, raw = "clipboard.txt", content.encode()
    elif kind in IMAGE_TYPES and len(content) <= 4 * ((MAX_BYTES + 2) // 3):
        name, raw = IMAGE_TYPES[kind], base64.b64decode(content, validate=True)
    else:
        raise ValueError("Unsupported clipboard data")
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Invalid clipboard size")
    return name, raw


def request_anonymization(upload, ocr_engine="tesseract"):
    request_id = uuid4().hex
    started = time.monotonic()
    LOGGER.info(
        json.dumps(
            {"component": "frontend", "event": "request_sent", "request_id": request_id}
        )
    )
    try:
        response = httpx.post(
            f"{API_URL}/api/v1/anonymize",
            headers={"X-Request-ID": request_id},
            files={"file": upload},
            params={"ocr_engine": ocr_engine},
            trust_env=False,
            timeout=httpx.Timeout(135 if ocr_engine == "vlm" else 45, connect=3),
        )
    except httpx.RequestError:
        LOGGER.info(
            json.dumps(
                {
                    "component": "frontend",
                    "event": "request_transport_error",
                    "request_id": request_id,
                }
            )
        )
        raise ValueError(
            f"API недоступен или не успел ответить. Запрос {request_id}."
        ) from None
    LOGGER.info(
        json.dumps(
            {
                "component": "frontend",
                "event": "response_received",
                "request_id": request_id,
                "status": response.status_code,
                "processing_ms": round((time.monotonic() - started) * 1000),
            }
        )
    )
    if response.is_error:
        try:
            code = response.json().get("code")
        except ValueError:
            code = None
        raise ValueError(
            ERRORS.get(code, f"API вернул ошибку HTTP {response.status_code}.")
            + f" Запрос {request_id}."
        )
    return response.json()


@st.cache_data(ttl=10, show_spinner=False)
def capabilities(url):
    """Cache only public server configuration, never the document."""
    try:
        response = httpx.get(
            f"{url}/readyz",
            params={"probe_inference": True},
            timeout=2,
            trust_env=False,
        )
        if response.status_code in {200, 503}:
            data = response.json()
            if isinstance(data, dict):
                return data
    except (httpx.HTTPError, ValueError):
        pass
    return {}


def invalidate_review():
    for key in ("confirmed", "llm_review", "pending_edit"):
        st.session_state.pop(key, None)


def reset_result():
    invalidate_review()
    for key in ("result", "edited", "normalization", "ocr_original"):
        st.session_state.pop(key, None)


SAMPLE_LEVELS = {
    "Лёгкий": ("easy", "Чёткая выписка с подписями полей"),
    "Средний": ("medium", "Наклон и размытие, ФИО с инициалами"),
    "Сложный": ("hard", "Наклон и размытие, данные внутри предложений"),
}


def sample_upload():
    dataset = st.radio(
        "Набор", ["Реальные рукописи", "Учебные медбланки"], horizontal=True
    )
    root = Path(__file__).with_name("samples")
    real = dataset == "Реальные рукописи"
    if real:
        samples = sorted((root / "hwr").glob("*.jpg"))
    else:
        level = st.radio("Сложность", list(SAMPLE_LEVELS), horizontal=True)
        folder, clinical = SAMPLE_LEVELS[level]
        samples = sorted((root / folder).glob("clinical-*"))
    if not samples:
        st.warning(
            "Нет примеров для этого уровня. Выбери другой уровень или загрузи файл."
        )
        return None
    current = st.session_state.get("sample_path")
    if st.button("Случайное изображение", icon="🎲") or current not in samples:
        current = random.choice([p for p in samples if p != current] or samples)
        st.session_state.sample_path = current
    if real:
        st.caption(
            f"Рукопись · {current.stem} · [HWR200](https://huggingface.co/datasets/AntiplagiatCompany/HWR200)"
        )
        st.caption(
            "Это сочинения. Для рукописей попробуй Qwen, для проверки маскирования выбери учебные медбланки."
        )
    else:
        st.caption(f"{clinical} · {current.stem} · вымышленные данные")
    data = current.read_bytes()
    st.image(data, width=660)
    return current.name, data


def main():
    st.set_page_config(page_title="Обезличивание меддокументов", layout="wide")
    st.title("Обезличивание меддокументов")
    st.caption("Учебный режим. Используй вымышленные данные.")
    if st.button("Очистить сеанс"):
        nonce = st.session_state.get("nonce", 0) + 1
        st.session_state.clear()
        st.session_state.nonce = nonce
        st.rerun()

    features = capabilities(API_URL)
    available = features.get("inference_available", True)
    llm = features.get("llm_configured", False) and available
    if features.get("llm_configured") and not available:
        st.caption(
            "Локальная модель vLLM недоступна. Можно обработать документ без неё."
        )
    limit = features.get("llm_max_chars", 4000)
    engines = ["tesseract"]
    if features.get("ppocr_configured"):
        engines.append("ppocr")
    if features.get("vlm_configured") and available:
        engines.append("vlm")
    ocr_engine = st.selectbox(
        "Распознавание сканов",
        engines,
        format_func=lambda value: {
            "tesseract": "Tesseract",
            "vlm": "VLM · " + (features.get("inference_model") or "vLLM"),
            "ppocr": "PP-OCRv6 — кириллица",
        }[value],
    )
    if ocr_engine == "vlm":
        st.caption(
            "Локальная VLM читает сканы и страницы PDF. Модель может изменить цифры или дописать текст. Используй вымышленные документы."
        )
    nonce = st.session_state.get("nonce", 0)
    mode = st.radio(
        "Источник",
        ["Файл", "Буфер обмена", "Тестовые сканы"],
        horizontal=True,
        key=f"source_{nonce}",
    )
    upload = None
    if mode == "Файл":
        document = st.file_uploader(
            "TXT, DOCX, PDF, PNG или JPEG",
            type=["txt", "docx", "pdf", "png", "jpg", "jpeg"],
            max_upload_size=10,
            key=f"upload_{nonce}",
        )
        if document is not None:
            upload = document.name, document.getvalue()
    elif mode == "Тестовые сканы":
        upload = sample_upload()
    else:
        clipboard = st.components.v2.component(
            "medical_deid_clipboard",
            html='<textarea aria-label="Вставка из буфера" placeholder="Кликни сюда и нажми ⌘V или Ctrl+V" rows="2"></textarea><p role="status" aria-live="polite"></p>',
            css="textarea { width:100%; padding:0.6rem; font:inherit; border:1px solid; border-radius:0.4rem; background:var(--st-secondary-background-color); color:var(--st-text-color); } p { margin:0.3rem 0; }",
            js=Path(__file__).with_name("clipboard.js").read_text(encoding="utf-8"),
        )
        result = clipboard(
            key=f"clipboard_{nonce}",
            data={"maxBytes": MAX_BYTES},
            on_paste_change=lambda: None,
        )
        if result.paste:
            try:
                st.session_state.pasted = pasted_upload(result.paste)
            except (ValueError, KeyError, TypeError, AttributeError):
                st.session_state.pop("pasted", None)
                st.error("Буфер обмена должен содержать текст, PNG или JPEG до 10 МиБ.")
        if upload := st.session_state.get("pasted"):
            st.caption(f"Из буфера: {upload[0]} · {len(upload[1]):,} байт")

    source_id = None
    if upload is not None:
        source_id = (mode, ocr_engine, upload[0], hashlib.sha256(upload[1]).hexdigest())
    if source_id != st.session_state.get("source_id"):
        st.session_state.source_id = source_id
        reset_result()

    if st.button("Обезличить", type="primary", disabled=upload is None):
        reset_result()
        with st.spinner("Обрабатываю документ…"):
            try:
                data = request_anonymization(upload, ocr_engine)
            except httpx.RequestError:
                st.error(
                    "API недоступен или не успел ответить. Проверь, что сервер запущен."
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.session_state.result = data
                st.session_state.edited = data["anonymized_text"]

    if data := st.session_state.get("result"):
        if llm and (
            "ocr_may_miss_text" in data["warnings"]
            or "ocr_original" in st.session_state
        ):
            source = st.session_state.get("ocr_original", data["extracted_text"])
            if len(source) > limit:
                st.caption(
                    f"Нормализация OCR доступна до {limit} символов. Текст сохранён целиком."
                )
            elif st.button("Предложить нормализацию OCR через LLM"):
                st.session_state.pop("normalization", None)
                try:
                    with st.spinner("Нормализую OCR-текст…"):
                        response = httpx.post(
                            f"{API_URL}/api/v1/normalize",
                            json={"text": source},
                            trust_env=False,
                            headers={"X-Request-ID": uuid4().hex},
                            timeout=110,
                        )
                        payload = response.json()
                        code = payload.get("code")
                        if code in {"normalization_rejected", "review_truncated"}:
                            # Only reflow wrapped prose, never use rejected model text.
                            normalized = re.sub(
                                r"(?<=[а-яё]) *\r?\n *(?=[а-яё])", " ", source
                            )
                            if normalized == source:
                                st.warning(
                                    "Ответ Qwen изменил содержание или оборвался. Исходный текст сохранён."
                                )
                            else:
                                st.session_state.normalization = (
                                    source,
                                    normalized,
                                    True,
                                )
                        elif not response.is_success:
                            st.error(
                                {
                                    "review_busy": "Qwen занята. Повтори после завершения текущего запроса.",
                                    "review_timeout": "Qwen не успела ответить. Попробуй более короткий текст.",
                                    "review_unavailable": "Проверь, что сервер Qwen запущен.",
                                }.get(
                                    code,
                                    "Ошибка сервиса нормализации. Исходный текст сохранён.",
                                )
                            )
                        elif payload["normalized_text"] == source:
                            st.info("Qwen не предложила изменений.")
                        else:
                            st.session_state.normalization = (
                                source,
                                payload["normalized_text"],
                                False,
                            )
                except (httpx.HTTPError, ValueError, KeyError):
                    st.error("Нет корректного ответа API. Исходный текст сохранён.")
            if proposed := st.session_state.get("normalization"):
                source, normalized, local = proposed
                if local:
                    st.warning(
                        "Ответ Qwen отклонён из-за изменения содержания или обрыва. Ниже только локальное объединение переносов между словами. Проверь перед применением."
                    )
                st.text_area("Исходный OCR", source, disabled=True)
                st.text_area("Предложенная нормализация", normalized, disabled=True)
                st.code(
                    "\n".join(
                        difflib.unified_diff(
                            source.splitlines(),
                            normalized.splitlines(),
                            fromfile="OCR",
                            tofile="Нормализация",
                            lineterm="",
                        )
                    ),
                    language="diff",
                )
                if st.button("Применить нормализацию и обезличить заново"):
                    try:
                        updated = request_anonymization(
                            ("normalized.txt", normalized.encode())
                        )
                        updated["warnings"] = list(
                            dict.fromkeys(data["warnings"] + updated["warnings"])
                        )
                        st.session_state.ocr_original = source
                        st.session_state.result = updated
                        st.session_state.edited = updated["anonymized_text"]
                        invalidate_review()
                        st.session_state.pop("normalization", None)
                        st.rerun()
                    except (httpx.HTTPError, ValueError) as exc:
                        st.error(str(exc))
        st.subheader("Проверка результата")
        st.warning(
            "Проверь, что не осталось персональных данных и сохранился нужный текст."
        )
        if "vlm_verify_transcription" in data["warnings"]:
            st.warning(
                "VLM распознала текст. Данные в нём ищут правила и выбранный детектор. Сверь со сканом ФИО, номера, дозы и даты."
            )
        elif "ocr_may_miss_text" in data["warnings"]:
            st.info("Использован OCR. Сверь распознанный текст со сканом.")
        if "docx_unsupported_content" in data["warnings"]:
            st.warning(
                "В DOCX есть элементы, пропущенные при извлечении. Сверь текст с документом."
            )
        st.caption(
            f"Найдено фрагментов: {len(data['entities'])} · "
            f"Детектор: {data['model_version']} · Запрос: {data['request_id']}"
        )
        if "ocr_original" in st.session_state:
            with st.expander("Сверить текст до нормализации"):
                st.text_area(
                    "Исходный OCR до нормализации",
                    st.session_state.ocr_original,
                    disabled=True,
                )
        original, edited = st.columns(2)
        with original:
            st.text_area(
                "Извлечённый текст", data["extracted_text"], disabled=True, height=300
            )
        with edited:
            if "pending_edit" in st.session_state:
                st.session_state.edited = st.session_state.pop("pending_edit")
            text = st.text_area(
                "Результат для правки",
                key="edited",
                height=300,
                on_change=invalidate_review,
            )
        if llm and len(text) > limit:
            st.caption(
                f"Проверка с LLM доступна до {limit} символов. Текст сохранён целиком."
            )
        elif llm and st.button(
            "Проверить остаточные данные с LLM", disabled=not text.strip()
        ):
            invalidate_review()
            with st.spinner("Проверяю текст…"):
                try:
                    result = httpx.post(
                        f"{API_URL}/api/v1/review",
                        json={"text": text},
                        trust_env=False,
                        headers={"X-Request-ID": uuid4().hex},
                        timeout=110,
                    )
                    if result.is_error:
                        error = result.json()
                        raise ValueError(
                            "LLM-проверка не завершена. Код "
                            + error.get("code", "unknown")
                            + ". Запрос "
                            + error.get("request_id", "unknown")
                            + "."
                        )
                    st.session_state.llm_review = (text, result.json())
                except httpx.HTTPError:
                    st.error("Нет ответа от API LLM-проверки. Повтори запрос.")
                except ValueError as exc:
                    st.error(str(exc))
        saved_review = st.session_state.get("llm_review")
        if llm and saved_review and saved_review[0] == text:
            review_data = saved_review[1]
            st.caption("Предложения LLM для ручной проверки")
            for finding in review_data["findings"]:
                st.write(finding["type"], text[finding["start"] : finding["end"]])
            if review_data["findings"] and st.button("Скрыть предложенные фрагменты"):
                revised = text
                for finding in sorted(
                    review_data["findings"],
                    key=lambda item: item["start"],
                    reverse=True,
                ):
                    revised = (
                        revised[: finding["start"]]
                        + "["
                        + finding["type"]
                        + "]"
                        + revised[finding["end"] :]
                    )
                st.session_state.pending_edit = revised
                st.session_state.pop("llm_review", None)
                st.session_state.pop("confirmed", None)
                st.rerun()
            if not review_data["findings"]:
                st.info(
                    "LLM не нашла подозрительных фрагментов. Проверь результат вручную."
                )
            for accepted, label in (
                (True, "Предложения полезны"),
                (False, "Предложения ошибочны"),
            ):
                if st.button(label):
                    try:
                        httpx.post(
                            f"{API_URL}/api/v1/review/feedback",
                            trust_env=False,
                            json={
                                "run_id": review_data["run_id"],
                                "accepted": accepted,
                            },
                            timeout=5,
                        ).raise_for_status()
                        st.success("Оценка сохранена.")
                    except httpx.HTTPError:
                        st.error("Оценку сохранить не удалось.")
        reviewed = st.checkbox("Я проверил результат", key="confirmed")
        st.download_button(
            "Скачать TXT",
            text.encode(),
            "anonymized.txt",
            "text/plain",
            disabled=not reviewed or not text.strip(),
        )


if __name__ == "__main__":
    main()
