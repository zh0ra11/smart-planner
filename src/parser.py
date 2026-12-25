"""
parser.py — умный разбор русскоязычного ввода событий.

Smart Planner 1.0 by z.h.0.r.a

Поддерживаемые фразы (регистр не важен):
  «сегодня», «завтра», «послезавтра»
  «через 5 дней / 2 недели / 1 месяц», «через час», «через 30 минут»
  «15 января», «15.01», «2026-01-15»
  «в пятницу», «в эту пятницу», «в следующий вторник»
  «25 числа» / «25-го» → повторение day_of_month:25
  «каждую пятницу», «по вторникам», «каждый второй вторник»
  «каждые 2 недели», «раз в 2 недели» → biweekly
  «каждую неделю», «еженедельно» → weekly
  «каждый день», «ежедневно» → daily
  «каждый месяц», «ежемесячно» → monthly
  «каждый год», «ежегодно» → yearly
  «в 14:30», «к 14:00», «в 9 утра», «в 6 вечера», «в 2 часа дня»
  «в полдень», «в полночь», «утром», «днём», «вечером», «ночью»
  «с 14 до 15», «14:00–15:15», «на час», «на 30 минут»
  «#проект», «@место»

Формат входа:  «встреча завтра в 14 часов»
Формат выхода: ParseResult(title, date, time, recurrence, duration, tags, location)
"""

from __future__ import annotations

import calendar as _calendar
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional

from .i18n import plural_unit, tr


@dataclass
class ParseResult:
    title: str = ""
    date: Optional[str] = None           # "YYYY-MM-DD"
    time: Optional[str] = None           # "HH:MM"
    recurrence: Optional[str] = None     # "daily" | "weekly" | "biweekly" | "monthly" | "yearly" | "day_of_month:N"
    duration_minutes: Optional[int] = None
    tags: list = field(default_factory=list)
    location: Optional[str] = None
    extra_tokens: list = field(default_factory=list)


# ─── Паттерны ────────────────────────────────────────────────────────────────

_RE_FLAGS = re.IGNORECASE | re.UNICODE

# Дата
_P_TODAY = re.compile(r"\bсегодня\b", _RE_FLAGS)
_P_TOMORROW = re.compile(r"\bзавтра\b", _RE_FLAGS)
_P_DAY_AFTER = re.compile(r"\bпослезавтра\b", _RE_FLAGS)
_P_IN_N_DAYS = re.compile(r"через\s+(\d+)\s+д(?:ень|ня|ней|н[её]й)", _RE_FLAGS)
_P_IN_N_WEEKS = re.compile(r"через\s+(\d+)\s+недел", _RE_FLAGS)
_P_IN_N_MONTHS = re.compile(r"через\s+(\d+)\s+мес", _RE_FLAGS)
_P_IN_WEEK = re.compile(r"\bчерез\s+неделю\b", _RE_FLAGS)
_P_IN_MONTH = re.compile(r"\bчерез\s+месяц\b", _RE_FLAGS)

# Относительное время
_P_IN_HALF_HOUR = re.compile(r"\bчерез\s+полчаса\b", _RE_FLAGS)
_P_IN_HOUR = re.compile(r"\bчерез\s+(?:час|часок)\b", _RE_FLAGS)
_P_IN_N_MINUTES = re.compile(r"\bчерез\s+(\d+)\s+минут", _RE_FLAGS)
_P_IN_N_HOURS = re.compile(r"\bчерез\s+(\d+)\s+час", _RE_FLAGS)

# Конкретная дата: «15 января», «3 марта»
_MONTHS_RU = {
    "января": 1, "февраля": 2, "марта": 3, "апреля": 4,
    "мая": 5, "июня": 6, "июля": 7, "августа": 8,
    "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
}
_P_DATE_EXPLICIT = re.compile(
    r"(\d{1,2})(?:\s*[-–]?\s*(?:го|ого|ое|е))?\s+("
    + "|".join(_MONTHS_RU.keys()) + r")(?:\s+(\d{4}))?", _RE_FLAGS
)
_P_DATE_ISO = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_P_DATE_SHORT = re.compile(r"\b(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\b")

# Дни недели
_WEEKDAYS = {
    "понедельник": 0, "вторник": 1, "среду": 2, "среда": 2,
    "четверг": 3, "пятницу": 4, "пятница": 4,
    "субботу": 5, "суббота": 5, "воскресенье": 6,
}
_WEEKDAYS_PLURAL = {
    "понедельникам": 0, "вторникам": 1, "средам": 2,
    "четвергам": 3, "пятницам": 4, "субботам": 5, "воскресеньям": 6,
}
_P_WEEKDAY = re.compile(
    r"\b(?:в|во|на)\s+"
    r"(?:(?:эт(?:у|от|о)|следующ(?:ую|ий|ее)|ближайш(?:ую|ий|ее))\s+)?"
    r"(понедельник|вторник|среду|среда|четверг|пятницу|пятница|субботу|суббота|воскресенье)\b",
    _RE_FLAGS,
)
_P_EVERY_WEEKDAY = re.compile(
    r"\b(?:кажд(?:ый|ую|ое)\s+(?:второй\s+)?|по\s+)"
    r"(понедельник|вторник|среду|среда|четверг|пятницу|пятница|субботу|суббота|воскресенье|"
    r"понедельникам|вторникам|средам|четвергам|пятницам|субботам|воскресеньям)\b",
    _RE_FLAGS,
)

# Повторение
_P_DAY_OF_MONTH = re.compile(r"(\d{1,2})\s*(?:числа|-го)", _RE_FLAGS)
_P_EVERY_N_WEEKS = re.compile(r"(?:каждые|раз\s+в)\s+2\s+недел", _RE_FLAGS)
_P_WEEKLY = re.compile(r"(?:каждую\s+недел|еженедельно|раз\s+в\s+неделю)", _RE_FLAGS)
_P_DAILY = re.compile(r"(?:каждый\s+день|ежедневно|раз\s+в\s+день)", _RE_FLAGS)
_P_MONTHLY = re.compile(r"(?:каждый\s+месяц|ежемесячно|раз\s+в\s+месяц)", _RE_FLAGS)
_P_YEARLY = re.compile(r"(?:каждый\s+год|ежегодно|раз\s+в\s+год)", _RE_FLAGS)

# Теги и место
_P_TAG = re.compile(r"#([\w][\w-]*)", re.UNICODE)
_P_PLACE = re.compile(r"@([\w][\w-]*)", re.UNICODE)

# Диапазоны времени: «с 14 до 15», «14:00–15:15»
_P_RANGE_DASH = re.compile(
    r"\b(\d{1,2}):(\d{2})\s*[-–—]\s*(\d{1,2}):(\d{2})\b"
)
_P_RANGE_WORDS = re.compile(
    r"\b(?:с|со)\s+(\d{1,2})(?::(\d{2}))?\s*(?:до|—|–|-)\s*"
    r"(\d{1,2})(?::(\d{2}))?\b",
    _RE_FLAGS,
)

# Длительность: «на час», «на 30 минут», «в течение 2 часов»
_P_DURATION_HALF = re.compile(
    r"\b(?:на|в\s+течение)\s+полчаса\b", _RE_FLAGS
)
_P_DURATION_ONE_HALF = re.compile(
    r"\b(?:на|в\s+течение)\s+полтора\s+часа\b", _RE_FLAGS
)
_P_DURATION_HOUR = re.compile(
    r"\b(?:на|в\s+течение)\s+(?:час|часок)\b", _RE_FLAGS
)
_P_DURATION = re.compile(
    r"\b(?:на|в\s+течение)\s+(\d+(?:[.,]\d+)?)\s*"
    r"(минут(?:а|ы|у)?|мин|час(?:а|ов)?|ч)\b",
    _RE_FLAGS,
)

# Время
_P_TIME_HM = re.compile(
    r"\b(?:в|во|к|на|at|around|by)?\s*(\d{1,2}):(\d{2})\b"
    r"(?:\s*(am|pm|утра|дня|вечера|ночи))?",
    _RE_FLAGS,
)
_P_TIME_HOURS = re.compile(
    r"\b(?:в|во|к|на)\s+(\d{1,2})\s*(?:час(?:а|ов)?|ч)\b"
    r"(?:\s*(утра|дня|вечера|ночи))?",
    _RE_FLAGS,
)
_P_TIME_AM = re.compile(r"\b(?:в|во|к|на)\s+(\d{1,2})\s+утра\b", _RE_FLAGS)
_P_TIME_PM = re.compile(r"\b(?:в|во|к|на)\s+(\d{1,2})\s+(?:вечера|дня)\b", _RE_FLAGS)
_P_TIME_BARE = re.compile(
    r"\b(?:в|во|к|на)\s+(\d{1,2})(?![\d:.])(?!\s*(?:недел|дн|мес|час|минут|год|нед))",
    _RE_FLAGS,
)
_P_NOON = re.compile(r"\b(?:в|во|к|на)\s+(?:полдень|обед)\b", _RE_FLAGS)
_P_MIDNIGHT = re.compile(r"\b(?:в|во|к|на)\s+полночь\b", _RE_FLAGS)
_P_DAY_PART = re.compile(r"\b(утром|днём|днем|вечером|ночью)\b", _RE_FLAGS)

_DAY_PART_TIME = {
    "утром": "09:00",
    "днём": "13:00",
    "днем": "13:00",
    "вечером": "18:00",
    "ночью": "23:00",
}

# ─── English input patterns ──────────────────────────────────────────────────

_MONTHS_EN = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}
_MONTHS_EN_RE = "|".join(sorted(_MONTHS_EN, key=len, reverse=True))
_P_DATE_EN_DM = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + _MONTHS_EN_RE + r")(?:,?\s+(\d{4}))?\b", _RE_FLAGS
)
_P_DATE_EN_MD = re.compile(
    r"\b(" + _MONTHS_EN_RE + r")\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b",
    _RE_FLAGS,
)
_P_TODAY_EN = re.compile(r"\btoday\b", _RE_FLAGS)
_P_TOMORROW_EN = re.compile(r"\btomorrow\b", _RE_FLAGS)
_P_DAY_AFTER_EN = re.compile(r"\b(?:the\s+)?day\s+after\s+tomorrow\b", _RE_FLAGS)
_P_IN_N_DAYS_EN = re.compile(r"\bin\s+(\d+)\s+days?\b", _RE_FLAGS)
_P_IN_N_WEEKS_EN = re.compile(r"\bin\s+(\d+)\s+weeks?\b", _RE_FLAGS)
_P_IN_N_MONTHS_EN = re.compile(r"\bin\s+(\d+)\s+months?\b", _RE_FLAGS)
_P_IN_WEEK_EN = re.compile(r"\b(?:in\s+(?:a|one)\s+week|next\s+week)\b", _RE_FLAGS)
_P_IN_MONTH_EN = re.compile(r"\b(?:in\s+(?:a|one)\s+month|next\s+month)\b", _RE_FLAGS)
_P_IN_HALF_HOUR_EN = re.compile(r"\bin\s+half\s+an\s+hour\b", _RE_FLAGS)
_P_IN_HOUR_EN = re.compile(r"\bin\s+(?:an|one|a)\s+hour\b", _RE_FLAGS)
_P_IN_N_MINUTES_EN = re.compile(r"\bin\s+(\d+)\s*(?:minutes?|mins?)\b", _RE_FLAGS)
_P_IN_N_HOURS_EN = re.compile(r"\bin\s+(\d+)\s*(?:hours?|hrs?)\b", _RE_FLAGS)
_P_WEEKDAYS_EN = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2, "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4, "saturday": 5, "sat": 5, "sunday": 6, "sun": 6,
}
_WEEKDAYS_EN_RE = "|".join(sorted(_P_WEEKDAYS_EN, key=len, reverse=True))
_P_WEEKDAY_EN = re.compile(
    r"\b(?:(on|this|next)\s+)?(" + _WEEKDAYS_EN_RE + r")\b", _RE_FLAGS
)
_P_EVERY_WEEKDAY_EN = re.compile(
    r"\bevery\s+(?:(second|other)\s+)?(" + _WEEKDAYS_EN_RE + r")\b", _RE_FLAGS
)
_P_EVERY_N_WEEKS_EN = re.compile(
    r"\bevery\s+(?:2|two|other)\s+weeks?\b", _RE_FLAGS
)
_P_WEEKLY_EN = re.compile(r"\b(?:every\s+week|weekly)\b", _RE_FLAGS)
_P_DAILY_EN = re.compile(r"\b(?:every\s+day|daily)\b", _RE_FLAGS)
_P_MONTHLY_EN = re.compile(r"\b(?:every\s+month|monthly)\b", _RE_FLAGS)
_P_YEARLY_EN = re.compile(r"\b(?:every\s+year|yearly|annually)\b", _RE_FLAGS)
_P_EVERY_N_DAYS_EN = re.compile(r"\bevery\s+(\d+)\s+days?\b", _RE_FLAGS)
_P_EVERY_N_HOURS_EN = re.compile(r"\bevery\s+(\d+)\s+hours?\b", _RE_FLAGS)
_P_EVERY_MONTH_DAY_EN = re.compile(
    r"\bevery\s+month\s+(?:on\s+)?(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\b", _RE_FLAGS
)
_P_DAY_OF_MONTH_EN = re.compile(
    r"\b(?:on\s+)?(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\s+of\s+(?:every|each)\s+month\b",
    _RE_FLAGS,
)
_P_EVERY_MONTH_DAY2_EN = re.compile(
    r"\b(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\s+of\s+(?:every|each)\s+month\b",
    _RE_FLAGS,
)
_P_RANGE_WORDS_EN = re.compile(
    r"\bfrom\s+(\d{1,2})(?::(\d{2}))?\s+(?:to|until|till)\s+"
    r"(\d{1,2})(?::(\d{2}))?\b",
    _RE_FLAGS,
)
_P_DURATION_HALF_EN = re.compile(r"\bfor\s+half\s+an\s+hour\b", _RE_FLAGS)
_P_DURATION_ONE_HALF_EN = re.compile(
    r"\bfor\s+(?:an|one)\s+hour\s+and\s+a\s+half\b", _RE_FLAGS
)
_P_DURATION_HOUR_EN = re.compile(r"\bfor\s+(?:an|one)\s+hour\b", _RE_FLAGS)
_P_DURATION_EN = re.compile(
    r"\bfor\s+(\d+(?:[.,]\d+)?)\s*"
    r"(minutes?|mins?|hours?|hrs?|days?)\b",
    _RE_FLAGS,
)
_P_TIME_HM_AMPM_EN = re.compile(
    r"\b(?:at\s+|around\s+|by\s+)?(\d{1,2}):(\d{2})\s*(am|pm)\b", _RE_FLAGS
)
_P_TIME_AMPM_EN = re.compile(
    r"\b(?:at\s+|around\s+|by\s+)?(\d{1,2})\s*(am|pm)\b", _RE_FLAGS
)
_P_TIME_AT_EN = re.compile(
    r"\b(?:at|around|by)\s+(\d{1,2})(?::(\d{2}))?(?:\s*(am|pm))?(?![\d:.])(?!\s*(?:st|nd|rd|th|%))",
    _RE_FLAGS,
)
_P_NOON_EN = re.compile(r"\bat\s+(?:noon|midday)\b", _RE_FLAGS)
_P_MIDNIGHT_EN = re.compile(r"\bat\s+midnight\b", _RE_FLAGS)
_P_DAY_PART_EN = re.compile(
    r"\b(?:in\s+the|this|tomorrow|today)\s+(morning|afternoon|evening)\b|\bat\s+night\b",
    _RE_FLAGS,
)
_P_DAY_PART_EN_BARE = re.compile(
    r"\b(morning|afternoon|evening)\b|\bat\s+night\b", _RE_FLAGS
)
_DAY_PART_TIME_EN = {
    "morning": "09:00", "afternoon": "13:00",
    "evening": "18:00", "night": "23:00",
}
_P_EVERY_N_DAYS_RU = re.compile(
    r"(?:каждые|каждый|раз\s+в)\s+(\d+)\s+(?:день|дня|дней)\b", _RE_FLAGS
)
_P_EVERY_N_HOURS_RU = re.compile(
    r"(?:каждые|каждый|раз\s+в)\s+(\d+)\s+(?:час|часа|часов)\b", _RE_FLAGS
)


# ─── Вспомогательное ─────────────────────────────────────────────────────────


def _clean_title(text: str, fallback: str) -> str:
    """Убирает оставшиеся предлоги и лишнюю пунктуацию по краям."""
    cleaned = re.sub(r"\s{2,}", " ", text).strip(" ,:;.-")
    words = cleaned.split()
    edge_prepositions = {
        "в", "во", "на", "к", "ко", "с", "со", "до", "после",
        "через", "у", "по", "около", "примерно",
        "by", "on", "at", "for", "in", "from",
    }
    while words and words[0].lower() in edge_prepositions:
        words.pop(0)
    while words and words[-1].lower() in edge_prepositions:
        words.pop()
    cleaned = " ".join(words).strip(" ,:;.-")
    return cleaned or fallback.strip()


def _nearest_day_of_month(day_n: int, today: date) -> Optional[date]:
    year, month = today.year, today.month
    for _ in range(13):
        last = _calendar.monthrange(year, month)[1]
        if day_n <= last:
            candidate = date(year, month, day_n)
            if candidate >= today:
                return candidate
        month += 1
        if month > 12:
            month = 1
            year += 1
    return None


def _next_weekday(today: date, weekday: int, force_next: bool = False) -> date:
    delta = (weekday - today.weekday()) % 7
    if force_next and delta == 0:
        delta = 7
    return today + timedelta(days=delta)


def _normalize_time(hour: int, minute: int, part: Optional[str] = None) -> Optional[str]:
    if minute < 0 or minute > 59 or hour < 0 or hour > 23:
        return None
    if part:
        part = part.lower()
        if part == "pm" and hour < 12:
            hour += 12
        elif part == "am" and hour == 12:
            hour = 0
        elif part in ("дня", "вечера") and hour < 12:
            hour += 12
        elif part == "ночи" and hour == 12:
            hour = 0
        elif part == "утра" and hour == 12:
            hour = 0
    return f"{hour:02d}:{minute:02d}"


def _apply_relative_clock(result: ParseResult, minutes: int) -> None:
    dt = datetime.now() + timedelta(minutes=minutes)
    result.date = dt.date().isoformat()
    result.time = dt.strftime("%H:%M")


def _future_date(
    day: int, month: int, year: Optional[int], today: date
) -> Optional[date]:
    """Дата с месяцем/днём; без года — ближайшая будущая (29 февраля ищет
    следующий високосный год)."""
    if year is not None:
        try:
            return date(int(year), month, day)
        except ValueError:
            return None
    candidate_year = today.year
    for _ in range(9):
        try:
            candidate = date(candidate_year, month, day)
        except ValueError:
            candidate_year += 1
            continue
        if candidate < today:
            candidate_year += 1
            continue
        return candidate
    return None


def _add_days_safe(today: date, days: int) -> Optional[str]:
    try:
        if days < 0 or days > 3_650_000:
            return None
        return (today + timedelta(days=days)).isoformat()
    except (OverflowError, ValueError):
        return None


def _add_weeks_safe(today: date, weeks: int) -> Optional[str]:
    return _add_days_safe(today, weeks * 7) if weeks <= 521_428 else None


def _add_months_safe(today: date, months: int) -> Optional[str]:
    if months < 0 or months > 12_000:
        return None
    try:
        month = today.month + months
        year = today.year + (month - 1) // 12
        month = (month - 1) % 12 + 1
        day = min(today.day, _calendar.monthrange(year, month)[1])
        return date(year, month, day).isoformat()
    except (OverflowError, ValueError):
        return None


def _cut(text: str, match) -> str:
    return text[:match.start()] + text[match.end():]


def _extract_dates_early(
    working: str, today: date, result: ParseResult
) -> str:
    """Полные даты и относительные даты разбираются ДО времени.

    Иначе «к 15 января» превращается в 15:00 без даты, а «tomorrow
    morning» теряет «завтра». Поздние блоки в parse_input остаются как
    страховка для форм, которые не покрыты здесь.
    """
    if result.date:
        return working

    # 1. Даты с названием месяца (RU «15 января», «25-го января»; EN).
    m = _P_DATE_EXPLICIT.search(working)
    if m:
        d = _future_date(
            int(m.group(1)), _MONTHS_RU[m.group(2).lower()],
            int(m.group(3)) if m.group(3) else None, today,
        )
        if d is not None:
            result.date = d.isoformat()
            return _cut(working, m)

    m = _P_DATE_EN_DM.search(working)
    if m:
        d = _future_date(
            int(m.group(1)), _MONTHS_EN[m.group(2).lower()],
            int(m.group(3)) if m.group(3) else None, today,
        )
        if d is not None:
            result.date = d.isoformat()
            return _cut(working, m)

    m = _P_DATE_EN_MD.search(working)
    if m:
        d = _future_date(
            int(m.group(2)), _MONTHS_EN[m.group(1).lower()],
            int(m.group(3)) if m.group(3) else None, today,
        )
        if d is not None:
            result.date = d.isoformat()
            return _cut(working, m)

    # 2. ISO и краткая дата.
    m = _P_DATE_ISO.search(working)
    if m:
        try:
            result.date = date.fromisoformat(m.group(1)).isoformat()
            return _cut(working, m)
        except ValueError:
            pass

    m = _P_DATE_SHORT.search(working)
    if m:
        d_n, mo_n = int(m.group(1)), int(m.group(2))
        if m.group(3):
            try:
                result.date = date(int(m.group(3)), mo_n, d_n).isoformat()
                return _cut(working, m)
            except ValueError:
                pass
        else:
            d = _future_date(d_n, mo_n, None, today)
            if d is not None:
                result.date = d.isoformat()
                return _cut(working, m)

    # 3. Относительные даты: «послезавтра» раньше «завтра», English
    # «day after tomorrow» раньше «tomorrow».
    if _P_DAY_AFTER.search(working):
        result.date = (today + timedelta(days=2)).isoformat()
        return _P_DAY_AFTER.sub("", working, count=1)
    m = _P_DAY_AFTER_EN.search(working)
    if m:
        result.date = (today + timedelta(days=2)).isoformat()
        return _cut(working, m)

    if _P_TODAY.search(working):
        result.date = today.isoformat()
        return _P_TODAY.sub("", working, count=1)
    if _P_TODAY_EN.search(working):
        result.date = today.isoformat()
        return _P_TODAY_EN.sub("", working, count=1)
    if _P_TOMORROW.search(working):
        result.date = (today + timedelta(days=1)).isoformat()
        return _P_TOMORROW.sub("", working, count=1)
    if _P_TOMORROW_EN.search(working):
        result.date = (today + timedelta(days=1)).isoformat()
        return _P_TOMORROW_EN.sub("", working, count=1)

    m = _P_IN_N_DAYS.search(working)
    if m:
        iso = _add_days_safe(today, int(m.group(1)))
        if iso:
            result.date = iso
            return _cut(working, m)

    m = _P_IN_N_WEEKS.search(working)
    if m:
        iso = _add_weeks_safe(today, int(m.group(1)))
        if iso:
            result.date = iso
            return _cut(working, m)

    m = _P_IN_N_MONTHS.search(working)
    if m:
        iso = _add_months_safe(today, int(m.group(1)))
        if iso:
            result.date = iso
            return _cut(working, m)

    if _P_IN_WEEK.search(working):
        result.date = (today + timedelta(weeks=1)).isoformat()
        return _P_IN_WEEK.sub("", working, count=1)
    if _P_IN_MONTH.search(working):
        iso = _add_months_safe(today, 1)
        if iso:
            result.date = iso
            return _P_IN_MONTH.sub("", working, count=1)

    m = _P_IN_N_DAYS_EN.search(working)
    if m:
        iso = _add_days_safe(today, int(m.group(1)))
        if iso:
            result.date = iso
            return _cut(working, m)

    m = _P_IN_N_WEEKS_EN.search(working)
    if m:
        iso = _add_weeks_safe(today, int(m.group(1)))
        if iso:
            result.date = iso
            return _cut(working, m)

    m = _P_IN_N_MONTHS_EN.search(working)
    if m:
        iso = _add_months_safe(today, int(m.group(1)))
        if iso:
            result.date = iso
            return _cut(working, m)

    if _P_IN_WEEK_EN.search(working):
        result.date = (today + timedelta(weeks=1)).isoformat()
        return _P_IN_WEEK_EN.sub("", working, count=1)
    if _P_IN_MONTH_EN.search(working):
        iso = _add_months_safe(today, 1)
        if iso:
            result.date = iso
            return _P_IN_MONTH_EN.sub("", working, count=1)

    return working


def _duration_minutes(value: str, unit: str) -> Optional[int]:
    try:
        amount = float(value.replace(",", "."))
    except ValueError:
        return None
    normalized = unit.lower()
    if normalized.startswith("час") or normalized == "ч" or normalized.startswith("h"):
        amount *= 60
    elif normalized.startswith("day") or normalized == "д":
        amount *= 24 * 60
    minutes = int(round(amount))
    if minutes <= 0:
        return None
    return min(minutes, 24 * 60)


def _parse_range(
    start_h: int, start_m: int, end_h: int, end_m: int
) -> Optional[tuple]:
    if not (0 <= start_h <= 23 and 0 <= end_h <= 23):
        return None
    if not (0 <= start_m <= 59 and 0 <= end_m <= 59):
        return None
    start = start_h * 60 + start_m
    end = end_h * 60 + end_m
    if end < start:
        end += 24 * 60
    duration = end - start
    if duration <= 0 or duration > 16 * 60:
        return None
    return f"{start_h:02d}:{start_m:02d}", duration


# ─── Разбор ──────────────────────────────────────────────────────────────────


def parse_input(text: str) -> ParseResult:
    """Разбирает свободный русский текст и извлекает поля события."""
    result = ParseResult()
    working = text.strip()
    today = date.today()

    # ── Теги и место ─────────────────────────────────────────────────────────
    for tag in _P_TAG.findall(working):
        if tag not in result.tags:
            result.tags.append(tag)
    working = _P_TAG.sub("", working)

    place = _P_PLACE.search(working)
    if place:
        result.location = place.group(1)
    working = _P_PLACE.sub("", working)

    # ── Диапазон «с 14 до 15» / «14:00–15:15» ────────────────────────────────
    range_match = (
        _P_RANGE_DASH.search(working)
        or _P_RANGE_WORDS.search(working)
        or _P_RANGE_WORDS_EN.search(working)
    )
    if range_match:
        groups = range_match.groups()
        start_h = int(groups[0])
        start_m = int(groups[1] or 0)
        end_h = int(groups[2])
        end_m = int(groups[3] or 0)
        parsed_range = _parse_range(start_h, start_m, end_h, end_m)
        if parsed_range:
            result.time, result.duration_minutes = parsed_range
            working = working[:range_match.start()] + working[range_match.end():]

    # ── Длительность «на час» / «на 30 минут» ────────────────────────────────
    if result.duration_minutes is None and _P_DURATION_HALF.search(working):
        result.duration_minutes = 30
        working = _P_DURATION_HALF.sub("", working, count=1)

    if result.duration_minutes is None and _P_DURATION_ONE_HALF.search(working):
        result.duration_minutes = 90
        working = _P_DURATION_ONE_HALF.sub("", working, count=1)

    if result.duration_minutes is None and _P_DURATION_HOUR.search(working):
        result.duration_minutes = 60
        working = _P_DURATION_HOUR.sub("", working, count=1)

    if result.duration_minutes is None:
        m = _P_DURATION.search(working)
        if m:
            minutes = _duration_minutes(m.group(1), m.group(2))
            if minutes:
                result.duration_minutes = minutes
                working = working[:m.start()] + working[m.end():]

    if result.duration_minutes is None and _P_DURATION_HALF_EN.search(working):
        result.duration_minutes = 30
        working = _P_DURATION_HALF_EN.sub("", working, count=1)
    if result.duration_minutes is None and _P_DURATION_ONE_HALF_EN.search(working):
        result.duration_minutes = 90
        working = _P_DURATION_ONE_HALF_EN.sub("", working, count=1)
    if result.duration_minutes is None and _P_DURATION_HOUR_EN.search(working):
        result.duration_minutes = 60
        working = _P_DURATION_HOUR_EN.sub("", working, count=1)
    if result.duration_minutes is None:
        m = _P_DURATION_EN.search(working)
        if m:
            minutes = _duration_minutes(m.group(1), m.group(2))
            if minutes:
                result.duration_minutes = minutes
                working = working[:m.start()] + working[m.end():]

    # ── Время ────────────────────────────────────────────────────────────────
    # Полные и относительные даты — раньше времени, иначе «к 15 января»
    # съедается как 15:00, а «tomorrow morning» теряет дату.
    working = _extract_dates_early(working, today, result)

    # English am/pm and "at HH:MM" forms first.
    m = _P_TIME_HM_AMPM_EN.search(working) if not result.time else None
    if m:
        normalized = _normalize_time(int(m.group(1)), int(m.group(2)), m.group(3))
        if normalized:
            result.time = normalized
            working = working[:m.start()] + working[m.end():]

    # Сначала точное «14:30» — оно не конфликтует с датами.
    if not result.time:
        m = _P_TIME_HM.search(working)
    else:
        m = None
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        part = m.group(3) if m.lastindex and m.lastindex >= 3 else None
        normalized = _normalize_time(hour, minute, part)
        if normalized:
            result.time = normalized
            working = working[:m.start()] + working[m.end():]

    if not result.time:
        m = _P_TIME_AMPM_EN.search(working)
        if m:
            normalized = _normalize_time(int(m.group(1)), 0, m.group(2))
            if normalized:
                result.time = normalized
                working = working[:m.start()] + working[m.end():]

    if not result.time:
        m = _P_TIME_AT_EN.search(working)
        if m:
            normalized = _normalize_time(
                int(m.group(1)), int(m.group(2) or 0), m.group(3)
            )
            if normalized:
                result.time = normalized
                working = working[:m.start()] + working[m.end():]

    if not result.time and _P_NOON_EN.search(working):
        result.time = "12:00"
        working = _P_NOON_EN.sub("", working, count=1)

    if not result.time and _P_MIDNIGHT_EN.search(working):
        result.time = "00:00"
        working = _P_MIDNIGHT_EN.sub("", working, count=1)

    if not result.time:
        m = _P_DAY_PART_EN.search(working)
        if m:
            part = (m.group(1) or "night").lower()
            result.time = _DAY_PART_TIME_EN.get(part)
            working = working[:m.start()] + working[m.end():]

    if not result.time:
        m = _P_DAY_PART_EN_BARE.search(working)
        if m:
            part = (m.group(1) or "night").lower()
            result.time = _DAY_PART_TIME_EN.get(part)
            working = working[:m.start()] + working[m.end():]

    if not result.time:
        m = _P_TIME_HOURS.search(working)
        if m:
            normalized = _normalize_time(
                int(m.group(1)), 0, m.group(2) if m.lastindex and m.lastindex >= 2 else None
            )
            if normalized:
                result.time = normalized
                working = working[:m.start()] + working[m.end():]

    if not result.time:
        m = _P_TIME_AM.search(working)
        if m:
            normalized = _normalize_time(int(m.group(1)), 0, "утра")
            if normalized:
                result.time = normalized
                working = working[:m.start()] + working[m.end():]

    if not result.time:
        m = _P_TIME_PM.search(working)
        if m:
            normalized = _normalize_time(int(m.group(1)), 0, "дня")
            if normalized:
                result.time = normalized
                working = working[:m.start()] + working[m.end():]

    if not result.time and _P_NOON.search(working):
        result.time = "12:00"
        working = _P_NOON.sub("", working, count=1)

    if not result.time and _P_MIDNIGHT.search(working):
        result.time = "00:00"
        working = _P_MIDNIGHT.sub("", working, count=1)

    if not result.time:
        m = _P_DAY_PART.search(working)
        if m:
            result.time = _DAY_PART_TIME.get(m.group(1).lower())
            working = working[:m.start()] + working[m.end():]

    if not result.time:
        m = _P_TIME_BARE.search(working)
        if m:
            normalized = _normalize_time(int(m.group(1)), 0)
            if normalized:
                result.time = normalized
                working = working[:m.start()] + working[m.end():]

    # ── Относительное время («через час», «через 30 минут») ─────────────────
    relative_clock_done = False
    if _P_IN_HALF_HOUR.search(working):
        _apply_relative_clock(result, 30)
        working = _P_IN_HALF_HOUR.sub("", working)
        relative_clock_done = True
    else:
        m = _P_IN_N_MINUTES.search(working)
        if m:
            _apply_relative_clock(result, int(m.group(1)))
            working = working[:m.start()] + working[m.end():]
            relative_clock_done = True
        else:
            m = _P_IN_HOUR.search(working)
            if m:
                _apply_relative_clock(result, 60)
                working = working[:m.start()] + working[m.end():]
                relative_clock_done = True
            else:
                m = _P_IN_N_HOURS.search(working)
                if m:
                    _apply_relative_clock(result, int(m.group(1)) * 60)
                    working = working[:m.start()] + working[m.end():]
                    relative_clock_done = True

    if not relative_clock_done:
        relative_clock_done = False
        if _P_IN_HALF_HOUR_EN.search(working):
            _apply_relative_clock(result, 30)
            working = _P_IN_HALF_HOUR_EN.sub("", working)
            relative_clock_done = True
        else:
            m = _P_IN_N_MINUTES_EN.search(working)
            if m:
                _apply_relative_clock(result, int(m.group(1)))
                working = working[:m.start()] + working[m.end():]
                relative_clock_done = True
            else:
                m = _P_IN_HOUR_EN.search(working)
                if m:
                    _apply_relative_clock(result, 60)
                    working = working[:m.start()] + working[m.end():]
                    relative_clock_done = True
                else:
                    m = _P_IN_N_HOURS_EN.search(working)
                    if m:
                        _apply_relative_clock(result, int(m.group(1)) * 60)
                        working = working[:m.start()] + working[m.end():]
                        relative_clock_done = True

    # ── Повторение ───────────────────────────────────────────────────────────
    weekday_recurrence: Optional[int] = None
    # Day-of-month forms must run before the generic monthly rule.
    if result.recurrence is None:
        m = (
            _P_EVERY_MONTH_DAY_EN.search(working)
            or _P_DAY_OF_MONTH_EN.search(working)
            or _P_EVERY_MONTH_DAY2_EN.search(working)
        )
        if m:
            day_n = int(m.group(1))
            if 1 <= day_n <= 31:
                result.recurrence = f"day_of_month:{day_n}"
                target = _nearest_day_of_month(day_n, today)
                if target:
                    result.date = target.isoformat()
                working = working[:m.start()] + working[m.end():]

    if result.recurrence is None and _P_EVERY_N_WEEKS.search(working):
        result.recurrence = "biweekly"
        working = _P_EVERY_N_WEEKS.sub("", working)
    elif result.recurrence is None and _P_EVERY_N_WEEKS_EN.search(working):
        result.recurrence = "biweekly"
        working = _P_EVERY_N_WEEKS_EN.sub("", working)
    else:
        m = _P_EVERY_WEEKDAY.search(working)
        if m:
            token = m.group(1).lower()
            weekday_recurrence = _WEEKDAYS_PLURAL.get(
                token, _WEEKDAYS.get(token)
            )
            if weekday_recurrence is not None:
                result.recurrence = "biweekly" if "второй" in m.group(0).lower() else "weekly"
                working = working[:m.start()] + working[m.end():]
        if result.recurrence is None:
            m = _P_EVERY_WEEKDAY_EN.search(working)
            if m:
                weekday_recurrence = _P_WEEKDAYS_EN.get(m.group(2).lower())
                if weekday_recurrence is not None:
                    result.recurrence = (
                        "biweekly" if (m.group(1) or "").lower() in ("second", "other") else "weekly"
                    )
                    working = working[:m.start()] + working[m.end():]
        if result.recurrence is None and _P_WEEKLY.search(working):
            result.recurrence = "weekly"
            working = _P_WEEKLY.sub("", working)
        elif result.recurrence is None and _P_DAILY.search(working):
            result.recurrence = "daily"
            working = _P_DAILY.sub("", working)
        elif result.recurrence is None and _P_MONTHLY.search(working):
            result.recurrence = "monthly"
            working = _P_MONTHLY.sub("", working)
        elif result.recurrence is None and _P_YEARLY.search(working):
            result.recurrence = "yearly"
            working = _P_YEARLY.sub("", working)

    if result.recurrence is None:
        m = _P_EVERY_N_DAYS_RU.search(working)
        if m:
            result.recurrence = f"every_days:{max(1, int(m.group(1)))}"
            working = working[:m.start()] + working[m.end():]
    if result.recurrence is None:
        m = _P_EVERY_N_HOURS_RU.search(working)
        if m:
            result.recurrence = f"every_hours:{max(1, int(m.group(1)))}"
            working = working[:m.start()] + working[m.end():]
    if result.recurrence is None:
        m = _P_EVERY_N_DAYS_EN.search(working)
        if m:
            result.recurrence = f"every_days:{max(1, int(m.group(1)))}"
            working = working[:m.start()] + working[m.end():]
    if result.recurrence is None:
        m = _P_EVERY_N_HOURS_EN.search(working)
        if m:
            result.recurrence = f"every_hours:{max(1, int(m.group(1)))}"
            working = working[:m.start()] + working[m.end():]
    if result.recurrence is None and _P_WEEKLY_EN.search(working):
        result.recurrence = "weekly"
        working = _P_WEEKLY_EN.sub("", working)
    elif result.recurrence is None and _P_DAILY_EN.search(working):
        result.recurrence = "daily"
        working = _P_DAILY_EN.sub("", working)
    elif result.recurrence is None and _P_MONTHLY_EN.search(working):
        result.recurrence = "monthly"
        working = _P_MONTHLY_EN.sub("", working)
    elif result.recurrence is None and _P_YEARLY_EN.search(working):
        result.recurrence = "yearly"
        working = _P_YEARLY_EN.sub("", working)

    # ── Дата по числу месяца (русская форма) ─────────────────────────────────
    if not result.recurrence:
        m = _P_DAY_OF_MONTH.search(working)
        if m:
            day_n = int(m.group(1))
            if 1 <= day_n <= 31:
                result.recurrence = f"day_of_month:{day_n}"
                target = _nearest_day_of_month(day_n, today)
                if target:
                    result.date = target.isoformat()
                working = working[:m.start()] + working[m.end():]

    # ── День недели (разовое событие) ────────────────────────────────────────
    if not result.date and not relative_clock_done:
        m = _P_WEEKDAY.search(working)
        if m:
            token = m.group(1).lower()
            weekday = _WEEKDAYS.get(token)
            if weekday is not None:
                force_next = "следующ" in m.group(0).lower()
                target = _next_weekday(today, weekday, force_next)
                result.date = target.isoformat()
                working = working[:m.start()] + working[m.end():]

    if not result.date and not relative_clock_done:
        m = _P_WEEKDAY_EN.search(working)
        if m:
            prefix = (m.group(1) or "").lower()
            # Avoid treating a recurrence phrase like "every Monday" as a
            # single occurrence after it has already been consumed.
            weekday = _P_WEEKDAYS_EN.get(m.group(2).lower())
            if weekday is not None and not _P_EVERY_WEEKDAY.search(working):
                force_next = prefix == "next"
                target = _next_weekday(today, weekday, force_next)
                result.date = target.isoformat()
                working = working[:m.start()] + working[m.end():]

    # ── Дата для повторения по дню недели ────────────────────────────────────
    if result.recurrence in ("weekly", "biweekly") and weekday_recurrence is not None:
        target = _next_weekday(today, weekday_recurrence)
        result.date = target.isoformat()

    # ── Относительные даты ───────────────────────────────────────────────────
    if not result.date and not relative_clock_done:
        if _P_TODAY.search(working):
            result.date = today.isoformat()
            working = _P_TODAY.sub("", working)
        elif _P_TOMORROW.search(working):
            result.date = (today + timedelta(days=1)).isoformat()
            working = _P_TOMORROW.sub("", working)
        elif _P_DAY_AFTER.search(working):
            result.date = (today + timedelta(days=2)).isoformat()
            working = _P_DAY_AFTER.sub("", working)

    if not result.date and not relative_clock_done:
        m = _P_IN_N_DAYS.search(working)
        if m:
            iso = _add_days_safe(today, int(m.group(1)))
            if iso:
                result.date = iso
                working = working[:m.start()] + working[m.end():]

    if not result.date and not relative_clock_done:
        m = _P_IN_N_WEEKS.search(working)
        if m:
            iso = _add_weeks_safe(today, int(m.group(1)))
            if iso:
                result.date = iso
                working = working[:m.start()] + working[m.end():]

    if not result.date and not relative_clock_done and _P_IN_WEEK.search(working):
        result.date = (today + timedelta(weeks=1)).isoformat()
        working = _P_IN_WEEK.sub("", working)

    if not result.date and not relative_clock_done:
        m = _P_IN_N_MONTHS.search(working)
        if m:
            iso = _add_months_safe(today, int(m.group(1)))
            if iso:
                result.date = iso
                working = working[:m.start()] + working[m.end():]

    if not result.date and not relative_clock_done and _P_IN_MONTH.search(working):
        iso = _add_months_safe(today, 1)
        if iso:
            result.date = iso
            working = _P_IN_MONTH.sub("", working)

    if not result.date and not relative_clock_done:
        if _P_TODAY_EN.search(working):
            result.date = today.isoformat()
            working = _P_TODAY_EN.sub("", working)
        elif _P_DAY_AFTER_EN.search(working):
            result.date = (today + timedelta(days=2)).isoformat()
            working = _P_DAY_AFTER_EN.sub("", working)
        elif _P_TOMORROW_EN.search(working):
            result.date = (today + timedelta(days=1)).isoformat()
            working = _P_TOMORROW_EN.sub("", working)

    if not result.date and not relative_clock_done:
        m = _P_IN_N_DAYS_EN.search(working)
        if m:
            iso = _add_days_safe(today, int(m.group(1)))
            if iso:
                result.date = iso
                working = working[:m.start()] + working[m.end():]
    if not result.date and not relative_clock_done:
        m = _P_IN_N_WEEKS_EN.search(working)
        if m:
            iso = _add_weeks_safe(today, int(m.group(1)))
            if iso:
                result.date = iso
                working = working[:m.start()] + working[m.end():]
    if not result.date and not relative_clock_done and _P_IN_WEEK_EN.search(working):
        result.date = (today + timedelta(weeks=1)).isoformat()
        working = _P_IN_WEEK_EN.sub("", working)
    if not result.date and not relative_clock_done:
        m = _P_IN_N_MONTHS_EN.search(working)
        if m:
            iso = _add_months_safe(today, int(m.group(1)))
            if iso:
                result.date = iso
                working = working[:m.start()] + working[m.end():]
    if not result.date and not relative_clock_done and _P_IN_MONTH_EN.search(working):
        iso = _add_months_safe(today, 1)
        if iso:
            result.date = iso
            working = _P_IN_MONTH_EN.sub("", working)

    # ── Явная дата: «15 января» / "15 January" ──────────────────────────────
    if not result.date:
        m = _P_DATE_EXPLICIT.search(working)
        if m:
            day = int(m.group(1))
            month = _MONTHS_RU[m.group(2).lower()]
            year = int(m.group(3)) if m.group(3) else today.year
            try:
                d = date(year, month, day)
                if d < today and not m.group(3):
                    d = d.replace(year=year + 1)
                result.date = d.isoformat()
                working = working[:m.start()] + working[m.end():]
            except ValueError:
                pass

    if not result.date:
        m = _P_DATE_EN_DM.search(working)
        if m:
            day = int(m.group(1))
            month = _MONTHS_EN[m.group(2).lower()]
            year = int(m.group(3)) if m.group(3) else today.year
            try:
                d = date(year, month, day)
                if d < today and not m.group(3):
                    d = d.replace(year=year + 1)
                result.date = d.isoformat()
                working = working[:m.start()] + working[m.end():]
            except ValueError:
                pass
    if not result.date:
        m = _P_DATE_EN_MD.search(working)
        if m:
            month = _MONTHS_EN[m.group(1).lower()]
            day = int(m.group(2))
            year = int(m.group(3)) if m.group(3) else today.year
            try:
                d = date(year, month, day)
                if d < today and not m.group(3):
                    d = d.replace(year=year + 1)
                result.date = d.isoformat()
                working = working[:m.start()] + working[m.end():]
            except ValueError:
                pass

    # ── ISO / краткая дата ───────────────────────────────────────────────────
    if not result.date:
        m = _P_DATE_ISO.search(working)
        if m:
            try:
                result.date = date.fromisoformat(m.group(1)).isoformat()
                working = working[:m.start()] + working[m.end():]
            except ValueError:
                pass

    if not result.date:
        m = _P_DATE_SHORT.search(working)
        if m:
            d_n = int(m.group(1))
            mo_n = int(m.group(2))
            if m.group(3):
                try:
                    result.date = date(
                        int(m.group(3)), mo_n, d_n
                    ).isoformat()
                    working = working[:m.start()] + working[m.end():]
                except ValueError:
                    pass
            else:
                d = _future_date(d_n, mo_n, None, today)
                if d is not None:
                    result.date = d.isoformat()
                    working = working[:m.start()] + working[m.end():]

    # Повторение без даты («пить таблетки каждый день в 9») получает
    # ближайшее вхождение — сегодня, чтобы не стать планом без даты.
    if result.recurrence and not result.date:
        result.date = today.isoformat()

    # ── Название = оставшийся текст ──────────────────────────────────────────
    result.title = _clean_title(working, text)
    return result


def format_duration(minutes: Optional[int]) -> str:
    """«30 мин», «1 ч», «1 ч 30 мин» (localized)."""
    if not minutes or minutes <= 0:
        return ""
    hours, rest = divmod(int(minutes), 60)
    if hours and rest:
        return tr("{hours} ч {rest} мин").format(hours=hours, rest=rest)
    if hours:
        return tr("{hours} ч").format(hours=hours)
    return tr("{rest} мин").format(rest=rest)


def describe_recurrence(recurrence: Optional[str]) -> str:
    """Возвращает читаемое описание правила повторения."""
    if not recurrence:
        return ""
    mapping = {
        "daily": "Ежедневно",
        "weekly": "Еженедельно",
        "biweekly": "Каждые 2 недели",
        "monthly": "Ежемесячно",
        "yearly": "Ежегодно",
    }
    if recurrence in mapping:
        return tr(mapping[recurrence])
    if recurrence.startswith("day_of_month:"):
        day = recurrence.split(":")[1]
        return tr("Каждое {day}-е число").format(day=day)
    if recurrence.startswith("every_days:"):
        try:
            days = int(recurrence.split(":", 1)[1])
        except (IndexError, ValueError):
            return recurrence
        return tr("Каждые {count} {unit}").format(
            count=days, unit=plural_unit(days, "день", "дня", "дней")
        )
    if recurrence.startswith("every_hours:"):
        try:
            hours = int(recurrence.split(":", 1)[1])
        except (IndexError, ValueError):
            return recurrence
        return tr("Каждые {count} {unit}").format(
            count=hours, unit=plural_unit(hours, "час", "часа", "часов")
        )
    from .recurrence import parse_custom_recurrence

    custom = parse_custom_recurrence(recurrence)
    if custom is not None:
        return custom.describe()
    return recurrence
