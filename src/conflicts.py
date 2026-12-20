"""
conflicts.py — мягкая проверка пересечений при сохранении события.

Не блокирует сохранение: предлагает сохранить, сдвинуть событие после
последнего конфликта или отменить. Всё локально, без карт и геолокации.
"""

from __future__ import annotations

from typing import Optional, Tuple

from PySide6.QtWidgets import QMessageBox

from .config import CONFLICT_DEFAULT_MINUTES
from .models import Event
from .i18n import tr


def _span(event: Event) -> str:
    duration = event.duration_minutes or CONFLICT_DEFAULT_MINUTES
    if event.time:
        return event.time_span or f"{event.time} · " + tr("{minutes} мин").format(minutes=duration)
    return tr("весь день")


def confirm_conflicts(
    parent,
    storage,
    event: Event,
    settings,
) -> Tuple[bool, Optional[str]]:
    """Проверяет конфликты и спрашивает, что делать.

    Возвращает ``(можно_сохранять, сообщение)``. Если конфликтов нет —
    ``(True, None)``. При сдвиге событие изменяется на месте.
    """
    if settings is None or not settings.get("conflict_check_enabled", True):
        return True, None
    if not event.date or not event.time:
        return True, None
    try:
        buffer_minutes = max(
            0, int(settings.get("conflict_buffer_minutes", 15))
        )
    except (TypeError, ValueError):
        buffer_minutes = 15

    conflicts = storage.find_conflicts(event, buffer_minutes)
    if not conflicts:
        return True, None

    lines = []
    for other, kind, gap in conflicts[:5]:
        suffix = ""
        if kind == "buffer":
            suffix = tr(" — перерыв {gap} мин").format(gap=gap)
        lines.append(f"• {_span(other)} — «{other.title}»{suffix}")

    box = QMessageBox(parent)
    box.setWindowTitle(tr("Пересечение по времени"))
    box.setIcon(QMessageBox.Warning)
    box.setText(tr("«{title}» пересекается с другими событиями").format(title=event.title))
    box.setInformativeText(
        "\n".join(lines)
        + (
            tr("\n\nМинимальный буфер: {minutes} мин.").format(minutes=buffer_minutes)
            if buffer_minutes
            else ""
        )
    )
    save_btn = box.addButton(tr("Сохранить всё равно"), QMessageBox.AcceptRole)
    shift_btn = box.addButton(tr("Сдвинуть после конфликта"), QMessageBox.ActionRole)
    cancel_btn = box.addButton(tr("Отмена"), QMessageBox.RejectRole)
    box.setDefaultButton(cancel_btn)
    box.exec()

    clicked = box.clickedButton()
    if clicked is save_btn:
        return True, None
    if clicked is shift_btn:
        if storage.shift_to_free(event, conflicts, buffer_minutes):
            return True, tr("Событие сдвинуто на {time}").format(time=event.time)
        return True, tr("Не удалось сдвинуть событие")
    return False, None
