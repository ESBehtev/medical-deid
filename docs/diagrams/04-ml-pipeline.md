# D4. ML-конвейер

Обучение выполняется отдельно от API. Кандидата выбирают по результатам эксперимента. Команда выпуска проверяет комплект модели и завершение прогона.

```mermaid
flowchart TB
    ds["Meddies · Parquet"] --> prep["Проверка разметки и дубликатов"]
    prep --> files["Разбиение по семействам шаблонов"]
    files -->|train| train["Дообучение H1"]
    cfg["Конфигурация TOML"] --> exp["Запуск эксперимента"]
    exp --> train
    train --> eval["Оценка на validation"]
    files -->|validation| eval
    exp -.-> track["MLflow · параметры и метрики"]
    eval -.-> track
    eval --> select{"Выбран завершённый прогон?"}
    select -->|Нет| cfg
    select -->|Да| rel["Проверка загрузки и выпуск"]
    rel --> dvc["Версия в DVC"]
    dvc --> mount["Подключение весов для чтения"]
    mount --> api["Проверка в API"]
```

Редактируемый исходник: [04-ml-pipeline.mmd](04-ml-pipeline.mmd). Сверка узлов с кодом: [CODE_MAP.md](CODE_MAP.md).
