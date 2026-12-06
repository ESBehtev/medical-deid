"""Propagate validated request identifiers without logging document content."""

import json
import logging
import re
import time
from uuid import uuid4

from starlette.responses import JSONResponse

LOGGER = logging.getLogger("uvicorn.error")


class Correlation:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = (
            dict(scope.get("headers", []))
            .get(b"x-request-id", b"")
            .decode("ascii", errors="ignore")
        )
        request_id = (
            incoming if re.fullmatch(r"[a-f0-9]{32}", incoming) else uuid4().hex
        )
        scope.setdefault("state", {})["request_id"] = request_id
        tracked = scope["path"] in {
            "/api/v1/anonymize",
            "/api/v1/review",
            "/api/v1/normalize",
            "/api/v1/review/feedback",
        }
        started, status, response_started = time.monotonic(), 500, False
        if tracked:
            LOGGER.info(
                json.dumps(
                    {
                        "component": "api",
                        "event": "request_started",
                        "request_id": request_id,
                    }
                )
            )

        async def correlated_send(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status, response_started = message["status"], True
                message["headers"] = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() != b"x-request-id"
                ] + [(b"x-request-id", request_id.encode())]
                if tracked:
                    message["headers"] = [
                        (key, value)
                        for key, value in message["headers"]
                        if key.lower() != b"cache-control"
                    ] + [(b"cache-control", b"no-store")]
            await send(message)

        try:
            await self.app(scope, receive, correlated_send)
        except Exception:
            if response_started:
                raise
            response = JSONResponse(
                {"request_id": request_id, "code": "internal_error"},
                status_code=500,
                headers={"Cache-Control": "no-store"},
            )
            await response(scope, receive, correlated_send)
        finally:
            if tracked:
                LOGGER.info(
                    json.dumps(
                        {
                            "component": "api",
                            "event": "request_finished",
                            "request_id": request_id,
                            "status": status,
                            "processing_ms": round((time.monotonic() - started) * 1000),
                        }
                    )
                )
