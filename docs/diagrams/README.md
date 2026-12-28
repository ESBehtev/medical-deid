# Диаграммы системы

Восемь диаграмм в mermaid. Каждая представлена двумя файлами: редактируемый исходник `.mmd` и готовый к вставке markdown-блок `.md` с тем же содержимым. Карта модулей и точек входа — в [CODE_MAP.md](CODE_MAP.md).

| № | Диаграмма | Исходник | О чём |
|---|---|---|---|
| D1 | Контекст системы | [01-context.mmd](01-context.mmd) · [01-context.md](01-context.md) | Пользователи, компоненты и внешние системы одной локальной установки |
| D2 | Компоненты и поток данных | [02-components.mmd](02-components.mmd) · [02-components.md](02-components.md) | Путь данных от файла до TXT-результата и место LLM-контура |
| D3 | Последовательность запроса | [03-request-sequence.mmd](03-request-sequence.mmd) · [03-request-sequence.md](03-request-sequence.md) | Обработка одного `/api/v1/anonymize`, ветвление OCR, ошибки, шаги подтверждения |
| D4 | ML-конвейер | [04-ml-pipeline.mmd](04-ml-pipeline.mmd) · [04-ml-pipeline.md](04-ml-pipeline.md) | Подготовка корпуса, обучение H1, оценка, трекинг, выпуск и поставка модели |
| D5 | Происхождение модели | [05-model-provenance.mmd](05-model-provenance.mmd) · [05-model-provenance.md](05-model-provenance.md) | Связка ревизия данных - суммы - конфигурация - commit - метрики - релиз - версия в API |
| D6 | Kubernetes и мониторинг | [06-kubernetes.mmd](06-kubernetes.mmd) · [06-kubernetes.md](06-kubernetes.md) | Кластер kind, приложения, Prometheus, Grafana, MLflow и цепочка доставки с откатом |
| D7 | LLM-контур | [07-llm-loop.mmd](07-llm-loop.mmd) · [07-llm-loop.md](07-llm-loop.md) | Нормализация OCR и review: проверки, защитные фильтры, телеметрия, обратная связь |
| D8 | Дерево метрик | [08-metrics-tree.mmd](08-metrics-tree.mmd) · [08-metrics-tree.md](08-metrics-tree.md) | Иерархия бизнес-, продуктовых, системных и ML-метрик с целями раздела 1.7 |

## Как запустить показанную систему

В корне проекта на Mac с Apple Silicon выполните `make up`. [Инструкция и требования](../../README.md#полный-запуск-на-mac-с-apple-silicon) описывают восстановление H1 и запуск из чистого клона. Остановка через `make down` сохраняет тома и веса.

- D1–D3 описывают путь документа. В полном Compose API и Streamlit работают в контейнерах. На Mac запущены Qwen3.5 через vLLM Metal и отдельная GLM-OCR через MLX-VLM. Пользователь выбирает один OCR на документ.
- D6 показывает отдельное развёртывание в Kubernetes. Для локального запуска через Compose кластер не нужен. В [полном профиле](../../compose.full.yaml) также поднимаются MLflow, Prometheus и Grafana.
- D7 относится к Qwen. GLM-OCR только читает сканы. D8 помогает отличить [качество OCR](../ocr-benchmark.md) от полноты скрытия полей.

## Обновление

Отредактируйте исходник `.mmd` и выполните `make diagrams`. Команда обновляет страницы диаграмм и рисунки D1, D2, D3 и D6 в проектном документе. При `make test` проверяются соответствие исходникам и ссылки в документации. GitHub отображает диаграммы в Markdown.
