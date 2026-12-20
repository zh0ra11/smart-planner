"""
templates.py — шаблоны событий и ритуалов.

Шаблон хранится отдельно от событий в ``data/templates.json`` и содержит
один или несколько шагов. Один шаг — обычное событие; несколько шагов —
ритуал («утренний ритуал», «подготовка отчёта»), который ставится на день
одним действием.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

from .config import get_data_dir
from .i18n import tr
from .models import Event


def _safe_tags(raw) -> list:
    if isinstance(raw, str):
        raw = re.split(r"[,;\s]+", raw)
    if not isinstance(raw, (list, tuple)):
        return []
    seen = []
    for tag in raw:
        value = str(tag).strip().lstrip("#")
        if value and value not in seen:
            seen.append(value)
    return seen


@dataclass
class TemplateStep:
    title: str = ""
    time: Optional[str] = None
    duration_minutes: int = 0
    recurrence: Optional[str] = None
    location: str = ""
    tags: list = field(default_factory=list)
    description: str = ""
    notify_before_minutes: int = 10

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "time": self.time,
            "duration_minutes": self.duration_minutes,
            "recurrence": self.recurrence,
            "location": self.location,
            "tags": list(self.tags),
            "description": self.description,
            "notify_before_minutes": self.notify_before_minutes,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "TemplateStep":
        try:
            duration = max(0, int(data.get("duration_minutes") or 0))
        except (TypeError, ValueError):
            duration = 0
        try:
            notify = max(0, int(data.get("notify_before_minutes", 10)))
        except (TypeError, ValueError):
            notify = 10
        return cls(
            title=str(data.get("title") or ""),
            time=data.get("time") or None,
            duration_minutes=duration,
            recurrence=data.get("recurrence") or None,
            location=str(data.get("location") or ""),
            tags=_safe_tags(data.get("tags")),
            description=str(data.get("description") or ""),
            notify_before_minutes=notify,
        )

    @classmethod
    def from_event(cls, event: Event) -> "TemplateStep":
        return cls(
            title=event.title,
            time=event.time,
            duration_minutes=event.duration_minutes,
            recurrence=event.recurrence,
            location=event.location,
            tags=list(event.tags),
            description=event.description,
            notify_before_minutes=event.notify_before_minutes,
        )


@dataclass
class Template:
    name: str
    steps: List[TemplateStep] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at,
            "steps": [step.to_dict() for step in self.steps],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Template":
        steps = [
            TemplateStep.from_dict(raw)
            for raw in (data.get("steps") or [])
            if isinstance(raw, dict)
        ]
        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            name=str(data.get("name") or "Без названия"),
            created_at=str(data.get("created_at") or datetime.now().isoformat()),
            steps=steps,
        )

    @property
    def first_step(self) -> Optional[TemplateStep]:
        return self.steps[0] if self.steps else None


class TemplateStore:
    """Простое JSON-хранилище шаблонов."""

    def __init__(self, path: Optional[str] = None):
        self._file = path or os.path.join(get_data_dir(), "templates.json")
        self._templates: List[Template] = []
        self.load()

    def load(self) -> None:
        self._templates = []
        if not os.path.exists(self._file):
            return
        try:
            with open(self._file, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            items = raw.get("templates", []) if isinstance(raw, dict) else raw
            if isinstance(items, list):
                self._templates = [
                    Template.from_dict(item)
                    for item in items
                    if isinstance(item, dict)
                ]
        except (json.JSONDecodeError, OSError, ValueError):
            self._templates = []

    def save(self) -> None:
        os.makedirs(os.path.dirname(self._file), exist_ok=True)
        payload = {"templates": [t.to_dict() for t in self._templates]}
        tmp = self._file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        shutil.move(tmp, self._file)

    def all(self) -> List[Template]:
        return sorted(self._templates, key=lambda t: t.name.casefold())

    def get(self, template_id: str) -> Optional[Template]:
        return next((t for t in self._templates if t.id == template_id), None)

    def by_name(self, name: str) -> Optional[Template]:
        needle = name.strip().casefold()
        return next(
            (t for t in self._templates if t.name.casefold() == needle), None
        )

    def put(self, template: Template) -> Template:
        for index, existing in enumerate(self._templates):
            if existing.id == template.id or (
                existing.name.casefold() == template.name.casefold()
            ):
                self._templates[index] = template
                break
        else:
            self._templates.append(template)
        self.save()
        return template

    def remove(self, template_id: str) -> bool:
        before = len(self._templates)
        self._templates = [
            t for t in self._templates if t.id != template_id
        ]
        if len(self._templates) != before:
            self.save()
            return True
        return False

    def save_event(self, name: str, event: Event) -> Template:
        """Сохраняет одно событие как шаблон (или заменяет шаблон с тем же именем)."""
        template = Template(name=name.strip() or event.title)
        template.steps = [TemplateStep.from_event(event)]
        existing = self.by_name(template.name)
        if existing:
            template.id = existing.id
            template.created_at = existing.created_at
        return self.put(template)

    def save_day(self, name: str, events: List[Event]) -> Template:
        """Сохраняет набор событий дня как ритуал из нескольких шагов."""
        steps = [
            TemplateStep.from_event(event)
            for event in sorted(events, key=lambda e: (e.time or "00:00", e.title))
        ]
        if not steps:
            raise ValueError(tr("В выбранном дне нет событий"))
        template = Template(name=name.strip() or tr("Мой ритуал"), steps=steps)
        existing = self.by_name(template.name)
        if existing:
            template.id = existing.id
            template.created_at = existing.created_at
        return self.put(template)

    @staticmethod
    def apply(template: Template, storage, target_date: str) -> int:
        """Создаёт события шаблона на указанную дату. Возвращает их число."""
        count = 0
        for step in template.steps:
            if not step.title:
                continue
            event = Event(
                title=step.title,
                date=target_date,
                time=step.time,
                duration_minutes=step.duration_minutes,
                recurrence=step.recurrence,
                location=step.location,
                tags=list(step.tags),
                description=step.description,
                notify_before_minutes=step.notify_before_minutes,
            )
            storage.add(event)
            count += 1
        return count


def preview_template(template: Template) -> str:
    """Короткое описание шага для подсказки в интерфейсе."""
    step = template.first_step
    if step is None:
        return tr("Пустой шаблон")
    pieces = [step.title or tr("Без названия")]
    if step.time:
        pieces.append(step.time)
    if step.duration_minutes:
        pieces.append(tr("{minutes} мин").format(minutes=step.duration_minutes))
    if len(template.steps) > 1:
        pieces.append(tr("шагов: {count}").format(count=len(template.steps)))
    return " · ".join(pieces)
