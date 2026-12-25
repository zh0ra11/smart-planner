"""
event_preview.py — небольшое окно предпросмотра события.

Открывается двойным кликом по карточке в «Планах»: название, полное
описание, дата и установленные параметры. Кнопки «Редактировать» и
«Удалить» возвращают действие родителю, который открывает обычный
редактор или стандартное подтверждение удаления.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .models import Event
from .parser import describe_recurrence, format_duration
from .theme import enable_dark_titlebar, get_palette
from .i18n import format_weekday_date, tr


def _notify_text(minutes: int) -> str:
    if minutes <= 0:
        return tr("в момент события")
    if minutes % 1440 == 0:
        return tr("за {days} дн.").format(days=minutes // 1440)
    if minutes % 60 == 0:
        return tr("за {hours} ч").format(hours=minutes // 60)
    return tr("за {minutes} мин").format(minutes=minutes)


def _date_text(event: Event) -> str:
    if not event.date:
        return tr("Без даты")
    try:
        d = date.fromisoformat(event.date)
    except (ValueError, TypeError):
        return event.date
    return f"{format_weekday_date(d)} {d.year}"


class EventPreviewDialog(QDialog):
    """Быстрый просмотр события с переходом в редактор или удаление."""

    def __init__(
        self,
        event: Event,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.event_data = event
        self.action: Optional[str] = None
        self.setWindowTitle(tr("Просмотр события"))
        self.setModal(True)
        self.setMinimumWidth(420)
        self.resize(460, 540)
        self._build_ui(theme)

    def _build_ui(self, theme: str) -> None:
        t = get_palette(theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(10)

        title = QLabel(self.event_data.title or tr("Без названия"))
        title.setObjectName("DayTitle")
        title.setWordWrap(True)
        # Название и описание могут прийти из чужого .ics — только текст,
        # без HTML-разметки и загрузки внешних ресурсов.
        title.setTextFormat(Qt.PlainText)
        title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(title)

        flags = []
        if self.event_data.important:
            flags.append(tr("Важное"))
        if self.event_data.habit:
            flags.append(tr("Привычка"))
        if self.event_data.payment:
            flags.append(self.event_data.cost_label or tr("Оплата"))
        if flags:
            flag_row = QHBoxLayout()
            flag_row.setSpacing(5)
            for text in flags:
                chip = QLabel(text)
                chip.setTextFormat(Qt.PlainText)
                chip.setObjectName("TagChip")
                flag_row.addWidget(chip)
            flag_row.addStretch(1)
            layout.addLayout(flag_row)

        form = QVBoxLayout()
        form.setSpacing(5)
        self._add_row(
            form, tr("Когда"),
            _date_text(self.event_data)
            + (
                f" · {self.event_data.time_span}"
                if self.event_data.time
                else (tr(" · весь день") if self.event_data.date else "")
            ),
        )
        self._add_row(
            form, tr("Повтор"),
            describe_recurrence(self.event_data.recurrence) or tr("Нет"),
        )
        if self.event_data.duration_minutes:
            self._add_row(
                form, tr("Длительность"),
                format_duration(self.event_data.duration_minutes),
            )
        self._add_row(
            form, tr("Статус"),
            tr("Готово") if self.event_data.is_done else tr("Не готово"),
        )
        if self.event_data.location:
            self._add_row(form, tr("Место"), self.event_data.location)
        if self.event_data.tags:
            self._add_row(
                form, tr("Теги"),
                ", ".join(f"#{tag}" for tag in self.event_data.tags),
            )
        if self.event_data.notify:
            self._add_row(
                form, tr("Напоминание"),
                _notify_text(int(self.event_data.notify_before_minutes)),
            )
        layout.addLayout(form)

        desc_label = QLabel(tr("Описание"))
        desc_label.setObjectName("Faint")
        layout.addWidget(desc_label)

        if self.event_data.description.strip():
            description = QTextEdit()
            description.setObjectName("PreviewDesc")
            description.setReadOnly(True)
            description.setPlainText(self.event_data.description)
            description.setMinimumHeight(110)
            description.setMaximumHeight(240)
            layout.addWidget(description, 1)
        else:
            empty = QLabel(tr("Без описания"))
            empty.setObjectName("EventMeta")
            layout.addWidget(empty)
            layout.addStretch(1)

        divider = QWidget()
        divider.setFixedHeight(1)
        divider.setStyleSheet(
            f"background-color: {t['border']}; border: none;"
        )
        layout.addWidget(divider)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        delete_btn = QPushButton(tr("Удалить"))
        delete_btn.setObjectName("Danger")
        delete_btn.setFixedHeight(34)
        delete_btn.clicked.connect(self._choose_delete)
        footer.addWidget(delete_btn)
        footer.addStretch(1)
        close_btn = QPushButton(tr("Закрыть"))
        close_btn.setObjectName("Ghost")
        close_btn.setFixedHeight(34)
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)
        edit_btn = QPushButton(tr("Редактировать"))
        edit_btn.setObjectName("Primary")
        edit_btn.setFixedHeight(34)
        edit_btn.setDefault(True)
        edit_btn.clicked.connect(self._choose_edit)
        footer.addWidget(edit_btn)
        layout.addLayout(footer)

    @staticmethod
    def _add_row(layout: QVBoxLayout, label: str, value: str) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        caption = QLabel(label)
        caption.setObjectName("Faint")
        caption.setFixedWidth(104)
        caption.setAlignment(Qt.AlignTop)
        row.addWidget(caption)
        text = QLabel(value)
        text.setObjectName("EventMeta")
        text.setTextFormat(Qt.PlainText)
        text.setWordWrap(True)
        text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row.addWidget(text, 1)
        layout.addLayout(row)

    def _choose_edit(self) -> None:
        self.action = "edit"
        self.accept()

    def _choose_delete(self) -> None:
        self.action = "delete"
        self.accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        enable_dark_titlebar(self)
