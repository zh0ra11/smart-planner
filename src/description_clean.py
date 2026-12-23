"""
description_clean.py — очистка описаний, импортированных из внешних .ics.

Некоторые источники (например, calend.ru) отдают DESCRIPTION уже обрезанным
посередине слова/предложения примерно на 240–250 символах. Хранить такой
обрывок незачем: оставляем первое законченное предложение, а если его нет —
описание очищается полностью.
"""

from __future__ import annotations

import re

_SENTENCE_END_RE = re.compile(r"[.!?…](?=\s|[А-ЯЁA-Z«»\"'(]|$)")
_TRUNCATED_MIN_LENGTH = 200


def first_sentence(text: str) -> str:
    """Первое законченное предложение или пустая строка."""
    raw = (text or "").strip()
    if not raw:
        return ""
    match = _SENTENCE_END_RE.search(raw)
    if match is None:
        return ""
    return raw[:match.end()].strip()


def looks_truncated(text: str) -> bool:
    """Похоже ли описание на обрезанный на полуслове текст источника."""
    raw = (text or "").rstrip()
    return len(raw) >= _TRUNCATED_MIN_LENGTH and raw[-1] not in ".!?…"


def clean_ics_description(text: str) -> str:
    """Чистит DESCRIPTION из .ics: убирает обрывок, если он обрезан."""
    raw = (text or "").strip()
    if not raw:
        return ""
    if looks_truncated(raw):
        return first_sentence(raw)
    return raw


def truncate_description(text: str, limit: int = 500) -> str:
    """Ограничивает длину, не разрывая слово и по возможности по предложению."""
    raw = (text or "").strip()
    if len(raw) <= limit:
        return raw
    cut = raw[:limit]
    matches = list(_SENTENCE_END_RE.finditer(cut))
    if matches and matches[-1].end() >= limit // 3:
        return cut[:matches[-1].end()].strip()
    cut = cut.rstrip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0].rstrip()
    return cut + "…"
