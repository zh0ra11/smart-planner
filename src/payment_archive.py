"""
payment_archive.py — история завершённых оплат.

Архив — отдельный файл `data/payment_archive.json`. Запись создаётся в
момент отметки оплаты, если у события включена галочка «История». Для
разовой оплаты событие после этого удаляется из `events.json` и остаётся
только в архиве; повторяющееся продолжает жить по своему расписанию.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

from .config import get_payment_archive_file
from .json_io import backup_corrupt_file, save_json_atomic
from .i18n import tr
from .models import Event


@dataclass
class PaymentRecord:
    """Одна завершённая оплата в архиве."""

    title: str
    kind: str = "payment"               # "payment" | "delivery"
    cost: str = ""
    currency: str = "BYN"
    paid_on: str = ""                   # "YYYY-MM-DD"
    due_date: Optional[str] = None      # дата, за которую заплатили
    recurrence: Optional[str] = None
    description: str = ""
    source_event_id: str = ""
    event_data: dict = field(default_factory=dict)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    archived_at: str = field(
        default_factory=lambda: datetime.now().isoformat()
    )

    @property
    def amount_label(self) -> str:
        return f"{self.cost} {self.currency}".strip() if self.cost else ""

    @classmethod
    def from_event(
        cls,
        event: Event,
        paid_on: str,
        due_date: Optional[str] = None,
        kind: Optional[str] = None,
    ) -> "PaymentRecord":
        return cls(
            title=event.title,
            kind=kind or event.delivery_kind or "payment",
            cost=event.cost,
            currency=event.currency or "BYN",
            paid_on=paid_on,
            due_date=due_date,
            recurrence=event.recurrence,
            description=event.description,
            source_event_id=event.id,
            event_data=event.to_dict(),
        )

    def to_event(self, when: Optional[str] = None) -> Event:
        """Возвращает событие для «Восстановить» или «Создать копию».

        ``when`` задаёт новую дату (для копии — сегодня); без него берётся
        дата, за которую была оплата, иначе дата из снимка. Отметки оплаты
        и статус сбрасываются: событие возвращается неоплаченным.
        """
        from .config import STATUS_TODO

        if self.event_data:
            event = Event.from_dict(dict(self.event_data))
        else:
            event = Event(
                title=self.title,
                description=self.description,
                payment=True,
                cost=self.cost,
                currency=self.currency,
                date=self.due_date,
                recurrence=self.recurrence,
            )
        event.id = str(uuid.uuid4())
        event.habit_log = []
        event.status = STATUS_TODO
        event.delivery_plan_id = ""
        event.delivery_kind = ""
        if self.kind == "delivery":
            event.payment = False
            event.payment_history = False
            event.cost = ""
        else:
            event.payment = True
            event.payment_history = True
            event.cost = self.cost
            event.currency = self.currency
        if when is not None:
            event.date = when
        elif self.due_date:
            event.date = self.due_date
        event.touch()
        return event

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "kind": self.kind,
            "cost": self.cost,
            "currency": self.currency,
            "paid_on": self.paid_on,
            "due_date": self.due_date,
            "recurrence": self.recurrence,
            "description": self.description,
            "source_event_id": self.source_event_id,
            "event_data": self.event_data,
            "archived_at": self.archived_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PaymentRecord":
        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            title=str(data.get("title") or ""),
            kind=str(data.get("kind") or "payment"),
            cost=str(data.get("cost") or ""),
            currency=str(data.get("currency") or "BYN"),
            paid_on=str(data.get("paid_on") or ""),
            due_date=data.get("due_date"),
            recurrence=data.get("recurrence"),
            description=str(data.get("description") or ""),
            source_event_id=str(data.get("source_event_id") or ""),
            event_data=(
                dict(data["event_data"])
                if isinstance(data.get("event_data"), dict) else {}
            ),
            archived_at=str(
                data.get("archived_at") or datetime.now().isoformat()
            ),
        )


class PaymentArchive:
    """JSON-хранилище истории оплат."""

    def __init__(self, data_file: Optional[str] = None):
        self._file = data_file or get_payment_archive_file()
        self._lock = threading.RLock()
        self._records: List[PaymentRecord] = []
        self.load()

    # ─── I/O ─────────────────────────────────────────────────────────────────

    def load(self) -> None:
        with self._lock:
            self._records = []
            if not os.path.exists(self._file):
                return
            try:
                with open(self._file, "r", encoding="utf-8") as handle:
                    raw = json.load(handle)
                items = (
                    raw.get("records", [])
                    if isinstance(raw, dict) else raw
                )
                if not isinstance(items, list):
                    raise ValueError(tr("payment_archive.json: records должен быть списком"))
                self._records = [
                    PaymentRecord.from_dict(item)
                    for item in items
                    if isinstance(item, dict)
                ]
            except (OSError, ValueError, TypeError, UnicodeDecodeError):
                backup_corrupt_file(self._file)
                self._records = []

    def save(self) -> None:
        with self._lock:
            save_json_atomic(
                self._file,
                {"records": [record.to_dict() for record in self._records]},
            )

    # ─── Записи ──────────────────────────────────────────────────────────────

    def records(self) -> List[PaymentRecord]:
        with self._lock:
            return sorted(
                self._records,
                key=lambda record: (record.paid_on, record.archived_at),
                reverse=True,
            )

    def add(self, record: PaymentRecord) -> None:
        with self._lock:
            self._records = [
                item for item in self._records
                if not (
                    item.source_event_id == record.source_event_id
                    and item.paid_on == record.paid_on
                    and item.due_date == record.due_date
                )
            ]
            self._records.append(record)
            self.save()

    def remove_event(self, event_id: str) -> int:
        """Удаляет все записи, созданные указанным событием."""
        with self._lock:
            before = len(self._records)
            if not event_id:
                return 0
            self._records = [
                item for item in self._records
                if item.source_event_id != event_id
            ]
            removed = before - len(self._records)
            if removed:
                self.save()
            return removed

    def remove_for(self, event_id: str, paid_on: str) -> int:
        with self._lock:
            before = len(self._records)
            self._records = [
                item for item in self._records
                if not (
                    item.source_event_id == event_id
                    and item.paid_on == paid_on
                )
            ]
            removed = before - len(self._records)
            if removed:
                self.save()
            return removed

    def remove(self, record_id: str) -> bool:
        """Удаляет одну запись по её id."""
        with self._lock:
            before = len(self._records)
            self._records = [
                item for item in self._records if item.id != record_id
            ]
            removed = len(self._records) != before
            if removed:
                self.save()
            return removed

    def clear(self) -> None:
        with self._lock:
            self._records = []
            self.save()
