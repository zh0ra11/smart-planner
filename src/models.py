"""
models.py — Модели данных Smart Planner 1.0
by z.h.0.r.a
"""

from __future__ import annotations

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
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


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
        return cls(
            id=data.get("id", str(uuid.uuid4())),
            title=data.get("title", ""),
            status=data.get("status", STATUS_TODO),
            date=data.get("date"),
            time=data.get("time"),
            description=data.get("description", ""),
            color=data.get("color"),
            duration_minutes=_safe_int(data.get("duration_minutes")),
            location=str(data.get("location") or ""),
            tags=[str(tag) for tag in (data.get("tags") or []) if str(tag).strip()],
            recurrence=data.get("recurrence"),
            habit=bool(data.get("habit", False)),
            habit_log=[str(day) for day in (data.get("habit_log") or []) if day],
            payment=bool(data.get("payment", False)),
            cost=str(data.get("cost") or ""),
            currency=str(data.get("currency") or "BYN"),
            payment_history=bool(data.get("payment_history", False)),
            important=bool(data.get("important", False)),
            delivery_plan_id=str(data.get("delivery_plan_id") or ""),
            delivery_kind=str(data.get("delivery_kind") or ""),
            notify=bool(data.get("notify", True)),
            notify_before_minutes=_safe_int(
                data.get("notify_before_minutes", 10), 10
            ),
            snoozed_until=data.get("snoozed_until"),
            created_at=data.get("created_at", datetime.now().isoformat()),
            updated_at=data.get("updated_at", datetime.now().isoformat()),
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
        base = self.snoozed_until_dt or datetime.now()
        self.snoozed_until = (base + timedelta(minutes=minutes)).isoformat()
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
