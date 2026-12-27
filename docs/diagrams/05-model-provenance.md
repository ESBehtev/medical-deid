# D5. Происхождение модели

У выпуска h1-20261206 seed равен 42. Метрики и сведения о запуске сохраняются в release.json. Метка git_dirty указывает на незакоммиченные изменения в исходном запуске.

```mermaid
flowchart TB
    rev["Ревизия Meddies"] --> sha["Хеш источника и разбиение"]
    sha --> run["Эксперимент H1"]
    conf["Конфигурация и seed"] --> run
    commit["Git commit и git_dirty"] --> run
    run --> model["Веса spaCy"]
    run --> metrics["Метрики validation"]
    run --> meta["Манифест прогона"]
    model --> reljson["release.json"]
    meta --> reljson
    metrics --> reljson
    reljson --> dvc["Указатель DVC"]
    dvc --> api{"Контрольные суммы верны?"}
    api -->|Да| resp["Версия модели в API"]
    api -->|Нет| reject["Остановка загрузки"]
```

Редактируемый исходник: [05-model-provenance.mmd](05-model-provenance.mmd). Сверка узлов с кодом: [CODE_MAP.md](CODE_MAP.md).
