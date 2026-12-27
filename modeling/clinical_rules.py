"""Context rules for explicit labels seen in document forms."""

import re

from modeling.baseline import NAME, PERSON, Entity, merge
from modeling.baseline import PATTERNS as BASE_PATTERNS

# These are serving rules. Keep the original B0/B1 experiments reproducible.
UPPER_NAME = r"[А-ЯЁ]{2,}(?:-[А-ЯЁ]{2,})?"
NAME_FIELDS = (
    BASE_PATTERNS["PERSON"],
    re.compile(
        rf"(?i:\b(?:фио(?:[ \t]+пациента)?|пациент(?:ка)?|врач))"
        rf"[ \t]*:[ \t]*({UPPER_NAME}(?:[ \t]+{UPPER_NAME}){{1,2}})(?=[.,;\n\r]|[ \t]*$)"
    ),
    re.compile(rf"(?i:\bдля[ \t]+пациента)[ \t]*:?[ \t]+({PERSON})"),
    re.compile(
        rf"(?i:\b(?:заключение[ \t]+передано|выписка[ \t]+выдана))[ \t]*:?[ \t]+"
        rf"({NAME}[ \t]+{NAME}[ \t]+[А-ЯЁ][а-яё]+(?:ич|вна|ична))\b"
    ),
)

FIELDS = {
    "SNILS": r"снилс\b[ \t:№]*(\d{11})",
    "BIRTH_DATE": r"(?:родил(?:ся|ась)|дата[ \t]+рождения[ \t]+пациента)[ \t]*:?[ \t]*(\d{1,2}[./-]\d{1,2}[./-]\d{4})",
    "PASSPORT": (
        r"(?:документ[ \t]+пациента"
        r"|серия[ \t]+(?:и|/)[ \t]+номер[ \t]+паспорта"
        r"|паспорт(?:[ \t]+гражданина)?[ \t]+(?:рф|россии)"
        r"|паспортные[ \t]+данные)"
        r"[ \t]*[:№]?[ \t]*(\d{2}[ \t]?\d{2}[ \t-]*\d{6})"
    ),
    "EMAIL": r"(?<![\w@])([\w.%+!-]+[ \t]*\(?[ \t]*@[ \t]*[\w!{}+.-]+[\w!{}+])(?![\w@])",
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


def extra_entities(text):
    return {
        Entity(*match.span(1), label)
        for label, pattern in PATTERNS.items()
        for match in pattern.finditer(text)
    }


def detect_clinical(text, detector):
    """Apply the configured detector and the serving context rules."""
    extra = extra_entities(text)
    # A labelled 11-digit SNILS starting with 8 can also look like a phone.
    snils = {(s.start, s.end) for s in extra if s.type == "SNILS"}
    entities = {
        s for s in detector(text) if s.type != "PHONE" or (s.start, s.end) not in snils
    } | extra
    entities.update(
        Entity(*match.span(1), "PERSON")
        for pattern in NAME_FIELDS
        for match in pattern.finditer(text)
    )
    if re.search(r"(?im)^РЕЗУЛЬТАТ ЛАБОРАТОРИИ[ \t]*$", text):
        entities.update(
            Entity(*match.span(1), "PASSPORT")
            for match in re.finditer(
                r"(?im)^Серия и номер:[ \t]*(\d{2}[ \t]?\d{2}[ \t-]*\d{6})(?!\d)", text
            )
        )
    return merge(list(entities))
