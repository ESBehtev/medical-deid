# D6. Развёртывание Kubernetes с мониторингом

PVC llm-traces создаётся вместе с API. MLflow, Prometheus и Grafana подключаются при развёртывании мониторинга. Модель работает на Mac вне кластера.

```mermaid
flowchart TB
    dev["Разработчик"] --> build["Docker build и kind load"]
    build -->|"make up"| apply["kubectl apply · Kustomize"]
    apply --> cluster
    build -->|"отдельная доставка"| tf["Terraform · образы и манифесты"]
    tf <--> store["История версий для отката"]
    user2(["Пользователь"]) -->|"port-forward 8501"| svcfe
    subgraph cluster["kind · namespace medical-deid"]
        svcfe["Service frontend"] --> fepod["Streamlit"]
        fepod -->|"HTTP"| svcapi["Service api · 8000"]
        svcapi --> apipod["FastAPI"]
        cm["ConfigMap"] --> fepod
        cm --> apipod
        secret["Необязательный Secret"] -.-> apipod
        apipod -->|"Запись телеметрии"| pvc[("PVC llm-traces")]
        llmflow["MLflow"] -->|"Чтение SQLite"| pvc
        graf["Grafana"] -->|"Запросы"| prom["Prometheus"]
        prom -->|"GET /metrics"| svcapi
        prom --> rules["Оповещения"]
    end
    tf --> cluster
    apipod -.->|"VLM и проверка текста"| host["vLLM Metal на Mac"]
```

Редактируемый исходник: [06-kubernetes.mmd](06-kubernetes.mmd). Сверка узлов с кодом: [CODE_MAP.md](CODE_MAP.md).
