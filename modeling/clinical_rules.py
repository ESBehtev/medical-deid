"""Context rules for explicit labels seen in document forms."""

import re

from modeling.baseline import Entity

FIELDS = {
    "BIRTH_DATE": r"(?:родил(?:ся|ась)|дата[ \t]+рождения[ \t]+пациента)[ \t]*:?[ \t]*(\d{1,2}[./-]\d{1,2}[./-]\d{4})",
    "PASSPORT": (
        r"(?:документ[ \t]+пациента"
        r"|серия[ \t]+(?:и|/)[ \t]+номер[ \t]+паспорта"
        r"|паспорт(?:[ \t]+гражданина)?[ \t]+(?:рф|россии)"
        r"|паспортные[ \t]+данные)"
        r"[ \t]*[:№]?[ \t]*(\d{2}[ \t]?\d{2}[ \t-]*\d{6})"
    ),
    "EMAIL": r"(?<![\w@])([\w.%+!-]+[ \t]*\(?[ \t]*@[ \t]*[\w!{}+.-]+[\w!{}+])(?![\w@])",
    "OMS": r"(?:номер[ \t]+медицинского[ \t]+полиса|страховой[ \t]+полис)[ \t]*[:№]?[ \t]*(\d{4}(?:[ \t-]?\d{4}){3})",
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
    entities = set(detector(text)) | extra_entities(text)
    if re.search(r"(?im)^РЕЗУЛЬТАТ ЛАБОРАТОРИИ[ \t]*$", text):
        entities.update(
            Entity(*match.span(1), "PASSPORT")
            for match in re.finditer(
                r"(?im)^Серия и номер:[ \t]*(\d{2}[ \t]?\d{2}[ \t-]*\d{6})(?!\d)", text
            )
        )
    return sorted(entities)
