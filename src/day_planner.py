"""
day_planner.py — эвристический планировщик дня.

Берёт задачи без даты и события «на весь день» на выбранную дату, находит
свободные окна между уже занятыми встречами и раскладывает задачи по часам.
Никакого ИИ: предсказуемый алгоритм, который можно объяснить.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .config import (
    CONFLICT_DEFAULT_MINUTES,
    DEFAULT_DAY_END,
    DEFAULT_DAY_START,
    DEFAULT_SLOT_MINUTES,
)
from .models import Event
from .i18n import tr


def _minutes(value: Optional[str], fallback: int) -> int:
    if not value:
        return fallback
    try:
        hour, minute = value.split(":")[:2]
        result = int(hour) * 60 + int(minute)
    except (ValueError, TypeError):
        return fallback
    return max(0, min(24 * 60, result))


def _clock(value: int) -> str:
    value = max(0, min(24 * 60 - 1, value))
    return f"{value // 60:02d}:{value % 60:02d}"


@dataclass
class PlannedSlot:
    event: Event
    start: str
    end: str


@dataclass
class PlanResult:
    slots: List[PlannedSlot] = field(default_factory=list)
    skipped: List[Event] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.slots)


def plan_day(
    storage,
    target_date: str,
    day_start: Optional[str] = None,
    day_end: Optional[str] = None,
    slot_minutes: int = DEFAULT_SLOT_MINUTES,
    buffer_minutes: int = 10,
    peak: str = "any",
) -> PlanResult:
    """Возвращает черновик расписания, не изменяя события."""
    start_limit = _minutes(day_start or DEFAULT_DAY_START, 9 * 60)
    end_limit = _minutes(day_end or DEFAULT_DAY_END, 21 * 60)
    if end_limit <= start_limit:
        start_limit, end_limit = 9 * 60, 21 * 60
    slot_minutes = max(5, int(slot_minutes or DEFAULT_SLOT_MINUTES))
    buffer_minutes = max(0, min(120, int(buffer_minutes or 0)))

    # Кандидаты: планы без даты (не привычки/оплаты) и события выбранного
    # дня без времени. Повторения без даты не раскладываем — у них своя дата.
    candidates: List[Event] = [
        event for event in storage.planner_undated()
        if not event.is_done and not event.recurrence
    ]
    seen = {event.id for event in candidates}
    for event in storage.for_date(target_date):
        if (
            event.id not in seen
            and not event.done_on(target_date)
            and not event.time
            and not event.recurrence
            and not event.delivery_plan_id
        ):
            candidates.append(event)
            seen.add(event.id)

    # Занятое время: встречи с временем (включая повторения на этот день).
    busy: List[Tuple[int, int]] = []
    for event in storage.for_date(target_date):
        if event.done_on(target_date) or not event.time:
            continue
        start = _minutes(event.time, start_limit)
        duration = event.duration_minutes or CONFLICT_DEFAULT_MINUTES
        end = min(24 * 60, start + max(5, duration))
        if end > start_limit and start < end_limit:
            busy.append((max(start, start_limit), min(end, end_limit)))
    busy.sort()

    # Свободные окна; после каждой встречи оставляем буфер.
    free: List[Tuple[int, int]] = []
    cursor = start_limit
    for busy_start, busy_end in busy:
        if busy_start > cursor:
            free.append((cursor, min(busy_start, end_limit)))
        cursor = max(cursor, min(end_limit, busy_end + buffer_minutes))
        if cursor >= end_limit:
            break
    if cursor < end_limit:
        free.append((cursor, end_limit))
    free = [(a, b) for a, b in free if b - a > 0]

    # Пиковые часы: сначала заполняем предпочтительное окно.
    peak = (peak or "any").lower()
    preferred = {
        "morning": (start_limit, 12 * 60),
        "day": (12 * 60, 17 * 60),
        "evening": (17 * 60, end_limit),
    }.get(peak)

    if preferred:
        def rank(window):
            a, b = window
            overlap = max(0, min(b, preferred[1]) - max(a, preferred[0]))
            return 0 if overlap > 0 else 1

        free.sort(key=lambda window: (rank(window), window[0]))

    result = PlanResult()
    for event in candidates:
        duration = max(5, event.duration_minutes or slot_minutes)
        placed = False
        for index, (window_start, window_end) in enumerate(free):
            if window_end - window_start < duration:
                continue
            result.slots.append(PlannedSlot(
                event=event,
                start=_clock(window_start),
                end=_clock(window_start + duration),
            ))
            next_start = window_start + duration
            if buffer_minutes and next_start < window_end:
                next_start = min(window_end, next_start + buffer_minutes)
            if next_start < window_end:
                free[index] = (next_start, window_end)
            else:
                free.pop(index)
            placed = True
            break
        if not placed:
            result.skipped.append(event)

    result.slots.sort(key=lambda slot: slot.start)
    return result


def apply_plan(slots: List[PlannedSlot], storage, target_date: str) -> int:
    """Записывает черновик в события. Возвращает число изменённых."""
    changed = 0
    for slot in slots:
        event = slot.event
        event.date = target_date
        event.time = slot.start
        event.snoozed_until = None
        storage.update(event)
        changed += 1
    return changed


def preview_text(result: PlanResult, limit: int = 12) -> str:
    if not result.slots:
        return tr("Свободного времени не нашлось.")
    lines = [
        f"{slot.start}–{slot.end}  ·  {slot.event.title}"
        for slot in result.slots[:limit]
    ]
    if len(result.slots) > limit:
        lines.append(tr("…и ещё {count}").format(count=len(result.slots) - limit))
    if result.skipped:
        lines.append("")
        lines.append(
            tr("Не поместились: ") + ", ".join(e.title for e in result.skipped[:5])
            + ("…" if len(result.skipped) > 5 else "")
        )
    return "\n".join(lines)
