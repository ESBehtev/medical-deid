FROM python:3.12-slim-bookworm AS dependencies
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
WORKDIR /app
COPY pyproject.toml uv.lock ./
ARG DEID_WITH_NER=0
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    if [ "$DEID_WITH_NER" = "1" ]; then \
        uv sync --frozen --no-dev --no-install-project --extra api --extra neural-ocr --extra ner --no-install-package ru-core-news-sm; \
    else \
        uv sync --frozen --no-dev --no-install-project --extra api --extra neural-ocr; \
    fi

FROM python:3.12-slim-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-rus \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --no-create-home app
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MLFLOW_DISABLE_TELEMETRY=true
COPY --from=dependencies /app/.venv /app/.venv
COPY backend/*.py ./backend/
COPY backend/prompts ./backend/prompts/
COPY modeling/baseline.py modeling/clinical_rules.py modeling/ner.py modeling/release.py ./modeling/
RUN mkdir -p /llm/artifacts && chown -R app /llm
USER app
EXPOSE 8000
CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000"]
