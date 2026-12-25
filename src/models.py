"""
models.py — Модели данных Smart Planner 1.0
by z.h.0.r.a
"""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, date, timedelta
from typing import Optional

from .config import STATUS_TODO


def normalize_cost(value: str) -> str:
    """Стоимость в одном формате: запятая → точка, один знак → два.

    ``9,1`` и ``9.1`` сохраняются как ``9.10``; ``9`` остаётся ``9``;
    пустая строка допустима.
    """
    text = str(value or "").strip().replace(",", ".")
    if text.endswith("."):
        text = text[:-1]
    if re.fullmatch(r"\d+\.\d", text):
        text += "0"
    return text


def _safe_int(value, default: int = 0) -> int:
    try:
        if isinstance(value, bool):
            return int(value)
        number = float(value) if isinstance(value, str) else value
        if isinstance(number, float) and not math.isfinite(number):
            return default
        return max(0, int(number))
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_text(value, default: str = "") -> str:
    """Строка из произвольного JSON-значения без падения на типах."""
    if isinstance(value, str):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return default


def _safe_optional_text(value) -> Optional[str]:
    return value if isinstance(value, str) else None


def _safe_string_list(value) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item) for item in value if item is not None and str(item).strip()]


def _safe_bool(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return bool(value)


@dataclass
class Event:
    """Одно событие / задача в планировщике."""

    title: str
    status: str = STATUS_TODO

    # Дата и время начала (None → событие без даты)
    date: Optional[str] = None          # "YYYY-MM-DD"
    time: Optional[str] = None          # "HH:MM"

    # Дополнительные поля
    description: str = ""
    color: Optional[str] = None         # произвольный hex-цвет (метка)
    duration_minutes: int = 0           # 0 → длительность не указана
    location: str = ""                  # «@место» из умного ввода
    tags: list[str] = field(default_factory=list)  # «#проект»

    # Повторение
    recurrence: Optional[str] = None    # "daily" | "weekly" | "biweekly" | "monthly" | "yearly" | "day_of_month:25" | None

    # Привычка: отметки хранятся по датам, независимо от статуса
    habit: bool = False
    habit_log: list[str] = field(default_factory=list)  # ["YYYY-MM-DD", ...]

    # Оплата: та же механика отметок, но отдельный раздел и стоимость
    payment: bool = False
    cost: str = ""                      # "10", "10.50" или пусто
    currency: str = "BYN"               # USD | EUR | BYN | RUB
    # История: завершённые оплаты сохраняются в архиве
    payment_history: bool = False

    # Важное: особые даты (дни рождения, юбилеи) в разделе «Важное»
    important: bool = False

    # Связь с планом доставки: событие создано планом, а не вручную.
    delivery_plan_id: str = ""
    delivery_kind: str = ""            # "delivery" | "payment"

    # Уведомление
    notify: bool = True
    notify_before_minutes: int = 10      # lead-time: 0=в момент, 10, 30, 60, 720, 1440, 4320
    snoozed_until: Optional[str] = None  # ISO datetime строка после откладывания

    # Системные
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    # ─── Сериализация ────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "date": self.date,
            "time": self.time,
            "description": self.description,
            "color": self.color,
            "duration_minutes": self.duration_minutes,
            "location": self.location,
            "tags": list(self.tags),
            "recurrence": self.recurrence,
            "habit": self.habit,
            "habit_log": list(self.habit_log),
            "payment": self.payment,
            "cost": self.cost,
            "currency": self.currency,
            "payment_history": self.payment_history,
            "important": self.important,
            "delivery_plan_id": self.delivery_plan_id,
            "delivery_kind": self.delivery_kind,
            "notify": self.notify,
            "notify_before_minutes": self.notify_before_minutes,
            "snoozed_until": self.snoozed_until,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Event":
        if not isinstance(data, dict):
            raise ValueError("Event.from_dict: ожидался объект")
        raw_id = data.get("id")
        if isinstance(raw_id, str) and raw_id.strip():
            event_id = raw_id
        else:
            event_id = str(uuid.uuid4())
        recurrence = data.get("recurrence")
        if not isinstance(recurrence, str) or not recurrence.strip():
            recurrence = None
        raw_status = data.get("status")
        status = raw_status if isinstance(raw_status, str) and raw_status else STATUS_TODO
        now = datetime.now().isoformat()
        created = _safe_optional_text(data.get("created_at")) or now
        updated = _safe_optional_text(data.get("updated_at")) or created
        return cls(
            id=event_id,
            title=_safe_text(data.get("title")),
            status=status,
            date=_safe_optional_text(data.get("date")),
            time=_safe_optional_text(data.get("time")),
            description=_safe_text(data.get("description")),
            color=_safe_optional_text(data.get("color")),
            duration_minutes=_safe_int(data.get("duration_minutes")),
            location=_safe_text(data.get("location")),
            tags=_safe_string_list(data.get("tags")),
            recurrence=recurrence,
            habit=_safe_bool(data.get("habit", False)),
            habit_log=_safe_string_list(data.get("habit_log")),
            payment=_safe_bool(data.get("payment", False)),
            cost=_safe_text(data.get("cost")),
            currency=_safe_text(data.get("currency"), "BYN") or "BYN",
            payment_history=_safe_bool(data.get("payment_history", False)),
            important=_safe_bool(data.get("important", False)),
            delivery_plan_id=_safe_text(data.get("delivery_plan_id")),
            delivery_kind=_safe_text(data.get("delivery_kind")),
            notify=_safe_bool(data.get("notify", True), True),
            notify_before_minutes=_safe_int(
                data.get("notify_before_minutes", 10), 10
            ),
            snoozed_until=_safe_optional_text(data.get("snoozed_until")),
            created_at=created,
            updated_at=updated,
        )

    # ─── Вспомогательные свойства ────────────────────────────────────────────

    @property
    def is_done(self) -> bool:
        """Выполнено ли событие на сегодня.

        Для привычки, оплаты и повторяющегося события состоянием служит
        отметка в ``habit_log`` за сегодня, поэтому отметка «готово» в
        «Планах», «Привычках» и «Оплатах» — одна и та же. Для разового
        события — общий статус.
        """
        if self.habit or self.payment or self.recurrence:
            return date.today().isoformat() in self.habit_log
        from .config import STATUS_DONE
        return self.status == STATUS_DONE

    def done_on(self, day) -> bool:
        """Выполнено ли событие на конкретную дату (``date`` или ISO-строка)."""
        if self.habit or self.payment or self.recurrence:
            target = day if isinstance(day, str) else day.isoformat()
            return target in self.habit_log
        return self.is_done

    @property
    def cost_label(self) -> str:
        """«10 USD» для карточки; пустая стоимость допустима."""
        if not self.payment:
            return ""
        return f"{self.cost} {self.currency}".strip() if self.cost else ""

    @property
    def has_date(self) -> bool:
        return self.date is not None

    @property
    def date_obj(self) -> Optional[date]:
        if not self.date:
            return None
        try:
            return date.fromisoformat(self.date)
        except (ValueError, TypeError):
            return None

    @property
    def datetime_obj(self) -> Optional[datetime]:
        if self.date and self.time:
            try:
                return datetime.fromisoformat(f"{self.date}T{self.time}")
            except ValueError:
                return None
        return None

    @property
    def end_time(self) -> Optional[str]:
        """Время окончания по длительности, если она указана."""
        if not self.time or self.duration_minutes <= 0:
            return None
        try:
            start = datetime.strptime(self.time, "%H:%M")
        except ValueError:
            return None
        end = start + timedelta(minutes=self.duration_minutes)
        return end.strftime("%H:%M")

    @property
    def time_span(self) -> str:
        """«14:00–15:00» или просто «14:00»."""
        if not self.time:
            return ""
        end = self.end_time
        return f"{self.time}–{end}" if end else self.time

    @property
    def search_blob(self) -> str:
        """Текст, по которому ищет локальный поиск."""
        parts = [
            self.title,
            self.description,
            self.location,
            " ".join(self.tags),
            self.date or "",
            self.time or "",
            self.cost,
            self.currency,
        ]
        return " ".join(parts).lower()

    @property
    def snoozed_until_dt(self) -> Optional[datetime]:
        if self.snoozed_until:
            try:
                return datetime.fromisoformat(str(self.snoozed_until))
            except (ValueError, TypeError):
                return None
        return None

    def snooze(self, minutes: int) -> None:
        from datetime import timedelta
        # Повторное «Отложить» отсчитывается от текущего момента, а не
        # прибавляется к уже истёкшей/будущей паузе.
        self.snoozed_until = (datetime.now() + timedelta(minutes=minutes)).isoformat()
        self.updated_at = datetime.now().isoformat()

    def shift(self, minutes: int) -> bool:
        """Переносит само событие на N минут (а не уведомление).

        Возвращает False, если у события нет даты и времени.
        """
        from datetime import timedelta
        dt = self.datetime_obj
        if dt is None:
            return False
        dt += timedelta(minutes=minutes)
        self.date = dt.date().isoformat()
        self.time = dt.strftime("%H:%M")
        self.snoozed_until = None
        self.updated_at = datetime.now().isoformat()
        return True

    def mark_done(self) -> None:
        from .config import STATUS_DONE
        if self.habit or self.payment or self.recurrence:
            today = date.today().isoformat()
            if today not in self.habit_log:
                self.habit_log.append(today)
                self.habit_log.sort()
        self.status = STATUS_DONE
        self.updated_at = datetime.now().isoformat()

    def mark_todo(self) -> None:
        from .config import STATUS_TODO
        if self.habit or self.payment or self.recurrence:
            today = date.today().isoformat()
            if today in self.habit_log:
                self.habit_log.remove(today)
        self.status = STATUS_TODO
        self.updated_at = datetime.now().isoformat()

    def touch(self) -> None:
        self.updated_at = datetime.now().isoformat()

    def __str__(self) -> str:
        parts = [self.title]
        if self.date:
            parts.append(self.date)
        if self.time:
            parts.append(self.time)
        return " | ".join(parts)
