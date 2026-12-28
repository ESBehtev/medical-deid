# Реестр технологий

Для базовой демонстрации достаточно Docker Compose. Интерфейс работает в Streamlit, запрос обрабатывает FastAPI, сканы читает Tesseract, а персональные данные находят правила B0 с контекстом. На Apple Silicon команда `make up` добавляет H1, PP-OCR, Qwen и GLM-OCR, поднимает MLflow, Prometheus и Grafana. Для запуска kind используется отдельный сценарий. [Запуск проекта](../README.md) · [Схемы](diagrams/README.md) · [Эксперименты](ML_Design_Doc.md#ocr-regression)

Версии библиотек приложения указаны по [uv.lock](../uv.lock). Для локального сервера есть отдельный [список зависимостей macOS](../infra/vllm-metal-requirements.txt). Состав окружений задаёт [pyproject.toml](../pyproject.toml). Версии внешних программ относятся к проверенной конфигурации.

## Загрузка документа и выдача текста

| Технология | Где используется | Задача и причина выбора |
|---|---|---|
| Python 3.12 и uv 0.13.13 | [Makefile](../Makefile), [образ API](../backend/Dockerfile), [образ UI](../frontend/Dockerfile) | Один файл зависимостей для двух контейнеров, обучения и тестов. При установке выбираются нужные группы пакетов |
| Streamlit 1.67.0 | [frontend/app.py](../frontend/app.py) | Загрузка документа, просмотр оригинала и правка результата. После правки пользователь подтверждает текст заново |
| JavaScript и Streamlit Components v2 | [clipboard.js](../frontend/clipboard.js) | Принимают текст или изображение по событию вставки в браузере |
| HTTPX 0.29.0 | [клиент UI](../frontend/app.py), [smoke](../infra/smoke.py) | Отправка файлов по HTTP с ограничением времени ожидания. Клиент UI передаёт идентификатор запроса |
| FastAPI 0.165.2, Starlette 1.10.0, Uvicorn 0.55.0 | [backend/app.py](../backend/app.py) | HTTP-маршруты, ограничение размера запроса, обработка ошибок, готовность сервиса и OpenAPI |
| Pydantic 2.14.4 и python-multipart 0.0.34 | [контракт API](../backend/app.py), [проверка LLM](../backend/review.py) | Разбор загрузки файла и проверка структуры ответов, включая предложенные моделью фрагменты |
| zipfile и XML из стандартной библиотеки | [docx_text.py](../backend/docx_text.py) | Извлечение текста DOCX с ограничением распаковки и предупреждениями о пропущенных элементах |
| pypdfium2 5.15.2 и Pillow 12.2.0 | [extract.py](../backend/extract.py) | Чтение текстового слоя PDF, рендер страниц со сканами, проверка размера и ориентации растра |

## Обезличивание и OCR

| Технология | Где используется | Задача и причина выбора |
|---|---|---|
| Регулярные выражения и интервалы | [baseline.py](../modeling/baseline.py), [clinical_rules.py](../modeling/clinical_rules.py) | B0 работает без весов. Общие контекстные правила учитывают подписи полей, затем пересекающиеся отрезки объединяются до замены |
| spaCy 3.8.14 и ru_core_news_sm 3.8.0 | [ner.py](../modeling/ner.py), [train.py](../modeling/train.py) | Распознавание ФИО на CPU. B1 использует исходную модель, H1 дообучена на подготовленных примерах |
| Tesseract 5.3.0 в Docker и 5.5.3 на Mac | [extract.py](../backend/extract.py) | Основной движок. Режим PSM 3, языки `rus+eng` в Compose и Kubernetes. Английский помогает распознавать адреса почты |
| RapidOCR 3.10.0 и ONNX Runtime 1.32.0 | [rapid_ocr.py](../backend/rapid_ocr.py) | Альтернативный движок для сравнения на дефектах печати. Отдельный процесс обрабатывает страницу на CPU |
| PP-OCRv6 Tiny, кириллические веса `97605e1` | [настройка](../compose.ocr.yaml), [версия весов](../versions/ppocr-cyrillic.dvc) | Распознавание строк после выделения областей текста. [Описание моделей и ограничения](ocr-models.md) |
| MLX-VLM и GLM-OCR-4bit | [Сервер OCR](../infra/glm_server.py), [общий запуск](../infra/full_stack.py) | Четвёртый вариант чтения сканов на Mac. Сервер получает только изображения и не участвует в текстовом review |
| vLLM Metal и Qwen3.5-4B MLX 4-bit | [compose.llm.yaml](../compose.llm.yaml), [prompts](../backend/prompts), [review.py](../backend/review.py) | [VLM](../backend/vision.py) расшифровывает изображение. Текстовые запросы предлагают исправления и находят остаточные идентификаторы. [Сервер](../infra/serve_vllm_metal.sh) работает на Mac вне Docker |

## Данные, обучение и эксперименты

| Инструмент | Где используется | Что позволяет проверить |
|---|---|---|
| csv и hashlib | [external_ocr.py](../modeling/external_ocr.py), [сравнение](ocr-benchmark.md) | Чтение рукописных эталонов и сверка контрольной суммы выборки перед сравнением трёх движков |
| PyArrow 21.0.0 и Parquet | [meddies.py](../modeling/meddies.py), [ocr_benchmark.py](../modeling/ocr_benchmark.py) | Чтение Meddies для обучения и ru-ocr-benchmark-hard для оценки OCR. Это разные задачи |
| TOML, tomllib и JSON | [h1.toml](../configs/experiments/h1.toml), [experiment.py](../modeling/experiment.py) | Конфигурация обучения, разбиение, seed, версия кода и состояние прогона |
| MLflow 3.18.0 и SQLite | [tracking.py](../modeling/tracking.py), [review.py](../backend/review.py) | Параметры обучения, метрики, версии подсказок и телеметрия LLM. Текст документов исключён из телеметрии |
| DVC 3.67.1 и SHA-256 | [versions](../versions), [release.py](../modeling/release.py) | Указатели на локальные артефакты и проверка комплекта файлов H1 при загрузке. Для восстановления нужен доступ к хранилищу |
| RapidFuzz 3.14.3 и difflib | [clinical_test.py](../modeling/clinical_test.py), [final_compare.py](../modeling/final_compare.py) | Расстояние Левенштейна для CER и выравнивание символов для раздельного учёта потерь OCR и ошибок детектора |
| Генераторы вымышленных бланков | [исходные формы](../modeling/clinical_test.py), [контрольные формы](../modeling/control_forms.py) | Дают текст с точными границами полей. Отдельный набор помогает заметить зависимость от шаблона |

## Запуск и наблюдение

| Инструмент | Где используется | Задача и границы |
|---|---|---|
| Docker Desktop, BuildKit и Compose | [compose.yaml](../compose.yaml), [.dockerignore](../.dockerignore) | Два контейнера на базе Python 3.12 slim. На компьютере открыт только порт UI на 127.0.0.1. Дополнительные режимы задаются файлами Compose |
| kind и kubectl | [kind.yaml](../infra/k8s/kind.yaml), [build.sh](../infra/k8s/build.sh) | Локальный Kubernetes v1.37.0 в Docker. Образы передаются в кластер без внешнего реестра |
| Deployment, Service, ConfigMap, Secret и PVC | [app.yaml](../infra/k8s/app.yaml), [описание Secret](../infra/k8s/secret.yaml) | Готовность и доступность сервисов. UI получает адрес API. Только API подключает необязательный Secret. Том трассировок создаётся до запуска API |
| Terraform и провайдер Kubernetes | [main.tf](../infra/terraform/main.tf), [delivery.py](../infra/delivery.py) | Возврат к сохранённым образам и конфигурации приложения. Изменение ConfigMap обновляет шаблон Pod при применении Terraform |
| prometheus-client 0.26.0, Prometheus 3.5.0, Grafana 12.1.0 | [metrics.py](../backend/metrics.py), [мониторинг](../infra/monitoring/app.yaml) | Длительность и статусы HTTP-запросов, частота OCR, графики и оповещения. Полноту скрытия можно посчитать только на размеченных данных |
| logging, JSON, X-Request-ID | [correlation.py](../backend/correlation.py), [frontend](../frontend/app.py) | Поиск событий одного запроса в двух сервисах без записи содержимого файла |

## Проверки

| Инструмент | Где используется | Как запустить |
|---|---|---|
| GNU Make и POSIX sh | [Makefile](../Makefile), [сборка для kind](../infra/k8s/build.sh) | `make setup-test` для окружения проверок, `make setup` для разработки с дополнительным OCR |
| Ruff 0.11.13 и pre-commit 4.2.0 | [.pre-commit-config.yaml](../.pre-commit-config.yaml) | `make lint` проверяет код и формат. `make hooks` устанавливает локальные проверки перед коммитом и отправкой |
| unittest и coverage 7.8.2 | [компоненты](../tests/components), [отчёт](../tests/COVERAGE_REPORT.md) | `make test` выполняет тесты. `make coverage` учитывает строки и ветви, порог 60% |
| Git и GitHub Actions | [quality.yaml](../.github/workflows/quality.yaml) | На PR и push в main предусмотрены `make setup-test` и `make check`. Результат удалённого запуска проверяют в Actions |
| Gitleaks | [audit_secrets.py](../infra/audit_secrets.py) | `make secrets` проверяет историю и отслеживаемые файлы локально |
| Проверки работающего API | [benchmark.py](../infra/benchmark.py), [api_quality.py](../infra/api_quality.py) | Первый скрипт измеряет скорость и ошибки, второй сравнивает результат с разметкой. [Команды запуска](RUNBOOK.md#api-quality) |
