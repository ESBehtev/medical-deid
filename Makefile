.PHONY: setup test evaluate lint coverage check hooks

PYTHON ?= python3
UV ?= $(if $(wildcard artifacts/tooling/uv),./artifacts/tooling/uv,uv)
export UV_CACHE_DIR ?= $(CURDIR)/artifacts/tooling/cache

setup:
	$(UV) sync --locked --extra ocr --extra ner --extra api --extra ui

test:
	$(PYTHON) -m unittest discover -s tests -v

evaluate:
	$(PYTHON) -m modeling.evaluate

lint:
	$(UV) run --locked --inexact ruff check backend frontend infra modeling tests
	$(UV) run --locked --inexact ruff format --check backend frontend infra modeling tests

coverage:
	$(UV) run --locked --inexact --extra api --extra ui coverage run -m unittest discover -s tests -v
	$(UV) run --locked --inexact coverage report
	$(UV) run --locked --inexact coverage xml

check: lint coverage

hooks:
	$(UV) run --locked --inexact pre-commit install --hook-type pre-commit --hook-type pre-push

.PHONY: experiment
EXPERIMENT_FLAGS ?= --track
EXPERIMENT_CONFIG ?= configs/experiments/h1.toml
EXPERIMENT_OUTPUT ?= artifacts/experiments/h1-seed42
experiment:
	$(PYTHON) -m modeling.experiment --config $(EXPERIMENT_CONFIG) --output $(EXPERIMENT_OUTPUT) $(EXPERIMENT_FLAGS)

.PHONY: artifacts-pull artifacts-status
artifacts-pull:
	$(UV) run --locked --inexact dvc pull
artifacts-status:
	$(UV) run --locked --inexact dvc status

.PHONY: mlflow-ui
mlflow-ui:
	$(UV) run --locked --inexact mlflow server --backend-store-uri sqlite:///artifacts/mlflow/tracking.db --host 127.0.0.1 --port 5001

.PHONY: release
release:
	$(PYTHON) -m modeling.release --experiment $(EXPERIMENT_OUTPUT) --version $(RELEASE_VERSION)
