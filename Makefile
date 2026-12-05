.PHONY: setup test evaluate lint coverage check hooks

PYTHON ?= python3
UV ?= $(if $(wildcard artifacts/tooling/uv),./artifacts/tooling/uv,uv)
export UV_CACHE_DIR ?= $(CURDIR)/artifacts/tooling/cache

setup:
	$(UV) sync --locked --extra ocr --extra ner --extra api

test:
	$(PYTHON) -m unittest discover -s tests -v

evaluate:
	$(PYTHON) -m modeling.evaluate

lint:
	$(UV) run --locked --inexact ruff check backend modeling tests
	$(UV) run --locked --inexact ruff format --check backend modeling tests

coverage:
	$(UV) run --locked --inexact --extra api coverage run -m unittest discover -s tests -v
	$(UV) run --locked --inexact coverage report
	$(UV) run --locked --inexact coverage xml

check: lint coverage

hooks:
	$(UV) run --locked --inexact pre-commit install --hook-type pre-commit --hook-type pre-push
