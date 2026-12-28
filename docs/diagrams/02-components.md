# D2. Компоненты и поток данных

Текстовый слой используется для страниц без изображений. Распознанный текст проходит тот же детектор и ручную проверку, что и обычный TXT.

```mermaid
flowchart TB
    up["Загрузка или вставка"] --> mw["FastAPI · лимит тела и ID запроса"]
    mw --> check{"Размер и формат допустимы?"}
    check -->|Нет| error["Ошибка с кодом и ID"]
    check -->|Да| extract{"Тип файла"}
    extract --> txt["TXT · UTF-8"]
    extract --> docx["DOCX · абзацы и таблицы"]
    extract --> pdf{"PDF · страница только с текстом?"}
    extract -->|"PNG или JPEG"| ocr["Tesseract, PP-OCR, Qwen или GLM-OCR"]
    pdf -->|"Нет · рендер 200 dpi"| ocr
    pdf -->|Да| layer["Текстовый слой"]
    txt --> detector["B0 или H1"]
    docx --> detector
    layer --> detector
    ocr --> detector
    detector --> rules["Контекстные правила и объединение интервалов"]
    rules --> redact["Замена маркерами"]
    redact --> result["Оригинал, результат и предупреждения"]
    result --> view["Сверка и правка в Streamlit"]
    view -.->|"По запросу"| llm["Проверка через API и vLLM"]
    llm -.->|"Предложения"| view
    view -->|"Подтверждение"| download["Скачать TXT"]
```

Редактируемый исходник: [02-components.mmd](02-components.mmd). Сверка узлов с кодом: [CODE_MAP.md](CODE_MAP.md).
