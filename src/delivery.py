"""
delivery.py — планы доставки: дни доставки, оплаты и использования.

План доставки — отдельная сущность, которая создаёт обычные события в
«Планах» и «Оплатах»:

* ``delivery`` — событие «Доставка: <план>» на дату доставки;
* ``payment`` — обычная оплата «Оплата: <план>» с суммой и валютой плана;
* ``usage`` — только отметка в календаре плана (день использования).

План — источник правды: сохранение синхронизирует связанные события,
удаление плана удаляет их. Завершённые дни остаются в плане, а события
исчезают из «Предстоящих» / «Оплат»; при включённой «Истории» в архив
добавляется запись.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

from .config import get_deliveries_file
from .json_io import backup_corrupt_file, save_json_atomic
from .models import Event
from .payment_archive import PaymentRecord
from .i18n import plural_unit, tr

KIND_DELIVERY = "delivery"
KIND_PAYMENT = "payment"
KIND_USAGE = "usage"
DELIVERY_KINDS = (KIND_DELIVERY, KIND_PAYMENT, KIND_USAGE)
KIND_LABELS = {
    KIND_DELIVERY: "Доставка",
    KIND_PAYMENT: "Оплата",
    KIND_USAGE: "Использование",
}


@dataclass
class DeliveryDay:
    """Одна отмеченная дата плана."""

    date: str
    kind: str = KIND_DELIVERY
    event_id: str = ""
    cost: str = ""
    description: str = ""
    done: bool = False

    def to_dict(self) -> dict:
        return {
            "date": self.date,
            "kind": self.kind,
            "event_id": self.event_id,
            "cost": self.cost,
            "description": self.description,
            "done": self.done,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DeliveryDay":
        kind = str(data.get("kind") or KIND_DELIVERY)
        if kind not in DELIVERY_KINDS:
            kind = KIND_DELIVERY
        return cls(
            date=str(data.get("date") or ""),
            kind=kind,
            event_id=str(data.get("event_id") or ""),
            cost=str(data.get("cost") or ""),
            description=str(data.get("description") or ""),
            done=bool(data.get("done", False)),
        )


@dataclass
class DeliveryPlan:
    """План одной доставки: название, описание и отмеченные даты."""

    title: str
    description: str = ""
    currency: str = "BYN"
    history: bool = False
    days: List[DeliveryDay] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    # ─── Дни ────────────────────────────────────────────────────────────────

    def days_of(self, kind: str) -> List[DeliveryDay]:
        return sorted(
            (day for day in self.days if day.kind == kind),
            key=lambda day: day.date,
        )

    def count(self, kind: str) -> int:
        return sum(1 for day in self.days if day.kind == kind)

    def day(self, date_str: str, kind: str) -> Optional[DeliveryDay]:
        for day in self.days:
            if day.date == date_str and day.kind == kind:
                return day
        return None

    def marks(self) -> dict:
        """{date: {kind, ...}} для календаря."""
        result = {}
        for day in self.days:
            result.setdefault(day.date, set()).add(day.kind)
        return result

    def put_day(self, date_str: str, kind: str) -> DeliveryDay:
        existing = self.day(date_str, kind)
        if existing is not None:
            return existing
        day = DeliveryDay(date=date_str, kind=kind)
        self.days.append(day)
        self.touch()
        return day

    def remove_day(self, date_str: str, kind: Optional[str] = None) -> List[DeliveryDay]:
        removed = [
            day for day in self.days
            if day.date == date_str and (kind is None or day.kind == kind)
        ]
        if removed:
            self.days = [day for day in self.days if day not in removed]
            self.touch()
        return removed

    def remove_kind(self, kind: str) -> None:
        self.days = [day for day in self.days if day.kind != kind]

    def date_span(self) -> tuple[Optional[str], Optional[str]]:
        dates = sorted(day.date for day in self.days if day.date)
        return (dates[0], dates[-1]) if dates else (None, None)

    def summary(self) -> str:
        deliveries = self.count(KIND_DELIVERY)
        payments = self.count(KIND_PAYMENT)
        usage = self.count(KIND_USAGE)

        bits = [
            tr("{count} {unit}").format(
                count=deliveries,
                unit=plural_unit(deliveries, "доставка", "доставки", "доставок"),
            )
        ]
        if payments:
            bits.append(
                tr("{count} {unit}").format(
                    count=payments,
                    unit=plural_unit(payments, "оплата", "оплаты", "оплат"),
                )
            )
        bits.append(
            tr("{count} {unit} использования").format(
                count=usage,
                unit=plural_unit(usage, "день", "дня", "дней"),
            )
        )
        return " · ".join(bits)

    def touch(self) -> None:
        self.updated_at = datetime.now().isoformat()

    # ─── Сериализация ───────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "currency": self.currency,
            "history": self.history,
            "days": [day.to_dict() for day in self.days],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "DeliveryPlan":
        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            title=str(data.get("title") or ""),
            description=str(data.get("description") or ""),
            currency=str(data.get("currency") or "BYN"),
            history=bool(data.get("history", False)),
            days=[
                DeliveryDay.from_dict(item)
                for item in (data.get("days") or [])
                if isinstance(item, dict) and item.get("date")
            ],
            created_at=str(
                data.get("created_at") or datetime.now().isoformat()
            ),
            updated_at=str(
                data.get("updated_at") or datetime.now().isoformat()
            ),
        )


class DeliveryStore:
    """JSON-хранилище планов доставки (`data/deliveries.json`)."""

    def __init__(self, data_file: Optional[str] = None):
        self._file = data_file or get_deliveries_file()
        self._lock = threading.RLock()
        self._plans: List[DeliveryPlan] = []
        self.load()

    # ─── I/O ─────────────────────────────────────────────────────────────────

    def load(self) -> None:
        with self._lock:
            self._plans = []
            if not os.path.exists(self._file):
                return
            try:
                with open(self._file, "r", encoding="utf-8") as handle:
                    raw = json.load(handle)
                items = (
                    raw.get("plans", []) if isinstance(raw, dict) else raw
                )
                if not isinstance(items, list):
                    raise ValueError(tr("deliveries.json: plans должен быть списком"))
                self._plans = [
                    DeliveryPlan.from_dict(item)
                    for item in items
                    if isinstance(item, dict)
                ]
            except (OSError, ValueError, TypeError, UnicodeDecodeError):
                backup_corrupt_file(self._file)
                self._plans = []

    def save(self) -> None:
        with self._lock:
            save_json_atomic(
                self._file,
                {"plans": [plan.to_dict() for plan in self._plans]},
            )

    # ─── Планы ───────────────────────────────────────────────────────────────

    def plans(self) -> List[DeliveryPlan]:
        with self._lock:
            return sorted(
                self._plans,
                key=lambda plan: (plan.created_at, plan.title.casefold()),
                reverse=True,
            )

    def get(self, plan_id: str) -> Optional[DeliveryPlan]:
        with self._lock:
            for plan in self._plans:
                if plan.id == plan_id:
                    return plan
            return None

    def add(self, storage, plan: DeliveryPlan) -> DeliveryPlan:
        with self._lock:
            self._plans.append(plan)
            self.save()
        self.sync(storage, plan)
        return plan

    def update(self, storage, plan: DeliveryPlan) -> DeliveryPlan:
        with self._lock:
            previous = self.get(plan.id)
            if previous is not None and previous is not plan:
                new_keys = {(day.date, day.kind) for day in plan.days}
                for day in previous.days:
                    if (
                        (day.date, day.kind) not in new_keys
                        and day.done
                        and day.event_id
                    ):
                        # День снят вместе с его завершением: запись
                        # архива больше не должна дублироваться.
                        storage.payment_archive.remove_event(day.event_id)
            plan.touch()
            for index, item in enumerate(self._plans):
                if item.id == plan.id:
                    self._plans[index] = plan
                    break
            else:
                self._plans.append(plan)
            self.save()
        self.sync(storage, plan)
        return plan

    def delete(self, storage, plan_id: str) -> bool:
        with self._lock:
            plan = self.get(plan_id)
            if plan is None:
                return False
            self._plans = [item for item in self._plans if item.id != plan_id]
            self.save()
        for event in storage.all():
            if event.delivery_plan_id == plan_id:
                storage.delete(event.id)
        return True

    # ─── Связь с событиями ───────────────────────────────────────────────────

    @staticmethod
    def _title(plan: DeliveryPlan, kind: str) -> str:
        prefix = tr("Доставка") if kind == KIND_DELIVERY else tr("Оплата")
        return f"{prefix}: {plan.title}".strip()

    def sync(self, storage, plan: DeliveryPlan) -> None:
        """Приводит события в «Планах»/«Оплатах» к текущему плану."""
        linked = {
            (event.delivery_kind, event.date): event
            for event in storage.all()
            if event.delivery_plan_id == plan.id
        }
        keep: set[str] = set()

        for day in list(plan.days):
            if day.kind not in (KIND_DELIVERY, KIND_PAYMENT):
                continue
            if day.done:
                continue
            event = storage.get(day.event_id) if day.event_id else None
            if event is None:
                event = linked.get((day.kind, day.date))
            if event is None:
                event = Event(
                    title=self._title(plan, day.kind),
                    date=day.date,
                    description=(
                        day.description or plan.description
                        if day.kind == KIND_PAYMENT
                        else plan.description
                    ),
                    tags=["доставка"],
                    payment=(day.kind == KIND_PAYMENT),
                    cost=day.cost,
                    currency=plan.currency,
                    payment_history=(plan.history and day.kind == KIND_PAYMENT),
                    delivery_plan_id=plan.id,
                    delivery_kind=day.kind,
                )
                storage.add(event)
            else:
                event.title = self._title(plan, day.kind)
                event.date = day.date
                if day.kind == KIND_PAYMENT:
                    event.payment = True
                    event.cost = day.cost
                    event.currency = plan.currency
                    event.description = day.description or plan.description
                    event.payment_history = plan.history
                else:
                    event.payment = False
                    event.cost = ""
                    event.description = plan.description
                event.delivery_plan_id = plan.id
                event.delivery_kind = day.kind
                if "доставка" not in event.tags:
                    event.tags.append("доставка")
                event.touch()
                storage.update(event)
            day.event_id = event.id
            keep.add(event.id)

        for event in storage.all():
            if event.delivery_plan_id == plan.id and event.id not in keep:
                storage.delete(event.id)
        self.save()

    def _find_day(self, event: Event, day_date: str):
        plan = self.get(event.delivery_plan_id)
        if plan is None:
            return None, None
        day = plan.day(day_date, event.delivery_kind)
        return plan, day

    def complete_delivery(
        self, storage, event: Event, day_date: str, done: bool
    ) -> None:
        """Отметка «Доставка выполнена»: день остаётся в плане."""
        plan, day = self._find_day(event, day_date)
        if plan is None or day is None:
            return
        day.done = bool(done)
        if done and plan.history:
            storage.payment_archive.add(
                PaymentRecord(
                    title=event.title,
                    kind=KIND_DELIVERY,
                    paid_on=day.date,
                    due_date=event.date,
                    description=event.description,
                    source_event_id=event.id,
                    event_data=event.to_dict(),
                )
            )
        elif not done:
            storage.payment_archive.remove_for(event.id, day.date)
        self.save()
        if done:
            storage.delete(event.id)

    def complete_payment(
        self, storage, event: Event, day_date: str, done: bool
    ) -> None:
        """Отметка оплаты: синхронизирует день плана; архив ведёт оплата."""
        plan, day = self._find_day(event, day_date)
        if plan is None or day is None:
            return
        day.done = bool(done)
        day.cost = event.cost
        day.description = (
            event.description
            if event.description != plan.description else day.description
        )
        self.save()
