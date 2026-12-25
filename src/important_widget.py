"""
important_widget.py — раздел «Важное»: особые даты по месяцам.

Важное — обычное событие с флагом ``important``. Раздел показывает каждое
такое событие один раз, независимо от повторения и статуса, в месяце его
даты. Год не важен: день рождения 1985-02-16 виден в феврале любого
выбранного месяца. События без даты собраны внизу под заголовком «Без даты».
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .events_widget import EventCard
from .icons import make_icon
from .theme import get_palette
from .widgets import EmptyState, IconButton, ScrollPreserver, confirm_delete, section_title
from .i18n import month_name, tr


class ImportantWidget(QWidget):
    """Особые даты, сгруппированные по месяцу без учёта года."""

    event_changed = Signal()
    back_requested = Signal()

    def __init__(
        self,
        storage,
        theme: str = "dark",
        settings=None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.storage = storage
        self.theme = theme
        self.settings = settings
        self._month = date.today().month
        self._setup_ui()
        self.refresh()

    # ─── UI ─────────────────────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        t = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 8, 10, 6)
        header_layout.setSpacing(4)

        back = IconButton("chevron-left", tr("Назад в «Планы»"), 28, 17)
        back.clicked.connect(self.back_requested.emit)
        header_layout.addWidget(back)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        title = QLabel(tr("Важное"))
        title.setObjectName("DayTitle")
        text_col.addWidget(title)
        self._summary = QLabel()
        self._summary.setObjectName("DaySubtitle")
        text_col.addWidget(self._summary)
        header_layout.addLayout(text_col, 1)

        add = QPushButton(tr("Новое"))
        add.setObjectName("Primary")
        add.setFixedHeight(30)
        add.setCursor(Qt.PointingHandCursor)
        add.setIcon(make_icon("plus", t["on_accent"], 14))
        add.clicked.connect(self._new_event)
        header_layout.addWidget(add)
        layout.addWidget(header)

        month_bar = QWidget()
        month_layout = QHBoxLayout(month_bar)
        month_layout.setContentsMargins(10, 2, 10, 6)
        month_layout.setSpacing(6)

        self._prev_btn = IconButton("chevron-left", tr("Предыдущий месяц"), 26, 14)
        self._prev_btn.clicked.connect(lambda: self._shift_month(-1))
        month_layout.addWidget(self._prev_btn)

        self._month_btn = QPushButton()
        self._month_btn.setObjectName("Pill")
        self._month_btn.setCursor(Qt.PointingHandCursor)
        self._month_btn.setToolTip(tr("Выбрать месяц"))
        self._month_btn.clicked.connect(self._pick_month)
        month_layout.addWidget(self._month_btn)

        self._next_btn = IconButton("chevron-right", tr("Следующий месяц"), 26, 14)
        self._next_btn.clicked.connect(lambda: self._shift_month(1))
        month_layout.addWidget(self._next_btn)
        month_layout.addStretch(1)
        layout.addWidget(month_bar)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._container = QWidget()
        self._list_layout = QVBoxLayout(self._container)
        self._list_layout.setContentsMargins(12, 2, 12, 10)
        self._list_layout.setSpacing(6)
        scroll.setWidget(self._container)
        layout.addWidget(scroll, 1)
        self._scroll_preserver = ScrollPreserver(scroll)

    # ─── Данные ─────────────────────────────────────────────────────────────

    def _clear(self) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def refresh(self, reset_scroll: bool = False) -> None:
        self._scroll_preserver.capture()
        try:
            self._render_list()
        finally:
            self._scroll_preserver.restore(reset=reset_scroll)

    def _render_list(self) -> None:
        self._clear()
        events = self.storage.important()
        dated = []
        undated = []
        for event in events:
            if not event.date:
                undated.append(event)
                continue
            try:
                event_date = date.fromisoformat(event.date)
            except (ValueError, TypeError):
                undated.append(event)
                continue
            if event_date.month == self._month:
                dated.append(event)

        summary = f"{month_name(self._month)} · {len(dated)}"
        if undated:
            summary += tr(" · без даты: {count}").format(count=len(undated))
        self._summary.setText(summary)
        self._month_btn.setText(month_name(self._month))

        if not dated and not undated:
            self._list_layout.addWidget(
                EmptyState(
                    "sparkle",
                    tr("В этом месяце ничего нет"),
                    tr("Отметьте «Важное» в событии — день рождения, юбилей "
                    "или годовщину — и оно появится здесь."),
                )
            )
            self._list_layout.addStretch(1)
            return

        for event in dated:
            self._add_card(event)
        if undated:
            self._list_layout.addWidget(section_title(tr("Без даты")))
            for event in undated:
                self._add_card(event)
        self._list_layout.addStretch(1)

    @staticmethod
    def _occurrence_date(event, today: Optional[date] = None) -> Optional[date]:
        """Дата отметки «Готово» в «Важном».

        Для ежегодного события (день рождения, годовщина) это вхождение в
        текущем году: 1998-12-24 → 2026-12-24. Год в подписи остаётся
        исходным (``display_date=event.date``), но отметка ищется и
        ставится на актуальную дату. 29.02 в невисокосный год не
        существует — остаётся исходная дата. Для остальных событий —
        дата события; без даты — None (отметка на сегодня).
        """
        if not event.date:
            return None
        try:
            base = date.fromisoformat(event.date)
        except (ValueError, TypeError):
            return None
        if event.recurrence == "yearly":
            current = today or date.today()
            try:
                return date(current.year, base.month, base.day)
            except ValueError:
                return base
        return base

    def _add_card(self, event) -> None:
        mark = self._occurrence_date(event)
        card = EventCard(
            event,
            self.theme,
            show_date=bool(event.date),
            display_date=event.date,
            done_date=mark.isoformat() if mark else None,
        )
        card.toggle_status.connect(self._toggle)
        card.edit_requested.connect(self._edit)
        card.delete_requested.connect(self._delete)
        card.preview_requested.connect(self._preview)
        self._list_layout.addWidget(card)

    # ─── Месяцы ─────────────────────────────────────────────────────────────

    def _shift_month(self, delta: int) -> None:
        self._month = (self._month - 1 + int(delta)) % 12 + 1
        self.refresh(reset_scroll=True)

    def _pick_month(self) -> None:
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose, True)
        for month in range(1, 13):
            name = month_name(month)
            action = QAction(name, menu)
            action.setCheckable(True)
            action.setChecked(month == self._month)
            action.triggered.connect(
                lambda checked=False, value=month: self._set_month(value)
            )
            menu.addAction(action)
        pos = self._month_btn.mapToGlobal(
            QPoint(0, self._month_btn.height() + 2)
        )
        menu.exec(pos)

    def _set_month(self, month: int) -> None:
        if 1 <= month <= 12:
            self._month = month
            self.refresh(reset_scroll=True)

    # ─── Действия ───────────────────────────────────────────────────────────

    def _toggle(self, event_id: str, day: Optional[str] = None) -> None:
        event = self.storage.get(event_id)
        if not event:
            return
        if day:
            target = day
        else:
            mark = self._occurrence_date(event)
            target = mark.isoformat() if mark else date.today().isoformat()
        self.storage.set_done_on(event, target, not event.done_on(target))
        self.refresh()
        self.event_changed.emit()

    def _preview(self, event_id: str) -> None:
        event = self.storage.get(event_id)
        if not event:
            return
        from .event_preview import EventPreviewDialog

        dialog = EventPreviewDialog(event, self.theme, self)
        dialog.exec()
        if dialog.action == "edit":
            self._edit(event_id)
        elif dialog.action == "delete":
            self._delete(event_id)

    def _new_event(self) -> None:
        from .event_dialog import EventDialog

        dialog = EventDialog(
            parent=self,
            important_default=True,
        )
        if dialog.exec() and dialog.result_event:
            self.storage.add(dialog.result_event)
            self.refresh()
            self.event_changed.emit()

    def _edit(self, event_id: str) -> None:
        event = self.storage.get(event_id)
        if not event:
            return
        from .event_dialog import EventDialog

        dialog = EventDialog(event=event, parent=self)
        if dialog.exec() and dialog.result_event:
            self.storage.update(dialog.result_event)
            self.refresh()
            self.event_changed.emit()

    def _delete(self, event_id: str) -> None:
        event = self.storage.get(event_id)
        if not event:
            return
        if confirm_delete(self, event.title):
            self.storage.delete(event_id)
            self.refresh()
            self.event_changed.emit()
