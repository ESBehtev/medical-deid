"""Baseline B0: rules and context for Russian medical text."""

import re
from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Entity:
    start: int
    end: int
    type: str


NAME = r"[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?"
INITIALS = r"[А-ЯЁ]\.[ \t]*[А-ЯЁ]\."
PERSON = rf"(?:{NAME}[ \t]+{NAME}[ \t]+{NAME}|{NAME}[ \t]+{INITIALS}|{INITIALS}[ \t]*{NAME}|{NAME}[ \t]+{NAME})(?![а-яёА-ЯЁ-])"
RULES = {
    "PERSON": rf"(?i:\b(?:фио(?:[ \t]+пациента)?|пациент(?:ка)?|лечащий[ \t]+врач|врач))\b[ \t]*:[ \t]*(?P<value>{PERSON})",
    "BIRTH_DATE": r"(?i:\b(?:дата[ \t]+рождения|д\.[ \t]*р\.))[ \t]*:?[ \t]*(?P<value>\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}-\d{2}-\d{2})(?!\d)",
    "PHONE": r"(?<!\d)(?P<value>(?:\+7|8)[ \t-]*(?:\(\d{3}\)|\d{3})[ \t-]*\d{3}[ \t-]*\d{2}[ \t-]*\d{2})(?!\d)",
    "EMAIL": r"(?P<value>[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})",
    "PASSPORT": r"(?i:\bпаспорт)\b[ \t:№]*(?P<value>\d{2}[ \t]?\d{2}[ \t-]*\d{6})(?!\d)",
    "OMS": r"(?i:\b(?:полис[ \t]+)?омс)\b[ \t:№]*(?P<value>\d{4}(?:[ \t-]?\d{4}){3})(?!\d)",
    "SNILS": r"(?<!\d)(?P<value>\d{3}-\d{3}-\d{3}[ \t-]\d{2})(?!\d)",
}
PATTERNS = {label: re.compile(pattern) for label, pattern in RULES.items()}


def detect(text: str) -> list[Entity]:
    return sorted(
        Entity(*match.span("value"), label)
        for label, pattern in PATTERNS.items()
        for match in pattern.finditer(text)
    )


def merge(entities: list[Entity]) -> list[Entity]:
    merged: list[Entity] = []
    for entity in sorted(entities):
        if merged and entity.start < merged[-1].end:
            previous = merged[-1]
            merged[-1] = Entity(
                previous.start, max(previous.end, entity.end), previous.type
            )
        else:
            merged.append(entity)
    return merged


def redact(text: str, entities: list[Entity]) -> str:
    for entity in reversed(merge(entities)):
        text = f"{text[: entity.start]}[{entity.type}]{text[entity.end :]}"
    return text
