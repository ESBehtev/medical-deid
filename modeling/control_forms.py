"""Frozen synthetic text controls outside the four clinical development forms."""

import argparse
import hashlib
import json
from functools import partial
from string import Formatter

from modeling.baseline import Entity, detect
from modeling.clinical_rules import detect_clinical
from modeling.evaluate import evaluate

VERSION = "control-forms-v1"
FORMS = (
    "Лист записи\nПациент: {PERSON}\nДата рождения: {BIRTH_DATE}\n"
    "Паспорт РФ № {PASSPORT}\nСНИЛС № {SNILS}\nОМС: {OMS}\n"
    "Подтверждение записи: {PHONE}, {EMAIL}. Контроль через 14 дней.",
    "ЗАЯВКА НА ВЫДАЧУ КОПИИ\nФИО: {PERSON}\nД. р. {BIRTH_DATE}\n"
    "Контакты: {EMAIL} / {PHONE}\nПаспортные данные: {PASSPORT}\n"
    "Страховой полис: {OMS}\nСНИЛС: {SNILS}\nДата выдачи 10.02.2026.",
    "Карта приёма\nПациентка: {PERSON}\nДата рождения {BIRTH_DATE}\n"
    "Телефон {PHONE}\tЭл. почта {EMAIL}\nПаспорт: {PASSPORT}\n"
    "Полис ОМС № {OMS}\tСНИЛС {SNILS}\nТемпература 36,7 °C. Доза 5 мг.",
    "Согласие на обратный звонок\nЗаявитель: {PERSON}\n"
    "Дата рождения: {BIRTH_DATE}\nСерия и номер паспорта: {PASSPORT}\n"
    "ОМС {OMS}\nСНИЛС {SNILS}\nЗвонить {PHONE}. Копия на {EMAIL}.\n"
    "Адрес для повторной отправки: {EMAIL}. Осмотр 11.03.2026.",
)
NEGATIVES = (
    "Журнал измерений. Давление 120/80. Утром 10 мг. Осмотр 09.09.2026.",
    "Код исследования: 00000000000. Контроль через 14 дней.",
    "Отделение: Дневной Стационар. Серия и номер: 00 00 000003.",
    "Для пациента назначено повторное исследование. Глюкоза 5,4 ммоль/л.",
)
NAMES = (
    "Лунин Мирон Аркадьевич",
    "Майский Савва Олегович",
    "Чернов Ян Маркович",
    "Садов Егор Ильич",
    "Нестеров Лев Никитич",
    "Осинов Фёдор Петрович",
    "Берестов Юрий Романович",
    "Леснов Игнат Игоревич",
    "Яровой Семён Павлович",
)


INITIALS = (
    "Лунина М. А.",
    "Майская В. О.",
    "Чернова Я. М.",
    "Садова Е. И.",
    "Нестерова Л. Н.",
    "Осинова Ф. П.",
    "Берестова Ю. Р.",
    "Леснова А. И.",
    "Яровая С. П.",
)


def render(template, values):
    """Derive offsets while rendering, including repeated identical values."""
    text, gold = "", set()
    for literal, label, _, _ in Formatter().parse(template):
        text += literal
        if label:
            start = len(text)
            text += values[label]
            gold.add(Entity(start, len(text), label))
    return text, gold


def records():
    for family, form in enumerate(FORMS):
        for index, full_name in enumerate(NAMES):
            last, first, _ = full_name.split()
            number = 100 * (family + 1) + index
            values = {
                "PERSON": (
                    full_name,
                    full_name.upper(),
                    INITIALS[index],
                    f"{first} {last}",
                )[family],
                "BIRTH_DATE": f"0{index + 1}.0{family + 1}.198{index}",
                "PASSPORT": f"00 00 {number:06}",
                "SNILS": f"000000{number:03}00"
                if family % 2
                else f"000-000-{number:03} 00",
                "OMS": f"0000 0000 0000 {number:04}",
                "PHONE": f"+7 (000) 000-0{family}-0{index}",
                "EMAIL": f"control{number}@example.test",
            }
            yield f"control-{number}", *render(form, values)
        yield f"negative-{family}", NEGATIVES[family], set()


def fingerprint(rows):
    data = [
        (key, text, [(s.start, s.end, s.type) for s in sorted(gold)])
        for key, text, gold in rows
    ]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Path to an optional spaCy release")
    args = parser.parse_args()
    detector, model = detect, "B0"
    if args.model:
        from modeling.ner import load_detector

        detector, model = load_detector(args.model)
    rows = list(records())
    result = evaluate(rows, detector=partial(detect_clinical, detector=detector))
    result.update(dataset=VERSION, sha256=fingerprint(rows), model=model)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
