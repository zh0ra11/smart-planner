"""
habits_widget.py — вкладка «Привычки»: отметки по дням и серии.

Привычка — обычное событие с флагом ``habit``. Отметки хранятся в
``habit_log`` по датам, поэтому серия не ломается от смены статуса события.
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
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icons import make_icon
from .models import Event
from .parser import describe_recurrence
from .theme import get_palette
from .widgets import ScrollPreserver, ElidedLabel, EmptyState, confirm_delete
from .i18n import tr, weekday_short_list

WEEKDAY_SHORT = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


class HabitCard(QFrame):
    """Карточка привычки: серия, последние 7 дней и отметка на сегодня."""

    toggle_requested = Signal(str, str)
    edit_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(
        self,
        event: Event,
        storage,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.event_data = event
        self.storage = storage
        self.theme = theme
        self.setObjectName("HabitCard")

        t = get_palette(theme)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 9, 8, 9)
        root.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        title = ElidedLabel(event.title)
        title.setObjectName("EventTitle")
        title.setToolTip(event.title)
        top.addWidget(title, 1)

        streak = storage.habit_streak(event)
        marks = storage.habit_mark_count(event)
        days = storage.habit_total(event)
        started = storage.habit_started(event)
        start_text = tr(" с {date}").format(date=f"{started.day:02d}.{started.month:02d}.{started.year}") if started else ""
        stats = QWidget()
        stats_layout = QVBoxLayout(stats)
        stats_layout.setContentsMargins(0, 0, 0, 0)
        stats_layout.setSpacing(1)

        streak_lbl = QLabel(
            tr("Серия: {streak} · Всего отметок: {marks}").format(streak=streak, marks=marks)
        )
        streak_lbl.setObjectName("HabitStreak")
        streak_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        streak_lbl.setToolTip(
            tr("Серия — дни подряд без пропуска. Всего отметок — сколько дней отмечено за всё время: {marks}.").format(marks=marks)
        )
        stats_layout.addWidget(streak_lbl)

        days_lbl = QLabel(tr("Всего дней: {days}").format(days=days))
        days_lbl.setObjectName("HabitDays")
        days_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        days_lbl.setToolTip(
            tr("Всего дней — количество дней{start} по сегодня: {days}.").format(start=start_text, days=days)
        )
        stats_layout.addWidget(days_lbl)
        top.addWidget(stats)

        menu_btn = QToolButton()
        menu_btn.setObjectName("IconButton")
        menu_btn.setIcon(make_icon("dots", t["text_faint"], 15))
        menu_btn.setFixedSize(22, 22)
        menu_btn.setCursor(Qt.PointingHandCursor)
        menu_btn.setToolTip(tr("Действия"))
        menu_btn.clicked.connect(self._open_menu)
        top.addWidget(menu_btn)
        root.addLayout(top)

        week_row = QHBoxLayout()
        week_row.setSpacing(4)
        today = date.today()
        for day, done in storage.habit_week(event):
            cell = QVBoxLayout()
            cell.setSpacing(2)
            caption = QLabel(weekday_short_list()[day.weekday()])
            caption.setObjectName("Faint")
            caption.setAlignment(Qt.AlignCenter)
            cell.addWidget(caption)
            dot = QPushButton()
            dot.setObjectName("HabitDot")
            dot.setCheckable(True)
            dot.setChecked(done)
            dot.setFixedSize(20, 20)
            dot.setCursor(Qt.PointingHandCursor)
            dot.setEnabled(day <= today)
            dot.setToolTip(
                f"{day.day}.{day.month:02d} — "
                + (tr("сделано") if done else tr("не отмечено"))
            )
            dot.clicked.connect(
                lambda checked=False, d=day.isoformat():
                self.toggle_requested.emit(self.event_data.id, d)
            )
            cell.addWidget(dot, 0, Qt.AlignHCenter)
            week_row.addLayout(cell)

        week_row.addStretch(1)
        done_week = sum(1 for _day, done in storage.habit_week(event) if done)
        week_lbl = QLabel(f"{done_week}/7")
        week_lbl.setObjectName("Muted")
        week_lbl.setToolTip(tr("Отметки за последние 7 дней (сегодня справа)"))
        week_row.addWidget(week_lbl)
        root.addLayout(week_row)

        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        recurrence = describe_recurrence(event.recurrence).lower()
        if event.time:
            meta = QLabel(f"{event.time_span} · {recurrence or tr('без повторения')}")
        else:
            meta = QLabel(f"{tr('Без времени')} · {recurrence or tr('без повторения')}")
        meta.setObjectName("EventMeta")
        bottom.addWidget(meta, 1)

        today_done = today.isoformat() in event.habit_log
        today_btn = QPushButton(
            tr("Сегодня сделано") if today_done else tr("Отметить сегодня")
        )
        today_btn.setObjectName("Pill" if today_done else "Primary")
        today_btn.setFixedHeight(26)
        today_btn.setCursor(Qt.PointingHandCursor)
        today_btn.clicked.connect(
            lambda checked=False, d=today.isoformat():
            self.toggle_requested.emit(self.event_data.id, d)
        )
        bottom.addWidget(today_btn)
        root.addLayout(bottom)

    def _open_menu(self) -> None:
        t = get_palette(self.theme)
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose, True)

        edit = QAction(tr("Редактировать"), menu)
        edit.setIcon(make_icon("pencil", t["text_muted"], 14))
        edit.triggered.connect(
            lambda: self.edit_requested.emit(self.event_data.id)
        )
        menu.addAction(edit)

        menu.addSeparator()
        delete = QAction(tr("Удалить привычку"), menu)
        delete.setIcon(make_icon("trash", t["danger"], 14))
        delete.triggered.connect(
            lambda: self.delete_requested.emit(self.event_data.id)
        )
        menu.addAction(delete)

        menu.exec(self.mapToGlobal(QPoint(self.width() - 20, 24)))


class HabitsWidget(QWidget):
    """Список привычек и быстрые отметки."""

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
        self._setup_ui()
        self.refresh()

    def _setup_ui(self) -> None:
        t = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 8, 10, 6)
        header_layout.setSpacing(4)

        back = QToolButton()
        back.setObjectName("IconButton")
        back.setIcon(make_icon("chevron-left", t["text_muted"], 17))
        back.setFixedSize(28, 28)
        back.setCursor(Qt.PointingHandCursor)
        back.setToolTip(tr("Назад в «Планы»"))
        back.clicked.connect(self.back_requested.emit)
        header_layout.addWidget(back)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        title = QLabel(tr("Привычки"))
        title.setObjectName("DayTitle")
        text_col.addWidget(title)
        self._summary = QLabel()
        self._summary.setObjectName("DaySubtitle")
        text_col.addWidget(self._summary)
        header_layout.addLayout(text_col, 1)

        add = QPushButton(tr("Новая"))
        add.setObjectName("Primary")
        add.setFixedHeight(30)
        add.setCursor(Qt.PointingHandCursor)
        add.setIcon(make_icon("plus", t["on_accent"], 14))
        add.clicked.connect(self._new_habit)
        header_layout.addWidget(add)
        layout.addWidget(header)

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
        habits = self.storage.habits()
        today = date.today()
        done_today = sum(1 for habit in habits if today.isoformat() in habit.habit_log)
        self._summary.setText(
            tr("Сегодня {done} из {total}").format(done=done_today, total=len(habits)) if habits
            else tr("Пока ни одной привычки")
        )

        if not habits:
            self._list_layout.addWidget(
                EmptyState(
                    "check",
                    tr("Привычек пока нет"),
                    tr("Создайте ежедневную привычку — зарядку, чтение, "
                    "прогулку — и отмечайте её по дням."),
                )
            )
            self._list_layout.addStretch(1)
            return

        for habit in habits:
            card = HabitCard(habit, self.storage, self.theme)
            card.toggle_requested.connect(self._toggle)
            card.edit_requested.connect(self._edit)
            card.delete_requested.connect(self._delete)
            self._list_layout.addWidget(card)
        self._list_layout.addStretch(1)

    def _toggle(self, event_id: str, day: str) -> None:
        self.storage.toggle_habit(event_id, day)
        self.refresh()
        self.event_changed.emit()

    def _new_habit(self) -> None:
        from .event_dialog import EventDialog

        dialog = EventDialog(
            parent=self,
            habit_default=True,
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
