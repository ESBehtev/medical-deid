# Расширенные инструкции и эксперименты

Команды ниже выполняются из корня репозитория. Начните с [главного README](../README.md). Для Makefile и shell-скриптов на Windows используйте WSL2; для Python заменяйте `.venv/bin/python` на `.venv/Scripts/python.exe` при запуске в PowerShell. Эти сценарии необязательны для первого запуска Docker Compose.

## Полный стенд на Apple Silicon

Выполните `make up` из корня проекта и дождитесь строки `Medical De-ID` с адресом интерфейса. Требования и порты перечислены в [README](../README.md#полный-запуск-на-mac-с-apple-silicon). На время загрузки H1 интерфейс ожидает готовности API. Инициализация MLflow может продолжаться ещё несколько минут.

Если запуск прервётся, проверьте состояние и последние сообщения контейнеров.

```bash
docker compose -f compose.yaml -f compose.full.yaml ps -a
docker compose -f compose.yaml -f compose.full.yaml logs --tail=40 api llmflow
tail -n 20 artifacts/stack/qwen.log artifacts/stack/glm.log
```

Команда `make down` остановит сервисы и освободит память, занятую моделями этого стенда. Для повторного запуска используйте `make up`. Веса и тома сохранятся. Если модель запущена вручную, её процесс нужно контролировать отдельно.

## Замеры API в Docker

Бенчмарк выполняет по 100 последовательных запросов на формат после трёх прогревочных. TXT и DOCX создаются из одного вымышленного текста. Для OCR передай синтетический PDF без текстового слоя. Отчёт содержит p95 полного HTTP-запроса, p95 внутри API, число ошибок, пропускную способность последовательного прогона и контрольные суммы файлов. Пик памяти cgroup включает запуск API, прогрев и все форматы.

```bash
docker compose -p medical-deid-perf -f compose.yaml -f compose.benchmark.yaml up --build -d --wait api
python3 infra/benchmark.py --pdf artifacts/clinical/scans/clinical-001.pdf --output artifacts/perf/b0.json
docker compose -p medical-deid-perf -f compose.yaml -f compose.benchmark.yaml exec -T api cat /sys/fs/cgroup/memory.peak
docker compose -p medical-deid-perf -f compose.yaml -f compose.benchmark.yaml down
```

Для H1 добавь `-f compose.h1.yaml` к командам Compose и укажи `artifacts/perf/h1.json` для отчёта. Порт бенчмарка 18512 открыт только на localhost. Чтобы его заменить, задай `DEID_BENCH_PORT` и передай такой же адрес через `--url`.

## Локальный API

```bash
make setup
DEID_TESSDATA="$PWD/artifacts/ocr/tessdata" .venv/bin/uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

Для OCR нужен Tesseract с языком `rus`. Если язык установлен системно, `DEID_TESSDATA` можно опустить. По умолчанию работает B0 с дополнительными контекстными правилами. Через `DEID_MODEL` можно указать пакет spaCy или локальную экспериментальную модель H1.

```bash
curl -fsS http://127.0.0.1:8000/healthz
curl -fsS http://127.0.0.1:8000/readyz
curl -fsS -F 'file=@artifacts/clinical/scans/clinical-001.pdf' http://127.0.0.1:8000/api/v1/anonymize
```

Передай синтетический TXT, DOCX, PNG/JPEG или PDF. Ответ содержит исходный и обработанный текст и диапазоны найденных сущностей. Проверь результат вручную перед использованием. API обрабатывает запрос синхронно и не пишет документы или извлечённый текст в логи. Ограничения: 10 МиБ на файл, 5 страниц PDF, 20 Мп на изображение или растр страницы, 20 000 символов, до 32 МиБ и 1000 частей для распакованного DOCX.

Для DOCX извлекаются абзацы и таблицы по порядку документа, затем подключённые колонтитулы. Встроенные изображения, текстовые поля, комментарии, сноски и удалённый текст не извлекаются. При наличии таких элементов интерфейс предупреждает о пропуске. Исходный DOCX остаётся исходником. Результат можно скачать в TXT.

## Веб-интерфейс

Оставь API запущенным. Во втором терминале из корня проекта:

```bash
make setup
.venv/bin/streamlit run frontend/app.py --server.address 127.0.0.1 --server.port 8501 --browser.gatherUsageStats false
```

Открой `http://127.0.0.1:8501`. Вариант «Файл» принимает TXT, DOCX, PDF, PNG и JPEG. Для вставки скопируй текст или сам скриншот, выбери «Буфер обмена», кликни по полю и нажми `⌘V` на Mac или `Ctrl+V`. DOCX и PDF выбирай как файл. После обработки сравни исходник с результатом, внеси правки и отметь проверку для скачивания TXT. Кнопка «Очистить сеанс» сбрасывает загрузку и результат.

URL сервиса настраивается через `DEID_API_URL`, по умолчанию `http://127.0.0.1:8000`. Интерфейс отправляет файл со стороны сервера Streamlit. Для Compose адрес можно заменить на имя сервиса API.

## Результат первой проверки

На пяти примерах для разработки B0 правильно обнаружил 8 из 9 сущностей, лишних находок не было. Пропущено ФИО в косвенном падеже в свободном тексте без подписи поля. Этот пример оставлен для сравнения с NER. Маленький набор проверяет запуск и расчёт метрик. Для приёмки нужен отдельный размеченный тестовый набор.

## Текстовый бенчмарк Meddies

Русская часть [Meddies PII v2](https://huggingface.co/datasets/Meddies/meddies-pii-v2), CC BY-NC 4.0. Импорт закреплён на ревизии и проверяет контрольную сумму исходного файла. Подготовка проверяет границы аннотаций, отбрасывает повреждённые записи и делит типы документов между train и validation. Это проверка переноса на другие форматы, а не случайная выборка. В validation попали два типа: HL7 и журналы портала пациента.

```bash
make setup
.venv/bin/python -m modeling.meddies download --source artifacts/meddies/russian.parquet
.venv/bin/python -m modeling.meddies prepare --source artifacts/meddies/russian.parquet --output artifacts/meddies/prepared
.venv/bin/python -m modeling.meddies evaluate --input artifacts/meddies/prepared/validation.jsonl --output artifacts/meddies/b0-validation.json
.venv/bin/python -m modeling.meddies evaluate --input artifacts/meddies/prepared/validation.jsonl --output artifacts/meddies/b1-validation.json --model ru_core_news_sm
```

Для `prepare` и `evaluate` сеть не нужна после установки зависимостей. Для B1 `make setup` устанавливает spaCy и `ru_core_news_sm` из lock-файла. Можно передать путь к локальной модели через `--model`. В контейнере входные данные можно подключить только для чтения, а отчёт записывать в отдельный том. Исходные и подготовленные данные остаются в `artifacts/`.

На validation B0 дал строгие precision 84,30%, recall 19,35%, F1 31,47% для `PERSON`, `PHONE` и `EMAIL`. Другие классы Meddies и итоговый семиклассовый тест в этот замер не входят.

### Разбор ошибок и дообучение H1

```bash
.venv/bin/python -m modeling.error_analysis --report artifacts/meddies/b1-validation.json --input artifacts/meddies/prepared/validation.jsonl
.venv/bin/python -m modeling.train --input artifacts/meddies/prepared/train.jsonl --output artifacts/meddies/h1-seed42 --seed 42 --epochs 1 --limit 800
.venv/bin/python -m modeling.meddies evaluate --input artifacts/meddies/prepared/validation.jsonl --output artifacts/meddies/h1-validation.json --model artifacts/meddies/h1-seed42
```

Для H1 берём 800 записей из train после перемешивания с seed 42. Если ФИО не совпадает с границами токенов, начинается или заканчивается пробельным токеном либо пересекается с другим ФИО, запись пропускается и учитывается в `experiment.json`. Обновляются только компоненты `tok2vec` и `ner`. Разбор ошибок выводит счётчики по типам документов и классам, без текста. Обучение и оценка работают без сети после установки окружения и подготовки данных.

### Отдельная проверка на учебных медбланках

Из четырёх шаблонов генерируются 200 размеченных текстов, включая 20 без персональных данных. Для первых 100 документов создаются PNG и ухудшенные JPEG. Для первых пяти есть также PDF с изображением страницы, пригодные для будущей проверки загрузки. Набор не использовался при обучении Meddies. Его шаблоны и синтетические значения ограничивают переносимость результатов.

```bash
make setup
.venv/bin/python -m modeling.clinical_test --root artifacts/clinical generate --font '/System/Library/Fonts/Supplemental/Arial.ttf'
.venv/bin/python -m modeling.clinical_test --root artifacts/clinical evaluate --output artifacts/clinical/h1-text-ocr.json --model artifacts/meddies/h1-seed44 --tessdata artifacts/ocr/tessdata
```

Для Linux или контейнера передай через `--font` доступный TTF со знаками кириллицы. Для воспроизведения тех же растров нужен тот же файл шрифта, его checksum сохраняется в манифесте. Без `--model` оценивается B0, для B1 укажи `ru_core_news_sm`. Флаг `--pages` сокращает OCR-прогон. CER измеряется по тексту после нормализации пробелов. Для полноты скрытия эталонная сущность с потерянными или заменёнными OCR символами считается пропуском OCR. Если символы читаются, но закрыты не все, это пропуск детектора. Автоматическое выравнивание может ошибаться на повторяющихся фрагментах. OCR-прогон оценивает PNG и JPEG.

### Проверка текущих правил API

Чтобы повторить замер качества с текущими правилами и тем же способом OCR, что в API, добавь `--serving`:

```bash
.venv/bin/python -m modeling.clinical_test --root artifacts/clinical evaluate --serving --tessdata artifacts/ocr/tessdata --output artifacts/clinical/b0-serving.json
.venv/bin/python -m modeling.clinical_test --root artifacts/clinical evaluate --serving --tessdata artifacts/ocr/tessdata --model artifacts/meddies/h1-seed44 --output artifacts/clinical/h1-serving.json
```

Этот прогон использует локальный Tesseract. Версия и контрольная сумма языкового файла записываются в отчёт. Учебный набор состоит из четырёх шаблонов и служит для сравнения двух режимов.

### Сравнение языков и отдельный контроль текстов

Контрольные тексты создаются в памяти из [четырёх шаблонов](../modeling/control_forms.py). Подготовка данных не требуется. Отчёт включает SHA-256 набора, число документов с неполным скрытием, строгие метрики и полное скрытие по каждому классу. Смена форм требует новой версии набора.

```bash
make evaluate-control
make evaluate-control DEID_MODEL=artifacts/releases/h1-20261206
```

Для парного сравнения OCR нужны `artifacts/clinical/test.jsonl`, сканы, выпуск H1 и файлы `rus.traineddata`, `eng.traineddata`. На Mac английский файл обычно установлен вместе с Homebrew Tesseract. Можно скопировать его в каталог с русской моделью из `$(brew --prefix)/share/tessdata/eng.traineddata`. Сверьте хеши и версию Tesseract в двух отчётах. Для запуска из корня проекта в Bash или Zsh:

```bash
out="$(mktemp -d)"
for lang in rus rus+eng; do
  DEID_TESS_LANG="$lang" .venv/bin/python -m modeling.clinical_test \
    --root artifacts/clinical evaluate --serving --pages 100 \
    --tessdata artifacts/ocr/tessdata --model artifacts/releases/h1-20261206 \
    --output "$out/h1-$lang.json"
done
printf 'Отчёты в %s\n' "$out"
```

Ошибки OCR и детектора считаются отдельно. Метрика `pages_with_incomplete_mask` показывает, на скольких страницах хотя бы один идентификатор не получил полного зачёта. Если на странице есть оба вида ошибок, она учитывается один раз.

<a id="api-quality"></a>

### Качество работающего API

Нужны окружение `make setup-test`, подготовленный выпуск H1 и синтетические сканы в `artifacts/clinical/scans`. Тестовый проект Compose публикует только API на loopback. Его можно запустить рядом с интерфейсом. Для VLM предварительно запустите `make vllm-serve`.

```bash
export DEID_RELEASE=h1-20261206
compose_quality() {
  docker compose -p medical-deid-quality -f compose.yaml -f compose.release.yaml \
    -f compose.ocr.yaml -f compose.llm.yaml -f compose.benchmark.yaml "$@"
}
compose_quality up -d --build --wait api
mkdir -p artifacts/reviews
.venv/bin/python -m infra.api_quality --pages 100 > artifacts/reviews/tesseract.json
.venv/bin/python -m infra.api_quality --pages 10 --engine tesseract > artifacts/reviews/tesseract-small.json
.venv/bin/python -m infra.api_quality --pages 10 --engine vlm > artifacts/reviews/vlm-small.json
compose_quality down
```

Уберите `-f compose.ocr.yaml`, если не подготовлены веса PP-OCR. Для сравнения этого движка задайте `--engine ppocr`. Без `--pages` проверяются только 40 контрольных и 200 исходных текстов. При `--pages N` к ним добавляются первые N оригиналов в двух вариантах. Для сравнения движков N должен совпадать. Две последние команды оценки повторяют [опыт с Qwen и Tesseract](ML_Design_Doc.md#vlm-comparison) на десяти парах сканов.

Отчёт не содержит документов. Он показывает долю полностью скрытых полей, потери OCR, ошибки детектора по категориям, CER и медиану времени обработки API. Счётчик `documents_with_number_changes` сравнивает последовательности групп цифр до и после OCR. Даже изменение пробелов внутри номера может изменить группировку. Это повод для проверки, а не число клинических ошибок.

Отдельно проверяйте остатки в итоговом тексте. `exposed_occurrences` считает все видимые копии различных эталонных значений без учёта регистра и пробелов. Граница маски разрывает строку поиска. `documents_with_exact_residual` учитывает документ один раз. `documents_with_fragment` отмечает документы с четырьмя и более подряд идущими видимыми буквами или цифрами одного поля по символьному выравниванию. Это сигнал для проверки. Одинаковые значения, совпадения цифр и ошибки выравнивания могут ввести в заблуждение. `documents_with_residual_signal` объединяет обе группы без двойного подсчёта.

## Проверка OCR на русских страницах

[Публичные оригиналы и рукописи](ocr-benchmark.md) проверяют три движка на одних и тех же 24 страницах. После `make setup-test` выполните `.venv/bin/python -m modeling.external_ocr prepare --download`, затем `.venv/bin/python -m modeling.external_ocr compare --output docs/benchmarks/ocr-real-v1`. Для пересчёта уже сохранённых результатов GPU не требуется. Ниже приведён отдельный исторический опыт с Tesseract на 145 изображениях.

Используется [ru-ocr-benchmark-hard](https://huggingface.co/datasets/metrika-labs/ru-ocr-benchmark-hard), конфигурация `pages`, набор `test` (Apache-2.0). Скрипт считает micro-CER: число посимвольных правок, делённое на длину эталонного текста. Перед сравнением нормализуются Unicode и пробелы, регистр и пунктуация сохраняются. Результат показывает качество распознавания страниц. Для оценки скрытия персональных данных нужен отдельный меднабор с разметкой сущностей.

Установи Tesseract, если его ещё нет (`brew install tesseract` на Mac). Из корня проекта:

```bash
make setup
mkdir -p artifacts/ocr/tessdata
curl -fL 'https://huggingface.co/datasets/metrika-labs/ru-ocr-benchmark-hard/resolve/refs%2Fconvert%2Fparquet/pages/test/0000.parquet' -o artifacts/ocr/pages.parquet
curl -fL 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/rus.traineddata' -o artifacts/ocr/tessdata/rus.traineddata
.venv/bin/python -m modeling.ocr_benchmark --download-images --limit 3
.venv/bin/python -m modeling.ocr_benchmark --download-images
```

Файл Parquet содержит эталонный текст и ссылки на изображения. Скрипт скачивает изображения по указанной в наборе ревизии и хранит их в `artifacts/ocr/images/`. После скачивания весь прогон можно повторить без сети и без `--download-images`. Каталог `artifacts/` исключён из Git. Отчёт выводится в JSON с версиями и контрольными суммами файлов. При первом запуске общее время включает загрузку изображений.

### Выбор OCR для сканов

В Streamlit доступны Tesseract, настроенный PP-OCRv6 с кириллическим распознавателем и VLM при успешной проверке модели в `/v1/models`. Выбор применяется к изображениям и сканам PDF.

Для PP-OCR скачайте публичные веса в локальный каталог артефактов:

```bash
mkdir -p artifacts/ocr
curl -fL https://huggingface.co/metrika-labs/PP-OCRv6_tiny_rec_cyrillic_onnx/resolve/97605e1/inference.onnx -o artifacts/ocr/ppocrv6-tiny-cyrillic.onnx
docker compose -f compose.yaml -f compose.h1.yaml -f compose.ocr.yaml up -d --build
```

Контрольная сумма SHA-256 весов:
`d804d23767efd82e188f591d77589d213d102a759785436c89ae6afb88721d05`.
Веса подключаются только для чтения. Для локального Python установите
`uv sync --extra api --extra neural-ocr` и задайте
`DEID_PPOCR_MODEL=artifacts/ocr/ppocrv6-tiny-cyrillic.onnx`.

API принимает параметр запроса `ocr_engine=tesseract` или `ocr_engine=ppocr`:

```bash
curl -f 'http://127.0.0.1:8000/api/v1/anonymize?ocr_engine=ppocr' -F 'file=@sample.png'
```

Этот адрес используется при локальном запуске API. В Compose API доступен
внутри сети сервисов. PP-OCR запускается отдельным процессом с общим лимитом
времени обработки документа. Время первого запуска включает загрузку моделей
в память. Ошибка загрузки весов возвращает `ocr_unavailable`.

### Конфигурация эксперимента

Параметры H1 находятся в `configs/experiments/h1.toml`. Пути в конфигурации
задаются относительно корня проекта. Подготовьте данные по инструкции выше,
затем выполните из корня:

```bash
make experiment PYTHON=.venv/bin/python
```

Команда обучает модель и оценивает её на validation. Каталог
`artifacts/experiments/h1-seed42` содержит модель, копию конфигурации,
метрики, логи этапов и `run.json` со статусом, Git commit и SHA-256 входных данных.
Для нового прогона укажите новый `EXPERIMENT_OUTPUT`; существующий каталог
защищён от перезаписи. Другую конфигурацию можно передать через
`EXPERIMENT_CONFIG`. TOML читается стандартной библиотекой Python 3.12.

### Версии данных и моделей

DVC фиксирует подготовленный Meddies, модель H1 seed44 для Compose и
кириллические веса PP-OCR. Файлы версий находятся в `versions/*.dvc`.
В проекте используется `core.no_scm` для совместимости с SHA-256 Git.
Файлы версий коммитятся обычными командами Git.

На этой машине хранилище находится рядом с проектом в
`../.medical-deid-dvc`. Настройка адреса локальная:

```bash
.venv/bin/dvc remote add --local -d local-store ../.medical-deid-dvc
make artifacts-pull
make artifacts-status
```

На другой машине скопируйте это хранилище и задайте его путь той же командой.
После переключения Git-версии выполните `make artifacts-pull`.
GitHub хранит файлы версий; доступ к самим артефактам обеспечивает DVC-хранилище.

После изменения данных или моделей выполните `.venv/bin/dvc commit versions/<имя>.dvc`,
затем `.venv/bin/dvc push` и закоммитьте обновлённый файл версии.

### MLflow

`make experiment` записывает прогон в локальный MLflow. Сохраняются параметры
обучения, версии данных, Git commit, общие и поклассовые метрики validation,
потери по эпохам, модель и логи. Файл `mlflow.json` в каталоге прогона
содержит его идентификатор. При ошибке прогон получает статус Failed.

```bash
make experiment PYTHON=.venv/bin/python EXPERIMENT_OUTPUT=artifacts/experiments/h1-tracked
make mlflow-ui
```

Открой http://127.0.0.1:5001, эксперимент `medical-deid`.
Для остановки интерфейса нажми Ctrl+C. База и артефакты лежат в
`artifacts/mlflow/`. Адрес хранилища и имя эксперимента можно задать
переменными `MLFLOW_TRACKING_URI` и `MLFLOW_EXPERIMENT_NAME`.
Запуск без трекинга доступен через `EXPERIMENT_FLAGS=`.

### Выпуск модели для API

Для `compose.release.yaml` и Kubernetes нужен проверяемый `release.json`. Включено `DEID_REQUIRE_RELEASE=1`. Загрузчик сверяет суммы файлов и указанную версию `DEID_RELEASE` до инициализации spaCy. Для работы с исходным каталогом модели предусмотрен отдельный экспериментальный `compose.h1.yaml`.

Завершённый эксперимент можно выпустить под отдельной версией:

```bash
make release PYTHON=.venv/bin/python EXPERIMENT_OUTPUT=artifacts/experiments/h1-tracked RELEASE_VERSION=h1-20261206
DEID_RELEASE=h1-20261206 docker compose -f compose.yaml -f compose.release.yaml up -d --build --wait
```

Команда сохраняет копию модели в `artifacts/releases/<версия>`.
В `release.json` записаны версия, параметры исходного прогона, метрики,
ссылка на MLflow и SHA-256 каждого файла. Повторный выпуск с той же версией
отклоняется. API проверяет целостность при загрузке и возвращает версию
в `model_version` и `/readyz`.

Версия фиксируется отдельным DVC-указателем в `versions/`.
После восстановления артефактов через `make artifacts-pull` задайте
`DEID_RELEASE` и выполните команду Compose выше. Для возврата к предыдущему
выпуску задайте его версию и повторите команду. Для прежней H1 seed44:

```bash
docker compose -f compose.yaml -f compose.h1.yaml up -d --wait
```

Публикация подтверждает воспроизводимость артефакта и его загрузку.
Решение о достижении целей качества принимается по результатам оценки.

### Локальный Kubernetes на Mac M1

Используется отдельный kind-кластер `medical-deid` в Docker.
Для первого запуска нужны Docker Desktop, kubectl и kind для ARM64:

```bash
mkdir -p artifacts/tooling
curl -fL https://kind.sigs.k8s.io/dl/v0.33.0/kind-darwin-arm64 -o artifacts/tooling/kind
chmod +x artifacts/tooling/kind
./artifacts/tooling/kind create cluster --config infra/k8s/kind.yaml --name medical-deid --kubeconfig artifacts/tooling/kubeconfig --wait 120s
make artifacts-pull
make k8s-build
make k8s-up
make k8s-status
make k8s-ui
```

При первом запуске `infra/k8s/app.yaml` создаёт PVC `llm-traces` для API. В манифесте мониторинга тот же том подключается к llmflow. Проверьте, что `kubectl --kubeconfig artifacts/tooling/kubeconfig -n medical-deid get pvc llm-traces` показывает Bound. В Terraform блок moved сохраняет адрес существующего тома при переходе из monitoring в app. После изменения ConfigMap применяйте конфигурацию через Terraform, хеш настроек в шаблоне пода инициирует обновление.

Интерфейс доступен на http://127.0.0.1:8502, пока работает port-forward.
API доступен frontend внутри кластера по `http://api:8000`.
Настройки вынесены в ConfigMap.
Секреты этому локальному запуску не требуются: объект Secret `medical-deid`
описан в `infra/k8s/secret.yaml` без значений — ключи задаются командой
`kubectl create secret generic` на машине оператора, в репозиторий они не
попадают. Только API ссылается на Secret с `optional: true`, поэтому
кластер работает и без него. Kubeconfig хранится в игнорируемом каталоге артефактов.

Внешний доступ оставлен как ClusterIP с port-forward (`make k8s-ui` для
интерфейса и аналогичные команды для Grafana и Prometheus). Это локальный
учебный кластер на одном компьютере: порты наружу не публикуются, а kind
не имеет LoadBalancer по умолчанию. Добавление NodePort или Ingress дало бы
доступ извне без аутентификации, что для сервиса с медицинскими
(пусть и синтетическими) данными избыточно. Если понадобится доступ с
другого устройства, безопаснее туннель SSH, чем открытый порт.

В образ API включаются выбранный выпуск H1 и веса PP-OCR.
Версию можно задать перед сборкой через `DEID_RELEASE`; по умолчанию
`h1-20261206`. Проверка SHA-256 выпуска выполняется перед сборкой
и при загрузке API. Для обоих сервисов заданы requests/limits,
startup/readiness/liveness probes. Один экземпляр каждого сервиса
рассчитан на локальную учебную нагрузку.

```bash
kubectl --kubeconfig artifacts/tooling/kubeconfig -n medical-deid logs deployment/api
make k8s-down
./artifacts/tooling/kind delete cluster --name medical-deid --kubeconfig artifacts/tooling/kubeconfig
```

`k8s-down` удаляет приложение из этого кластера.
Последняя команда удаляет сам учебный кластер.

### Terraform, доставка и откат

Terraform управляет ресурсами из `infra/k8s/app.yaml`.
Установите Terraform 1.17.3 ARM64 в `artifacts/tooling/terraform`.
После первого запуска Kubernetes импортируйте существующее приложение:

```bash
make delivery-init
```

Команда сохраняет текущие образы под отдельными тегами и импортирует ресурсы
в Terraform. State, параметры текущего и предыдущего выпусков хранятся локально
в `artifacts/terraform/`. Этот каталог нужно сохранить вместе с DVC-хранилищем.

После merge или выбора Git tag обновление запускается локально:

```bash
git switch main
git pull --ff-only
make check
make artifacts-pull
make deploy
```

Рабочая копия перед доставкой должна быть закоммичена. Теги образов включают
Git commit и контрольную сумму выпуска модели. Сборка загружает образы в kind,
Terraform применяет изменения, затем проверяются rollout и запрос обезличивания.
При ошибке применения или проверки выполняется возврат к сохранённым образам.

```bash
make rollback
```

Команда возвращает предыдущую успешную версию и повторяет проверки.
Для повторной доставки уже собранного выпуска используются его локальные образы.
Новые снимки `current.json` и `previous.json` содержат теги API и frontend и данные ConfigMap `medical-deid`. Terraform пересчитывает аннотацию `medical-deid/config-hash` и обновляет Pod при изменении этих параметров. При принятии существующей установки начальное значение берётся из кластера. Старые снимки без `app_config` восстанавливают только образы. Состояние PVC, Secret, манифесты мониторинга и прочие изменения инфраструктуры таким способом не откатываются. `KIND_CLUSTER` должен совпадать с именем кластера в выделенном `artifacts/tooling/kubeconfig`.

После импорта используйте `make deploy` и `make rollback` для обновлений.
Прямой `k8s-up` предназначен для первоначального развёртывания.
Автоматического запуска доставки в GitHub пока нет.

### Проверка доставки 28 декабря 2026 года

В отдельном kind на Mac подготовлены два локальных снимка приложения с разными тегами и таймаутами. Префикс образов заменён в тестовой копии для изоляции. Через `infra.delivery` выполнены `adopt`, `deploy` и `rollback`. После импорта Terraform изменил семь ресурсов и добавил десять. Для каждой смены версии обновились четыре ресурса. Для этого опыта выделены собственные kubeconfig и Terraform state.

| Проверка | До обновления | После deploy | После rollback |
|---|---|---|---|
| Образ API, начало идентификатора | `11affb5a380c` | `e6a2e8200589` | `11affb5a380c` |
| `DEID_LLM_TIMEOUT` | 85 с | 90 с | 85 с |
| Начало хеша конфигурации | `ec04af1344dd` | `843a5193695b` | `ec04af1344dd` |
| Версия модели | `h1-20261206` | `h1-20261206` | `h1-20261206` |
| Готовые службы | 5/5 | 5/5 | 5/5 |

Снимки тегов образов, готовности и хеша конфигурации до обновления и после отката совпали. Внутри Pod проверено значение 85 с. Повторный `terraform plan -detailed-exitcode` завершился с кодом 0. Веса H1 на обоих этапах одинаковые, переход между двумя обученными моделями не проверялся.

Из Pod интерфейса после возврата отправлены учебные TXT и PDF. TXT с неразрывным пробелом обработан за 38 мс. В двухстраничном PDF через Tesseract обнаружены 14 фрагментов, обе даты рождения скрыты, длительность 5 117 мс. Запросы вернули HTTP 200 и попали в разные серии гистограммы. Это одиночные проверки, по ним нельзя оценивать p95. Оба запроса выполнены без работающего vLLM. В Grafana ответил `/api/health`, в Prometheus все пять правил имели состояние `ok`.

При импорте второго образа свободное место внутри виртуальной машины Docker временно снизилось до нуля. Для воспроизведения закладывайте запас на распаковку и одновременное хранение двух версий.

### Prometheus и Grafana

Мониторинг разворачивается через Terraform вместе с `make deploy`.
Prometheus собирает `/metrics` API раз в 10 секунд.
Grafana получает источник данных и дашборд Medical de-identification
из ConfigMap автоматически.

```bash
make grafana-ui
# В другом терминале
make prometheus-ui
```

Grafana доступна на http://127.0.0.1:3000, Prometheus — http://127.0.0.1:9090.
Локальная Grafana открывает анонимный просмотр дашборда с ролью Viewer.
Доступ с Mac идёт через port-forward на loopback.

Дашборд показывает доступность API, частоту запросов, ошибки HTTP,
p95 задержки, найденные типы сущностей, распределение длины текста,
число OCR-документов и память процесса API. Содержимое документов,
имена файлов и идентификаторы запросов в метрики не включаются.
Эти агрегаты описывают работу системы, качество обезличивания оценивается
отдельными размеченными тестами.

В Prometheus заданы правила DeidAPIDown (1 минута недоступности),
DeidHighErrorRate (больше 5% серверных ошибок в течение 2 минут)
и три правила задержки по режиму обработки. Для `DeidSlowText` порог p95 равен 3 с, для `DeidSlowOCR` — 30 с отдельно по Tesseract и PP-OCR, для `DeidSlowVLM` — 120 с. Окно составляет 5 минут, превышение должно длиться 2 минуты. Порог VLM отслеживает её технический лимит. Учебная цель для OCR в разделе 1.7 остаётся 30 с.
Их состояние видно на странице Alerts. Внешние уведомления пока не настроены.
Для данных Prometheus и Grafana выделены PVC по 1 ГиБ, история Prometheus —
7 дней. Удаление namespace или kind-кластера удаляет локальное хранилище.

### Поиск запроса в логах

Streamlit создаёт `request_id` и передаёт его в заголовке `X-Request-ID`.
API возвращает тот же идентификатор в заголовке и JSON, включая ошибки.
При прямом вызове можно передать 32 строчные шестнадцатеричные цифры;
некорректный идентификатор заменяется новым.

События frontend: `request_sent`, `response_received`,
`request_transport_error`. События API: `request_started`,
`inference_completed`, `request_failed`, `request_finished`.
В логах сохраняются технические поля и идентификатор запроса.

```bash
kubectl --kubeconfig artifacts/tooling/kubeconfig -n medical-deid logs deployment/frontend --since=10m | rg '<request_id>'
kubectl --kubeconfig artifacts/tooling/kubeconfig -n medical-deid logs deployment/api --since=10m | rg '<request_id>'
```

Идентификатор виден в результате обработки и сообщении об ошибке интерфейса.
Он служит для связи событий, в метрики Prometheus не добавляется.

### LLM-контроль и нормализация OCR

Запрос `GET /readyz?probe_inference=true` дополнительно проверяет доступность выбранного имени модели на локальном `/v1/models`. Обычная проба `/readyz` не обращается к vLLM. При `vlm_truncated` выберите другой движок и повторите загрузку. После принятия нормализации доступны исходная транскрипция и предупреждение о сверке с изображением. Скачивание требует повторного подтверждения.

Команда `make llm-evaluate` выполняет восемь проверок в строгом режиме. Сначала сохраняется JSON, затем при любом провале команда возвращает ненулевой код. Локальный прогон 27 декабря дал 8/8 на Qwen и 0/8 при намеренном отключении сервера. Для проверки отключённого сервера используйте отдельное имя `LLM_REPORT`. В Makefile, Docker и манифестах Kubernetes телеметрия MLflow отключена. При прямом запуске Python задайте `export MLFLOW_DISABLE_TELEMETRY=true`.

[Инструкция для Apple Silicon](../README.md#подключение-llm) описывает установку vLLM Metal и Qwen3.5-4B. Основной API и среда модели разделены. Для запуска сервера используйте `make vllm-serve`. После загрузки весов проверьте `curl -fsS http://127.0.0.1:18088/v1/models`.

В Compose и в ConfigMap Kubernetes адрес сервера задаёт `DEID_LLM_URL=http://host.docker.internal:18088/v1`. При запуске Python на Mac укажите `http://127.0.0.1:18088/v1`. Имя сервиса задаёт `DEID_LLM_MODEL=qwen3.5-4b-mlx-4bit`, чтение изображений включает `DEID_VLM_ENABLED=1`. В Kubernetes команда `make llm-ui` открывает интерфейс MLflow. Время ответа на текст ограничивает `DEID_LLM_TIMEOUT`, на документ в режиме VLM отведено 120 секунд.

После OCR кнопка «Предложить нормализацию OCR через LLM» показывает исходник,
предложенный текст и diff. Допускаются изменения пробелов и подмена визуально близких букв. Изменения чисел и маркеров отклоняются.
Применение запускает обезличивание заново. Исходный OCR остаётся в сеансе.

Для результата доступна кнопка «Проверить остаточные данные с LLM».
Предложения содержат проверенные диапазоны точных цитат. Их можно принять,
скрыть и запустить проверку повторно. При изменении текста старые предложения
теряют актуальность. Оценка «полезны/ошибочны» записывается как feedback.

LLM ограничена 4000 символами входа, размером ответа и временем обработки.
Одновременно выполняется один вызов на процесс API. Невалидный ответ,
неоднозначная/выдуманная цитата, пересекающиеся диапазоны отклоняются.
Промпты в `backend/prompts/` версионируются и отделяют инструкции от документа.
Инструкции внутри документа рассматриваются как данные. Решение о применении
правок принимает пользователь, качество медицинского текста проверяется вручную.

MLflow LLMOps доступен на http://127.0.0.1:5002, эксперимент `deid-llm`.
В Runs и Traces сохраняются версия и текст системного промпта, модель,
request_id, задержка, количество токенов, число находок и feedback.
Документы и цитаты в телеметрию не записываются. External API cost равна нулю
для локального runtime; стоимость ресурсов Mac отдельно не рассчитывается.
SQLite и артефакты хранятся на PVC `llm-traces`.

Версионный синтетический evaluation-набор и его запуск:

```bash
DEID_LLM_URL=http://127.0.0.1:18088/v1 make llm-evaluate LLM_REPORT=artifacts/llm/vllm-evaluation.json
```

Отчёт команды выше находится в `artifacts/llm/vllm-evaluation.json`. Параметр `LLM_REPORT` позволяет сохранить предыдущий результат.

Версии промптов выбираются через `DEID_REVIEW_PROMPT` (`review-v1`, `review-v2` или
`review-v3`) и `DEID_NORMALIZE_PROMPT` (`normalize-v1`).
В каждом ответе, MLflow run и trace фиксируются имя версии и SHA-256 текста.
Старые файлы сохраняются. Новые изменения промпта оформляются новой версией.

В MLflow Prompt Registry зарегистрированы `deid-review/1`,
`deid-review/2`, `deid-review/3` и `deid-normalize/1`. При регистрации проверяется,
что существующая версия содержит тот же текст.
MLflow-контейнер ограничен 1536 МиБ, job executor отключён.
На локальной Qwen3.5-4B через vLLM 27 декабря пройдены все 8 текстовых проверок. В исходном эксперименте на Qwen3 8B результат составил 7 из 8. Этот набор использовался при разработке подсказок.

Review-v3 исключает уже скрытые маркеры и уточняет поиск искажённых OCR email.

### Проверка секретов

Для аудита используется Gitleaks 8.30.1. Бинарный файл для macOS ARM64
из официального release помещается в `artifacts/tooling/gitleaks`.

```bash
make secrets
```

Команда проверяет все доступные Git refs и текущие отслеживаемые файлы,
редактирует найденные значения в отчётах и завершает работу с ошибкой
при новых срабатываниях. Отчёты сохраняются в `artifacts/tooling/secrets-*.json`.
Два исторических срабатывания на URL внутреннего smoke-теста разобраны
в `.gitleaksignore`; текущая строка имеет точечную аннотацию.
Локальные `.env*`, kubeconfig, Terraform state и конфигурация DVC remote
исключены из Git. Пример `.env.example` разрешён.

### Общее сравнение конвейеров

`configs/experiments/final.toml` задаёт 20 учебных бланков из разных частей
набора. Каждый оценивается в PNG и ухудшенном JPEG. Сравниваются B0/Tesseract,
H1/Tesseract, H1/PP-OCR и H1/PP-OCR с нормализацией, review либо обоими этапами.

```bash
DEID_LLM_URL=http://127.0.0.1:18088/v1 make compare-final
```

Каталог вывода должен быть новым; его можно задать через `COMPARISON_OUTPUT`.
В нём сохраняются конфигурация, промежуточный прогресс и `report.json`
с происхождением данных, метриками и временем. Используются функции serving.
OCR выполняется один раз для изображения/движка, повторные варианты используют
тот же результат и измеренное время этапа. LLM-review одинакового текста
также разделяет ответ между вариантами.

Автоматически применяются все валидные предложения LLM, чтобы измерить их
потенциальный эффект. Продуктовый интерфейс по-прежнему требует ручного принятия.
Ошибки LLM учитываются отдельно, при них остаётся результат основного детектора.
Полнота полного скрытия считается строго относительно исходной разметки;
потери OCR остаются ошибками. Доля скрытых сохранившихся символов персональных
данных приводится отдельно. Лишнее скрытие и потери неперсонального текста
измеряются по посимвольному выравниванию, семантическую сохранность они не доказывают.
Это набор разработки, использованный в error analysis; независимую клиническую
оценку он не заменяет. Время измеряется локально на Mac после загрузки модели.


### Результаты общего сравнения

| Вариант | Полное скрытие PNG | Полное скрытие JPEG | Медиана этапов, с | Лишнее скрытие PNG/JPEG |
|---|---:|---:|---:|---:|
| B0 + Tesseract | 78.57% | 75.89% | 0.34 | 0.00% / 0.00% |
| H1 + Tesseract | 85.71% | 82.14% | 0.36 | 0.00% / 0.00% |
| H1 + PP-OCR | 85.71% | 84.82% | 1.61 | 0.00% / 0.00% |
| H1 + PP-OCR + нормализация | 87.50% | 88.39% | 11.34 | 0.00% / 0.00% |
| H1 + PP-OCR + review | 87.50% | 86.61% | 2.43 | 0.64% / 0.00% |
| H1 + PP-OCR + нормализация + review | 89.29% | 90.18% | 12.35 | 0.64% / 0.00% |

Сравнение выполнено локально на Mac на 20 учебных бланках, каждый в PNG и ухудшенном JPEG (40 изображений, 240 результатов). В эксперименте автоматически применялись все валидные предложения LLM. В интерфейсе принятие ручное.

На обоих форматах цель 90% ещё не подтверждена: PNG полного контура — 89,29%, JPEG — 90,18%. В одном чистом бланке LLM ошибочно предложила скрыть дату исследования 18.11.2026 и показатель глюкозы 5,4 ммоль/л как BIRTH_DATE. Это дало лишнее скрытие 0,64% на PNG. Доля исходных неперсональных символов, потерянных из-за OCR или скрытия: H1/Tesseract 0,96% PNG и 4,47% JPEG; H1/PP-OCR 0,32% и 0,26%; полный контур 0,96% и 0,26%.

LLM-отказы на этом прогоне отсутствовали. Набор уже использовался при разработке и error analysis. Семантическая сохранность медицинского текста и обобщение на новые клинические документы отдельно не подтверждены. Нормализация и review остаются опциональными.
