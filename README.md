# Обезличивание медицинских документов

Тема 9. Сейчас работает B0, базовый алгоритм для русскоязычного текста. Он находит семь типов прямых идентификаторов и заменяет их маркерами. Лабораторные значения и даты исследований сохраняются.

```bash
make test
make evaluate
```

Для этих команд нужен Python 3.10+ без сторонних пакетов. Тестовые данные вымышлены. При оценке строгого обнаружения сверяются тип и обе границы каждой сущности. При оценке полноты скрытия проверяется, закрыт ли весь чувствительный диапазон.

## Результат первой проверки

На пяти примерах для разработки B0 правильно обнаружил 8 из 9 сущностей, лишних находок не было. Пропущено ФИО в косвенном падеже в свободном тексте без подписи поля. Этот пример оставлен для сравнения с NER. Маленький набор проверяет запуск и расчёт метрик. Для приёмки нужен отдельный размеченный тестовый набор.

## Проверка OCR на русских страницах

Используется [ru-ocr-benchmark-hard](https://huggingface.co/datasets/metrika-labs/ru-ocr-benchmark-hard), конфигурация `pages`, набор `test` (Apache-2.0). Скрипт считает micro-CER: число посимвольных правок, делённое на длину эталонного текста. Перед сравнением нормализуются Unicode и пробелы, регистр и пунктуация сохраняются. Результат показывает качество распознавания страниц. Для оценки скрытия персональных данных нужен отдельный меднабор с разметкой сущностей.

Установи Tesseract, если его ещё нет (`brew install tesseract` на Mac). Из корня проекта:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-ocr.txt
mkdir -p artifacts/ocr/tessdata
curl -fL 'https://huggingface.co/datasets/metrika-labs/ru-ocr-benchmark-hard/resolve/refs%2Fconvert%2Fparquet/pages/test/0000.parquet' -o artifacts/ocr/pages.parquet
curl -fL 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/rus.traineddata' -o artifacts/ocr/tessdata/rus.traineddata
.venv/bin/python -m modeling.ocr_benchmark --download-images --limit 3
.venv/bin/python -m modeling.ocr_benchmark --download-images
```

Файл Parquet содержит эталонный текст и ссылки на изображения. Скрипт скачивает изображения по указанной в наборе ревизии и хранит их в `artifacts/ocr/images/`. После скачивания весь прогон можно повторить без сети и без `--download-images`. Каталог `artifacts/` исключён из Git. Отчёт выводится в JSON с версиями и контрольными суммами файлов. При первом запуске общее время включает загрузку изображений.
