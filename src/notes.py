"""
notes.py — заметки блокнота Smart Planner 1.0.

Заметки живут отдельно от событий: ``data/notes.json``. Заголовок в списке
берётся из первой непустой строки, поэтому отдельного поля названия нет.
Папки — это теги заметки: ``# (мое, финансы)`` создаёт две группы, и заметка
видна в обеих. Заметки без тегов остаются в общем списке.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, List, Optional, Tuple

from .config import get_notes_file
from .i18n import tr
from .json_io import backup_corrupt_file, save_json_atomic


def _now() -> str:
    return datetime.now().isoformat()


_TAG_SPLIT_RE = re.compile(r"[,;]")


def parse_note_tags(text: str) -> List[str]:
    """Разбирает строку тегов: ``# (мое, финансы)`` → ``["мое", "финансы"]``.

    Допускаются ``#мое``, ``# мое``, скобки и несколько значений через
    запятую или точку с запятой. Регистр сохраняется, дубликаты без учёта
    регистра отбрасываются.
    """
    raw = (text or "").strip()
    if not raw:
        return []
    raw = raw.lstrip("#").strip()
    if raw.startswith("(") and raw.endswith(")"):
        raw = raw[1:-1].strip()
    tags: List[str] = []
    seen = set()
    for part in _TAG_SPLIT_RE.split(raw):
        tag = part.strip().strip("#").strip()
        if not tag:
            continue
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        tags.append(tag[:40])
    return tags


def format_note_tags(tags: Iterable[str]) -> str:
    """Строка для поля тегов: ``(мое, финансы)``.

    Решётка стоит отдельной меткой слева от поля, поэтому здесь её нет:
    вместе получается ``# (мое, финансы)``.
    """
    values = [str(tag).strip() for tag in tags if str(tag).strip()]
    return "(" + ", ".join(values) + ")" if values else ""


@dataclass
class Note:
    body: str = ""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    tags: List[str] = field(default_factory=list)
    order: int = 0

    @property
    def title(self) -> str:
        for line in self.body.splitlines():
            text = " ".join(line.split())
            if text:
                return text[:60]
        return tr("Без названия")

    @property
    def folder_keys(self) -> List[str]:
        return [tag.casefold() for tag in self.tags]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "body": self.body,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "tags": list(self.tags),
            "order": int(self.order),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Note":
        raw_tags = data.get("tags") or []
        if isinstance(raw_tags, str):
            tags = parse_note_tags(raw_tags)
        else:
            tags = [str(tag).strip() for tag in raw_tags if str(tag).strip()]
        try:
            order = int(data.get("order", 0))
        except (TypeError, ValueError):
            order = 0
        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            body=str(data.get("body") or ""),
            created_at=str(data.get("created_at") or _now()),
            updated_at=str(data.get("updated_at") or _now()),
            tags=tags,
            order=order,
        )


class NoteStore:
    """Список заметок с атомарным сохранением в JSON.

    Порядок заметок ручной: ``order`` растёт сверху вниз. Новые заметки
    получают значение меньше минимального и появляются сверху.
    """

    def __init__(self, data_file: Optional[str] = None):
        self._file = data_file or get_notes_file()
        self.notes: List[Note] = []
        self.load()

    def load(self) -> None:
        self.notes = []
        if not os.path.exists(self._file):
            return
        try:
            with open(self._file, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
            items = raw.get("notes", []) if isinstance(raw, dict) else raw
            if not isinstance(items, list):
                raise ValueError(tr("notes.json: notes должен быть списком"))
            for index, item in enumerate(items):
                if not isinstance(item, dict):
                    continue
                note = Note.from_dict(item)
                if "order" not in item:
                    note.order = index
                self.notes.append(note)
        except (
            OSError, ValueError, TypeError, AttributeError, UnicodeDecodeError,
        ):
            backup_corrupt_file(self._file)
            self.notes = []
        self._sort()

    def _sort(self) -> None:
        self.notes.sort(key=lambda note: (note.order, note.created_at))

    def save(self) -> None:
        self._sort()
        save_json_atomic(
            self._file,
            {"notes": [note.to_dict() for note in self.notes]},
        )

    def create(self, body: str = "") -> Note:
        lowest = min((note.order for note in self.notes), default=0)
        note = Note(body=body, order=lowest - 1)
        self.notes.append(note)
        self._sort()
        self.save()
        return note

    def delete(self, note_id: str) -> bool:
        before = len(self.notes)
        self.notes = [note for note in self.notes if note.id != note_id]
        if len(self.notes) == before:
            return False
        self.save()
        return True

    def get(self, note_id: str) -> Optional[Note]:
        return next((note for note in self.notes if note.id == note_id), None)

    def folders(self) -> List[Tuple[str, int]]:
        """Папки из тегов: ``[(имя, количество), ...]`` по алфавиту."""
        names: dict = {}
        for note in self.notes:
            for tag in note.tags:
                key = tag.casefold()
                if key not in names:
                    names[key] = [tag, 0]
                names[key][1] += 1
        return sorted(
            ((display, count) for display, count in names.values()),
            key=lambda pair: pair[0].casefold(),
        )

    def notes_for_group(self, tag: Optional[str]) -> List[Note]:
        """Заметки без тегов (``tag=None``) или с указанным тегом."""
        if tag is None:
            selected = [note for note in self.notes if not note.tags]
        else:
            key = tag.casefold()
            selected = [
                note for note in self.notes if key in note.folder_keys
            ]
        return sorted(selected, key=lambda note: (note.order, note.created_at))

    def set_tags(self, note_id: str, tags: Iterable[str]) -> bool:
        note = self.get(note_id)
        if note is None:
            return False
        cleaned: List[str] = []
        seen = set()
        for tag in tags:
            value = str(tag).strip()
            key = value.casefold()
            if not value or key in seen:
                continue
            seen.add(key)
            cleaned.append(value[:40])
        note.tags = cleaned
        note.updated_at = _now()
        self.save()
        return True

    def move(
        self, note_id: str, delta: int, tag: Optional[str] = None
    ) -> bool:
        """Двигает заметку на ``delta`` внутри общего списка или папки."""
        group = self.notes_for_group(tag)
        try:
            index = next(
                pos for pos, note in enumerate(group) if note.id == note_id
            )
        except StopIteration:
            return False
        target = index + int(delta)
        if target < 0 or target >= len(group):
            return False
        first, second = group[index], group[target]
        first.order, second.order = second.order, first.order
        self._sort()
        self.save()
        return True

    def total_chars(self) -> int:
        return sum(len(note.body) for note in self.notes)
