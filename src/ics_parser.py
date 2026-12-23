"""
ics_parser.py — Парсер .ics файлов (iCalendar) для Smart Planner 1.0
by z.h.0.r.a

Поддерживаемые форматы:
  - DTSTART:YYYYMMDDTHHMMSSZ        (UTC → локальное время)
  - DTSTART:YYYYMMDDTHHMMSS         (local)
  - DTSTART;TZID=Europe/Moscow:YYYYMMDDTHHMMSS  (Google Calendar)
  - DTSTART;VALUE=DATE:YYYYMMDD     (all-day)
  - SUMMARY, DESCRIPTION, UID, LOCATION
  - RRULE: FREQ=DAILY/WEEKLY/MONTHLY/YEARLY (+ INTERVAL)

Без внешних зависимостей — только stdlib. Для TZID нужна база зон IANA
(на Linux она системная; на Windows при отсутствии tzdata такой TZID
читается как локальное время).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import List, Dict, Optional, Tuple

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover — Python < 3.9
    ZoneInfo = None
    ZoneInfoNotFoundError = Exception

from .models import Event

from .i18n import tr
from .description_clean import (
    clean_ics_description,
    first_sentence,
    truncate_description,
)



# ────────────────────────────────────────────────────────────────────────────
# Вспомогательные функции
# ────────────────────────────────────────────────────────────────────────────

def _unfold(text: str) -> str:
    """Разворачивает продолжения строк RFC 5545 (CRLF + пробел/таб)."""
    # Handle both CRLF and LF line endings
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Unfold: newline followed by space/tab is a line continuation
    return re.sub(r"\n[ \t]", "", text)


def _parse_dtstart(value: str, params: Dict[str, str]) -> Tuple[Optional[str], Optional[str]]:
    """
    Разбирает значение DTSTART.
    Возвращает (date_str "YYYY-MM-DD", time_str "HH:MM" или None).
    """
    # All-day: VALUE=DATE
    if params.get("VALUE") == "DATE" or (len(value) == 8 and value.isdigit()):
        try:
            d = datetime.strptime(value, "%Y%m%d").date()
            return d.isoformat(), None
        except ValueError:
            return None, None

    raw = (value or "").strip()
    is_utc = raw.upper().endswith("Z")
    clean = raw[:-1] if is_utc else raw

    parsed: Optional[datetime] = None
    # Try YYYYMMDDTHHMMSS
    for fmt in ("%Y%m%dT%H%M%S", "%Y%m%dT%H%M"):
        try:
            parsed = datetime.strptime(clean, fmt)
            break
        except ValueError:
            continue
    if parsed is None:
        # Try ISO: 2025-04-15T10:00:00
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M"):
            try:
                parsed = datetime.strptime(clean, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        return None, None

    if is_utc:
        local = parsed.replace(tzinfo=timezone.utc).astimezone()
        return local.date().isoformat(), local.strftime("%H:%M")

    tzid = params.get("TZID")
    if tzid and ZoneInfo is not None:
        try:
            tz = ZoneInfo(tzid)
        except (ZoneInfoNotFoundError, KeyError, ValueError):
            tz = None
        if tz is not None:
            try:
                local = parsed.replace(tzinfo=tz).astimezone()
            except (OverflowError, ValueError):
                pass
            else:
                return local.date().isoformat(), local.strftime("%H:%M")

    return parsed.date().isoformat(), parsed.strftime("%H:%M")


def _parse_rrule(rrule: str) -> Optional[str]:
    """
    Разбирает RRULE и возвращает строку повторения в формате приложения.
    Поддерживаются: DAILY, WEEKLY, MONTHLY.
    BYDAY=MO,WE,FR → weekly (упрощённо).
    """
    if not rrule:
        return None
    parts = {}
    for part in rrule.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            parts[k.strip().upper()] = v.strip()

    freq = parts.get("FREQ", "").upper()
    try:
        interval = int(parts.get("INTERVAL", "1"))
    except (TypeError, ValueError):
        return None
    if interval < 1:
        return None

    if freq == "DAILY":
        if interval == 1:
            return "daily"
        return f"every_days:{interval}"
    if freq == "WEEKLY":
        if interval == 1:
            return "weekly"
        if interval == 2:
            return "biweekly"
        return f"every_days:{7 * interval}"
    if freq == "MONTHLY":
        if interval == 1:
            return "monthly"
        return f"every_calendar:{interval}m"
    if freq == "YEARLY":
        if interval == 1:
            return "yearly"
        return f"every_calendar:{interval}y"
    return None


def _unescape(text: str) -> str:
    """Раскодирует escaped символы iCalendar."""
    text = text.replace("\\n", "\n")
    text = text.replace("\\N", "\n")
    text = text.replace("\\,", ",")
    text = text.replace("\\;", ";")
    text = text.replace("\\\\", "\\")
    return text


def _parse_property_line(line: str) -> Tuple[str, Dict[str, str], str]:
    """
    Разбирает одну строку свойства iCalendar.
    Возвращает (property_name, params_dict, value).
    Например: DTSTART;TZID=Europe/Moscow:20250415T100000
    → ("DTSTART", {"TZID": "Europe/Moscow"}, "20250415T100000")
    """
    # Split name+params from value at first ':'
    # But beware of ':' inside param values (e.g. TZID=America/New_York)
    colon_idx = line.find(":")
    if colon_idx < 0:
        return line.strip(), {}, ""

    name_params = line[:colon_idx]
    value = line[colon_idx + 1:]

    parts = name_params.split(";")
    prop_name = parts[0].strip().upper()
    params: Dict[str, str] = {}
    for part in parts[1:]:
        if "=" in part:
            k, v = part.split("=", 1)
            params[k.strip().upper()] = v.strip().strip('"')
        else:
            params[part.strip().upper()] = ""

    return prop_name, params, value.strip()


# ────────────────────────────────────────────────────────────────────────────
# Структура результата
# ────────────────────────────────────────────────────────────────────────────

class ICSEvent:
    """Промежуточное представление VEVENT из .ics файла."""

    __slots__ = (
        "uid", "summary", "description", "location", "url",
        "date_str", "time_str", "recurrence", "raw_uid",
    )

    def __init__(self):
        self.uid: str = ""
        self.summary: str = ""
        self.description: str = ""
        self.location: str = ""
        self.url: str = ""
        self.date_str: Optional[str] = None
        self.time_str: Optional[str] = None
        self.recurrence: Optional[str] = None
        self.raw_uid: str = ""

    def dedup_key(self) -> str:
        """Ключ дедупликации: UID или title+date."""
        if self.raw_uid:
            return self.raw_uid
        return f"{self.summary.lower()}|{self.date_str or ''}"


# ────────────────────────────────────────────────────────────────────────────
# Основной парсер
# ────────────────────────────────────────────────────────────────────────────

class ICSParser:
    """
    Парсер .ics файлов.
    Использует только stdlib, без внешних зависимостей.
    """

    def parse_file(self, path: str) -> List[ICSEvent]:
        """Читает .ics файл и возвращает список ICSEvent."""
        # Try UTF-8 first, fall back to latin-1 (common for older iCal exports)
        for encoding in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                with open(path, "r", encoding=encoding) as f:
                    content = f.read()
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ValueError(tr("Не удалось прочитать файл: {path}").format(path=path))

        return self.parse_string(content)

    def parse_string(self, content: str) -> List[ICSEvent]:
        """Парсит строку iCalendar и возвращает список ICSEvent."""
        content = _unfold(content)
        events: List[ICSEvent] = []
        lines = content.split("\n")

        in_vevent = False
        current: Optional[ICSEvent] = None

        for line in lines:
            line = line.rstrip()
            if not line:
                continue

            upper = line.upper()

            if upper == "BEGIN:VEVENT":
                in_vevent = True
                current = ICSEvent()
                continue

            if upper == "END:VEVENT":
                in_vevent = False
                if current and current.summary:
                    events.append(current)
                current = None
                continue

            if not in_vevent or current is None:
                continue

            prop_name, params, value = _parse_property_line(line)

            if prop_name == "UID":
                current.raw_uid = value
                current.uid = value

            elif prop_name == "SUMMARY":
                current.summary = _unescape(value)

            elif prop_name == "DESCRIPTION":
                current.description = _unescape(value)

            elif prop_name == "LOCATION":
                current.location = _unescape(value)

            elif prop_name == "URL":
                current.url = value

            elif prop_name == "DTSTART":
                d, t = _parse_dtstart(value, params)
                current.date_str = d
                current.time_str = t

            elif prop_name == "RRULE":
                current.recurrence = _parse_rrule(value)

        return events


# ────────────────────────────────────────────────────────────────────────────
# Конвертация ICSEvent → Event (модель приложения)
# ────────────────────────────────────────────────────────────────────────────

def _ics_event_to_app_event(ics_ev) -> Event:
    """Собирает Event приложения из одного ICSEvent."""
    raw_description = ics_ev.description or ""
    if "calend.ru" in f"{ics_ev.raw_uid} {getattr(ics_ev, 'url', '')}".lower():
        # Календарь праздников calend.ru отдаёт DESCRIPTION уже обрезанным
        # посередине фразы; оставляем только первое предложение.
        description_text = first_sentence(raw_description)
    else:
        description_text = clean_ics_description(raw_description)

    desc_parts = []
    if description_text:
        desc_parts.append(description_text)
    if ics_ev.location:
        desc_parts.append(tr("Место: {location}").format(location=ics_ev.location))
    description = truncate_description("\n".join(desc_parts), 500)

    return Event(
        title=ics_ev.summary or tr("(без названия)"),
        date=ics_ev.date_str,
        time=ics_ev.time_str,
        description=description,
        recurrence=ics_ev.recurrence,
        notify=True,
        notify_before_minutes=10,
    )


def ics_events_to_app_events(ics_events: List[ICSEvent], existing_keys: set) -> Tuple[List, int]:
    """
    Конвертирует ICSEvent в Event модели приложения.

    Args:
        ics_events: Список событий из парсера.
        existing_keys: Набор уже существующих dedup_key для дедупликации.

    Returns:
        (new_events, skipped_count) — список Event и количество пропущенных дубликатов.
    """
    new_events = []
    skipped = 0

    for ics_ev in ics_events:
        key = ics_ev.dedup_key()
        if key in existing_keys:
            skipped += 1
            continue
        existing_keys.add(key)
        new_events.append(_ics_event_to_app_event(ics_ev))

    return new_events, skipped


def _title_key(title: str) -> str:
    return " ".join((title or "").split()).casefold()


def apply_ics_events(storage, ics_events: List[ICSEvent]) -> Tuple[int, int, int]:
    """Импортирует .ics по уникальному названию: обновляет, а не дублирует.

    Если событие с таким названием уже есть, его дата, время, описание и
    повторение перезаписываются новыми значениями. Полностью совпадающие
    события пропускаются. Остальные поля (теги, оплата, статус) сохраняются.

    Returns:
        (added, updated, skipped)
    """
    existing = {}
    for event in storage.all():
        key = _title_key(event.title)
        if key and key not in existing:
            existing[key] = event

    added = updated = skipped = 0
    for ics_ev in ics_events:
        candidate = _ics_event_to_app_event(ics_ev)
        key = _title_key(candidate.title)
        current = existing.get(key)
        if current is None:
            storage.add(candidate)
            existing[key] = candidate
            added += 1
            continue

        same = (
            current.date == candidate.date
            and current.time == candidate.time
            and current.description == candidate.description
            and current.recurrence == candidate.recurrence
        )
        if same:
            skipped += 1
            continue

        current.date = candidate.date
        current.time = candidate.time
        current.description = candidate.description
        current.recurrence = candidate.recurrence
        storage.update(current)
        updated += 1

    return added, updated, skipped


def build_existing_dedup_keys(storage) -> set:
    """
    Строит набор dedup-ключей из существующих событий в хранилище.
    Ключ: "{title_lower}|{date_str}" (аналогично ICSEvent.dedup_key).
    UID-based ключи нет в текущих событиях (они не хранят uid),
    поэтому используем title+date подход.
    """
    keys = set()
    for ev in storage.all():
        key = f"{ev.title.lower()}|{ev.date or ''}"
        keys.add(key)
    return keys
