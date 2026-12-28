.PHONY: setup setup-test test evaluate lint coverage check hooks

PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
TEST_EXTRAS = --extra api --extra ui --extra ner --extra ocr
UV ?= $(if $(wildcard artifacts/tooling/uv),./artifacts/tooling/uv,uv)
export MLFLOW_DISABLE_TELEMETRY = true
export UV_CACHE_DIR ?= $(CURDIR)/artifacts/tooling/cache

setup:
	$(UV) sync --locked $(TEST_EXTRAS) --extra neural-ocr

setup-test:
	$(UV) sync --locked $(TEST_EXTRAS)

test:
	$(PYTHON) -m unittest discover -s tests -v

evaluate:
	$(PYTHON) -m modeling.evaluate

.PHONY: evaluate-control
evaluate-control:
	$(PYTHON) -m modeling.control_forms $(if $(DEID_MODEL),--model "$(DEID_MODEL)")

lint:
	$(UV) run --locked --inexact ruff check backend frontend infra modeling tests
	$(UV) run --locked --inexact ruff format --check backend frontend infra modeling tests

coverage:
	$(UV) run --locked --inexact $(TEST_EXTRAS) coverage run -m unittest discover -s tests -v
	$(UV) run --locked --inexact coverage report
	$(UV) run --locked --inexact coverage xml

check: lint coverage evaluate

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

KUBECONFIG_LOCAL = artifacts/tooling/kubeconfig
.PHONY: k8s-build k8s-up k8s-status k8s-ui k8s-down
k8s-build:
	sh infra/k8s/build.sh
k8s-up:
	kubectl --kubeconfig $(KUBECONFIG_LOCAL) apply -f infra/k8s/app.yaml
	kubectl --kubeconfig $(KUBECONFIG_LOCAL) -n medical-deid rollout status deployment/api --timeout=180s
	kubectl --kubeconfig $(KUBECONFIG_LOCAL) -n medical-deid rollout status deployment/frontend --timeout=180s
k8s-status:
	kubectl --kubeconfig $(KUBECONFIG_LOCAL) -n medical-deid get pods,services
k8s-ui:
	kubectl --kubeconfig $(KUBECONFIG_LOCAL) -n medical-deid port-forward service/frontend 8502:8501 --address 127.0.0.1
k8s-down:
	kubectl --kubeconfig $(KUBECONFIG_LOCAL) delete namespace medical-deid

.PHONY: delivery-init deploy rollback
delivery-init:
	./artifacts/tooling/terraform -chdir=infra/terraform init
	.venv/bin/python -m infra.delivery adopt
deploy:
	.venv/bin/python -m infra.delivery deploy
rollback:
	.venv/bin/python -m infra.delivery rollback

.PHONY: grafana-ui prometheus-ui
grafana-ui:
	kubectl --kubeconfig $(KUBECONFIG_LOCAL) -n medical-deid port-forward service/grafana 3000:3000 --address 127.0.0.1
prometheus-ui:
	kubectl --kubeconfig $(KUBECONFIG_LOCAL) -n medical-deid port-forward service/prometheus 9090:9090 --address 127.0.0.1

.PHONY: llm-evaluate llm-ui
LLM_REPORT ?= artifacts/llm/evaluation.json
llm-evaluate:
	$(PYTHON) -m modeling.llm_evaluate --strict --output "$(LLM_REPORT)"
llm-ui:
	kubectl --kubeconfig $(KUBECONFIG_LOCAL) -n medical-deid port-forward service/llmflow 5002:5000 --address 127.0.0.1

.PHONY: secrets
secrets:
	.venv/bin/python -m infra.audit_secrets

.PHONY: compare-final
COMPARISON_OUTPUT ?= artifacts/comparison/final
compare-final:
	.venv/bin/python -m modeling.final_compare --output $(COMPARISON_OUTPUT)

.PHONY: diagrams
diagrams:
	$(PYTHON) -m infra.sync_diagrams

.PHONY: vllm-setup vllm-serve
vllm-setup:
	sh infra/setup_vllm_metal.sh
	sh infra/download_vlm.sh

vllm-serve:
	sh infra/serve_vllm_metal.sh

.PHONY: up down status logs
up down status logs:
	python3 -u infra/full_stack.py $@
