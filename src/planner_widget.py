"""
planner_widget.py — вкладка «Планы»: предстоящие события и планы без даты.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .config import PLANNER_NARROW_WIDTH
from .conflicts import confirm_conflicts
from .events_widget import EventCard
from .icons import make_icon
from .models import Event
from .theme import get_palette
from .widgets import (
    EmptyState,
    IconButton,
    ScrollPreserver,
    SegmentedControl,
    attach_middle_click,
    section_title,
)
from .i18n import format_weekday_date, month_gen, tr

# Периоды: подпись, количество дней. 0 — «Сейчас» (сегодня + планы без даты),
# 3 — сегодня/завтра/послезавтра, -1 — все будущие.
PLANNER_PERIODS = [
    ("Сейчас", 0),
    ("3 дня", 3),
    ("7 дней", 7),
    ("30 дней", 30),
    ("Все", -1),
]
DEFAULT_PERIOD_IDX = 1
PLANNER_SHORT_LABELS = ["Сейчас", "3д", "7д", "30д", "Все"]


class PlannerWidget(QWidget):
    """Предстоящие события, сгруппированные по датам, и планы без даты."""

    event_changed = Signal()
    timer_requested = Signal(str)
    date_focus_requested = Signal(str)
    habits_requested = Signal()
    payments_requested = Signal()
    important_requested = Signal()
    delivery_requested = Signal()
    delivery_plan_edit_requested = Signal(str)
    detach_requested = Signal(str)

    def __init__(
        self,
        storage,
        theme: str = "dark",
        country: str = "BY",
        settings=None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.storage = storage
        self.theme = theme
        self.country = country
        self.settings = settings
        self._period_idx = self._saved_index()
        self._period_days: int = PLANNER_PERIODS[self._period_idx][1]
        self._show_done: bool = self._saved_show_done()
        self._past_mode = False
        self._compact_periods = None
        self._compact_done = None
        self._bar_compact: Optional[bool] = None
        self._bar_narrow: Optional[bool] = None
        self._page_size = max(50, int(
            settings.get("planner_page_size", 200) if settings else 200
        ))
        self._visible_limit = self._page_size
        self._setup_ui()
        self.refresh()

    # ─── UI ─────────────────────────────────────────────────────────────────

    def _saved_index(self) -> int:
        if self.settings is None:
            return DEFAULT_PERIOD_IDX
        try:
            index = int(self.settings.get("planner_period", DEFAULT_PERIOD_IDX))
        except (TypeError, ValueError):
            index = DEFAULT_PERIOD_IDX
        return max(0, min(len(PLANNER_PERIODS) - 1, index))

    def _saved_show_done(self) -> bool:
        if self.settings is None:
            return False
        return bool(self.settings.get("planner_show_done", False))

    def _setup_ui(self) -> None:
        t = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar = QWidget()
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(14, 8, 10, 6)
        bar_layout.setSpacing(8)
        self._bar_layout = bar_layout

        self._period = SegmentedControl([tr(label) for label, _ in PLANNER_PERIODS], small=True)
        self._period.setLabels([tr(label) for label in PLANNER_SHORT_LABELS])
        self._period.setCurrentIndex(self._period_idx)
        for index, (label, _days) in enumerate(PLANNER_PERIODS):
            self._period.setToolTipFor(index, tr(label))
        self._period.currentChanged.connect(self._on_period_change)
        bar_layout.addWidget(self._period)

        bar_layout.addStretch(1)

        self._plan_btn = IconButton(
            "sparkle", tr("Разложить день по часам"), 30, 16
        )
        self._plan_btn.clicked.connect(self._plan_day)
        bar_layout.addWidget(self._plan_btn)

        self._done_toggle = QPushButton(tr("Завершённые"))
        self._done_toggle.setObjectName("Pill")
        self._done_toggle.setCheckable(True)
        self._done_toggle.setChecked(self._show_done)
        self._done_toggle.setCursor(Qt.PointingHandCursor)
        self._done_toggle.setToolTip(tr("Показывать / скрывать завершённые события"))
        self._done_toggle.setIcon(make_icon(
            "check", t["accent"] if self._show_done else t["text_faint"], 12
        ))
        self._done_toggle.toggled.connect(self._on_done_toggle)
        bar_layout.addWidget(self._done_toggle)

        layout.addWidget(bar)

        # Закреплённая полоса разделов: два ряда, не прокручивается.
        section_bar = QWidget()
        section_outer = QVBoxLayout(section_bar)
        section_outer.setContentsMargins(0, 0, 0, 0)
        section_outer.setSpacing(3)

        section_layout = QHBoxLayout()
        section_layout.setContentsMargins(12, 3, 10, 2)
        section_layout.setSpacing(5)
        self._section_layout = section_layout

        self._upcoming_btn = QPushButton(tr("Предстоящие"))
        self._upcoming_btn.setObjectName("Pill")
        self._upcoming_btn.setCheckable(True)
        self._upcoming_btn.setChecked(True)
        self._upcoming_btn.setCursor(Qt.PointingHandCursor)
        self._upcoming_btn.setToolTip(tr("Вернуться к предстоящим событиям"))
        self._upcoming_btn.clicked.connect(self._show_upcoming)
        section_layout.addWidget(self._upcoming_btn)

        self._past_btn = QPushButton(tr("Прошедшие"))
        self._past_btn.setObjectName("Pill")
        self._past_btn.setCheckable(True)
        self._past_btn.setCursor(Qt.PointingHandCursor)
        self._past_btn.setToolTip(
            tr("Все события с прошедшей датой и без повторения")
        )
        self._past_btn.toggled.connect(self._on_past_toggled)
        section_layout.addWidget(self._past_btn)

        self._search_btn = QPushButton(tr("Поиск"))
        self._search_btn.setObjectName("Pill")
        self._search_btn.setCheckable(True)
        self._search_btn.setCursor(Qt.PointingHandCursor)
        self._search_btn.setToolTip(tr("Показать или скрыть поле поиска"))
        self._search_btn.toggled.connect(self._on_search_toggled)
        section_layout.addWidget(self._search_btn)

        section_layout.addStretch(1)
        self._section_count = QLabel()
        self._section_count.setObjectName("CountBadge")
        self._section_count.hide()
        section_layout.addWidget(self._section_count)
        section_outer.addLayout(section_layout)

        section_layout2 = QHBoxLayout()
        section_layout2.setContentsMargins(12, 0, 10, 4)
        section_layout2.setSpacing(5)
        self._section_layout2 = section_layout2

        self._important_section_btn = QPushButton(tr("Важное"))
        self._important_section_btn.setObjectName("Pill")
        self._important_section_btn.setCursor(Qt.PointingHandCursor)
        self._important_section_btn.setToolTip(
            tr("Дни рождения, юбилеи и другие особые даты по месяцам")
        )
        self._important_section_btn.clicked.connect(
            self.important_requested.emit
        )
        section_layout2.addWidget(self._important_section_btn)

        self._payments_section_btn = QPushButton(tr("Оплаты"))
        self._payments_section_btn.setObjectName("Pill")
        self._payments_section_btn.setCursor(Qt.PointingHandCursor)
        self._payments_section_btn.setToolTip(tr("Открыть оплаты и подписки"))
        self._payments_section_btn.clicked.connect(
            self.payments_requested.emit
        )
        section_layout2.addWidget(self._payments_section_btn)

        self._delivery_section_btn = QPushButton(tr("Доставка"))
        self._delivery_section_btn.setObjectName("Pill")
        self._delivery_section_btn.setCursor(Qt.PointingHandCursor)
        self._delivery_section_btn.setToolTip(
            tr("Планы доставки: дни доставки, оплат и использования")
        )
        self._delivery_section_btn.clicked.connect(
            self.delivery_requested.emit
        )
        section_layout2.addWidget(self._delivery_section_btn)

        self._habits_section_btn = QPushButton(tr("Привычки"))
        self._habits_section_btn.setObjectName("Pill")
        self._habits_section_btn.setCursor(Qt.PointingHandCursor)
        self._habits_section_btn.setToolTip(tr("Открыть привычки"))
        self._habits_section_btn.clicked.connect(self.habits_requested.emit)
        section_layout2.addWidget(self._habits_section_btn)
        section_layout2.addStretch(1)
        section_outer.addLayout(section_layout2)

        self._section_buttons = [
            self._upcoming_btn, self._past_btn, self._search_btn,
            self._important_section_btn, self._payments_section_btn,
            self._delivery_section_btn, self._habits_section_btn,
        ]
        for button, target in (
            (self._upcoming_btn, "planner:upcoming"),
            (self._past_btn, "planner:past"),
            (self._search_btn, "planner:search"),
            (self._important_section_btn, "important"),
            (self._payments_section_btn, "payments"),
            (self._delivery_section_btn, "delivery"),
            (self._habits_section_btn, "habits"),
        ):
            attach_middle_click(
                button,
                lambda target=target: self.detach_requested.emit(target),
            )
        layout.addWidget(section_bar)

        self._search_wrap = QWidget()
        search_layout = QHBoxLayout(self._search_wrap)
        search_layout.setContentsMargins(14, 0, 10, 6)
        search_layout.setSpacing(6)
        self._search_input = QLineEdit()
        self._search_input.setObjectName("SearchInput")
        self._search_input.setPlaceholderText(
            tr("Поиск: имя, описание, место, #тег…")
        )
        self._search_input.setClearButtonEnabled(True)
        self._search_input.textChanged.connect(self._on_search_text_changed)
        self._search_input.returnPressed.connect(self._on_search_submitted)
        search_layout.addWidget(self._search_input, 1)

        self._search_submit = QToolButton()
        self._search_submit.setObjectName("IconButton")
        self._search_submit.setIcon(
            make_icon("search", get_palette(self.theme)["text_muted"], 16)
        )
        self._search_submit.setFixedSize(28, 28)
        self._search_submit.setCursor(Qt.PointingHandCursor)
        self._search_submit.setToolTip(tr("Найти (Enter)"))
        self._search_submit.clicked.connect(self._on_search_submitted)
        search_layout.addWidget(self._search_submit)

        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(180)
        self._search_timer.timeout.connect(self._apply_search)
        self._search_anim = None

        self._search_wrap.hide()
        layout.addWidget(self._search_wrap)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._container = QWidget()
        self._main_layout = QVBoxLayout(self._container)
        self._main_layout.setContentsMargins(12, 2, 12, 8)
        self._main_layout.setSpacing(5)

        scroll.setWidget(self._container)
        layout.addWidget(scroll, 1)
        self._scroll_preserver = ScrollPreserver(scroll)

        # Быстрое добавление плана без даты
        quick = QFrame()
        quick.setObjectName("QuickAddBar")
        quick_layout = QHBoxLayout(quick)
        quick_layout.setContentsMargins(12, 8, 12, 8)
        quick_layout.setSpacing(6)

        self._quick_input = QLineEdit()
        self._quick_input.setObjectName("QuickInput")
        self._quick_input.setPlaceholderText(tr("Добавить план без даты…"))
        self._quick_input.returnPressed.connect(self._quick_add_undated)

        btn_add = QPushButton()
        btn_add.setObjectName("Primary")
        btn_add.setFixedSize(34, 34)
        btn_add.setIcon(make_icon("plus", t["on_accent"], 16))
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.setToolTip(tr("Добавить план (Enter)"))
        btn_add.clicked.connect(self._quick_add_undated)

        btn_full = IconButton("pencil", tr("Добавить с деталями"), 34, 16)
        btn_full.clicked.connect(self._open_full_dialog)

        quick_layout.addWidget(self._quick_input, 1)
        quick_layout.addWidget(btn_add)
        quick_layout.addWidget(btn_full)
        layout.addWidget(quick)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_period_labels()

    def _update_period_labels(self) -> None:
        compact = self.width() < PLANNER_NARROW_WIDTH
        narrow = self.width() < 450
        changed = False

        bar_compact = self.width() < 520
        bar_narrow = self.width() < 450
        if (
            (bar_compact != self._bar_compact
             or bar_narrow != self._bar_narrow)
            and hasattr(self, "_section_buttons")
        ):
            self._bar_compact = bar_compact
            self._bar_narrow = bar_narrow
            for button in self._section_buttons:
                button.setProperty("compact", bar_compact)
                button.setProperty("narrow", bar_narrow)
                button.style().unpolish(button)
                button.style().polish(button)
            if bar_narrow:
                self._section_layout.setContentsMargins(5, 3, 4, 2)
                self._section_layout2.setContentsMargins(5, 0, 4, 3)
                self._section_layout.setSpacing(3)
                self._section_layout2.setSpacing(3)
            elif bar_compact:
                self._section_layout.setContentsMargins(8, 3, 6, 2)
                self._section_layout2.setContentsMargins(8, 0, 6, 3)
                self._section_layout.setSpacing(4)
                self._section_layout2.setSpacing(4)
            else:
                self._section_layout.setContentsMargins(12, 3, 10, 2)
                self._section_layout2.setContentsMargins(12, 0, 10, 4)
                self._section_layout.setSpacing(5)
                self._section_layout2.setSpacing(5)
            changed = True

        if compact != self._compact_periods:
            self._compact_periods = compact
            labels = (
                [tr(label) for label in PLANNER_SHORT_LABELS] if compact
                else [tr(label) for label, _days in PLANNER_PERIODS]
            )
            self._period.setLabels(labels)
            self._period.updateGeometry()
            changed = True

        if narrow != self._compact_done:
            self._compact_done = narrow
            if narrow:
                self._done_toggle.setText("")
                self._done_toggle.setFixedWidth(30)
                self._bar_layout.setContentsMargins(8, 8, 8, 6)
                self._bar_layout.setSpacing(6)
            else:
                self._done_toggle.setText(tr("Завершённые"))
                self._done_toggle.setMinimumWidth(0)
                self._done_toggle.setMaximumWidth(16777215)
                self._bar_layout.setContentsMargins(14, 8, 10, 6)
                self._bar_layout.setSpacing(8)
            changed = True

        if changed:
            self.layout().activate()

    # ─── Фильтры ────────────────────────────────────────────────────────────

    def _on_period_change(self, index: int) -> None:
        if 0 <= index < len(PLANNER_PERIODS):
            self._period_idx = index
            self._period_days = PLANNER_PERIODS[index][1]
            self._visible_limit = self._page_size
            self._past_mode = False
            self._past_btn.blockSignals(True)
            self._past_btn.setChecked(False)
            self._past_btn.blockSignals(False)
            self._upcoming_btn.setChecked(True)
            if self.settings is not None:
                self.settings.set("planner_period", index)
            if hasattr(self, "_search_input") and self._search_input.text():
                self._search_input.clear()
            self.refresh(reset_scroll=True)

    def _show_upcoming(self) -> None:
        self._past_mode = False
        self._past_btn.blockSignals(True)
        self._past_btn.setChecked(False)
        self._past_btn.blockSignals(False)
        self._upcoming_btn.setChecked(True)
        if self._search_input.text():
            self._search_input.clear()
        self._visible_limit = self._page_size
        self.refresh(reset_scroll=True)

    def _on_past_toggled(self, checked: bool) -> None:
        self._past_mode = checked
        self._upcoming_btn.setChecked(not checked)
        if checked:
            if self._search_btn.isChecked():
                self._search_btn.setChecked(False)
            if self._search_input.text():
                self._search_input.clear()
            self._visible_limit = self._page_size
        self.refresh(reset_scroll=True)

    def _on_search_toggled(self, checked: bool) -> None:
        self._search_wrap.setVisible(checked)
        if checked:
            self._past_mode = False
            self._past_btn.blockSignals(True)
            self._past_btn.setChecked(False)
            self._past_btn.blockSignals(False)
            self._upcoming_btn.setChecked(True)
            self._search_input.setFocus()
        elif self._search_input.text():
            self._search_input.clear()
        else:
            self.refresh(reset_scroll=True)

    def _on_search_text_changed(self, text: str) -> None:
        # Поиск запускается только по Enter или кнопке-лупе. Пока человек
        # печатает, старый результат остаётся на месте — без перерисовки
        # на каждую букву. Очистка поля сразу возвращает текущий раздел.
        if not text.strip():
            self._search_timer.stop()
            self._visible_limit = self._page_size
            self.refresh(reset_scroll=True)

    def _on_search_submitted(self) -> None:
        self._visible_limit = self._page_size
        if not self._search_input.text().strip():
            self._search_timer.stop()
            self.refresh()
            return
        # Небольшая пауза: поле успевает дорисоваться, а список
        # перестраивается один раз — без промежуточных полос.
        self._search_timer.start()

    def _apply_search(self) -> None:
        query = self._search_input.text().strip()
        if not query:
            self.refresh(reset_scroll=True)
            return
        results = self.storage.search(query)
        self._scroll_preserver.capture()
        self._clear()
        self._render_search(query, results)
        self._main_layout.addStretch(1)
        self._scroll_preserver.restore(reset=True)
        self._fade_in_results()

    def _fade_in_results(self) -> None:
        if self._search_anim is not None:
            self._search_anim.stop()
        effect = QGraphicsOpacityEffect(self._container)
        self._container.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(140)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(
            lambda: self._container.setGraphicsEffect(None)
        )
        anim.finished.connect(anim.deleteLater)
        self._search_anim = anim
        anim.start()

    def _on_done_toggle(self, checked: bool) -> None:
        self._show_done = checked
        if self.settings is not None:
            self.settings.set("planner_show_done", bool(checked))
        t = get_palette(self.theme)
        self._done_toggle.setIcon(
            make_icon("check", t["accent"] if checked else t["text_faint"], 12)
        )
        self.refresh(reset_scroll=True)

    # ─── Содержимое ─────────────────────────────────────────────────────────

    def _event_date(self, event) -> Optional[str]:
        """Дата показываемого вхождения: для повторов — ближайшая должная."""
        if self.storage.is_time_recurrence(event.recurrence):
            return event.date
        return self.storage.effective_date(event) or event.date

    def _is_done(self, event) -> bool:
        day = self._event_date(event)
        if day:
            return event.done_on(day)
        return event.is_done

    def _filter_done(self, events) -> list:
        return list(events) if self._show_done else [
            event for event in events if not self._is_done(event)
        ]

    def refresh(self, reset_scroll: bool = False) -> None:
        self._scroll_preserver.capture()
        try:
            self._clear()

            query = (
                self._search_input.text().strip()
                if hasattr(self, "_search_input") else ""
            )
            if query:
                self._render_search(query)
            elif self._past_mode:
                self._render_past()
            elif self._period_days == 0:
                self._render_now()
            else:
                self._render_period()

            self._main_layout.addStretch(1)
        finally:
            self._scroll_preserver.restore(reset=reset_scroll)

    def _set_section_count(self, count: int) -> None:
        if not hasattr(self, "_section_count"):
            return
        self._section_count.setText(str(count))
        self._section_count.setVisible(bool(count))

    def _render_period(self) -> None:
        # «3 дня» — сегодня, завтра и послезавтра, а не +3 суток включительно.
        days = 2 if self._period_days == 3 else self._period_days
        upcoming_all = self.storage.upcoming(days=days)
        upcoming = self._filter_done(upcoming_all)

        total_upcoming = len(upcoming)
        self._set_section_count(total_upcoming)
        shown_upcoming = upcoming[:self._visible_limit]

        if not upcoming:
            if not self._show_done and any(
                self._is_done(ev) for ev in upcoming_all
            ):
                self._add_empty(
                    "check", tr("Всё выполнено"),
                    tr("Завершённые события скрыты. Включите «Завершённые», чтобы увидеть их."),
                )
            else:
                self._add_empty(
                    "calendar", tr("Пока пусто"),
                    tr("На этот период событий нет. Добавьте план ниже."),
                )
        else:
            last_group: Optional[str] = None
            for ev in shown_upcoming:
                group = self._event_date(ev)
                if group != last_group:
                    last_group = group
                    self._add_date_header(group)
                card = EventCard(
                    ev, self.theme,
                    show_date=False,
                    display_date=group,
                )
                self._connect_card(card, group)
                self._main_layout.addWidget(card)
            remaining = total_upcoming - len(shown_upcoming)
            if remaining > 0:
                self._add_more_button(remaining)

        self._render_undated()

    def _render_now(self) -> None:
        """Режим «Сейчас»: сначала планы без даты, затем только сегодня."""
        self._render_undated()

        today_all = self.storage.upcoming(days=0)
        today = self._filter_done(today_all)
        self._set_section_count(len(today))
        self._add_section(tr("Сегодня"), len(today), habits=True)
        if not today:
            if not self._show_done and any(
                self._is_done(ev) for ev in today_all
            ):
                self._add_empty(
                    "check", tr("На сегодня всё выполнено"),
                    tr("Завершённые события скрыты."),
                )
            else:
                self._add_empty(
                    "calendar", tr("На сегодня пусто"),
                    tr("Добавьте событие или разложите день по часам."),
                )
            return
        for event in today:
            display = self._event_date(event)
            card = EventCard(
                event, self.theme,
                show_date=False,
                display_date=display,
            )
            self._connect_card(card, display)
            self._main_layout.addWidget(card)

    def _render_undated(self) -> None:
        undated_all = self.storage.planner_undated()
        undated = self._filter_done(undated_all)
        self._add_section(tr("Планы без даты"), len(undated))
        if not undated:
            if not self._show_done and any(
                self._is_done(ev) for ev in undated_all
            ):
                self._add_empty(
                    "check", tr("Все планы выполнены"),
                    tr("Завершённые планы скрыты."),
                )
            else:
                self._add_empty(
                    "check", tr("Список пуст"),
                    tr("Планы без даты появятся здесь."),
                )
            return
        for event in undated:
            card = EventCard(event, self.theme, show_date=False)
            self._connect_card(card, None)
            self._main_layout.addWidget(card)

    def _render_search(self, query: str, results=None) -> None:
        if results is None:
            results = self.storage.search(query)
        self._set_section_count(len(results))
        if not results:
            self._add_empty(
                "search", tr("Ничего не найдено"),
                tr("Попробуйте другое слово, имя или #тег."),
            )
            return

        shown = results[:self._visible_limit]
        last_group: Optional[str] = None
        for display, event in shown:
            group = display or ""
            if group != last_group:
                last_group = group
                if group:
                    self._add_date_header(group, with_year=True)
                else:
                    self._add_date_header(None, fallback=tr("Без даты"))
            card = EventCard(
                event, self.theme,
                show_date=False,
                display_date=group or None,
            )
            self._connect_card(card, group or None)
            self._main_layout.addWidget(card)
        remaining = len(results) - len(shown)
        if remaining > 0:
            self._add_more_button(remaining)

    def _render_past(self) -> None:
        """Прошедшие события: старые даты без повторения, новые сверху."""
        events = self.storage.past()
        self._set_section_count(len(events))
        if not events:
            self._add_empty(
                "calendar", tr("Прошедших событий нет"),
                tr("Здесь появятся события с датой раньше сегодняшней и без "
                "повторения."),
            )
            return

        shown = events[:self._visible_limit]
        last_group: Optional[str] = None
        for event in shown:
            group = event.date or ""
            if group != last_group:
                last_group = group
                self._add_date_header(group, with_year=True)
            card = EventCard(
                event, self.theme,
                show_date=False,
                display_date=group or None,
            )
            self._connect_card(card, group or None)
            self._main_layout.addWidget(card)
        remaining = len(events) - len(shown)
        if remaining > 0:
            self._add_more_button(remaining)

    def _clear(self) -> None:
        while self._main_layout.count():
            item = self._main_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _connect_card(self, card: EventCard, display_date: Optional[str]) -> None:
        card.toggle_status.connect(
            lambda event_id, day=display_date:
            self._on_toggle(event_id, day)
        )
        card.edit_requested.connect(self._on_edit)
        card.delete_requested.connect(self._on_delete)
        card.preview_requested.connect(self._on_preview)
        card.snooze_requested.connect(self._on_snooze)
        card.timer_requested.connect(self.timer_requested)
        card.date_focus_requested.connect(self.date_focus_requested)

    # ─── Вспомогательные виджеты ────────────────────────────────────────────

    def _add_section(
        self, text: str, count: int, habits: bool = False,
        payments: bool = False
    ) -> None:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(2, 8, 2, 2)
        layout.setSpacing(6)

        label = section_title(text)
        layout.addWidget(label)
        if count:
            badge = QLabel(str(count))
            badge.setObjectName("CountBadge")
            layout.addWidget(badge)
        layout.addStretch(1)
        if payments:
            pay_btn = QPushButton(tr("Оплаты"))
            pay_btn.setObjectName("Pill")
            pay_btn.setCursor(Qt.PointingHandCursor)
            pay_btn.setToolTip(tr("Открыть оплаты и подписки"))
            pay_btn.clicked.connect(self.payments_requested.emit)
            layout.addWidget(pay_btn)
        if habits:
            btn = QPushButton(tr("Привычки"))
            btn.setObjectName("Pill")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tr("Открыть привычки"))
            btn.clicked.connect(self.habits_requested.emit)
            layout.addWidget(btn)
        self._main_layout.addWidget(row)

    def _add_empty(self, icon: str, title: str, text: str) -> None:
        empty = EmptyState(icon, title, text)
        empty.setMinimumHeight(130)
        self._main_layout.addWidget(empty)

    def _add_more_button(self, remaining: int) -> None:
        btn = QPushButton(tr("Показать ещё {count}").format(count=remaining))
        btn.setObjectName("Pill")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(
            tr("Построчная отрисовка: сначала первые {count} событий").format(count=self._page_size)
        )
        btn.clicked.connect(self._show_more)
        self._main_layout.addWidget(btn)

    def _show_more(self) -> None:
        self._visible_limit += self._page_size
        # Новые карточки дописываются ниже — текущая позиция сохраняется.
        self.refresh()

    def _add_date_header(
        self,
        date_str: Optional[str],
        with_year: bool = False,
        fallback: Optional[str] = None,
    ) -> None:
        if not date_str:
            if fallback:
                label = QLabel(fallback)
                label.setObjectName("DateHeader")
                self._main_layout.addWidget(label)
            return
        try:
            d = date.fromisoformat(date_str)
        except ValueError:
            return

        today = date.today()
        if d == today:
            label_text = tr("Сегодня · {date}").format(date=f"{d.day} {month_gen(d.month)}")
            obj = "DateHeaderToday"
        elif d == today + timedelta(days=1):
            label_text = tr("Завтра · {date}").format(date=f"{d.day} {month_gen(d.month)}")
            obj = "DateHeader"
        else:
            label_text = format_weekday_date(d)
            obj = "DateHeader"

        if with_year and d.year != today.year:
            label_text += f" {d.year}"

        label = QLabel(label_text)
        label.setObjectName(obj)
        self._main_layout.addWidget(label)

    # ─── Действия с карточками ──────────────────────────────────────────────

    def _on_toggle(
        self, event_id: str, day: Optional[str] = None
    ) -> None:
        ev = self.storage.get(event_id)
        if ev:
            if ev.payment:
                target = date.today().isoformat()
            else:
                target = day or self._event_date(ev)
                if not target:
                    target = date.today().isoformat()
            self.storage.set_done_on(ev, target, not ev.done_on(target))
            self.refresh()
            self.event_changed.emit()

    def _on_preview(self, event_id: str) -> None:
        event = self.storage.get(event_id)
        if not event:
            return
        from .event_preview import EventPreviewDialog

        dialog = EventPreviewDialog(event, self.theme, self)
        dialog.exec()
        if dialog.action == "edit":
            self._on_edit(event_id)
        elif dialog.action == "delete":
            self._on_delete(event_id)

    def _on_edit(self, event_id: str) -> None:
        ev = self.storage.get(event_id)
        if not ev:
            return
        if ev.delivery_plan_id:
            self.delivery_plan_edit_requested.emit(ev.delivery_plan_id)
            return
        from .event_dialog import EventDialog

        dlg = EventDialog(event=ev, parent=self)
        if dlg.exec() and dlg.result_event:
            updated = dlg.result_event
            allowed, _note = confirm_conflicts(
                self, self.storage, updated, self.settings
            )
            if not allowed:
                return
            self.storage.update(updated)
            self.refresh()
            self.event_changed.emit()

    def _on_delete(self, event_id: str) -> None:
        from .widgets import confirm_delete

        ev = self.storage.get(event_id)
        if not ev:
            return
        if ev.delivery_plan_id:
            QMessageBox.information(
                self,
                tr("План доставки"),
                tr("Это событие создано планом доставки. Изменить или удалить "
                "его можно в разделе «Доставка»."),
            )
            self.delivery_requested.emit()
            return
        if confirm_delete(self, ev.title):
            self.storage.delete(event_id)
            self.refresh()
            self.event_changed.emit()

    def _on_snooze(self, event_id: str, minutes: int) -> None:
        ev = self.storage.get(event_id)
        if ev and ev.shift(minutes):
            self.storage.update(ev)
            self.refresh()
            self.event_changed.emit()

    # ─── Быстрое добавление ─────────────────────────────────────────────────

    def _quick_add_undated(self) -> None:
        text = self._quick_input.text().strip()
        if not text:
            return
        from .parser import parse_input

        res = parse_input(text)
        ev = Event(
            title=res.title or text,
            # В блоке «Планы без даты» обычный текст остаётся без даты.
            date=res.date,
            time=res.time,
            recurrence=res.recurrence,
            duration_minutes=res.duration_minutes or 0,
            location=res.location or "",
            tags=list(res.tags),
        )
        allowed, _note = confirm_conflicts(self, self.storage, ev, self.settings)
        if not allowed:
            return
        self.storage.add(ev)
        self._quick_input.clear()
        self.refresh()
        self.event_changed.emit()

    def _open_full_dialog(self) -> None:
        from .event_dialog import EventDialog

        dlg = EventDialog(default_date=None, parent=self)
        if dlg.exec() and dlg.result_event:
            event = dlg.result_event
            allowed, _note = confirm_conflicts(
                self, self.storage, event, self.settings
            )
            if not allowed:
                return
            self.storage.add(event)
            self.refresh()
            self.event_changed.emit()

    # ─── Планировщик дня ────────────────────────────────────────────────────

    def _plan_day(self) -> None:
        from .day_planner import apply_plan, plan_day, preview_text

        settings = self.settings
        def value(key, default):
            return settings.get(key, default) if settings is not None else default

        result = plan_day(
            self.storage,
            date.today().isoformat(),
            day_start=value("planner_day_start", "09:00"),
            day_end=value("planner_day_end", "21:00"),
            slot_minutes=int(value("planner_slot_minutes", 30)),
            buffer_minutes=int(value("planner_buffer_minutes", 10)),
            peak=value("planner_peak", "any"),
        )
        if not result.slots:
            QMessageBox.information(
                self,
                tr("Планировщик дня"),
                tr("Нет задач без даты, которые можно разложить.")
                + (
                    tr("\nНе поместились: ")
                    + ", ".join(event.title for event in result.skipped[:6])
                    if result.skipped else ""
                ),
            )
            return

        box = QMessageBox(self)
        box.setWindowTitle(tr("Планировщик дня"))
        box.setIcon(QMessageBox.Question)
        box.setText(
            tr("Разложить {count} задач на сегодня по часам?").format(count=result.total)
        )
        box.setInformativeText(preview_text(result))
        plan_btn = box.addButton(tr("Разложить"), QMessageBox.AcceptRole)
        box.addButton(tr("Отмена"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not plan_btn:
            return
        changed = apply_plan(
            result.slots, self.storage, date.today().isoformat()
        )
        self.refresh()
        self.event_changed.emit()
        QMessageBox.information(
            self, tr("Планировщик дня"),
            tr("Разложено задач: {count}.").format(count=changed)
        )
