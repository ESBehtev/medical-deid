import json
import logging
import os
import shutil
import subprocess
import time
from contextlib import asynccontextmanager
from importlib.util import find_spec
from pathlib import Path
from threading import Lock
from typing import Annotated
from uuid import uuid4

from fastapi import FastAPI, File, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from backend.metrics import CHARACTERS, ENTITIES, OCR, Metrics
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.correlation import Correlation
from backend.inference import model_available, model_name, vision_enabled
from backend.review import (
    LLM_MAX_CHARS,
    NormalizationRejected,
    ReviewInput,
    feedback,
    review,
)
from backend.extract import ExtractionError, extract, tesseract_languages
from modeling.baseline import detect, redact
from modeling.clinical_rules import detect_clinical

MAX_FILE = 10 * 1024 * 1024
MAX_REQUEST = MAX_FILE + 64 * 1024
FORMATS = {".txt", ".docx", ".pdf", ".png", ".jpg", ".jpeg"}
PIPELINE = "0.1.0"
LOGGER = logging.getLogger("uvicorn.error")


class Span(BaseModel):
    start: int
    end: int
    type: str


class Result(BaseModel):
    request_id: str
    status: str
    extracted_text: str
    anonymized_text: str
    entities: list[Span]
    warnings: list[str]
    model_version: str
    pipeline_version: str
    processing_ms: int


class BodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] not in {
            "/api/v1/anonymize",
            "/api/v1/review",
            "/api/v1/normalize",
            "/api/v1/review/feedback",
        }:
            await self.app(scope, receive, send)
            return
        read = 0

        async def limited_receive():
            nonlocal read
            message = await receive()
            read += len(message.get("body", b""))
            if read > MAX_REQUEST:
                # HTTPException passes through Starlette's multipart parser.
                raise StarletteHTTPException(413)
            return message

        await self.app(scope, limited_receive, send)


def failure(request, status, code):
    request_id = getattr(request.state, "request_id", None) or uuid4().hex
    LOGGER.info(
        json.dumps(
            {
                "component": "api",
                "event": "request_failed",
                "request_id": request_id,
                "status": status,
                "code": code,
            }
        )
    )
    return JSONResponse(
        {"request_id": request_id, "code": code},
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


def has_russian_ocr(tessdata):
    if not shutil.which("tesseract"):
        return False
    command = ["tesseract", "--list-langs"]
    if tessdata:
        command.extend(["--tessdata-dir", tessdata])
    try:
        result = subprocess.check_output(
            command, text=True, timeout=5, stderr=subprocess.DEVNULL
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return set(tesseract_languages().split("+")).issubset(result.splitlines())


@asynccontextmanager
async def lifespan(app):
    if os.getenv("DEID_LLM_URL"):
        import mlflow

        mlflow.set_tracking_uri(
            os.getenv("MLFLOW_TRACKING_URI", "sqlite:////tmp/deid-llm.db")
        )
    path = os.getenv("DEID_MODEL", "")
    app.state.tessdata = os.getenv("DEID_TESSDATA")
    app.state.ocr_ready = has_russian_ocr(app.state.tessdata)
    app.state.detector, app.state.version = detect, "B0"
    app.state.detector_lock = Lock()
    expected = os.getenv("DEID_RELEASE")
    required = os.getenv("DEID_REQUIRE_RELEASE") == "1" or bool(expected)
    if required and not path:
        raise ValueError("Missing DEID_MODEL for required release")
    if path:
        from modeling.ner import load_detector

        app.state.detector, meta = load_detector(
            path, require_release=required, expected_version=expected
        )
        app.state.version = f"{Path(path).name}:{meta['version']}"
    yield


app = FastAPI(title="Medical De-identification", version=PIPELINE, lifespan=lifespan)
app.add_middleware(BodyLimit)
app.add_middleware(Metrics)
app.add_middleware(Correlation)


@app.exception_handler(RequestValidationError)
async def validation_error(request, _):
    return failure(request, 422, "invalid_request")


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    codes = {
        400: "invalid_multipart",
        413: "upload_too_large",
        404: "not_found",
        405: "method_not_allowed",
    }
    return failure(request, exc.status_code, codes.get(exc.status_code, "http_error"))


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})


@app.get("/healthz")
def health():
    return {"status": "ok"}


@app.get("/readyz")
def ready(response: Response, probe_inference: bool = False):
    if not app.state.ocr_ready:
        response.status_code = 503
    return {
        "status": "ready" if app.state.ocr_ready else "degraded",
        "model": app.state.version,
        "ocr": app.state.ocr_ready,
        "tesseract_languages": tesseract_languages(),
        "ppocr_configured": Path(os.getenv("DEID_PPOCR_MODEL", "")).is_file()
        and find_spec("rapidocr") is not None
        and find_spec("onnxruntime") is not None,
        **(
            {"inference_available": model_available()}
            if probe_inference and os.getenv("DEID_LLM_URL")
            else {}
        ),
        "llm_configured": bool(os.getenv("DEID_LLM_URL")),
        "llm_max_chars": LLM_MAX_CHARS,
        "vlm_configured": vision_enabled(),
        "inference_model": model_name() if os.getenv("DEID_LLM_URL") else None,
    }


@app.post("/api/v1/anonymize", response_model=Result)
def anonymize(
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File()],
    ocr_engine: str = "tesseract",
):
    started = time.monotonic()
    kind = Path(file.filename or "").suffix.lower()
    if kind not in FORMATS:
        return failure(request, 415, "unsupported_format")
    if ocr_engine not in {"tesseract", "ppocr", "vlm"}:
        return failure(request, 422, "invalid_ocr_engine")
    request.state.mode = "text" if kind in {".txt", ".docx"} else ocr_engine
    payload = file.file.read(MAX_FILE + 1)
    if len(payload) > MAX_FILE:
        return failure(request, 413, "upload_too_large")
    try:
        text, extraction_warnings = extract(
            payload,
            kind,
            app.state.tessdata,
            timeout=120 if ocr_engine == "vlm" else 30,
            ocr_engine=ocr_engine,
        )
        with app.state.detector_lock:
            entities = detect_clinical(text, app.state.detector)
    except ExtractionError as exc:
        return failure(request, exc.status, exc.code)
    warnings = ["manual_review_required", *extraction_warnings]
    used_ocr = "ocr_may_miss_text" in extraction_warnings
    request.state.mode = ocr_engine if used_ocr else "text"
    CHARACTERS.observe(len(text))
    for entity in entities:
        ENTITIES.labels(entity.type).inc()
    if used_ocr:
        OCR.labels(ocr_engine).inc()
    duration = round((time.monotonic() - started) * 1000)
    LOGGER.info(
        json.dumps(
            {
                "component": "api",
                "event": "inference_completed",
                "request_id": request.state.request_id,
                "format": kind,
                "size": len(payload),
                "ocr": used_ocr,
                "processing_ms": duration,
                "entities": len(entities),
                "status": 200,
                "pipeline": PIPELINE,
            }
        )
    )
    response.headers["Cache-Control"] = "no-store"
    return Result(
        request_id=request.state.request_id,
        status="ok",
        extracted_text=text,
        anonymized_text=redact(text, entities),
        entities=[Span(start=s.start, end=s.end, type=s.type) for s in entities],
        warnings=warnings,
        model_version=app.state.version,
        pipeline_version=PIPELINE,
        processing_ms=duration,
    )


class FeedbackInput(BaseModel):
    run_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    accepted: bool


@app.post("/api/v1/review")
def review_result(body: ReviewInput, request: Request):
    try:
        return review(body.text, request.state.request_id)
    except ValueError as exc:
        code = str(exc)
        return failure(
            request,
            503,
            code if code in {"review_unavailable", "review_busy"} else "review_failed",
        )


@app.post("/api/v1/review/feedback")
def review_feedback(body: FeedbackInput, request: Request):
    try:
        feedback(body.run_id, body.accepted)
    except Exception:
        return failure(request, 422, "invalid_review")
    return {"status": "recorded", "request_id": request.state.request_id}


@app.post("/api/v1/normalize")
def normalize_result(body: ReviewInput, request: Request):
    try:
        return review(body.text, request.state.request_id, task="normalize")
    except NormalizationRejected:
        return failure(request, 422, "normalization_rejected")
    except ValueError as exc:
        code = str(exc)
        status = {
            "review_busy": 429,
            "review_timeout": 504,
            "review_truncated": 422,
            "review_unavailable": 503,
        }
        return failure(
            request,
            status.get(code, 503),
            code if code in status else "normalization_failed",
        )
