"""Generate and score a separate, synthetic seven-class clinical challenge."""

import argparse
import hashlib
import json
import subprocess
from collections import Counter
from difflib import SequenceMatcher
from functools import partial
from pathlib import Path

from modeling.baseline import detect, merge
from modeling.clinical_rules import detect_clinical
from modeling.evaluate import evaluate
from modeling.meddies import records

FORMS = (
    (
        "ВЫПИСКА ИЗ СТАЦИОНАРА",
        "Пациент: {person}",
        "Дата рождения: {birth}",
        "Телефон: {phone}",
        "Паспорт: {passport}",
        "Полис ОМС: {oms}",
        "СНИЛС: {snils}",
        "Почта: {email}",
    ),
    (
        "ЗАКЛЮЧЕНИЕ КОНСУЛЬТАЦИИ",
        "Заключение передано: {person}.",
        "Родился {birth}.",
        "Связаться по номеру {phone}.",
        "Документ пациента: {passport}.",
        "ОМС № {oms}",
        "Страховой номер {snils}.",
        "Ответ направить на {email}.",
    ),
    (
        "НАПРАВЛЕНИЕ НА ИССЛЕДОВАНИЕ",
        "ФИО пациента: {person}",
        "Дата рождения: {birth}",
        "Контакт: {phone}",
        "Паспорт № {passport}",
        "Полис ОМС № {oms}",
        "СНИЛС: {snils}",
        "E-mail: {email}",
    ),
    (
        "РЕЗУЛЬТАТ ЛАБОРАТОРИИ",
        "Исследование для пациента {person}.",
        "Год и дата рождения пациента: {birth}",
        "Для уведомлений: {phone}",
        "Серия и номер: {passport}",
        "Страховой полис: {oms}",
        "СНИЛС {snils}",
        "Адрес для связи: {email}",
    ),
)
LABELS = {
    "person": "PERSON",
    "birth": "BIRTH_DATE",
    "phone": "PHONE",
    "passport": "PASSPORT",
    "oms": "OMS",
    "snils": "SNILS",
    "email": "EMAIL",
}
SURNAMES = (
    "Орехов",
    "Болотин",
    "Рощин",
    "Снегирёв",
    "Травин",
    "Мельничук",
    "Крутов",
    "Луговой",
)
NAMES = (
    "Аркадий",
    "Матвей",
    "Тимофей",
    "Леонид",
    "Савелий",
    "Роман",
    "Михаил",
    "Виктор",
)
PATRONYMICS = (
    "Олегович",
    "Антонович",
    "Игоревич",
    "Яковлевич",
    "Денисович",
    "Андреевич",
    "Никитич",
    "Петрович",
)
CLINICAL = (
    "Дата исследования: 15.10.2026. С-реактивный белок: 12 мг/л.",
    "Исследование от 18.11.2026. Глюкоза 5,4 ммоль/л. Контроль через 14 дней.",
    "Осмотр 22.09.2026. Температура 36,7 °C. Доза по выписке 10 мг.",
    "Динамика стабильная. Контрольный анализ назначен на 12.12.2026.",
)


def fixture(index):
    family = index % len(FORMS)
    if index % 10 == 0:
        return "УЧЕБНЫЙ БЛАНК\n" + FORMS[family][0] + "\n" + CLINICAL[family], []
    number = f"{index:04d}"
    name = NAMES[index % 8]
    middle = PATRONYMICS[index // 8 % 8]
    surname = SURNAMES[index // 3 % 8]
    person = (
        f"{surname} {name} {middle}"
        if family in (0, 1)
        else f"{surname} {name[0]}. {middle[0]}."
        if family == 2
        else f"{name} {surname}"
    )
    phone = f"+7 (000) 000-{number[:2]}-{number[2:]}"
    values = {
        "person": person,
        "birth": f"{index % 27 + 1:02d}.{index % 12 + 1:02d}.{1950 + index % 55}",
        "phone": phone if family != 3 else f"8 000 000 {number[:2]} {number[2:]}",
        "passport": f"00 00 00{number}",
        "oms": f"0000 0000 0000 {number}",
        "snils": f"000-000-{index:03d} 00",
        "email": f"case{number}@example.test",
    }
    text = "УЧЕБНЫЙ БЛАНК\n"
    entities = []
    for line in FORMS[family]:
        if "{" in line:
            prefix, rest = line.split("{", 1)
            key, suffix = rest.split("}", 1)
            start = len(text) + len(prefix)
            entities.append([start, start + len(values[key]), LABELS[key]])
            text += prefix + values[key] + suffix + "\n"
        else:
            text += line + "\n"
    return text + CLINICAL[family], entities


def generate(output, font_path):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    Image.init()

    scans = output / "scans"
    scans.mkdir(parents=True, exist_ok=True)
    font = ImageFont.truetype(str(font_path), size=44)
    with (output / "test.jsonl").open("w", encoding="utf-8") as stream:
        for index in range(1, 201):
            text, spans = fixture(index)
            doc_id = f"clinical-{index:03d}"
            row = {"id": doc_id, "text": text, "entities": spans}
            if index <= 100:
                page = Image.new("L", (1800, 1300), 255)
                draw = ImageDraw.Draw(page)
                line_step = 83
                for line_number, line in enumerate(text.splitlines()):
                    draw.text(
                        (95, 90 + line_number * line_step), line, font=font, fill=0
                    )
                # Coordinates refer to the clean layout; scoring uses transcript alignment.
                regions = []
                for start, end, label in spans:
                    prefix = text[:start].rsplit("\n", 1)[-1]
                    line_y = 90 + text[:start].count("\n") * line_step
                    line_x = 95 + font.getlength(prefix)
                    regions.append(
                        {
                            "type": label,
                            "span": [start, end],
                            "box": list(
                                draw.textbbox(
                                    (line_x, line_y), text[start:end], font=font
                                )
                            ),
                        }
                    )
                page.save(scans / f"{doc_id}.png", dpi=(250, 250))
                if index <= 5:
                    page.convert("RGB").save(scans / f"{doc_id}.pdf", resolution=250)
                page.filter(ImageFilter.GaussianBlur(radius=1.6)).rotate(
                    4, resample=Image.Resampling.BICUBIC, fillcolor=255
                ).save(scans / f"{doc_id}-degraded.jpg", quality=55, dpi=(250, 250))
                row["clean_regions"] = regions
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    (output / "manifest.json").write_text(
        json.dumps(
            {
                "version": "clinical-challenge-v1",
                "documents": 200,
                "source_scan_pages": 100,
                "scan_variants": ["clean", "degraded"],
                "template_families": len(FORMS),
                "font_sha256": hashlib.sha256(font_path.read_bytes()).hexdigest(),
            },
            indent=2,
        )
        + "\n"
    )


def alignment(reference, transcript):
    # Ignore whitespace differences. Only exact, monotonically aligned characters
    # receive credit, so OCR deletions and substitutions stay in the denominator.
    left = [(i, c) for i, c in enumerate(reference) if not c.isspace()]
    right = [(i, c) for i, c in enumerate(transcript) if not c.isspace()]
    matcher = SequenceMatcher(
        None, "".join(c for _, c in left), "".join(c for _, c in right), autojunk=False
    )
    return {
        left[a + i][0]: right[b + i][0]
        for a, b, size in matcher.get_matching_blocks()
        for i in range(size)
    }


def field_outcome(source, span, matched, masked):
    """Assign one outcome per gold field. An OCR loss takes precedence."""
    chars = [i for i in range(span.start, span.end) if not source[i].isspace()]
    if any(i not in matched for i in chars):
        return "ocr_loss"
    if all(matched[i] in masked for i in chars):
        return "fully_hidden"
    return "detector_miss"


def residual_counts(source, transcript, entities, matched, masked):
    """Check all visible text, including duplicate values outside the alignment."""
    visible = "".join(
        "\0" if i in masked else c.casefold()
        for i, c in enumerate(transcript)
        if i in masked or not c.isspace()
    )
    values = {"".join(source[s.start : s.end].split()).casefold() for s in entities}
    copies = sum(visible.count(value) for value in values if value)
    fragments = 0
    for span in entities:
        run = 0
        previous = -1
        for i in range(span.start, span.end):
            if not source[i].isalnum():
                continue
            j = matched.get(i)
            if j is None or j in masked:
                run, previous = 0, -1
                continue
            if previous >= 0 and any(
                transcript[k].isalnum() or k in masked for k in range(previous + 1, j)
            ):
                run = 0
            previous = j
            run += 1
            if run >= 4:
                fragments += 1
                break
    return Counter(
        exposed_occurrences=copies,
        documents_with_exact_residual=int(bool(copies)),
        documents_with_fragment=int(bool(fragments)),
        documents_with_residual_signal=int(bool(copies or fragments)),
    )


def score_ocr(source, transcript, entities, detector, per_category=None):
    matched = alignment(source, transcript)
    masked = {
        i for span in merge(detector(transcript)) for i in range(span.start, span.end)
    }
    totals = residual_counts(source, transcript, entities, matched, masked)
    for span in entities:
        outcome = field_outcome(source, span, matched, masked)
        totals["gold"] += 1
        totals[outcome] += 1
        if per_category is not None:
            per_category.setdefault(span.type, Counter())[outcome] += 1
    return totals


def ocr(root, tessdata, detector, count, serving=False):
    from rapidfuzz.distance import Levenshtein

    out = {}
    for variant, suffix in (("clean", ".png"), ("degraded", "-degraded.jpg")):
        totals = Counter(pages=0, gold=0, fully_hidden=0, ocr_loss=0, detector_miss=0)
        per_category = {}
        for doc_id, text, entities in records(root / "test.jsonl"):
            if totals["pages"] >= count:
                break
            image = root / "scans" / (doc_id + suffix)
            if serving:
                from backend.extract import ExtractionError, extract

                try:
                    transcript, _ = extract(
                        image.read_bytes(), image.suffix, str(tessdata)
                    )
                except ExtractionError as exc:
                    if exc.code != "empty_document":
                        raise
                    transcript = ""
                    totals["empty_ocr_pages"] += 1
            else:
                transcript = subprocess.check_output(
                    [
                        "tesseract",
                        str(image),
                        "stdout",
                        "--tessdata-dir",
                        str(tessdata),
                        "-l",
                        "rus",
                        "--psm",
                        "6",
                    ],
                    text=True,
                    stderr=subprocess.PIPE,
                    timeout=60,
                )
            a, b = " ".join(text.split()), " ".join(transcript.split())
            totals["edits"] += Levenshtein.distance(a, b)
            totals["characters"] += len(a)
            counts = score_ocr(text, transcript, entities, detector, per_category)
            totals.update(counts)
            totals["pages_with_ocr_loss"] += counts["ocr_loss"] > 0
            totals["pages_with_detector_miss"] += counts["detector_miss"] > 0
            totals["pages_with_incomplete_mask"] += (
                counts["fully_hidden"] < counts["gold"]
            )
            totals["pages"] += 1
        out[variant] = {
            **totals,
            "per_category": dict(sorted(per_category.items())),
            "cer": totals["edits"] / totals["characters"],
            "full_mask_recall": totals["fully_hidden"] / totals["gold"],
        }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    gen = commands.add_parser("generate")
    gen.add_argument("--font", type=Path, required=True)
    run = commands.add_parser("evaluate")
    run.add_argument("--model")
    run.add_argument(
        "--serving",
        action="store_true",
        help="Use API context rules and image extraction",
    )
    run.add_argument("--tessdata", type=Path)
    run.add_argument(
        "--pages", type=int, default=100, choices=range(1, 101), metavar="1..100"
    )
    run.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "generate":
        generate(args.root, args.font)
        return
    detector, meta = detect, None
    if args.model:
        from modeling.ner import load_detector

        detector, meta = load_detector(args.model)
    if args.serving:
        detector = partial(detect_clinical, detector=detector)
    path = args.root / "test.jsonl"
    report = {
        "model": meta,
        "serving_pipeline": args.serving,
        "input_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "text": evaluate(records(path), detector=detector),
    }
    if args.tessdata:
        languages = "rus"
        if args.serving:
            from backend.extract import tesseract_languages

            languages = tesseract_languages()
        report["tesseract_languages"] = languages
        report["language_files"] = {
            lang: hashlib.sha256(
                (args.tessdata / f"{lang}.traineddata").read_bytes()
            ).hexdigest()
            for lang in languages.split("+")
        }
        report["tesseract"] = subprocess.check_output(
            ["tesseract", "--version"], text=True
        ).splitlines()[0]
        report["tessdata_sha256"] = report["language_files"]["rus"]
        report["ocr"] = ocr(
            args.root, args.tessdata, detector, args.pages, serving=args.serving
        )
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    report["text"].pop("errors")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
