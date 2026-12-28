# Чек-лист для преподавателя

Тема 9 — система автоматического обезличивания медицинских данных. Индивидуальный проект [ESBehtev/medical-deid](https://github.com/ESBehtev/medical-deid). Сверка на 27.12.2026.

Для команды из одного человека требуется 50% пунктов, по условию автора. В исходнике 74 подпункта, порог — 37. Консервативная самооценка — **69 выполнено (93,2%), 5 частично**. Частичные пункты в процент не включены. Окончательный зачёт определяет преподаватель. Формулировки всех требований ниже сохранены дословно из исходного чек-листа.

## Краткий дизайн и границы

Пользователь загружает TXT, DOCX, PDF, PNG или JPEG либо вставляет изображение из буфера обмена. Streamlit передаёт файл FastAPI. После извлечения текста или OCR правила и spaCy NER находят PERSON, BIRTH_DATE, PHONE, EMAIL, PASSPORT, OMS и SNILS. Результат с маркерами пользователь проверяет и правит перед выгрузкой TXT. Обезличенный исходный PDF/скан не формируется, оформление не восстанавливается. Медицинские значения и даты исследований должны сохраняться. Реальные пациентские документы в учебной демонстрации не используются.

B0 — правила; H1 — дообученная spaCy для PERSON вместе с правилами. Для чтения сканов доступны Tesseract, PP-OCR, Qwen3.5 через vLLM и GLM-OCR через MLX-VLM. По запросу Qwen нормализует текст или ищет остаточные идентификаторы. Пользователь подтверждает изменения; нормализованный текст проходит детектор повторно. Промпты версионируются, LLM-телеметрия хранится в MLflow без содержимого документов.

Основные компоненты — modeling, backend, frontend, infra, configs, tests. Зависимости зафиксированы uv.lock. Данные и модели хранятся через DVC, эксперименты — MLflow. Развёртывание поддерживает Compose и локальный kind с Terraform, Prometheus и Grafana. Полный [ML Design Doc](ML_Design_Doc.md) опубликован в репозитории. Пункты 1.1–1.9 ниже содержат прямые ссылки на его разделы; этот документ также содержит краткую сводку для проверки.

Ценность — сократить ручное обезличивание, сохранив полезный медицинский текст. Цели — полнота скрытия текста ≥97%, сканов ≥90%, строгая precision ≥90%, лишнее скрытие ≤1%, успешная обработка допустимых документов ≥95%, внутренние ошибки ≤1%, p95 без OCR ≤3 с, с OCR ≤30 с и память API ≤4 ГБ. Сокращение времени пользователя на 30% требует отдельного пользовательского исследования, оно не проведено. Защитные метрики — лишнее скрытие, задержка и ошибки; агрегаты найденных сущностей не доказывают полноту.

Лимиты — файл 10 МиБ, до 5 страниц PDF, до 20 мегапикселей растра, до 20 тысяч символов извлечённого текста. Для LLM вход ограничен 4 тысячами символов; один запрос на процесс и timeout ограничивают нагрузку. Обработка синхронная. Компромисс PP-OCR/LLM — качество, задержка и дополнительные зависимости. Гарантия полного удаления персональных данных не заявляется.

## Качество и ограничения

[Повторный замер 27 декабря](ML_Design_Doc.md#ocr-regression) охватывает исходные и контрольные тексты, а также пары PNG и JPEG. В контроле из 40 новых форм H1 с правилами скрыла 260 из 261 поля. В одном документе остался фрагмент ФИО.

В эксперименте 6 декабря на 40 изображениях учебного dev-набора полнота скрытия PNG/JPEG составила 78,57%/75,89% для B0+Tesseract, 85,71%/84,82% для H1+PP-OCR и 89,29%/90,18% для H1+PP-OCR+нормализация+review. Медиана суммы измеренных этапов последнего варианта — 12,35 с, против 1,61 с у H1+PP-OCR. Это сравнение этапов, а не HTTP-нагрузочный тест. При расчёте эффекта review принимались все валидные предложения, в интерфейсе решение остаётся ручным.

На PNG LLM ошибочно предложила скрыть дату исследования и показатель глюкозы, лишнее скрытие составило 0,64%. Набор использовался при разработке и не является независимой клинической валидацией. Цели качества в целом не подтверждены. Полная таблица и протокол приведены в [README](../README.md), процедура — в [final_compare.py](../modeling/final_compare.py). Следующий этап — независимая оценка и разбор пропусков OCR/EMAIL/PASSPORT, затем проверка влияния изменений на защитные метрики.

Датасеты и веса исключены из Git. В репозитории есть [числовые результаты OCR](ocr-benchmark.md). DVC-хранилище сейчас локальное и переносится отдельно. Базовый Compose с B0 запускается без них. При наличии H1 команда [make up](../README.md#полный-запуск-на-mac-с-apple-silicon) запускает оба сервера моделей и пять сервисов Compose. Независимого ревью при одном авторе нет.

## Сводка по разделам

| Раздел | Выполнено | Частично | Не выполнено |
|---|---:|---:|---:|
| 1 | 9 | 0 | 0 |
| 2 | 8 | 1 | 0 |
| 3 | 8 | 1 | 0 |
| 4 | 8 | 1 | 0 |
| 5 | 8 | 1 | 0 |
| 6 | 10 | 0 | 0 |
| 7 | 8 | 1 | 0 |
| 8 | 10 | 0 | 0 |

## Подтверждения каждого подпункта

### 1.1 Подготовлен актуальный ML Design Doc: проблема, ценность решения и границы проекта.

**Выполнено.** Учебная система обнаруживает прямые идентификаторы в медицинских документах. Границы, ценность и проектный дизайн опубликованы в ML Design Doc.

Где смотреть — [ML Design Doc, раздел 1.1](ML_Design_Doc.md#design-1-1), [README.md](../README.md).

### 1.2 Описаны пользователи системы и основные сценарии использования.

**Выполнено.** Пользователь загружает документ, проверяет маскировку, исправляет результат и скачивает TXT.

Где смотреть — [ML Design Doc, раздел 1.2](ML_Design_Doc.md#design-1-2), [frontend/app.py](../frontend/app.py).

### 1.3 Зафиксированы входные и выходные данные, интерфейсы и общий поток данных между компонентами.

**Выполнено.** Streamlit передаёт файл в FastAPI, извлечение и OCR предшествуют детектору, затем возвращаются текст и диапазоны.

Где смотреть — [ML Design Doc, раздел 1.3](ML_Design_Doc.md#design-1-3), [backend/app.py](../backend/app.py), [backend/extract.py](../backend/extract.py), [frontend/app.py](../frontend/app.py).

### 1.4 Сформулированы цели и антицели проекта.

**Выполнено.** Цель — скрытие семи типов идентификаторов с ручной проверкой. Диагностика, рукописи и сохранение оформления не входят в задачу.

Где смотреть — [ML Design Doc, раздел 1.4](ML_Design_Doc.md#design-1-4), [README.md](../README.md).

### 1.5 Описаны ограничения, допущения, риски и трейдоффы: качество, latency, стоимость, сложность эксплуатации.

**Выполнено.** Лимиты файлов и OCR ограничивают ресурсы. LLM повышает задержку и иногда скрывает полезные медицинские данные.

Где смотреть — [ML Design Doc, раздел 1.5](ML_Design_Doc.md#design-1-5), [backend/extract.py](../backend/extract.py), [backend/review.py](../backend/review.py), [README.md](../README.md).

### 1.6 Построена иерархия бизнес-, продуктовых, системных и ML-метрик; выделены основные и защитные метрики.

**Выполнено.** Оцениваются время пользователя, полнота скрытия, лишняя маскировка, задержка, ошибки и память. Онлайн-агрегаты не заменяют оценку качества.

Где смотреть — [ML Design Doc, раздел 1.6](ML_Design_Doc.md#design-1-6), [modeling/final_compare.py](../modeling/final_compare.py), [backend/metrics.py](../backend/metrics.py), [infra/benchmark.py](../infra/benchmark.py).

### 1.7 Определены измеримые критерии успешности и целевые значения ключевых метрик.

**Выполнено.** Цели и ограничения приведены выше. Наличие критериев не означает их достижения.

Где смотреть — [измеренные результаты и границы проверки, раздел 1.7](ML_Design_Doc.md#design-1-7), [README.md](../README.md), [configs/experiments/final.toml](../configs/experiments/final.toml).

### 1.8 Определены и реализованы бейзлайны; итоговое решение сравнено с ними.

**Выполнено.** Шесть вариантов сравнены на 40 учебных изображениях. В отдельном [внешнем опыте](ocr-benchmark.md) все три OCR прочитали один и тот же набор из 24 страниц. В оценку включены отказы.

Где смотреть — [ML Design Doc, раздел 1.8](ML_Design_Doc.md#design-1-8), [modeling/final_compare.py](../modeling/final_compare.py), [README.md](../README.md).

### 1.9 Есть план экспериментов и развития системы: гипотезы, приоритеты и критерии принятия решений.

**Выполнено.** Конфигурации экспериментов, общий протокол сравнения и разбор ошибок задают последовательность проверки гипотез.

Где смотреть — [ML Design Doc, раздел 1.9](ML_Design_Doc.md#design-1-9), [configs/experiments/h1.toml](../configs/experiments/h1.toml), [configs/experiments/final.toml](../configs/experiments/final.toml), [modeling/error_analysis.py](../modeling/error_analysis.py).

### 2.1 Проект разделён на логические компоненты/репозитории: modeling, serving/backend, frontend или эквивалентная структура.

**Выполнено.** Выделены обучение, API, интерфейс, инфраструктура и тесты.

Где смотреть — [modeling/train.py](../modeling/train.py), [backend/app.py](../backend/app.py), [frontend/app.py](../frontend/app.py), [infra/delivery.py](../infra/delivery.py).

### 2.2 В репозиториях есть понятная структура каталогов, README и воспроизводимый способ локального запуска.

**Выполнено.** README содержит запуск, работу с артефактами и команды проверки.

Где смотреть — [README.md](../README.md), [Makefile](../Makefile).

### 2.3 Настроен командный Git-процесс: рабочие ветки, Merge Request/Pull Request и правила слияния.

**Выполнено.** Изменения проходят через рабочие ветки и PR в main. Правила описаны отдельно.

Где смотреть — [CONTRIBUTING.md](../CONTRIBUTING.md).

### 2.4 Для значимых изменений проводится code review; по истории виден вклад участников команды.

**Частично.** Работает один автор. Есть PR и проверки перед слиянием, но независимого ревью другим участником нет.

Где смотреть — [CONTRIBUTING.md](../CONTRIBUTING.md).

### 2.5 Зависимости и окружение проекта фиксируются воспроизводимо: uv, Poetry, lock-файл или эквивалент.

**Выполнено.** Python 3.12, группы зависимостей и lock-файл фиксируют окружение.

Где смотреть — [pyproject.toml](../pyproject.toml), [uv.lock](../uv.lock), [.python-version](../.python-version).

### 2.6 Настроены автоматические проверки качества кода: Ruff/линтер, форматирование, при необходимости типизация.

**Выполнено.** Ruff проверяет код и форматирование в make check.

Где смотреть — [Makefile](../Makefile), [pyproject.toml](../pyproject.toml).

### 2.7 Используются pre-commit hooks или аналогичный механизм локальных проверок.

**Выполнено.** Pre-commit запускает линтер, pre-push — локальный набор проверок.

Где смотреть — [.pre-commit-config.yaml](../.pre-commit-config.yaml), [Makefile](../Makefile).

### 2.8 Конфигурация и секреты отделены от кода; секретные данные не хранятся в Git.

**Выполнено.** Environment отделён от кода. Gitleaks проверяет историю и отслеживаемые файлы, исключения ложных срабатываний точечные.

Где смотреть — [compose.yaml](../compose.yaml), [.gitignore](../.gitignore), [infra/audit_secrets.py](../infra/audit_secrets.py), [.gitleaksignore](../.gitleaksignore).

### 2.9 Повторяемые инженерные операции автоматизированы через Makefile, Bash или аналогичный механизм.

**Выполнено.** Сборка, проверки, эксперименты, доставка и откат доступны через make.

Где смотреть — [Makefile](../Makefile).

### 3.1 Написаны unit-тесты для ключевой бизнес-/ML-логики проекта.

**Выполнено.** Unit-тесты проверяют правила, маскирование и LLM-валидацию.

Где смотреть — [tests/components/modeling/test_baseline.py](../tests/components/modeling/test_baseline.py), [tests/components/modeling/test_clinical_rules.py](../tests/components/modeling/test_clinical_rules.py), [tests/components/backend/test_review.py](../tests/components/backend/test_review.py).

### 3.2 Есть тесты преобразований данных, схем входов/выходов или критичного preprocessing/postprocessing.

**Выполнено.** Проверяются документы, API-контракт и преобразования диапазонов.

Где смотреть — [tests/components/backend/test_api.py](../tests/components/backend/test_api.py), [tests/components/backend/test_ocr_selection.py](../tests/components/backend/test_ocr_selection.py), [tests/components/modeling/test_clinical_test.py](../tests/components/modeling/test_clinical_test.py).

### 3.3 Есть проверки модельного контракта: загрузка модели, форма входов/выходов, инварианты или quality smoke-check.

**Выполнено.** Проверены NER-контракт и целостность выпуска модели.

Где смотреть — [tests/components/modeling/test_ner.py](../tests/components/modeling/test_ner.py), [tests/components/modeling/test_release.py](../tests/components/modeling/test_release.py).

### 3.4 Реализован хотя бы один integration-тест нескольких компонентов системы.

**Выполнено.** API-тесты объединяют HTTP, извлечение документа и детектор; smoke обращается к API из frontend.

Где смотреть — [tests/components/backend/test_api.py](../tests/components/backend/test_api.py), [infra/smoke.py](../infra/smoke.py).

### 3.5 Есть smoke-тест работоспособности собранной системы или сервиса.

**Выполнено.** Отдельный smoke проверяет собранный сервис и используется при доставке.

Где смотреть — [infra/smoke.py](../infra/smoke.py), [infra/delivery.py](../infra/delivery.py).

### 3.6 Измеряется покрытие тестами; критичные участки проекта покрыты осмысленно.

**Выполнено.** Порог совокупного покрытия строк и ветвей составляет 60%. Проверяются обработка файлов, OCR, изменение текста в интерфейсе, обучение и откат. Набор и исключения приведены в [отчёте](../tests/COVERAGE_REPORT.md).

Где смотреть — [pyproject.toml](../pyproject.toml), [Makefile](../Makefile), [tests/components/modeling/test_baseline.py](../tests/components/modeling/test_baseline.py).

### 3.7 Используется структурированное логирование и единый подход к диагностике ошибок.

**Выполнено.** JSON-события и request_id связывают этапы обработки. Содержимое документов не записывается.

Где смотреть — [backend/correlation.py](../backend/correlation.py), [backend/app.py](../backend/app.py).

### 3.8 Настроен CI в GitLab/GitHub с автоматическим запуском тестов и проверок качества.

**Выполнено.** [Проверка PR №31](https://github.com/ESBehtev/medical-deid/actions/runs/52144132336) на GitHub Actions прошла на Ubuntu. Ruff проверил код и форматирование, прошли все 93 теста. Покрытие составило 68,21% при пороге 60%. Отчёт `coverage.xml` опубликован в артефактах запуска.

Где смотреть — [workflow quality](../.github/workflows/quality.yaml), [отчёт о проверках](../tests/COVERAGE_REPORT.md).

28 декабря на Mac дополнительно прошли [120 тестов Python и проверка событий буфера обмена](../tests/COVERAGE_REPORT.md). Результат относится к локальной итерации.

### 3.9 CI формирует полезные результаты проверки и не позволяет незаметно слить неработающий код.

**Частично.** Локальный pre-push останавливает отправку при провале проверок и печатает результат. Серверные required checks и защита main не настроены.

Где смотреть — [.pre-commit-config.yaml](../.pre-commit-config.yaml), [Makefile](../Makefile).

### 4.1 В modeling-репозитории воспроизводится подготовка данных, обучение/дообучение и оценка модели.

**Выполнено.** Подготовка Meddies, обучение spaCy и оценка имеют отдельные команды.

Где смотреть — [modeling/meddies.py](../modeling/meddies.py), [modeling/train.py](../modeling/train.py), [modeling/evaluate.py](../modeling/evaluate.py).

### 4.2 Конфигурации экспериментов организованы через Hydra или эквивалентную систему.

**Выполнено.** TOML-конфигурация задаёт данные, seed и параметры обучения; runner сохраняет копию.

Где смотреть — [configs/experiments/h1.toml](../configs/experiments/h1.toml), [modeling/experiment.py](../modeling/experiment.py).

### 4.3 Данные, модели или крупные артефакты версионируются через DVC или эквивалент.

**Выполнено.** DVC-указатели версионируют данные, модели и OCR-веса. Хранилище локальное и переносится отдельно.

Где смотреть — [.dvc/config](../.dvc/config), [README.md](../README.md).

### 4.4 ML-конвейер разбит на воспроизводимые этапы: например prepare → train → evaluate.

**Выполнено.** Runner выполняет этапы обучения и оценки с сохранением результатов; подготовка данных вынесена отдельно.

Где смотреть — [modeling/meddies.py](../modeling/meddies.py), [modeling/experiment.py](../modeling/experiment.py).

### 4.5 Настроено логирование экспериментов в MLflow, Weights & Biases или аналогичной системе.

**Выполнено.** MLflow сохраняет параметры, метрики, loss, модель и статус запуска.

Где смотреть — [modeling/tracking.py](../modeling/tracking.py), [modeling/experiment.py](../modeling/experiment.py).

### 4.6 Для ключевого эксперимента восстанавливается связка Git commit → данные → config → метрики → модель.

**Частично.** Метаданные связывают commit, config, данные и модель. Исходный обучающий запуск release помечен git_dirty=true, поэтому точное восстановление всего его исходного кода ограничено.

Где смотреть — [modeling/experiment.py](../modeling/experiment.py), [modeling/release.py](../modeling/release.py).

### 4.7 Бейзлайны и экспериментальные модели представлены в общей системе сравнения.

**Выполнено.** Общий runner сравнивает B0, H1 и варианты OCR/LLM на одинаковых примерах.

Где смотреть — [modeling/final_compare.py](../modeling/final_compare.py).

### 4.8 Итоговый модельный артефакт сохраняется, версионируется и передаётся в serving-компонент воспроизводимым способом.

**Выполнено.** Release содержит версию и SHA-256. Serving проверяет целостность и загружает выбранный выпуск.

Где смотреть — [modeling/release.py](../modeling/release.py), [modeling/ner.py](../modeling/ner.py), [compose.release.yaml](../compose.release.yaml).

### 4.9 Проведён error analysis неудачных примеров; выводы использованы для улучшения модели или системы.

**Выполнено.** Ошибки PERSON, EMAIL и PASSPORT разобраны и использованы для правил. Финальный отчёт учитывает ложные находки LLM.

Где смотреть — [modeling/error_analysis.py](../modeling/error_analysis.py), [modeling/clinical_rules.py](../modeling/clinical_rules.py), [modeling/final_compare.py](../modeling/final_compare.py).

### 5.1 Реализован отдельный сервис инференса с понятным API-контрактом: FastAPI/Pydantic или эквивалент.

**Выполнено.** FastAPI предоставляет версионированный контракт с Pydantic-схемами.

Где смотреть — [backend/app.py](../backend/app.py).

### 5.2 API валидирует входные данные и корректно обрабатывает ошибочные запросы.

**Выполнено.** Проверяются тип, размер, содержимое и лимиты извлечения. Ошибки имеют коды и request_id.

Где смотреть — [backend/app.py](../backend/app.py), [backend/extract.py](../backend/extract.py), [backend/docx_text.py](../backend/docx_text.py).

### 5.3 Реализован health/readiness endpoint или эквивалентная проверка состояния сервиса.

**Выполнено.** healthz проверяет процесс, readyz — готовность выбранной модели.

Где смотреть — [backend/app.py](../backend/app.py).

### 5.4 Версия или путь к модели задаются через конфигурацию, а не жёстко зашиты в код.

**Выполнено.** Модель и OCR выбираются через environment и конфигурацию запуска.

Где смотреть — [compose.yaml](../compose.yaml), [compose.h1.yaml](../compose.h1.yaml), [compose.release.yaml](../compose.release.yaml).

### 5.5 Выбран и обоснован режим обработки запросов: sync, async, batch или другой.

**Выполнено.** Короткие документы обрабатываются синхронно с лимитами и timeout. LLM ограничен одним запросом на процесс.

Где смотреть — [backend/app.py](../backend/app.py), [backend/review.py](../backend/review.py).

### 5.6 Измерены latency, throughput и/или потребление ресурсов сервиса.

**Выполнено.** Есть протокол Docker-бенчмарка задержки и памяти и измерение времени этапов OCR/LLM.

Где смотреть — [infra/benchmark.py](../infra/benchmark.py), [modeling/final_compare.py](../modeling/final_compare.py), [README.md](../README.md).

### 5.7 При необходимости применена оптимизация инференса: ONNX Runtime, TensorRT, Triton или эквивалент.

**Частично.** PP-OCR использует ONNX Runtime. На текущем сравнении он медленнее Tesseract, ускорение не доказано; постоянный OCR-worker не реализован.

Где смотреть — [backend/rapid_ocr.py](../backend/rapid_ocr.py), [modeling/final_compare.py](../modeling/final_compare.py).

### 5.8 Предусмотрено версионирование API/модели или безопасное обновление модели.

**Выполнено.** API v1 и неизменяемые выпуски модели позволяют явно выбрать версию и вернуть предыдущую.

Где смотреть — [backend/app.py](../backend/app.py), [modeling/release.py](../modeling/release.py), [infra/delivery.py](../infra/delivery.py).

### 5.9 Serving корректно интегрирован с frontend и другими компонентами системы.

**Выполнено.** Streamlit работает с API по сети, включая OCR, review, normalization и feedback.

Где смотреть — [frontend/app.py](../frontend/app.py), [backend/app.py](../backend/app.py).

### 6.1 Каждый собственный сервис имеет Dockerfile и запускается без ручной настройки локального Python-окружения.

**Выполнено.** API и frontend имеют собственные Dockerfile с зафиксированными зависимостями.

Где смотреть — [backend/Dockerfile](../backend/Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile).

### 6.2 Настроен .dockerignore; лишние данные, кэши, секреты и локальные артефакты не входят в build context.

**Выполнено.** Артефакты, датасеты, секреты и окружение исключены из контекста сборки.

Где смотреть — [.dockerignore](../.dockerignore).

### 6.3 Слои Dockerfile организованы с учётом кэширования зависимостей.

**Выполнено.** Lock-файлы копируются до исходников, установка зависимостей кэшируется.

Где смотреть — [backend/Dockerfile](../backend/Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile).

### 6.4 Используется multi-stage build или другой обоснованный способ оптимизации runtime-образа.

**Выполнено.** Сборочные стадии отделены от runtime, процессы работают непривилегированным пользователем.

Где смотреть — [backend/Dockerfile](../backend/Dockerfile), [frontend/Dockerfile](../frontend/Dockerfile).

### 6.5 Параметры контейнеров передаются через environment/config.

**Выполнено.** Порты, адрес API, модель и параметры OCR задаются окружением.

Где смотреть — [compose.yaml](../compose.yaml), [compose.yaml](../compose.yaml).

### 6.6 Frontend собирается и запускается как отдельный контейнер.

**Выполнено.** Streamlit собирается и запускается отдельным сервисом.

Где смотреть — [frontend/Dockerfile](../frontend/Dockerfile), [compose.yaml](../compose.yaml).

### 6.7 Docker Compose объединяет frontend, serving и необходимые дополнительные сервисы.

**Выполнено.** Базовый Compose объединяет API и frontend; overlays подключают H1 и PP-OCR.

Где смотреть — [compose.yaml](../compose.yaml), [compose.h1.yaml](../compose.h1.yaml), [compose.ocr.yaml](../compose.ocr.yaml).

### 6.8 Настроено сетевое взаимодействие между Compose-сервисами.

**Выполнено.** Frontend обращается к API по имени сервиса внутри сети Compose.

Где смотреть — [compose.yaml](../compose.yaml).

### 6.9 При необходимости используются volumes, healthchecks и зависимости запуска сервисов.

**Выполнено.** Healthchecks и depends_on контролируют готовность. Модели подключаются read-only.

Где смотреть — [compose.yaml](../compose.yaml), [compose.release.yaml](../compose.release.yaml), [compose.ocr.yaml](../compose.ocr.yaml).

### 6.10 Вся локальная система запускается и останавливается небольшим набором команд.

**Выполнено.** README содержит up, ps, logs и down; базовый режим не требует обученной модели.

Где смотреть — [README.md](../README.md).

### 7.1 Для основных сервисов подготовлены Kubernetes-манифесты или Helm-конфигурация.

**Выполнено.** Манифесты описывают Deployment и Service API и интерфейса.

Где смотреть — [infra/k8s/app.yaml](../infra/k8s/app.yaml).

### 7.2 Конфигурации вынесены в ConfigMap/аналоги, секреты — в Secret или внешний secret storage.

**Частично.** Параметры находятся в ConfigMap. Только API получает необязательный Secret. В учебной конфигурации ключи не требуются, значения в Git не хранятся.

Где смотреть — [infra/k8s/app.yaml](../infra/k8s/app.yaml), [infra/terraform/main.tf](../infra/terraform/main.tf).

### 7.3 Настроены readiness/liveness probes или эквивалентные проверки.

**Выполнено.** У контейнеров заданы readiness и liveness probes.

Где смотреть — [infra/k8s/app.yaml](../infra/k8s/app.yaml).

### 7.4 Для контейнеров заданы requests/limits ресурсов; при необходимости настроен GPU.

**Выполнено.** Requests и limits ограничивают CPU и память. GPU контейнерам не требуется.

Где смотреть — [infra/k8s/app.yaml](../infra/k8s/app.yaml), [infra/monitoring/app.yaml](../infra/monitoring/app.yaml).

### 7.5 Настроен внешний доступ через Ingress, NodePort, LoadBalancer или другой подход.

**Выполнено.** Локальный внешний доступ организован через port-forward на loopback.

Где смотреть — [Makefile](../Makefile), [README.md](../README.md).

### 7.6 Система разворачивается в Kubernetes-кластере: локальном или доступном команде.

**Выполнено.** Стек запускался в kind ARM64, Kubernetes v1.37.0. В последней проверке пять Pod Ready.

Где смотреть — [infra/k8s/kind.yaml](../infra/k8s/kind.yaml), [infra/k8s/build.sh](../infra/k8s/build.sh), [README.md](../README.md).

### 7.7 Используется Terraform либо GitOps с ArgoCD; допускается сочетание подходов.

**Выполнено.** Terraform управляет приложением и мониторингом. State хранится локально вне Git.

Где смотреть — [infra/terraform/main.tf](../infra/terraform/main.tf), [infra/delivery.py](../infra/delivery.py).

### 7.8 Есть понятная цепочка доставки от merge/tag до новой версии развёрнутого приложения.

**Выполнено.** После merge оператор запускает make deploy. Теги связаны с commit и моделью, затем apply, rollout и smoke.

Где смотреть — [infra/delivery.py](../infra/delivery.py), [Makefile](../Makefile).

### 7.9 Предусмотрен безопасный rollback или переключение на предыдущую версию сервиса/модели.

**Выполнено.** [Проверены доставка и откат](RUNBOOK.md#проверка-доставки-28-декабря-2026-года) двух версий приложения с изменением таймаута. После возврата совпали теги образов API и интерфейса, хеш ConfigMap и значение переменной в Pod. На обеих версиях использованы одинаковые веса H1. Содержимое томов и секреты отдельно не восстанавливались.

Где смотреть — [infra/delivery.py](../infra/delivery.py), [tests/components/infra/test_delivery.py](../tests/components/infra/test_delivery.py).

### 8.1 Сервисы экспортируют технические и прикладные метрики в Prometheus или совместимую систему.

**Выполнено.** Prometheus собирает запросы, ошибки, задержку, длину текста, сущности и OCR.

Где смотреть — [backend/metrics.py](../backend/metrics.py), [infra/monitoring/app.yaml](../infra/monitoring/app.yaml).

### 8.2 В Grafana создан рабочий дашборд: availability, latency, errors, нагрузка и/или ресурсы.

**Выполнено.** Grafana получает готовый dashboard доступности, нагрузки, p95, ошибок и прикладных показателей.

Где смотреть — [infra/monitoring/dashboard.json](../infra/monitoring/dashboard.json).

### 8.3 Отслеживаются ML-метрики: распределения входов/предсказаний, уверенность, drift или другие релевантные показатели.

**Выполнено.** Онлайн отслеживаются агрегаты входной длины и типов найденных сущностей; качество отдельно оценивается на размеченных данных. Автоматического ground-truth recall и drift detector нет.

Где смотреть — [backend/metrics.py](../backend/metrics.py), [infra/monitoring/dashboard.json](../infra/monitoring/dashboard.json), [modeling/final_compare.py](../modeling/final_compare.py).

### 8.4 Определены условия деградации/аварии и механизм их обнаружения.

**Выполнено.** Правила обнаруживают недоступность, ошибки и высокую задержку. Проверен firing при остановке API и восстановление. Внешние уведомления не настроены.

Где смотреть — [infra/monitoring/app.yaml](../infra/monitoring/app.yaml).

### 8.5 Логи и при возможности трассировка позволяют проследить пользовательский запрос через компоненты системы; OpenTelemetry приветствуется.

**Выполнено.** X-Request-ID связывает frontend и API, LLM имеет MLflow traces. OpenTelemetry не подключён.

Где смотреть — [backend/correlation.py](../backend/correlation.py), [frontend/app.py](../frontend/app.py), [backend/review.py](../backend/review.py).

### 8.6 В проект добавлен отдельный LLM-компонент, решающий осмысленную задачу продукта.

**Выполнено.** LLM предлагает остаточные идентификаторы и опционально нормализует OCR с ручным подтверждением.

Где смотреть — [backend/review.py](../backend/review.py), [frontend/app.py](../frontend/app.py).

### 8.7 LLM-компонент работает через vLLM, Ollama, внешний API или другой выбранный runtime; параметры вынесены из кода.

**Выполнено.** Для Qwen3.5-4B используется [vLLM Metal на Mac](../infra/serve_vllm_metal.sh). Адрес, модель, лимиты и timeout задаются окружением.

Где смотреть — [клиент vLLM](../backend/inference.py), [параметры Compose](../compose.llm.yaml), [результаты проверки на сканах и тексте](ML_Design_Doc.md#vlm-comparison).

### 8.8 Настроен Langfuse или аналогичный LLMOps-инструмент для traces, prompts, latency, token usage/cost.

**Выполнено.** MLflow Runs/Traces/Prompt Registry сохраняет latency, tokens, prompt version, feedback и нулевую внешнюю API-стоимость. Тексты документов не логируются.

Где смотреть — [backend/review.py](../backend/review.py), [infra/monitoring/app.yaml](../infra/monitoring/app.yaml).

### 8.9 Промпты версионируются; существует небольшой evaluation-набор и процедура оценки LLM/RAG-компонента.

**Выполнено.** Промпты неизменяемо версионируются с SHA-256. Есть evaluation-набор и команда оценки; набор использовался при доработке, независимым тестом не является.

Где смотреть — [backend/prompts/review-v3.txt](../backend/prompts/review-v3.txt), [backend/prompts/normalize-v1.txt](../backend/prompts/normalize-v1.txt), [configs/llm/evaluation.json](../configs/llm/evaluation.json), [modeling/llm_evaluate.py](../modeling/llm_evaluate.py).

### 8.10 Учтены LLM-риски: guardrails, prompt injection, невалидные ответы, feedback loop; реализована релевантная часть защит.

**Выполнено.** Валидируются JSON, точные цитаты, диапазоны, числа и маркеры. Применение ручное, feedback сохраняется. Полная защита от prompt injection не гарантируется.

Где смотреть — [backend/review.py](../backend/review.py), [tests/components/backend/test_review.py](../tests/components/backend/test_review.py), [frontend/app.py](../frontend/app.py).

## Короткая демонстрация

Базовый запуск из корня репозитория при работающем Docker Desktop

```bash
docker compose up --build -d --wait
docker compose ps
open http://localhost:8501
docker compose logs --tail=30
docker compose down
```

Вставить вымышленный текст `Пациент: Учебнов Павел. Почта: ui@example.test`, проверить маркеры, затем загрузить учебный скан. Для полного контура с H1, PP-OCR и LLM использовать соответствующие инструкции README и подготовленные артефакты. На подготовленной машине `make k8s-status` показывает Pod, `make k8s-ui` открывает интерфейс на 8502. Метрики и LLMOps доступны через `make grafana-ui`, `make prometheus-ui`, `make llm-ui` в отдельных терминалах.

Проверка кода после установки Python 3.12 и uv

```bash
make setup
make check
make secrets
```

Аудит секретов требует Gitleaks, установка описана в README. Историю веток и слияний можно показать через `git log --graph --oneline --all` и вкладку закрытых Pull Requests на GitHub.
