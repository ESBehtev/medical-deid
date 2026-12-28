"""Context rules for explicit labels seen in document forms."""

import re

from modeling.baseline import NAME, PERSON, Entity, merge
from modeling.baseline import PATTERNS as BASE_PATTERNS

# These are serving rules. Keep the original B0/B1 experiments reproducible.
UPPER_NAME = r"[А-ЯЁ]{2,}(?:-[А-ЯЁ]{2,})?"
FIO = r"ф\.?[ \t]*и\.?[ \t]*о\.?(?:[ \t]+пациента)?"
NAME_LABEL = rf"(?i:\b(?:{FIO}|пациент(?:ка)?|врач))"
AFTER_LABEL = r"[ \t]*:[ \t]*(?:\r?\n[ \t]*)?"
NEXT_FIELD = (
    r"(?=[.,;\n\r]|[ \t]*$|[ \t]+(?i:дата[ \t]+рожд|д[.]?р[.:]|"
    r"тел(?:ефон)?[.:]|снилс\b|паспорт\b|полис\b|омс\b|адрес:|почта:))"
)
LOWER_NAME = r"[а-яё]{2,}(?:-[а-яё]+)?"
NAME_FIELDS = (
    BASE_PATTERNS["PERSON"],
    re.compile(rf"{NAME_LABEL}{AFTER_LABEL}({PERSON})(?![ \t]*:)"),
    re.compile(
        rf"{NAME_LABEL}{AFTER_LABEL}({UPPER_NAME}(?:[ \t]+{UPPER_NAME}){{1,2}}){NEXT_FIELD}"
    ),
    # Avoid treating free text after "Пациент:" as a lower-case name.
    re.compile(
        rf"(?i:\b{FIO}){AFTER_LABEL}({LOWER_NAME}[ \t]+{LOWER_NAME}[ \t]+"
        rf"[а-яё]+(?:ич|вна|ична)){NEXT_FIELD}"
    ),
    re.compile(rf"(?i:\bдля[ \t]+пациента)[ \t]*:?[ \t]+({PERSON})"),
    re.compile(
        rf"(?i:\b(?:заключение[ \t]+передано|выписка[ \t]+выдана))[ \t]*:?[ \t]+"
        rf"({NAME}[ \t]+{NAME}[ \t]+[А-ЯЁ][а-яё]+(?:ич|вна|ична))\b"
    ),
)

# OCR may wrap an initial or the surname onto the next line.
NAME_GAP = r"[ \t]*(?:\r?\n[ \t]*)?"
INITIALS_FIRST = re.compile(
    rf"(?<![\w.])([А-ЯЁ]\.{NAME_GAP}[А-ЯЁ]\.){NAME_GAP}{NAME}(?![\w-])"
)

FIELDS = {
    "SNILS": r"снилс\b[ \t:№]*(\d{11}|\d{3}(?:[ \t-]\d{3}){2}[ \t-]\d{2})",
    "BIRTH_DATE": (
        r"(?:родил(?:ся|ась)|дата[ \t]+рожд(?:ения(?:[ \t]+пациента)?|\.)|др(?=[ \t]*:))"
        r"[ \t]*:?[ \t]*(\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2})"
    ),
    "PHONE": r"(?:телефон|тел\.?)[ \t]*:[ \t]*(7\d{10})",
    "PASSPORT": (
        r"(?:документ[ \t]+пациента"
        r"|серия[ \t]+(?:и|/)[ \t]+номер[ \t]+паспорта"
        r"|паспорт(?:[ \t]+гражданина)?[ \t]+(?:рф|россии)"
        r"|паспортные[ \t]+данные|паспорт)"
        r"[ \t]*[:№]?[ \t]*(\d{2}[ \t]?\d{2}[ \t-]*(?:№[ \t]*)?\d{6})"
    ),
    "EMAIL": (
        r"(?<![\w@])([\w.%+!-]+[ \t]*\(?[ \t]*@[ \t]*[\w!{}+.-]+[\w!{}+]"
        r"(?:[ \t]+\.[ \t]*[a-zа-яё]{2,24}\b)?)(?![\w@])"
    ),
    # Tesseract can turn the label ОМС into Latin OMC and № into Ne.
    # Require the label and an entire 16-digit value, never rewrite the source.
    "OMS": (
        r"(?:[оo][мm][сc]\b[ \t]*(?:[:№]|n(?:o|e)\.?)?"
        r"|(?:номер[ \t]+медицинского[ \t]+полиса|страховой[ \t]+полис)[ \t]*[:№]?)"
        r"[ \t]*(\d{4}(?:[ \t-]?\d{4}){3})"
    ),
}
PATTERNS = {
    label: re.compile(rf"\b{rule}(?!\d)", re.IGNORECASE)
    for label, rule in FIELDS.items()
}
STUDY_CODE = re.compile(
    r"(?i:\b(?:код|номер)[ \t]+исследования)[ \t]*[:№][ \t]*(8\d{10})(?!\d)"
)
ADJACENT_FIELD = re.compile(
    r"(?i:[ \t]+(?:дата|телефон|снилс|паспорт|полис|омс|адрес|почта))$"
)
SPACES = str.maketrans({ch: " " for ch in "\u00a0\u202f\u2007"})


def extra_entities(text):
    return {
        Entity(*match.span(1), label)
        for label, pattern in PATTERNS.items()
        for match in pattern.finditer(text)
    }


def detect_clinical(text, detector):
    """Apply the configured detector and the serving context rules."""
    # One code point in, one out. All intervals still index the original text.
    text = text.translate(SPACES)
    extra = extra_entities(text)
    # A labelled 11-digit SNILS starting with 8 can also look like a phone.
    non_phones = {(s.start, s.end) for s in extra if s.type == "SNILS"}
    non_phones.update(match.span(1) for match in STUDY_CODE.finditer(text))
    entities = {
        s
        for s in detector(text)
        if s.type != "PHONE" or (s.start, s.end) not in non_phones
    } | extra
    entities.update(
        Entity(*match.span(1), "PERSON")
        for pattern in NAME_FIELDS
        for match in pattern.finditer(text)
    )
    # In "ФИО: Тестов А. М. Контроль..." the initials already belong
    # to the preceding surname. Do not mask the next sentence as well.
    name_starts = {
        s.end: s.start for s in sorted(entities, reverse=True) if s.type == "PERSON"
    }
    for match in INITIALS_FIRST.finditer(text):
        if name_starts.get(match.end(1), match.start()) >= match.start():
            entities.add(Entity(*match.span(), "PERSON"))
    if re.search(r"(?im)^РЕЗУЛЬТАТ ЛАБОРАТОРИИ[ \t]*$", text):
        entities.update(
            Entity(*match.span(1), "PASSPORT")
            for match in re.finditer(
                r"(?im)^Серия и номер:[ \t]*(\d{2}[ \t]?\d{2}[ \t-]*\d{6})(?!\d)", text
            )
        )
    # A title-case label in the next column can look like a third name.
    trimmed = []
    for span in entities:
        if span.type == "PERSON" and (
            match := ADJACENT_FIELD.search(text, span.start, span.end)
        ):
            if match.start() > span.start and re.match(
                r"(?i:[ \t]*(?::|рожд))", text[span.end :]
            ):
                span = Entity(span.start, match.start(), span.type)
        trimmed.append(span)
    return merge(trimmed)
