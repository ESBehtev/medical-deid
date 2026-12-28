"""Bounded, content-free operational metrics for the API."""

import time

from prometheus_client import Counter, Histogram

REQUESTS = Counter("deid_http_requests_total", "HTTP requests", ["route", "status"])
LATENCY = Histogram(
    "deid_http_duration_seconds",
    "HTTP request duration",
    ["route", "mode"],
    buckets=(0.01, 0.05, 0.1, 0.5, 1, 2, 3, 5, 10, 30, 60, 90, 120, 150, 180),
)
ENTITIES = Counter("deid_entities_total", "Detected entities", ["type"])
CHARACTERS = Histogram(
    "deid_input_characters",
    "Extracted text length",
    buckets=(100, 500, 1000, 5000, 10000, 20000),
)
OCR = Counter(
    "deid_ocr_documents_total", "Successfully processed OCR documents", ["engine"]
)


class Metrics:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] == "/metrics":
            await self.app(scope, receive, send)
            return
        route = (
            scope["path"]
            if scope["path"]
            in {
                "/healthz",
                "/readyz",
                "/api/v1/anonymize",
                "/api/v1/review",
                "/api/v1/normalize",
                "/api/v1/review/feedback",
            }
            else "other"
        )
        started, status = time.monotonic(), 500

        async def measured_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, measured_send)
        finally:
            REQUESTS.labels(route, str(status)).inc()
            mode = scope.get("state", {}).get("mode")
            if mode not in {"text", "tesseract", "ppocr", "vlm", "glm"}:
                mode = "other"
            LATENCY.labels(route, mode).observe(time.monotonic() - started)
