# Обезличивание медицинских документов

Учебный проект по теме 9. Принимает TXT, DOCX, PDF, PNG и JPEG, распознаёт текст сканов и заменяет персональные данные маркерами. Веб-интерфейс позволяет загрузить файл, вставить текст или изображение из буфера обмена, проверить результат и скачать TXT.

Скрываются ФИО, дата рождения, телефон, email, паспорт, ОМС и СНИЛС. Используются правила, опционально spaCy NER, Tesseract, PP-OCR, Qwen3.5 через vLLM Metal. **Результат нужно проверять вручную.** Полное удаление персональных данных не гарантируется. Исходный PDF/скан не закрашивается, результат — текст без исходного оформления.

## Полный запуск на Mac с Apple Silicon

Из корня проекта при запущенном Docker Desktop выполните одну команду.

```bash
make up
```

Откройте [интерфейс](http://127.0.0.1:8501). Для сканов можно выбрать Tesseract, PP-OCR или Qwen3.5. Для нормализации и проверки текста используется Qwen. ФИО ищет H1 вместе с контекстными правилами. Переключение движка выполняется вручную.

| Где работает | Компонент | Как открыть |
|---|---|---|
| Kubernetes | Streamlit и FastAPI | [Интерфейс](http://127.0.0.1:8501), API доступен только внутри кластера |
| Kubernetes | MLflow | [Проверки текста и запусков](http://127.0.0.1:5002) |
| Kubernetes | Grafana и Prometheus | [Дашборд](http://127.0.0.1:3000/d/medical-deid), [правила](http://127.0.0.1:9090/alerts) |
| macOS, GPU | Qwen3.5-4B-MLX-4bit через vLLM Metal | [Список моделей](http://127.0.0.1:18088/v1/models) |

[Сценарий запуска](infra/full_stack.py) создаёт или повторно использует кластер kind `medical-deid`. В нём работают пять Deployment. API содержит H1, правила, Tesseract и PP-OCR. Qwen запускается на самом Mac и доступна подам через `host.docker.internal:18088`. На Linux и в WSL2 без локального сервера Qwen доступны CPU-движки. Эти платформы отдельно не проверены.

Для первого запуска нужны Docker, make, Python 3.12, kubectl и kind (в PATH или `artifacts/tooling/kind`). На Mac с Apple Silicon нужны macOS 15+ и uv для установки vLLM Metal. На чистом компьютере подключите [локальное хранилище DVC](docs/RUNBOOK.md#версии-данных-и-моделей) и восстановите выпуск `artifacts/releases/h1-20261206`. Если DVC уже настроен, сценарий попробует загрузить выпуск сам. Публичные веса скачиваются при первом запуске. Без H1 используйте базовый Compose ниже.

```bash
make status
make logs
make down
```

`make down` останавливает локальные перенаправления портов и запущенную скриптом Qwen, уменьшает число реплик приложения и мониторинга до нуля. Кластер и его тома остаются. Для повторного запуска используйте `make up`. Перед переходом с Compose выполните `docker compose down`.

## Как попробовать без своего файла

Выберите «Источник» → «Тестовые сканы». В «Реальных рукописях» оставлены три примера из [HWR200](frontend/samples/hwr/NOTICE.txt) с ошибкой Qwen ниже 10% на оригиналах [бенчмарка](docs/ocr-benchmark.md). Два скана и одна светлая фотография доступны без выбора уровня. Фотография для интерфейса уменьшена. Это подборка для демонстрации, для расчёта метрик по-прежнему используются все 24 страницы. Для рукописей выбирайте Qwen.

В «Учебных медбланках» есть 18 вымышленных примеров трёх уровней сложности. «Случайное изображение» меняет пример. После смены OCR остаётся тот же скан. Нажмите «Обезличить» для повторного сравнения.

В Kubernetes нормализация `normalize-v2` предлагает Qwen выбрать номера правок пробелов, переносов и визуально похожих букв. Сервер применяет выбранные изменения к исходному тексту и проверяет числа, маркеры и состав символов. Сравните результат с оригиналом и подтвердите повторное обезличивание.

## С чего начать

[Демонстрация за пять минут](docs/DEFENSE.md) · [ML Design Doc](docs/ML_Design_Doc.md) · [Проверка требований](docs/CHECKLIST_FOR_TEACHER.md) · [Сравнение OCR на 24 страницах](docs/ocr-benchmark.md)

[Устройство системы](docs/diagrams/README.md) · [Реестр технологий](docs/tech-registry.md) · [Движки OCR](docs/ocr-models.md) · [Тесты и покрытие](tests/COVERAGE_REPORT.md)

- [Быстрый запуск на macOS и Windows](#быстрый-запуск-на-macos-и-windows) — полный стенд на Mac или базовый Docker на CPU.
- [Подключение PP-OCR](#подключение-pp-ocr) — второй OCR-движок, без обучения.
- [Подключение H1](#подключение-h1) — обученная модель ФИО.
- [Qwen3.5 и vLLM на Mac](#подключение-llm) — чтение сканов, нормализация и проверка остаточных данных.
- [Разработка без Docker](#разработка-без-docker) — Python, тесты, локальные API и UI.
- [Сравнение трёх OCR на публичных страницах](docs/ocr-benchmark.md) — печатные документы, сканы рукописей и фотографии.
- [План демонстрации](docs/DEFENSE.md) — что показать и как объяснить результаты.
- [Расширенные инструкции](docs/RUNBOOK.md) — данные, обучение, DVC, MLflow, Kubernetes, Terraform, мониторинг и бенчмарки.
- [ML Design Doc](docs/ML_Design_Doc.md) — проблема, архитектура, метрики, критерии и результаты экспериментов.
- [Чек-лист для преподавателя](docs/CHECKLIST_FOR_TEACHER.md) — все 74 требования, статусы и подтверждения.

## Быстрый запуск на macOS и Windows

**Все сервисы и модели на настроенном Mac с Apple Silicon** запускаются из корня проекта при работающем Docker Desktop.

```bash
make up
```

[Открыть Streamlit](http://127.0.0.1:8501) · [Требования и восстановление H1](#полный-запуск-на-mac-с-apple-silicon). Остановка — `make down`. При переходе с базового режима сначала выполните `docker compose down`. Если полный стенд уже запущен, следующие шаги можно пропустить.

### 1. Установить инструменты

Нужны [Git](https://git-scm.com/downloads) и [Docker Desktop](https://www.docker.com/products/docker-desktop/). На MacBook M1/M2/M3 выберите Docker Desktop для Apple silicon. На Windows используйте Linux containers и backend WSL2; первоначальную настройку описывает [инструкция Docker для Windows](https://docs.docker.com/desktop/setup/install/windows-install/).

Запустите Docker Desktop и дождитесь готовности движка. Для сборки нужен интернет. Python, Tesseract, spaCy и make на компьютере для этого способа не нужны — зависимости устанавливаются в контейнеры. Для полного запуска на Apple Silicon с моделями см. второй вариант в шаге 3.

### 2. Скачать проект

В Terminal на macOS или PowerShell на Windows выполните одинаковые команды:

```text
git clone https://github.com/ESBehtev/medical-deid.git
cd medical-deid
docker version
docker compose version
```

`docker version` должен показать Client и Server. Если Server недоступен, проверьте, что Docker Desktop запущен. Все следующие команды выполняются из этой директории, где лежит `compose.yaml`.

### 3. Выбрать один вариант запуска

**Базовый режим на CPU для macOS и Windows.** Запускает только API и интерфейс с B0 и Tesseract, без LLM и VLM.

```text
docker compose up --build -d --wait --wait-timeout 180
docker compose ps
```

Первая сборка скачивает образы и зависимости и может занять несколько минут. В `ps` оба сервиса — `api` и `frontend` — должны иметь состояние `healthy`.

Откройте [http://localhost:8501](http://localhost:8501). Базовый вариант использует правила B0 с контекстом и Tesseract с языками `rus+eng`. **Он работает сразу после клонирования**: `.env`, датасеты, обученная H1, vLLM и DVC-хранилище не требуются.

**Всё сразу на Mac с Apple Silicon.** Если базовый режим уже работает, сначала выполните `docker compose down`. При наличии [выпуска H1 и инструментов для Mac](#полный-запуск-на-mac-с-apple-silicon) выполните из корня проекта одну команду.

```bash
make up
```

Приложение и мониторинг запускаются сразу в Kubernetes. Qwen3.5 через vLLM Metal работает на GPU Mac. Дождитесь строки `Medical De-ID`. Остановка через `make down`.

### 4. Проверить работу

В интерфейсе выберите «Буфер обмена» и вставьте вымышленный текст:

```text
Пациент: Учебнов Павел. Почта: ui@example.test
```

Нажмите «Обезличить». ФИО и email должны замениться на `[PERSON]` и `[EMAIL]`. Для OCR загрузите PNG/JPEG с печатным русским текстом или вставьте скриншот в поле буфера через ⌘V на Mac или Ctrl+V на Windows. DOCX и PDF загружайте как файлы.

Сравните исходный текст с результатом, внесите правки и отметьте «Я проверил результат» — после этого доступно скачивание TXT. Для демонстрации используйте вымышленные данные.

Дополнительная автоматическая проверка, одинаковая на обеих системах:

```text
docker compose cp infra/smoke.py frontend:/tmp/smoke.py
docker compose exec -T frontend python /tmp/smoke.py
```

Ожидается `Service discovery, readiness and TXT masking: OK`. Проверка подтверждает сеть frontend → API, готовность русского OCR и маскирование текста; качество OCR на изображениях оценивается отдельно.

### 5. Посмотреть логи и остановить

```text
docker compose logs --tail=100
docker compose logs -f api
docker compose down
```

Из просмотра логов выходят через Ctrl+C. `down` останавливает и удаляет контейнеры проекта. Для повторного запуска используйте команду из шага 3. Датасеты и модели в локальном `artifacts/` команда не удаляет.

Если порт 8501 занят, создайте в корне файл `.env` с одной строкой `DEID_UI_PORT=8503`, повторите запуск и откройте [http://localhost:8503](http://localhost:8503). Файл `.env` исключён из Git. В Windows проверьте, что редактор не добавил расширение `.txt`.

## Как устроен проект

Streamlit передаёт файл в FastAPI. Извлечённый текст проходит через детектор и правила маскирования. В интерфейсе можно сверить результат, отредактировать его и подтвердить выгрузку TXT. Смена файла, OCR-движка или редакции текста сбрасывает подтверждение.

[Схема обработки документа](docs/diagrams/02-components.md) · [Как работает VLM](docs/ocr-models.md#vlm) · [Проверка на 440 документах](docs/ML_Design_Doc.md#ocr-regression) · [Qwen и Tesseract на 20 сканах](docs/ML_Design_Doc.md#vlm-comparison)

| Каталог / файл | Назначение |
|---|---|
| `backend/` | FastAPI, извлечение документов, OCR и LLM |
| `frontend/` | Streamlit, буфер обмена, правки и выгрузка |
| `modeling/` | Данные, обучение, оценка и выпуск модели |
| `configs/` | Конфигурации экспериментов и LLM evaluation |
| `infra/` | Smoke, бенчмарки, Kubernetes, Terraform и мониторинг |
| `tests/` | Автоматические тесты |
| `versions/` | DVC-указатели на данные и модели |
| `artifacts/` | Локальные данные, веса и отчёты, исключённые из Git |
| `compose*.yaml` | Базовый запуск и дополнительные режимы |

В Compose интерфейс доступен с компьютера, а API — только внутри сети по `http://api:8000`. Поэтому `localhost:8000` в этом режиме не открыт. Для прямого HTTP-доступа используйте локальный запуск ниже.

## Подключение PP-OCR

Этот шаг необязателен. PP-OCR может лучше работать со сложными дефектами, но не превосходит Tesseract на всех страницах. Для него нужны публичные кириллические веса.

macOS, Terminal:

```bash
mkdir -p artifacts/ocr
curl -fL 'https://huggingface.co/metrika-labs/PP-OCRv6_tiny_rec_cyrillic_onnx/resolve/97605e1/inference.onnx' -o artifacts/ocr/ppocrv6-tiny-cyrillic.onnx
shasum -a 256 artifacts/ocr/ppocrv6-tiny-cyrillic.onnx
```

Windows, PowerShell:

```powershell
New-Item -ItemType Directory -Force artifacts/ocr | Out-Null
curl.exe -fL "https://huggingface.co/metrika-labs/PP-OCRv6_tiny_rec_cyrillic_onnx/resolve/97605e1/inference.onnx" -o artifacts/ocr/ppocrv6-tiny-cyrillic.onnx
Get-FileHash artifacts/ocr/ppocrv6-tiny-cyrillic.onnx -Algorithm SHA256
```

Ожидаемый SHA-256 — `d804d23767efd82e188f591d77589d213d102a759785436c89ae6afb88721d05`. Если он не совпадает, не подключайте файл.

Запуск на обеих системах:

```text
docker compose -f compose.yaml -f compose.ocr.yaml up --build -d --wait --wait-timeout 180
```

В интерфейсе выберите PP-OCR в поле «Распознавание сканов». H1 для этого не требуется. Веса подключаются только для чтения. При первом обращении RapidOCR может скачать дополнительные модели детекции и ориентации; контейнеру нужен интернет. Первый запрос может занять больше времени.

## Подключение H1

H1 — дообученная spaCy для ФИО, используемая вместе с правилами остальных классов. Обученных весов в GitHub нет. Выберите один путь:

1. Получить у автора DVC-хранилище и восстановить артефакты по [инструкции DVC](docs/RUNBOOK.md#версии-данных-и-моделей). Самого `git clone` для восстановления недостаточно, публичный DVC remote не настроен.
2. Самостоятельно подготовить данные и обучить модель по [инструкции экспериментов](docs/RUNBOOK.md#конфигурация-эксперимента). Для Windows эти расширенные команды удобнее выполнять в WSL2.

После восстановления авторского выпуска должны существовать `artifacts/releases/h1-20261206/release.json` и файлы модели. Добавьте в `.env` строку `DEID_RELEASE=h1-20261206`, затем:

```text
docker compose -f compose.yaml -f compose.release.yaml up --build -d --wait --wait-timeout 180
```

Для собственного выпуска задайте его имя. Проверка целостности выполняется при загрузке. PP-OCR можно добавить ещё одним аргументом `-f compose.ocr.yaml` перед `up`. Не запускайте H1, пока файлы модели не подготовлены — Compose намеренно не создаёт пустой каталог вместо модели.

## Подключение LLM

Для полного запуска используйте `make up`. Далее описан ручной запуск только Qwen и отдельных вариантов Compose. Qwen может выполнять как OCR, так и текстовые задачи.

На Mac с Apple Silicon один локальный сервер vLLM Metal загружает [Qwen3.5-4B в 4 битах](https://huggingface.co/mlx-community/Qwen3.5-4B-MLX-4bit). В роли VLM модель читает изображения и страницы PDF. Для проверки уже извлечённого текста она получает только текст. Оба режима включаются явно. Tesseract остаётся основным движком.

Нужны macOS 15 или новее, uv, Python 3.12 и свободное место под отдельное окружение и примерно 3,1 ГБ весов. В первом терминале из корня проекта выполните установку один раз, затем запустите сервер.

```bash
make vllm-setup
make vllm-serve
```

Во втором терминале дождитесь ответа `/v1/models` и запустите интерфейс с API.

```bash
curl -fsS http://127.0.0.1:18088/v1/models
docker compose -f compose.yaml -f compose.llm.yaml up --build -d --wait
```

Если выпуск H1 и веса PP-OCR уже восстановлены, можно вручную подключить их к Compose с уже работающей Qwen. Эта команда не создаёт кластер, сервер модели и мониторинг. Основной сценарий с Kubernetes — `make up`.

```bash
DEID_RELEASE=h1-20261206 docker compose -f compose.yaml -f compose.release.yaml -f compose.ocr.yaml -f compose.llm.yaml up --build -d --wait
```

В [интерфейсе](http://127.0.0.1:8501) выберите «Распознавание сканов» → «VLM · qwen3.5-4b-mlx-4bit», загрузите синтетический PNG, JPEG или PDF со сканом и нажмите «Обезличить». Проверьте числа, адреса и даты по изображению. Модель может дописать или пропустить фрагмент. Движок не переключается на другой автоматически при ошибке.

Сервер работает на самом Mac и слушает только `127.0.0.1:18088`. Контейнер API обращается к нему по `host.docker.internal`. Передача изображений во внешние API не предусмотрена. Чтобы освободить память, завершите сервер через Ctrl+C и запустите базовый вариант Compose.

Нормализация показывает исходник и изменения, а review предлагает фрагменты для скрытия. Правки применяет пользователь. LLM может ошибочно предложить скрыть медицинские данные. Базовое обезличивание не требует LLM.

PP-OCR и H1 подключаются дополнительными `-f compose.ocr.yaml` и `-f compose.release.yaml` перед `up`. **Для логов, перезапуска и остановки используйте тот же набор `-f`, что при запуске.** Для возврата к базовому режиму остановите текущий набор через `down`, затем выполните обычный запуск из начала README.

В простом Compose-режиме LLM-телеметрия хранится во временном каталоге контейнера и теряется при его пересоздании. В полном режиме `make up` база MLflow и артефакты сохраняются в PVC `llm-traces`.

## Настройки

`.env` используется Compose для подстановки переменных. Он не передаёт автоматически любые переменные внутрь контейнеров — это делают соответствующие `compose*.yaml`. Полный список переменных с описаниями и примерами — в [.env.example](.env.example): скопируйте его в `.env` и раскомментируйте нужные строки.

| Переменная | Где действует | По умолчанию / назначение |
|---|---|---|
| `DEID_UI_PORT` | Compose | `8501`, порт интерфейса |
| `DEID_RELEASE` | `compose.release.yaml` | Обязательное имя подготовленного выпуска |
| `DEID_H1_DIR` | `compose.h1.yaml` | Путь к модели без release, режим для разработки |
| `DEID_LLM_URL` | LLM overlay / локальный API | `http://host.docker.internal:18088/v1` в Compose, `http://127.0.0.1:18088/v1` при локальном запуске |
| `DEID_LLM_MODEL` | LLM overlay / локальный API | `qwen3.5-4b-mlx-4bit` |
| `DEID_VLM_ENABLED` | `compose.llm.yaml` | `1` включает чтение изображений, `0` оставляет только текстовые функции модели |
| `DEID_LLM_TIMEOUT` | LLM overlay / локальный API | `90` секунд |
| `DEID_API_URL` | Локальный frontend | `http://127.0.0.1:8000`; в Compose настроен автоматически |
| `DEID_MODEL` | Локальный API | Без значения используются правила B0 |
| `DEID_TESSDATA` | Локальный API | Папка с языковыми файлами Tesseract |
| `DEID_TESS_LANG` | Локальный API и Compose | `rus` по умолчанию в Python, `rus+eng` в контейнерах |
| `DEID_PPOCR_MODEL` | Локальный API | Путь к кириллической ONNX-модели |

Пароли и ключи в Git не добавляйте. Для базового запуска секреты не нужны.

## Разработка без Docker

Этот вариант требует Python **3.12**, [uv](https://docs.astral.sh/uv/getting-started/installation/) и для OCR — Tesseract с языком `rus`. На Windows установите Tesseract отдельно, добавьте его каталог в PATH и проверьте `tesseract --list-langs`. Либо используйте Docker, где русский OCR уже установлен. На Mac Tesseract можно установить через Homebrew, а `rus.traineddata` скачать по расширенной инструкции OCR.

Если Tesseract установлен, но `rus` отсутствует в списке языков, скачайте языковой файл.

macOS:

```bash
mkdir -p artifacts/ocr/tessdata
curl -fL 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/rus.traineddata' -o artifacts/ocr/tessdata/rus.traineddata
export DEID_TESSDATA="$PWD/artifacts/ocr/tessdata"
```

Windows, PowerShell:

```powershell
New-Item -ItemType Directory -Force artifacts/ocr/tessdata | Out-Null
curl.exe -fL "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/rus.traineddata" -o artifacts/ocr/tessdata/rus.traineddata
$env:DEID_TESSDATA = (Resolve-Path artifacts/ocr/tessdata).Path
```

Переменная действует в текущем терминале — запускайте API в нём. Сам исполняемый файл `tesseract` также должен быть доступен через PATH.

Одинаковая установка Python-окружения на macOS и Windows:

```text
uv python install 3.12
uv sync --locked --extra ocr --extra ner --extra api --extra ui --extra neural-ocr
uv run --locked --inexact python -m unittest discover -s tests -v
```

Затем API в первом терминале:

```text
uv run --locked --inexact uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Интерфейс во втором терминале, из той же директории:

```text
uv run --locked --inexact streamlit run frontend/app.py --server.address 127.0.0.1 --server.port 8501 --browser.gatherUsageStats false
```

API-документация — [http://localhost:8000/docs](http://localhost:8000/docs). Для проверки создайте `sample.txt` в UTF-8 с вымышленным текстом из примера. На macOS используйте `curl`, на Windows — **`curl.exe`**, чтобы не вызвать PowerShell alias:

```text
curl.exe -f http://localhost:8000/healthz
curl.exe -f http://localhost:8000/readyz
curl.exe -f -F "file=@sample.txt" http://localhost:8000/api/v1/anonymize
```

На macOS в этих трёх командах замените `curl.exe` на `curl`. API принимает также DOCX, PDF и изображения. Остановка каждого локального процесса — Ctrl+C. Без доступного русского Tesseract readiness/OCR могут не пройти, поэтому установку OCR нужно завершить до проверки.

Полная проверка разработки на Mac или в WSL2 — `make check`, установка hooks — `make hooks`. В обычном PowerShell тот же набор проверок выполняется напрямую:

```text
uv run --locked --inexact ruff check backend frontend infra modeling tests
uv run --locked --inexact ruff format --check backend frontend infra modeling tests
uv run --locked --inexact coverage run -m unittest discover -s tests -v
uv run --locked --inexact coverage report
uv run --locked --inexact coverage xml
uv run --locked --inexact python -m modeling.evaluate
```

В [GitHub Actions](.github/workflows/quality.yaml) настроены проверки pull request и push в main. Локально их можно повторить через `make setup-test` и `make check`. Для полного окружения с PP-OCR используйте `make setup`. Правила веток и слияния — [CONTRIBUTING.md](CONTRIBUTING.md).

## Ограничения и результаты

В [сравнение на 24 публичных страницах](docs/ocr-benchmark.md) входят три движка.

Файл — до 10 МиБ, PDF — до 5 страниц, растр — до 20 мегапикселей, извлечённый текст — до 20 000 символов. Для DOCX дополнительно ограничены распакованный размер и число частей; изображения и сложные элементы DOCX могут быть пропущены с предупреждением. Рукописи, лица, подписи, QR-коды и косвенные идентификаторы не входят в покрытие первой версии. Документы и цитаты не записываются в технические логи.

**Какой движок выбрать.** На [одинаковых публичных страницах](docs/ocr-benchmark.md) у Tesseract наименьшая ошибка на печатном тексте (CER 5,05%, медиана 1,74 с). На рукописях Qwen3.5 выиграла 10 из 12 сравнений, две фотографии модель не дочитала. С учётом отказов CER у Qwen составил 38,75%, у PP-OCR 44,39%. Рукопись нужно сверять с оригиналом построчно. По этим данным нельзя оценить долю скрытых персональных данных.

На внешнем OCR-наборе ru-ocr-benchmark-hard (145 изображений) CER составил 24,46% для Tesseract PSM 3, 20,01% для PSM 6 и 19,41% для текущего PP-OCR. При этом на обычных сканах CER — 8,52%, 7,11% и 16,48% соответственно. Меньше CER — лучше. Это общий OCR-бенчмарк, а не оценка удаления персональных данных из реальных медицинских документов.

В эксперименте 6 декабря на 40 синтетических изображениях полнота скрытия составила:

| Вариант | PNG | JPEG |
|---|---:|---:|
| B0 + Tesseract | 78,57% | 75,89% |
| H1 + Tesseract | 85,71% | 82,14% |
| H1 + PP-OCR | 85,71% | 84,82% |
| H1 + PP-OCR + нормализация + review | 89,29% | 90,18% |

LLM дала ложные предложения по дате исследования и глюкозе. Цели качества в целом не подтверждены; независимой клинической валидации нет. Подробные результаты и процедуры — в [расширенной инструкции](docs/RUNBOOK.md#результаты-общего-сравнения).

### Контроль на новых формах

`make evaluate` проверяет пять коротких примеров B0. Для проверки правил API на 40 других вымышленных документах используйте `make evaluate-control`. При наличии локального выпуска выполните `make evaluate-control DEID_MODEL=artifacts/releases/h1-20261206`.

В этом наборе B0 с контекстом скрыл 252 из 261 поля, H1 с контекстом — 260. В одном документе у H1 осталось ФИО. В Docker API с Tesseract 5.3.0, двумя языками и H1 на чистых PNG скрыто 597 из 630 полей, на ухудшенных JPEG — 584 из 630. [Условия и результаты замеров](docs/ML_Design_Doc.md#ocr-regression).

## Если не запускается

| Симптом | Что проверить |
|---|---|
| `docker` не найден | Установка Docker Desktop и новый терминал после установки |
| Cannot connect to Docker daemon | Docker Desktop запущен; на Windows включены Linux containers / WSL2 |
| Порт занят | `DEID_UI_PORT=8503` в `.env`, повторный запуск, адрес с новым портом |
| Сборка не скачивает зависимости | Интернет, доступ к Docker Hub, GitHub и реестрам пакетов; подробности в выводе сборки |
| API unhealthy | `docker compose logs --tail=100 api`; для H1 проверьте каталог и целостность модели |
| `localhost:8000` не отвечает | В Compose этот порт не опубликован; используйте UI или локальный API |
| PP-OCR недоступен | Overlay OCR подключён, файл весов существует и checksum совпадает, доступны дополнительные модели |
| Модель недоступна после `make up` | Посмотрите `artifacts/stack/qwen.log`, проверьте порт 18088, затем повторите `make up` |
| Qwen недоступна при ручном запуске | Проверьте `make vllm-serve`, ответ `/v1/models`, имя модели и подключение `compose.llm.yaml` |
| `dvc pull` не скачивает модели | Нужен отдельно полученный DVC store и настроенный local remote |
| Вместо изображения вставляется путь | Скопируйте само изображение/скриншот либо загрузите файл через «Файл» |

Для обращения с ошибкой приложите команду запуска и технический лог. Исходные медицинские документы и их содержимое в issue не публикуйте.
