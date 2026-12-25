"""
events_widget.py — карточка события и панель выбранного дня.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .conflicts import confirm_conflicts
from .holidays import holiday_name
from .icons import make_icon, make_pixmap
from .models import Event
from .parser import describe_recurrence, format_duration
from .theme import get_palette
from .widgets import (
    ElidedLabel,
    EmptyState,
    IconButton,
    ScrollPreserver,
    StatusButton,
    hline,
)
from .i18n import format_weekday_date, month_gen, tr

WEEKDAY_FULL_RU = ["Понедельник", "Вторник", "Среда",
                   "Четверг", "Пятница", "Суббота", "Воскресенье"]
MONTH_GEN_RU = {
    1: "января", 2: "февраля", 3: "марта", 4: "апреля",
    5: "мая", 6: "июня", 7: "июля", 8: "августа",
    9: "сентября", 10: "октября", 11: "ноября", 12: "декабря",
}

# Быстрые интервалы переноса события
RESCHEDULE_INTERVALS = [
    ("+ 30 минут", 30),
    ("+ 2 часа", 120),
    ("+ 6 часов", 360),
    ("+ 1 день", 1440),
]


class _SunStrip(QFrame):
    """Полоса «Восход · Закат · Время»: тянется мышью по вертикали."""

    dragged = Signal(int)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._last_y: Optional[int] = None
        self.drag_enabled = True
        self.setCursor(Qt.SizeVerCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.LeftButton and self.drag_enabled:
            self._last_y = int(event.globalPosition().y())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._last_y is not None and self.drag_enabled:
            current = int(event.globalPosition().y())
            delta = current - self._last_y
            self._last_y = current
            if delta:
                self.dragged.emit(delta)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._last_y = None
        super().mouseReleaseEvent(event)


class EventCard(QFrame):
    """Компактная карточка события с меню действий."""

    toggle_status = Signal(str)
    edit_requested = Signal(str)
    delete_requested = Signal(str)
    preview_requested = Signal(str)
    snooze_requested = Signal(str, int)
    timer_requested = Signal(str)
    date_focus_requested = Signal(str)

    def __init__(
        self,
        event: Event,
        theme: str = "dark",
        show_date: bool = False,
        display_date: Optional[str] = None,
        done_date: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        # Не называем атрибут `event`: QWidget.event() должен остаться методом.
        self.event_data = event
        self.theme = theme
        self._display_date = display_date
        # Дата отметки может отличаться от отображаемой: в «Важном» год
        # рождения остаётся в подписи, а отметка ставится на текущий год.
        done_day = done_date if done_date is not None else display_date
        done = (
            event.done_on(done_day)
            if done_day else event.is_done
        )
        self._done = done
        self._done_date = done_date
        t = get_palette(theme)

        self.setObjectName("EventCardDone" if done else "EventCard")
        self.setAttribute(Qt.WA_Hover, True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        root = QHBoxLayout(self)
        root.setContentsMargins(10, 8, 6, 8)
        root.setSpacing(9)

        self._status = StatusButton(done)
        self._status.clicked.connect(lambda: self.toggle_status.emit(event.id))
        root.addWidget(self._status, 0, Qt.AlignTop)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(6)

        title = ElidedLabel(event.title)
        title.setObjectName("EventTitleDone" if done else "EventTitle")
        title.setToolTip(event.title)
        title_row.addWidget(title, 1)

        if event.time:
            time_lbl = QLabel(event.time_span)
            time_lbl.setObjectName("EventMetaAccent")
            title_row.addWidget(time_lbl, 0, Qt.AlignVCenter)
        elif event.duration_minutes:
            time_lbl = QLabel(format_duration(event.duration_minutes))
            time_lbl.setObjectName("EventMetaAccent")
            title_row.addWidget(time_lbl, 0, Qt.AlignVCenter)

        body.addLayout(title_row)

        meta_bits = []
        if event.recurrence:
            meta_bits.append(("repeat", describe_recurrence(event.recurrence)))
        if event.payment:
            meta_bits.append(("card", event.cost_label or tr("Оплата")))
        if event.location:
            meta_bits.append(("pin", event.location))
        if show_date:
            iso = display_date or event.date
            if iso:
                try:
                    d = date.fromisoformat(iso)
                    label = f"{d.day} {month_gen(d.month)}"
                    if d.year != date.today().year:
                        label += f" {d.year}"
                    meta_bits.append(("calendar", label))
                except ValueError:
                    pass

        if meta_bits:
            meta_row = QHBoxLayout()
            meta_row.setContentsMargins(0, 0, 0, 0)
            meta_row.setSpacing(10)
            for icon_name, text in meta_bits:
                cell = QHBoxLayout()
                cell.setContentsMargins(0, 0, 0, 0)
                cell.setSpacing(3)
                icon_lbl = QLabel()
                icon_lbl.setPixmap(make_pixmap(icon_name, t["text_faint"], 11, 2.0))
                icon_lbl.setFixedSize(11, 11)
                cell.addWidget(icon_lbl)
                lbl = QLabel(text)
                lbl.setObjectName("EventMeta")
                cell.addWidget(lbl)
                meta_row.addLayout(cell)
            meta_row.addStretch(1)
            body.addLayout(meta_row)

        if event.tags:
            tags_row = QHBoxLayout()
            tags_row.setContentsMargins(0, 1, 0, 0)
            tags_row.setSpacing(4)
            for tag in event.tags[:3]:
                shown_tag = tr("доставка") if tag == "доставка" else tag
                chip = QLabel(f"#{shown_tag}")
                chip.setObjectName("TagChip")
                chip.setToolTip(f"#{shown_tag}")
                tags_row.addWidget(chip)
            if len(event.tags) > 3:
                more = QLabel(f"+{len(event.tags) - 3}")
                more.setObjectName("TagChip")
                tags_row.addWidget(more)
            tags_row.addStretch(1)
            body.addLayout(tags_row)

        if event.description:
            desc = ElidedLabel(" ".join(event.description.split()))
            desc.setObjectName("EventDesc")
            desc.setToolTip(event.description)
            body.addWidget(desc)

        root.addLayout(body, 1)

        self._menu_btn = QToolButton()
        self._menu_btn.setObjectName("IconButton")
        self._menu_btn.setIcon(make_icon("dots", t["text_faint"], 16))
        self._menu_btn.setIconSize(self._menu_btn.iconSize())
        self._menu_btn.setFixedSize(24, 24)
        self._menu_btn.setCursor(Qt.PointingHandCursor)
        self._menu_btn.setToolTip(tr("Действия"))
        self._menu_btn.clicked.connect(self._open_menu)
        root.addWidget(self._menu_btn, 0, Qt.AlignTop)

        # Минимум должен вмещать все строки: иначе QVBoxLayout в тесной
        # панели дня сжимает карточку до 48 px и текст накладывается.
        self.setMinimumHeight(max(48, self.sizeHint().height()))

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.LeftButton:
            self.preview_requested.emit(self.event_data.id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    # ─── Меню ───────────────────────────────────────────────────────────────

    def _open_menu(self) -> None:
        t = get_palette(self.theme)
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose, True)

        if not self._done and self.event_data.time:
            move_menu = menu.addMenu(tr("Перенести"))
            move_menu.setIcon(make_icon("clock", t["text_muted"], 14))
            for label, minutes in RESCHEDULE_INTERVALS:
                action = QAction(tr(label), move_menu)
                action.triggered.connect(
                    lambda checked=False, m=minutes: self.snooze_requested.emit(
                        self.event_data.id, m
                    )
                )
                move_menu.addAction(action)

        timer = QAction(tr("Таймер по событию"), menu)
        timer.setIcon(make_icon("timer", t["accent"], 14))
        timer.setToolTip(tr("Запустить обратный отсчёт на длительность события"))
        timer.triggered.connect(
            lambda: self.timer_requested.emit(self.event_data.id)
        )
        menu.addAction(timer)

        if self._display_date or self.event_data.date:
            focus = QAction(tr("Перейти к дате"), menu)
            focus.setIcon(make_icon("calendar", t["text_muted"], 14))
            focus.triggered.connect(
                lambda: self.date_focus_requested.emit(
                    self._display_date or self.event_data.date or ""
                )
            )
            menu.addAction(focus)

        edit = QAction(tr("Редактировать"), menu)
        edit.setIcon(make_icon("pencil", t["text_muted"], 14))
        edit.triggered.connect(lambda: self.edit_requested.emit(self.event_data.id))
        menu.addAction(edit)

        menu.addSeparator()

        delete = QAction(tr("Удалить"), menu)
        delete.setIcon(make_icon("trash", t["danger"], 14))
        delete.triggered.connect(lambda: self.delete_requested.emit(self.event_data.id))
        menu.addAction(delete)

        pos = self._menu_btn.mapToGlobal(QPoint(0, self._menu_btn.height() + 2))
        menu.exec(pos)


class DayEventsWidget(QWidget):
    """Заголовок выбранного дня, список событий и быстрое добавление."""

    event_added = Signal()
    event_changed = Signal()
    date_focus = Signal(str)
    timer_requested = Signal(str)
    date_focus_requested = Signal(str)
    delivery_edit_requested = Signal(str)
    delivery_requested = Signal()
    resize_requested = Signal(int)
    lock_toggled = Signal(bool)
    fit_requested = Signal()

    def __init__(
        self,
        storage,
        theme: str = "dark",
        country: str = "BY",
        settings=None,
        holiday_store=None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.storage = storage
        self.theme = theme
        self.country = country
        self.holiday_store = holiday_store
        self.settings = settings
        self._current_date: Optional[str] = date.today().isoformat()
        self._resize_locked = False

        self._setup_ui()
        self.load_date(self._current_date)

    # ─── UI ─────────────────────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        head_layout = QHBoxLayout(header)
        head_layout.setContentsMargins(14, 8, 10, 7)
        head_layout.setSpacing(8)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        self._header = QLabel(tr("Выберите день"))
        self._header.setObjectName("DayTitle")
        self._header.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        text_col.addWidget(self._header)

        self._holiday_lbl = QLabel()
        self._holiday_lbl.setObjectName("HolidayLabel")
        self._holiday_lbl.hide()
        text_col.addWidget(self._holiday_lbl)

        head_layout.addLayout(text_col, 1)

        self._count_lbl = QLabel()
        self._count_lbl.setObjectName("CountBadge")
        self._count_lbl.hide()
        head_layout.addWidget(self._count_lbl, 0, Qt.AlignVCenter)

        self._btn_new = IconButton("plus", tr("Новое событие"), 30, 16)
        self._btn_new.clicked.connect(self._open_full_dialog)
        head_layout.addWidget(self._btn_new, 0, Qt.AlignVCenter)

        layout.addWidget(header)
        layout.addWidget(hline())

        self._sun_frame = _SunStrip()
        self._sun_frame.setObjectName("SunStrip")
        sun_layout = QHBoxLayout(self._sun_frame)
        sun_layout.setContentsMargins(14, 6, 8, 6)
        sun_layout.setSpacing(7)
        self._sun_icon = QLabel()
        self._sun_icon.setFixedSize(13, 13)
        self._sun_icon.setPixmap(
            make_pixmap("sun", get_palette(self.theme)["weekend"], 13, 2.0)
        )
        self._sun_label = QLabel()
        self._sun_label.setObjectName("SunText")
        sun_layout.addWidget(self._sun_icon)
        sun_layout.addWidget(self._sun_label, 1)

        self._pin_btn = IconButton(
            "pin", tr("Зафиксировать размер календаря"), 24, 13, checkable=True
        )
        self._pin_btn.toggled.connect(self._on_pin_toggled)
        sun_layout.addWidget(self._pin_btn, 0, Qt.AlignVCenter)

        self._fit_btn = QToolButton()
        self._fit_btn.setObjectName("IconButton")
        self._fit_btn.setText(tr("А"))
        self._fit_btn.setToolTip(
            tr("Подогнать календарь по границам месяцев: 1м — по нижней, "
            "3м — 1 → 2 → 3 месяца")
        )
        self._fit_btn.setFixedSize(24, 24)
        self._fit_btn.setCursor(Qt.PointingHandCursor)
        fit_font = self._fit_btn.font()
        fit_font.setPixelSize(11)
        fit_font.setBold(True)
        self._fit_btn.setFont(fit_font)
        self._fit_btn.clicked.connect(self.fit_requested.emit)
        sun_layout.addWidget(self._fit_btn, 0, Qt.AlignVCenter)

        self._sun_frame.dragged.connect(self._on_resize_dragged)
        self._sun_frame.hide()
        layout.addWidget(self._sun_frame)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._container = QWidget()
        self._events_layout = QVBoxLayout(self._container)
        self._events_layout.setContentsMargins(12, 8, 12, 8)
        self._events_layout.setSpacing(6)
        self._events_layout.addStretch(1)

        scroll.setWidget(self._container)
        layout.addWidget(scroll, 1)
        self._scroll_preserver = ScrollPreserver(scroll)

        # Быстрое добавление
        quick = QFrame()
        quick.setObjectName("QuickAddBar")
        quick_layout = QVBoxLayout(quick)
        quick_layout.setContentsMargins(12, 8, 12, 8)
        quick_layout.setSpacing(3)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)

        self._quick_input = QLineEdit()
        self._quick_input.setObjectName("QuickInput")
        self._quick_input.setPlaceholderText(tr("Встреча завтра в 14:00…"))
        self._quick_input.returnPressed.connect(self._quick_add)
        self._quick_input.textChanged.connect(self._update_quick_hint)

        btn_add = QPushButton()
        btn_add.setObjectName("Primary")
        btn_add.setFixedSize(34, 34)
        btn_add.setIcon(make_icon("plus", get_palette(self.theme)["on_accent"], 16))
        btn_add.setCursor(Qt.PointingHandCursor)
        btn_add.setToolTip(tr("Добавить (Enter)"))
        btn_add.clicked.connect(self._quick_add)

        btn_full = IconButton("pencil", tr("Открыть полную форму"), 34, 16)
        btn_full.clicked.connect(self._open_full_dialog)

        quick_row.addWidget(self._quick_input, 1)
        quick_row.addWidget(btn_add)
        quick_row.addWidget(btn_full)
        quick_layout.addLayout(quick_row)

        hint_row = QHBoxLayout()
        hint_row.setSpacing(6)
        self._quick_hint = QLabel()
        self._quick_hint.setObjectName("QuickHint")
        self._quick_hint.hide()
        self._quick_edit_btn = QPushButton(tr("Исправить"))
        self._quick_edit_btn.setObjectName("Pill")
        self._quick_edit_btn.setFixedHeight(22)
        self._quick_edit_btn.setCursor(Qt.PointingHandCursor)
        self._quick_edit_btn.setToolTip(tr("Открыть полную форму с разобранными полями"))
        self._quick_edit_btn.clicked.connect(self._edit_parsed)
        self._quick_edit_btn.hide()
        hint_row.addWidget(self._quick_hint)
        hint_row.addWidget(self._quick_edit_btn)
        hint_row.addStretch(1)
        quick_layout.addLayout(hint_row)
        layout.addWidget(quick)

    # ─── Публичные методы ───────────────────────────────────────────────────

    def load_date(self, date_str: Optional[str]) -> None:
        changed = date_str != getattr(self, "_current_date", None)
        self._current_date = date_str
        self._refresh(reset_scroll=changed)

    def refresh(self) -> None:
        self._refresh()

    def set_holiday_store(self, holiday_store) -> None:
        self.holiday_store = holiday_store
        self._refresh()

    # ─── Внутренние методы ──────────────────────────────────────────────────

    def _clear(self) -> None:
        while self._events_layout.count():
            item = self._events_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _refresh(self, reset_scroll: bool = False) -> None:
        self._scroll_preserver.capture()
        try:
            self._render_day()
        finally:
            self._scroll_preserver.restore(reset=reset_scroll)

    def _render_day(self) -> None:
        self._clear()

        if not self._current_date:
            self._header.setText(tr("Выберите день"))
            self._holiday_lbl.hide()
            self._count_lbl.hide()
            self._sun_frame.hide()
            self._events_layout.addStretch(1)
            self._events_layout.addWidget(
                EmptyState("calendar", tr("День не выбран"), tr("Нажмите на дату в календаре"))
            )
            self._events_layout.addStretch(1)
            return

        d = date.fromisoformat(self._current_date)
        today = date.today()
        prefix = ""
        if d == today:
            prefix = tr("Сегодня · ")
        elif d == today + timedelta(days=1):
            prefix = tr("Завтра · ")
        self._header.setText(f"{prefix}{format_weekday_date(d)}")

        if self.holiday_store is not None:
            hname = self.holiday_store.holiday_label(self._current_date)
        else:
            hname = holiday_name(self._current_date, self.country)
        if hname:
            self._holiday_lbl.setText(hname)
            self._holiday_lbl.show()
        else:
            self._holiday_lbl.hide()

        self._update_sun(d)

        events = self.storage.for_date(self._current_date)
        if events:
            active = sum(
                1 for e in events if not e.done_on(self._current_date)
            )
            self._count_lbl.setText(f"{active}/{len(events)}")
            self._count_lbl.setToolTip(tr("Активных / всего событий"))
            self._count_lbl.show()
        else:
            self._count_lbl.hide()

        if not events:
            self._events_layout.addStretch(1)
            self._events_layout.addWidget(
                EmptyState(
                    "calendar",
                    tr("На этот день пусто"),
                    tr("Добавьте событие в строке ниже или нажмите +"),
                )
            )
        else:
            for ev in events:
                card = EventCard(
                    ev, self.theme, display_date=self._current_date
                )
                card.toggle_status.connect(
                    lambda event_id, day=self._current_date:
                    self._on_toggle(event_id, day)
                )
                card.edit_requested.connect(self._on_edit)
                card.delete_requested.connect(self._on_delete)
                card.snooze_requested.connect(self._on_snooze)
                card.timer_requested.connect(self.timer_requested)
                card.date_focus_requested.connect(self.date_focus_requested)
                self._events_layout.addWidget(card)

        self._events_layout.addStretch(1)

    def _update_sun(self, day: date) -> None:
        if self.settings is not None:
            enabled = bool(self.settings.get("sun_enabled", True))
            lat = float(self.settings.get("sun_lat", 53.9006))
            lon = float(self.settings.get("sun_lon", 27.5590))
            tz_id = self.settings.get("sun_tz", "Europe/Minsk")
        else:
            enabled = True
            lat, lon, tz_id = 53.9006, 27.5590, "Europe/Minsk"
        if not enabled:
            self._sun_frame.hide()
            return
        from .astro import sun_summary

        text = sun_summary(day, lat, lon, tz_id)
        if text:
            self._sun_label.setText(text)
            self._sun_frame.show()
        else:
            self._sun_frame.hide()

    def _on_resize_dragged(self, delta: int) -> None:
        if not self._resize_locked:
            self.resize_requested.emit(delta)

    def _on_pin_toggled(self, checked: bool) -> None:
        self.set_resize_locked(checked)
        self.lock_toggled.emit(checked)

    def set_resize_locked(self, locked: bool) -> None:
        self._resize_locked = bool(locked)
        self._sun_frame.drag_enabled = not locked
        self._pin_btn.blockSignals(True)
        self._pin_btn.setChecked(locked)
        self._pin_btn.blockSignals(False)
        self._pin_btn.setToolTip(
            tr("Разрешить изменение размера") if locked
            else tr("Зафиксировать размер календаря")
        )

    # ─── Действия ───────────────────────────────────────────────────────────

    def _update_quick_hint(self, text: str) -> None:
        text = text.strip()
        if not text:
            self._quick_hint.hide()
            self._quick_edit_btn.hide()
            return
        from .parser import describe_recurrence, format_duration, parse_input

        res = parse_input(text)
        bits = []
        if res.date:
            try:
                d = date.fromisoformat(res.date)
                today = date.today()
                if d == today:
                    bits.append(tr("сегодня"))
                elif d == today + timedelta(days=1):
                    bits.append(tr("завтра"))
                else:
                    bits.append(f"{d.day} {month_gen(d.month)}")
            except ValueError:
                pass
        if res.time:
            bits.append(res.time)
        if res.duration_minutes:
            bits.append(format_duration(res.duration_minutes))
        if res.recurrence:
            bits.append(describe_recurrence(res.recurrence).lower())
        if res.location:
            bits.append(f"@{res.location}")
        if res.tags:
            bits.append(" ".join(f"#{tag}" for tag in res.tags))
        if bits:
            self._quick_hint.setText("→ " + " · ".join(bits))
            self._quick_hint.show()
            self._quick_edit_btn.show()
        else:
            self._quick_hint.hide()
            self._quick_edit_btn.hide()

    def _quick_add(self) -> None:
        text = self._quick_input.text().strip()
        if not text:
            return
        from .parser import parse_input

        res = parse_input(text)
        ev = Event(
            title=res.title or text,
            date=res.date or self._current_date,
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
        self._quick_hint.hide()
        self._quick_edit_btn.hide()
        self._refresh()
        if ev.date and ev.date != self._current_date:
            self.date_focus.emit(ev.date)
        self.event_added.emit()

    def _open_full_dialog(self) -> None:
        from .event_dialog import EventDialog

        dlg = EventDialog(default_date=self._current_date, parent=self)
        if dlg.exec() and dlg.result_event:
            ev = dlg.result_event
            allowed, _note = confirm_conflicts(
                self, self.storage, ev, self.settings
            )
            if not allowed:
                return
            self.storage.add(ev)
            self._refresh()
            if ev.date and ev.date != self._current_date:
                self.date_focus.emit(ev.date)
            self.event_added.emit()

    def _edit_parsed(self) -> None:
        """Открывает полную форму с полями, разобранными из быстрой строки."""
        text = self._quick_input.text().strip()
        if not text:
            return
        from .event_dialog import EventDialog

        dlg = EventDialog(default_date=self._current_date, parent=self)
        dlg._smart_input.setText(text)
        dlg._parse_smart()
        if dlg.exec() and dlg.result_event:
            ev = dlg.result_event
            allowed, _note = confirm_conflicts(
                self, self.storage, ev, self.settings
            )
            if not allowed:
                return
            self.storage.add(ev)
            self._quick_input.clear()
            self._quick_hint.hide()
            self._quick_edit_btn.hide()
            self._refresh()
            if ev.date and ev.date != self._current_date:
                self.date_focus.emit(ev.date)
            self.event_added.emit()

    def _on_toggle(self, event_id: str, day: Optional[str] = None) -> None:
        ev = self.storage.get(event_id)
        if ev:
            if ev.payment:
                target = date.today().isoformat()
            else:
                target = day or self._current_date or date.today().isoformat()
            self.storage.set_done_on(
                ev, target, not ev.done_on(target)
            )
            self._refresh()
            self.event_changed.emit()

    def _on_edit(self, event_id: str) -> None:
        ev = self.storage.get(event_id)
        if not ev:
            return
        if ev.delivery_plan_id:
            self.delivery_edit_requested.emit(ev.delivery_plan_id)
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
            self._refresh()
            self.event_changed.emit()

    def _on_delete(self, event_id: str) -> None:
        from .widgets import confirm_delete

        ev = self.storage.get(event_id)
        if ev and ev.delivery_plan_id:
            from PySide6.QtWidgets import QMessageBox as _Box

            _Box.information(
                self,
                tr("План доставки"),
                tr("Это событие создано планом доставки. Изменить или удалить "
                "его можно в разделе «Доставка»."),
            )
            self.delivery_requested.emit()
            return

        if not ev:
            return
        if confirm_delete(self, ev.title):
            self.storage.delete(event_id)
            self._refresh()
            self.event_changed.emit()

    def _on_snooze(self, event_id: str, minutes: int) -> None:
        ev = self.storage.get(event_id)
        if ev and ev.shift(minutes):
            self.storage.update(ev)
            self._refresh()
            self.event_changed.emit()
