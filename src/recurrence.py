"""
recurrence.py — календарные интервалы повторения.

Пользователь задаёт интервал компактной строкой: ``1ч3д2м1г``
(часы, дни, месяцы, годы). Месяцы и годы считаются календарно:
``2м`` — каждые два месяца, а не 60 дней. Внутри приложения интервал
хранится как ``every_calendar:1h3d2m1y``.
"""

from __future__ import annotations

import calendar
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Iterator, Optional

from .i18n import plural_unit, tr

PREFIX = "every_calendar:"

_UNIT_WORDS = {
    # часы
    "ч": "h", "час": "h", "часа": "h", "часов": "h",
    "h": "h", "hour": "h", "hours": "h",
    # дни
    "д": "d", "день": "d", "дня": "d", "дней": "d",
    "d": "d", "day": "d", "days": "d",
    # месяцы
    "м": "m", "мес": "m", "месяц": "m", "месяца": "m",
    "месяцев": "m", "month": "m", "months": "m", "m": "m",
    # годы
    "г": "y", "год": "y", "года": "y", "лет": "y",
    "y": "y", "year": "y", "years": "y",
}

_UNIT_RE = re.compile(
    r"(\d+)\s*("
    + "|".join(
        sorted((re.escape(word) for word in _UNIT_WORDS), key=len, reverse=True)
    )
    + r")",
    re.IGNORECASE,
)

_SEPARATORS_RE = re.compile(r"[\s,;.]+")


@dataclass(frozen=True)
class CustomInterval:
    """Календарный интервал повторения."""

    hours: int = 0
    days: int = 0
    months: int = 0
    years: int = 0

    def __post_init__(self) -> None:
        for name in ("hours", "days", "months", "years"):
            value = int(getattr(self, name))
            if value < 0:
                raise ValueError(f"{name} must be non-negative")
            object.__setattr__(self, name, value)
        if self.is_empty:
            raise ValueError("interval is empty")

    @property
    def is_empty(self) -> bool:
        return not (self.hours or self.days or self.months or self.years)

    @property
    def total_months(self) -> int:
        return self.years * 12 + self.months

    @property
    def fixed_seconds(self) -> int:
        """Секунды, если интервал не содержит месяцев/лет."""
        if self.total_months:
            return 0
        return self.days * 86400 + self.hours * 3600

    @property
    def has_time_shift(self) -> bool:
        """Меняется ли время суток от вхождения к вхождению."""
        return self.hours > 0

    def to_recurrence(self) -> str:
        parts = []
        for unit, value in (
            ("h", self.hours),
            ("d", self.days),
            ("m", self.months),
            ("y", self.years),
        ):
            if value:
                parts.append(f"{value}{unit}")
        return PREFIX + "".join(parts)

    def describe(self) -> str:
        parts = []
        for value, one, few, many in (
            (self.years, "год", "года", "лет"),
            (self.months, "месяц", "месяца", "месяцев"),
            (self.days, "день", "дня", "дней"),
            (self.hours, "час", "часа", "часов"),
        ):
            if value:
                parts.append(f"{value} {plural_unit(value, one, few, many)}")
        if not parts:
            return ""
        if len(parts) == 1 and self.years + self.months + self.days + self.hours == 1:
            return tr("Каждый {value}").format(value=parts[0])
        return tr("Каждые {value}").format(value=" ".join(parts))


def parse_interval_text(text: str) -> Optional[CustomInterval]:
    """Разбирает ``1ч3д2м1г``, ``1h3d2m1y`` или ``1 час 3 дня``.

    Возвращает None, если строка пустая, содержит неизвестные символы или
    ни одной ненулевой единицы.
    """
    raw = (text or "").strip().lower()
    if not raw:
        return None

    values = {"h": 0, "d": 0, "m": 0, "y": 0}
    position = 0
    matched = False
    for match in _UNIT_RE.finditer(raw):
        gap = raw[position:match.start()]
        if gap and not _SEPARATORS_RE.fullmatch(gap):
            return None
        try:
            value = int(match.group(1))
        except ValueError:
            return None
        if value < 0 or value > 9999:
            return None
        unit = _UNIT_WORDS[match.group(2).lower()]
        values[unit] += value
        position = match.end()
        matched = True

    if not matched:
        return None
    tail = raw[position:]
    if tail and not _SEPARATORS_RE.fullmatch(tail):
        return None
    if not any(values.values()):
        return None
    # Не даём календарной арифметике выйти за пределы datetime (год 9999):
    # максимум 100 лет / 1200 месяцев; часы и дни — до 9999.
    if (
        values["h"] > 9999
        or values["d"] > 9999
        or values["y"] > 100
        or values["y"] * 12 + values["m"] > 1200
    ):
        return None
    return CustomInterval(
        hours=values["h"],
        days=values["d"],
        months=values["m"],
        years=values["y"],
    )


def parse_custom_recurrence(recurrence: Optional[str]) -> Optional[CustomInterval]:
    """Разбирает внутренний формат ``every_calendar:...``."""
    if not recurrence or not recurrence.startswith(PREFIX):
        return None
    return parse_interval_text(recurrence[len(PREFIX):])


def is_custom(recurrence: Optional[str]) -> bool:
    return bool(recurrence and recurrence.startswith(PREFIX))


def add_months(moment: datetime, months: int) -> datetime:
    """Прибавляет календарные месяцы с переносом на последний день месяца."""
    if not months:
        return moment
    total = moment.year * 12 + (moment.month - 1) + int(months)
    year, month_index = divmod(total, 12)
    month = month_index + 1
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


def add_interval(
    moment: datetime, interval: CustomInterval, multiplier: int = 1
) -> datetime:
    multiplier = int(multiplier)
    months = multiplier * interval.total_months
    result = add_months(moment, months)
    return result + timedelta(
        days=multiplier * interval.days,
        hours=multiplier * interval.hours,
    )


def occurrence(
    origin: datetime, interval: CustomInterval, index: int
) -> datetime:
    return add_interval(origin, interval, max(0, int(index)))


def _fixed_index(
    origin: datetime, step_seconds: int, target: datetime
) -> int:
    elapsed = (target - origin).total_seconds()
    return max(0, int(math.ceil(elapsed / step_seconds)))


def _candidate_indices(
    origin: datetime, interval: CustomInterval, target: datetime
) -> Iterator[int]:
    if interval.total_months == 0:
        step = interval.fixed_seconds
        if step <= 0:
            return
        start = _fixed_index(origin, step, target)
        for index in range(max(0, start - 1), start + 2):
            yield index
        return

    average_seconds = (
        (interval.total_months * 30.44 + interval.days) * 86400
        + interval.hours * 3600
    )
    if average_seconds <= 0:
        return
    approx = int(
        max(0.0, (target - origin).total_seconds()) / average_seconds
    )
    for index in range(max(0, approx - 3), approx + 4):
        yield index


def matches_datetime(
    origin: datetime,
    interval: CustomInterval,
    target: datetime,
    tolerance_seconds: float = 1.0,
) -> bool:
    if target < origin:
        return False
    for index in _candidate_indices(origin, interval, target):
        if abs((occurrence(origin, interval, index) - target).total_seconds()) <= tolerance_seconds:
            return True
    return False


def occurrence_on_date(
    origin: datetime,
    interval: CustomInterval,
    target_date: date,
    now: Optional[datetime] = None,
) -> Optional[datetime]:
    """Первое вхождение интервала в указанную дату (или None)."""
    if not interval or target_date < origin.date():
        return None

    if interval.total_months == 0:
        step = interval.fixed_seconds
        if step <= 0:
            return None
        day_start = datetime.combine(target_date, time.min)
        day_end = day_start + timedelta(days=1)
        if day_end <= origin:
            return None
        start = max(day_start, origin)
        index = _fixed_index(origin, step, start)
        value = occurrence(origin, interval, index)
        if value.date() != target_date:
            return None

        # Для сегодняшнего дня показываем ближайшее будущее вхождение.
        moment = now or datetime.now()
        if target_date == moment.date() and value < moment:
            later_index = _fixed_index(origin, step, moment)
            later = occurrence(origin, interval, later_index)
            if later.date() == target_date:
                value = later
        return value

    for index in _candidate_indices(
        origin, interval, datetime.combine(target_date, time.min)
    ):
        value = occurrence(origin, interval, index)
        if value.date() == target_date:
            return value
    return None


def matches_date(
    origin: datetime, interval: CustomInterval, target_date: date
) -> bool:
    return occurrence_on_date(origin, interval, target_date) is not None


def next_datetime(
    origin: datetime, interval: CustomInterval, after: datetime
) -> Optional[datetime]:
    """Ближайшее вхождение начиная с ``after`` (включительно)."""
    if after <= origin:
        return origin

    if interval.total_months == 0:
        step = interval.fixed_seconds
        if step <= 0:
            return None
        return occurrence(origin, interval, _fixed_index(origin, step, after))

    average_seconds = (
        (interval.total_months * 30.44 + interval.days) * 86400
        + interval.hours * 3600
    )
    if average_seconds <= 0:
        return None
    approx = int(
        max(0.0, (after - origin).total_seconds()) / average_seconds
    )
    index = max(0, approx)
    guard = 0
    # Календарные месяцы и переносы могут сдвинуть оценку на пару шагов.
    while index > 0 and occurrence(origin, interval, index - 1) >= after and guard < 64:
        index -= 1
        guard += 1
    guard = 0
    while occurrence(origin, interval, index) < after and guard < 64:
        index += 1
        guard += 1
    return occurrence(origin, interval, index)


def dates_between(
    origin: datetime,
    interval: CustomInterval,
    start: date,
    end: date,
) -> Iterator[date]:
    """Даты вхождений в диапазоне [start, end], без повторов."""
    if end < start or end < origin.date():
        return

    if interval.total_months == 0:
        step = interval.fixed_seconds
        if step <= 0:
            return
        first = max(start, origin.date())
        day_start = datetime.combine(first, time.min)
        if first == origin.date():
            index = 0
        else:
            index = _fixed_index(origin, step, day_start)
        last_date: Optional[date] = None
        while True:
            value = occurrence(origin, interval, index)
            if value.date() > end:
                break
            if value.date() >= start and value.date() != last_date:
                yield value.date()
                last_date = value.date()
            index += 1
        return

    step_months = interval.total_months
    average_seconds = (
        (step_months * 30.44 + interval.days) * 86400
        + interval.hours * 3600
    )
    if average_seconds <= 0:
        return
    approx = int(
        max(
            0.0,
            (datetime.combine(start, time.min) - origin).total_seconds(),
        ) / average_seconds
    )
    index = max(0, approx - 3)
    guard = 0
    while guard < 100000:
        value = occurrence(origin, interval, index)
        if value.date() > end:
            break
        if value.date() >= start:
            yield value.date()
        index += 1
        guard += 1


def calendar_diff(start: date, end: date) -> Optional[tuple[int, int, int]]:
    """Полные годы, месяцы и дни между датами (end >= start)."""
    if end < start:
        return None
    start_dt = datetime.combine(start, time.min)
    end_dt = datetime.combine(end, time.min)

    years = end.year - start.year
    if add_months(start_dt, years * 12) > end_dt:
        years -= 1
    anchor = add_months(start_dt, years * 12)

    months = 0
    while months < 11 and add_months(anchor, months + 1) <= end_dt:
        months += 1
    anchor = add_months(anchor, months)
    days = (end_dt - anchor).days
    return max(0, years), months, max(0, days)
