"""
calendar_widget.py — компактный трёхмесячный календарь.

Три месяца идут вертикально, но делят одну шапку дней недели. Дни рисуются
вручную, поэтому сетка тянется по ширине панели, а не живёт в фиксированных
32-пиксельных ячейках.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import List, Optional, Set, Tuple

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .holidays import is_holiday
from .theme import enable_dark_titlebar, get_palette
from .widgets import IconButton, SegmentedControl
from .i18n import month_name, tr, weekday_short_list

calendar.setfirstweekday(0)  # Понедельник — первый день недели

MONTH_NAMES_RU = {
    1: "Январь", 2: "Февраль", 3: "Март",
    4: "Апрель", 5: "Май", 6: "Июнь",
    7: "Июль", 8: "Август", 9: "Сентябрь",
    10: "Октябрь", 11: "Ноябрь", 12: "Декабрь",
}
MONTH_GEN_RU = {
    1: "января", 2: "февраля", 3: "марта", 4: "апреля",
    5: "мая", 6: "июня", 7: "июля", 8: "августа",
    9: "сентября", 10: "октября", 11: "ноября", 12: "декабря",
}
WEEKDAY_SHORT = ["ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ", "ВС"]
WEEKDAY_FULL_RU = ["Понедельник", "Вторник", "Среда", "Четверг",
                   "Пятница", "Суббота", "Воскресенье"]

CELL_HEIGHT = 23
CELL_HEIGHT_COMPACT = 20
HEADER_HEIGHT = 20
HEADER_HEIGHT_COMPACT = 17
COL_GAP = 2
CELL_RADIUS = 7.0
CELL_INNER = 22.0


class MonthGrid(QWidget):
    """Один месяц: заголовок и сетка дней, отрисованная QPainter'ом."""

    day_clicked = Signal(str)
    header_clicked = Signal(int, int)

    def __init__(
        self,
        year: int,
        month: int,
        selected_date: Optional[str] = None,
        event_dates: Optional[Set[str]] = None,
        theme: str = "dark",
        country: str = "BY",
        compact: bool = False,
        show_events: bool = True,
        show_year: bool = True,
        holiday_dates: Optional[Set[str]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.year = year
        self.month = month
        self.selected_date = selected_date
        self.event_dates: Set[str] = set(event_dates or ())
        self.theme = theme
        self.country = country
        self._holiday_dates: Optional[Set[str]] = (
            set(holiday_dates) if holiday_dates is not None else None
        )
        self.compact = compact
        self.show_events = show_events
        self.show_year = show_year
        self._cell_h = CELL_HEIGHT_COMPACT if compact else CELL_HEIGHT
        self._header_h = HEADER_HEIGHT_COMPACT if compact else HEADER_HEIGHT
        self._hover: Optional[str] = None

        self._rows = self._build_rows()
        self._month_event_count = sum(
            1 for d in self.event_dates
            if d.startswith(f"{year:04d}-{month:02d}-")
        )

        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(self._natural_height())

    # ─── Геометрия ──────────────────────────────────────────────────────────

    def _natural_height(self) -> int:
        return self._header_h + len(self._rows) * self._cell_h

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(300, self._natural_height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        width = 90 if not self.show_year else 180
        return QSize(width, self._natural_height())

    def _cell_width(self) -> float:
        return max(1.0, (self.width() - (6 * COL_GAP)) / 7.0)

    def _cell_rect(self, row: int, col: int) -> QRectF:
        cw = self._cell_width()
        x = col * (cw + COL_GAP)
        y = self._header_h + row * self._cell_h
        return QRectF(x, y, cw, self._cell_h)

    def _hit_test(self, pos) -> Optional[Tuple[int, int]]:
        x, y = pos.x(), pos.y()
        if y < self._header_h:
            return None
        row = int((y - self._header_h) / self._cell_h)
        if row < 0 or row >= len(self._rows):
            return None
        cw = self._cell_width() + COL_GAP
        col = int(x / cw)
        if col < 0 or col > 6:
            return None
        return row, col

    @staticmethod
    def _selection_visible(date_str: str, in_month: bool,
                           selected_date: Optional[str]) -> bool:
        """Выделяем дату только в её собственном месяце.

        Верхняя и нижняя недели показывают соседний месяц бледным текстом.
        Иначе один и тот же день (например, 6 декабря) оказывается выделен
        и в ноябрьской, и в декабрьской сетке.
        """
        return in_month and date_str == selected_date

    def _build_rows(self) -> List[List[Tuple[str, int, bool]]]:
        cal = calendar.monthcalendar(self.year, self.month)
        prev_y, prev_m = _add_months(self.year, self.month, -1)
        next_y, next_m = _add_months(self.year, self.month, 1)
        days_in_prev = calendar.monthrange(prev_y, prev_m)[1]
        first_weekday = date(self.year, self.month, 1).weekday()
        next_day = 1
        rows: List[List[Tuple[str, int, bool]]] = []

        for row_idx, week in enumerate(cal):
            row: List[Tuple[str, int, bool]] = []
            for col_idx, day in enumerate(week):
                if day == 0:
                    if row_idx == 0:
                        d = date(prev_y, prev_m,
                                 days_in_prev - (first_weekday - 1 - col_idx))
                    else:
                        d = date(next_y, next_m, next_day)
                        next_day += 1
                    row.append((d.isoformat(), d.day, False))
                else:
                    d = date(self.year, self.month, day)
                    row.append((d.isoformat(), day, True))
            rows.append(row)
        return rows

    def set_selected(self, date_str: Optional[str]) -> None:
        self.selected_date = date_str
        self.update()

    def set_holiday_dates(self, dates: Optional[Set[str]]) -> None:
        self._holiday_dates = set(dates) if dates is not None else None
        self.update()

    def set_event_dates(self, dates: Set[str]) -> None:
        self.event_dates = set(dates)
        self._month_event_count = sum(
            1 for d in self.event_dates
            if d.startswith(f"{self.year:04d}-{self.month:02d}-")
        )
        self.update()

    def set_compact(self, compact: bool) -> None:
        if compact == self.compact:
            return
        self.compact = compact
        self._cell_h = CELL_HEIGHT_COMPACT if compact else CELL_HEIGHT
        self._header_h = HEADER_HEIGHT_COMPACT if compact else HEADER_HEIGHT
        self.setMinimumHeight(self._natural_height())
        self.update()

    def set_show_events(self, show: bool) -> None:
        if show == self.show_events:
            return
        self.show_events = show
        self.update()

    # ─── Отрисовка ──────────────────────────────────────────────────────────

    def paintEvent(self, event) -> None:  # noqa: N802
        t = get_palette(self.theme)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        # Заголовок месяца
        is_current = (date.today().year == self.year and
                      date.today().month == self.month)
        head_color = t["accent"] if is_current else t["text_muted"]
        head_font = QFont(self.font())
        head_font.setPixelSize(10)
        head_font.setWeight(QFont.DemiBold)
        head_font.setLetterSpacing(QFont.AbsoluteSpacing, 0.4)
        p.setFont(head_font)
        p.setPen(QColor(head_color))
        title = month_name(self.month)
        if self.show_year:
            title = f"{title} {self.year}"
        p.drawText(
            QRectF(0, 0, self.width() - 30, self._header_h),
            Qt.AlignLeft | Qt.AlignVCenter,
            title,
        )

        today = date.today().isoformat()
        day_font = QFont(self.font())
        day_font.setPixelSize(11 if not self.compact else 10)
        p.setFont(day_font)

        for row_idx, row in enumerate(self._rows):
            for col_idx, (d_str, day_num, in_month) in enumerate(row):
                cell = self._cell_rect(row_idx, col_idx)
                inner = QRectF(
                    cell.center().x() - CELL_INNER / 2,
                    cell.center().y() - CELL_INNER / 2,
                    CELL_INNER,
                    CELL_INNER,
                )
                is_selected = self._selection_visible(
                    d_str, in_month, self.selected_date
                )
                is_today = in_month and d_str == today
                is_hover = d_str == self._hover and in_month
                is_weekend = date.fromisoformat(d_str).weekday() in (5, 6)
                if self._holiday_dates is not None:
                    is_hday = d_str in self._holiday_dates
                else:
                    is_hday = is_holiday(d_str, self.country)

                if is_selected:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(t["accent"]))
                    p.drawRoundedRect(inner, CELL_RADIUS, CELL_RADIUS)
                    text_color = QColor(t["on_accent"])
                else:
                    if is_hover and in_month:
                        p.setPen(Qt.NoPen)
                        p.setBrush(QColor(t["surface_3"]))
                        p.drawRoundedRect(inner, CELL_RADIUS, CELL_RADIUS)
                    if is_today:
                        p.setPen(QPen(QColor(t["accent"]), 1.2))
                        p.setBrush(Qt.NoBrush)
                        p.drawRoundedRect(inner.adjusted(0.6, 0.6, -0.6, -0.6),
                                          CELL_RADIUS, CELL_RADIUS)
                        text_color = QColor(t["accent"])
                    elif not in_month:
                        text_color = QColor(t["text_faint"])
                        text_color.setAlpha(120)
                    elif is_weekend:
                        text_color = QColor(t["weekend"])
                    else:
                        text_color = QColor(t["text"])

                font = QFont(day_font)
                font.setWeight(QFont.DemiBold if (is_selected or is_today) else QFont.Normal)
                p.setFont(font)
                p.setPen(text_color)
                p.drawText(cell, Qt.AlignCenter, str(day_num))

                if in_month and not is_selected:
                    if t.get("event_dots", True) and is_hday:
                        p.setPen(Qt.NoPen)
                        p.setBrush(QColor(t["holiday"]))
                        p.drawEllipse(QPointF(cell.right() - 5.5, cell.top() + 5.0), 1.8, 1.8)
                    if (t.get("event_dots", True) and self.show_events
                            and d_str in self.event_dates):
                        p.setPen(Qt.NoPen)
                        p.setBrush(QColor(t.get("event_dot") or t["accent"]))
                        p.drawEllipse(QPointF(cell.center().x(), cell.bottom() - 4.0), 2.0, 2.0)
                elif (is_selected and t.get("event_dots", True)
                      and self.show_events and d_str in self.event_dates):
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(t["on_accent"]))
                    p.drawEllipse(QPointF(cell.center().x(), cell.bottom() - 4.0), 1.8, 1.8)

        p.end()

    # ─── Ввод ───────────────────────────────────────────────────────────────

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        hit = self._hit_test(event.position().toPoint())
        new_hover = None
        if hit:
            row, col = hit
            d_str, _day, in_month = self._rows[row][col]
            if in_month:
                new_hover = d_str
        if new_hover != self._hover:
            self._hover = new_hover
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = None
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        if event.position().y() < self._header_h:
            self.header_clicked.emit(self.year, self.month)
            return
        hit = self._hit_test(event.position().toPoint())
        if hit:
            row, col = hit
            d_str, _day, _in_month = self._rows[row][col]
            self.day_clicked.emit(d_str)


class MonthPickerDialog(QDialog):
    """Аккуратный выбор месяца вместо системного QInputDialog."""

    def __init__(self, year: int, month: int, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._year = year
        self._month = month
        self._selected: Optional[Tuple[int, int]] = None
        self.setWindowTitle(tr("Перейти к месяцу"))
        self.setModal(True)
        self.setFixedWidth(306)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(6)
        btn_prev = IconButton("chevron-left", tr("Предыдущий год"), 28, 16)
        btn_prev.clicked.connect(lambda: self._shift_year(-1))
        self._year_lbl = QLabel(str(self._year))
        self._year_lbl.setObjectName("DayTitle")
        self._year_lbl.setAlignment(Qt.AlignCenter)
        btn_next = IconButton("chevron-right", tr("Следующий год"), 28, 16)
        btn_next.clicked.connect(lambda: self._shift_year(1))
        top.addWidget(btn_prev)
        top.addWidget(self._year_lbl, 1)
        top.addWidget(btn_next)
        layout.addLayout(top)

        self._grid = QGridLayout()
        self._grid.setSpacing(6)
        layout.addLayout(self._grid)

        btn_cancel = QPushButton(tr("Отмена"))
        btn_cancel.setObjectName("Ghost")
        btn_cancel.clicked.connect(self.reject)
        footer = QHBoxLayout()
        footer.addStretch(1)
        footer.addWidget(btn_cancel)
        layout.addLayout(footer)

        self._fill_months()

    def _fill_months(self) -> None:
        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

        for index, (num, name) in enumerate(((m, month_name(m)) for m in range(1, 13))):
            btn = QPushButton(name)
            btn.setObjectName("Pill")
            btn.setCheckable(True)
            btn.setChecked(num == self._month)
            btn.setFixedHeight(34)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, m=num: self._choose(m))
            self._grid.addWidget(btn, index // 3, index % 3)

    def _shift_year(self, delta: int) -> None:
        self._year += delta
        self._year_lbl.setText(str(self._year))
        self._fill_months()

    def _choose(self, month: int) -> None:
        self._month = month
        self._selected = (self._year, self._month)
        self.accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        enable_dark_titlebar(self)

    @classmethod
    def get_month(
        cls, parent: Optional[QWidget], year: int, month: int
    ) -> Optional[Tuple[int, int]]:
        dlg = cls(year, month, parent)
        if dlg.exec() == QDialog.Accepted:
            return dlg._selected
        return None


class ThreeMonthCalendar(QWidget):
    """
    Три последовательных месяца с общей шапкой дней недели.

    _year / _month — центральный (текущий) месяц.
    """

    date_selected = Signal(str)
    month_changed = Signal(int, int)
    range_changed = Signal(str, str)
    year_mode_changed = Signal(bool)
    mode_changed = Signal(str)

    MODES = ("1m", "3m", "year")

    def __init__(
        self,
        theme: str = "dark",
        country: str = "BY",
        event_dates: Optional[Set[str]] = None,
        holiday_store=None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        today = date.today()
        self._year = today.year
        self._month = today.month
        self._selected: Optional[str] = today.isoformat()
        self._event_dates: Set[str] = set(event_dates or ())
        self.theme = theme
        self.country = country
        self._holiday_store = holiday_store
        self._compact = False
        self._mode = "3m"
        self._last_non_year_mode = "3m"
        self._grids: List[MonthGrid] = []
        self.setFocusPolicy(Qt.StrongFocus)
        self._setup_ui()

    # ─── UI ─────────────────────────────────────────────────────────────────

    def _setup_ui(self) -> None:
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(14, 8, 14, 4)
        self._layout.setSpacing(6)

        # Навигация
        nav = QHBoxLayout()
        nav.setContentsMargins(0, 0, 0, 0)
        nav.setSpacing(4)

        self._btn_prev = IconButton("chevron-left", tr("Предыдущий месяц"), 28, 16)
        self._btn_prev.clicked.connect(self._go_prev)

        self._title_btn = QPushButton()
        self._title_btn.setObjectName("CalNavTitle")
        self._title_btn.setCursor(Qt.PointingHandCursor)
        self._title_btn.setFlat(True)
        self._title_btn.setToolTip(tr("Перейти к месяцу и году"))
        self._title_btn.clicked.connect(lambda: self._jump_to_month())

        self._btn_next = IconButton("chevron-right", tr("Следующий месяц"), 28, 16)
        self._btn_next.clicked.connect(self._go_next)

        self._btn_today = QPushButton(tr("Сегодня"))
        self._btn_today.setObjectName("Pill")
        self._btn_today.setCursor(Qt.PointingHandCursor)
        self._btn_today.setFixedHeight(28)
        self._btn_today.clicked.connect(self._go_today)

        self._mode_switch = SegmentedControl([tr("1м"), tr("3м"), tr("Год")], small=True)
        self._mode_switch.setFixedWidth(132)
        self._mode_switch.setToolTip(tr("Один месяц, три месяца или весь год"))
        self._mode_switch.setCurrentIndex(1)
        self._mode_switch.currentChanged.connect(self._on_mode_switch)

        nav.addWidget(self._btn_prev)
        nav.addWidget(self._title_btn)
        nav.addWidget(self._btn_next)
        nav.addStretch(1)
        nav.addWidget(self._mode_switch)
        nav.addWidget(self._btn_today)
        self._layout.addLayout(nav)

        # Общая шапка дней недели (для режима трёх месяцев)
        self._weekdays_widget = QWidget()
        weekdays = QHBoxLayout(self._weekdays_widget)
        weekdays.setContentsMargins(0, 2, 0, 2)
        weekdays.setSpacing(COL_GAP)
        for name in weekday_short_list():
            lbl = QLabel(name)
            lbl.setObjectName("Weekday")
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            weekdays.addWidget(lbl, 1)
        self._layout.addWidget(self._weekdays_widget)

        # Три месяца
        self._months_widget = QWidget()
        self._months_container = QVBoxLayout(self._months_widget)
        self._months_container.setContentsMargins(0, 0, 0, 0)
        self._months_container.setSpacing(4)
        self._layout.addWidget(self._months_widget)

        # Двенадцать месяцев года
        self._year_widget = QWidget()
        self._year_grid = QGridLayout(self._year_widget)
        self._year_grid.setContentsMargins(0, 0, 0, 0)
        self._year_grid.setSpacing(4)
        self._year_widget.hide()
        self._layout.addWidget(self._year_widget)
        self._layout.addStretch(1)

        self._rebuild_grids()

    # ─── Перестройка ────────────────────────────────────────────────────────

    def _rebuild_grids(self) -> None:
        self._clear_layout(self._months_container)
        self._clear_layout(self._year_grid)
        self._grids.clear()

        if self._mode == "year":
            self._build_year_grids()
        elif self._mode == "1m":
            self._build_one_month()
        else:
            self._build_three_months()

        self.refresh_holidays()
        self._update_nav_title()
        self._emit_range()

    def refresh_theme(self) -> None:
        """Перерисовать календарь после смены оттенка или цвета точек."""
        for grid in self._grids:
            grid.update()
        self._weekdays_widget.update()
        self._year_widget.update()

    def set_holiday_store(self, holiday_store) -> None:
        self._holiday_store = holiday_store
        self.refresh_holidays()

    def refresh_holidays(self) -> None:
        """Update holiday dots from the user-managed store."""
        if self._holiday_store is None:
            for grid in self._grids:
                grid.set_holiday_dates(None)
            return
        try:
            start, end = self.visible_range()
            dates = self._holiday_store.holiday_dates(start, end)
        except Exception:
            dates = set()
        for grid in self._grids:
            grid.set_holiday_dates(dates)

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _build_one_month(self) -> None:
        grid = MonthGrid(
            self._year, self._month,
            selected_date=self._selected,
            event_dates=self._event_dates,
            theme=self.theme,
            country=self.country,
            compact=self._compact,
        )
        grid.day_clicked.connect(self._on_day_clicked)
        grid.header_clicked.connect(self._on_header_clicked)
        self._months_container.addWidget(grid)
        self._grids.append(grid)

    def _build_three_months(self) -> None:
        for i in range(-1, 2):
            y, m = _add_months(self._year, self._month, i)
            grid = MonthGrid(
                y, m,
                selected_date=self._selected,
                event_dates=self._event_dates,
                theme=self.theme,
                country=self.country,
                compact=self._compact,
            )
            grid.day_clicked.connect(self._on_day_clicked)
            grid.header_clicked.connect(self._on_header_clicked)
            self._months_container.addWidget(grid)
            self._grids.append(grid)

    def _build_year_grids(self) -> None:
        """12 месяцев года: 3 колонки × 4 ряда, компактно и без событий."""
        for col in range(3):
            header = QWidget()
            header_layout = QHBoxLayout(header)
            header_layout.setContentsMargins(0, 0, 0, 0)
            header_layout.setSpacing(COL_GAP)
            for name in weekday_short_list():
                lbl = QLabel(name)
                lbl.setObjectName("WeekdayYear")
                lbl.setAlignment(Qt.AlignCenter)
                lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                header_layout.addWidget(lbl, 1)
            self._year_grid.addWidget(header, 0, col)

        for index in range(12):
            month = index + 1
            grid = MonthGrid(
                self._year, month,
                selected_date=self._selected,
                event_dates=self._event_dates,
                theme=self.theme,
                country=self.country,
                compact=True,
                show_events=False,
                show_year=False,
            )
            grid.day_clicked.connect(self._on_day_clicked)
            grid.header_clicked.connect(self._on_header_clicked)
            self._year_grid.addWidget(grid, 1 + index // 3, index % 3)
            self._grids.append(grid)

        for col in range(3):
            self._year_grid.setColumnStretch(col, 1)

    def _update_nav_title(self) -> None:
        if self._mode == "year":
            self._title_btn.setText(f"{self._year}")
            self._title_btn.setToolTip(tr("Выбрать месяц и вернуться к трём месяцам"))
        else:
            self._title_btn.setText(f"{month_name(self._month)} {self._year}")
            self._title_btn.setToolTip(tr("Перейти к месяцу и году"))

    def _on_mode_switch(self, index: int) -> None:
        self._set_mode(self.MODES[index] if 0 <= index < len(self.MODES) else "3m")

    def _set_year_mode(self, year_mode: bool) -> None:
        if year_mode:
            self._set_mode("year")
        else:
            self._set_mode(self._last_non_year_mode or "3m")

    def _set_mode(self, mode: str) -> None:
        if mode not in self.MODES:
            mode = "3m"
        if mode == self._mode:
            return
        was_year = self._mode == "year"
        if mode != "year":
            self._last_non_year_mode = mode
        self._mode = mode
        index = self.MODES.index(mode)
        self._mode_switch.setCurrentIndex(index)
        year_mode = mode == "year"
        self._weekdays_widget.setVisible(not year_mode)
        self._months_widget.setVisible(not year_mode)
        self._year_widget.setVisible(year_mode)
        self._btn_prev.setToolTip(
            tr("Предыдущий год") if year_mode else tr("Предыдущий месяц")
        )
        self._btn_next.setToolTip(
            tr("Следующий год") if year_mode else tr("Следующий месяц")
        )
        self._rebuild_grids()
        # Сигнал только при реальном входе/выходе из годового режима:
        # переключение 1м ↔ 3м не должно трогать сохранённую высоту полосы.
        if year_mode != was_year:
            self.year_mode_changed.emit(year_mode)
        self.mode_changed.emit(mode)

    def set_mode(self, mode: str) -> None:
        self._set_mode(mode)

    @property
    def mode(self) -> str:
        return self._mode

    def month_fit_height(self, count: int = 1) -> int:
        """Высота календаря, при которой целиком видны первые count месяцев.

        Верхняя часть (навигация и шапка недели) берётся из реальной
        геометрии, поэтому нижняя граница месяца совпадает с границей
        области, а не обрезается на несколько пикселей.
        """
        if self._mode == "year":
            return self.sizeHint().height()
        grids = list(self._grids)
        if not grids:
            return max(140, self._weekdays_widget.sizeHint().height() + 60)
        if self._mode == "1m":
            count = 1
        else:
            count = max(1, min(3, int(count)))
        margins = self._layout.contentsMargins()
        top = self._months_widget.geometry().top()
        if top <= 0:
            # Виджет ещё не показан: считаем верхнюю часть по sizeHint.
            top = margins.top()
            top += max(28, self._btn_today.sizeHint().height())
            top += self._layout.spacing()
            top += self._weekdays_widget.sizeHint().height()
            top += self._layout.spacing()
        height = top
        spacing = self._months_container.spacing()
        for index, grid in enumerate(grids[:count]):
            if index:
                height += spacing
            height += grid.sizeHint().height()
        height += margins.bottom()
        return max(140, height)

    def natural_height(self) -> int:
        """Высота, при которой текущий месяц/три месяца видны целиком."""
        if self._mode == "year":
            return self.sizeHint().height()
        return self.month_fit_height(3 if self._mode == "3m" else 1)

    @property
    def year_mode(self) -> bool:
        return self._mode == "year"

    def _emit_range(self) -> None:
        if self._mode == "year":
            start = date(self._year, 1, 1)
            end = date(self._year, 12, 31)
            self.range_changed.emit(start.isoformat(), end.isoformat())
            return
        if self._mode == "1m":
            start = date(self._year, self._month, 1)
            last_day = calendar.monthrange(self._year, self._month)[1]
            end = date(self._year, self._month, last_day)
            self.range_changed.emit(start.isoformat(), end.isoformat())
            return
        start_y, start_m = _add_months(self._year, self._month, -1)
        end_y, end_m = _add_months(self._year, self._month, 1)
        start = date(start_y, start_m, 1) - timedelta(days=7)
        last_day = calendar.monthrange(end_y, end_m)[1]
        end = date(end_y, end_m, last_day) + timedelta(days=7)
        self.range_changed.emit(start.isoformat(), end.isoformat())

    # ─── Навигация ──────────────────────────────────────────────────────────

    def _on_day_clicked(self, date_str: str) -> None:
        self.setFocus(Qt.MouseFocusReason)
        if self._mode == "year":
            try:
                d = date.fromisoformat(date_str)
            except ValueError:
                return
            self._year, self._month = d.year, d.month
            self._selected = date_str
            self._set_mode(self._last_non_year_mode or "3m")
            self.date_selected.emit(date_str)
            self.month_changed.emit(self._year, self._month)
            return
        self._selected = date_str
        for grid in self._grids:
            grid.set_selected(self._selected)
        self.date_selected.emit(date_str)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if not self._selected:
            super().keyPressEvent(event)
            return
        try:
            d = date.fromisoformat(self._selected)
        except ValueError:
            super().keyPressEvent(event)
            return

        key = event.key()
        delta = None
        if key == Qt.Key_Left:
            delta = timedelta(days=-1)
        elif key == Qt.Key_Right:
            delta = timedelta(days=1)
        elif key == Qt.Key_Up:
            delta = timedelta(days=-7)
        elif key == Qt.Key_Down:
            delta = timedelta(days=7)
        elif key == Qt.Key_PageUp:
            y, m = _add_months(d.year, d.month, -1)
            self._year, self._month = y, m
            self.focus_date(date(y, m, min(d.day, calendar.monthrange(y, m)[1])).isoformat())
            return
        elif key == Qt.Key_PageDown:
            y, m = _add_months(d.year, d.month, 1)
            self._year, self._month = y, m
            self.focus_date(date(y, m, min(d.day, calendar.monthrange(y, m)[1])).isoformat())
            return
        elif key == Qt.Key_Home:
            self._go_today()
            return

        if delta is not None:
            self.focus_date((d + delta).isoformat())
        else:
            super().keyPressEvent(event)

    def _on_header_clicked(self, year: int, month: int) -> None:
        self._jump_to_month(year, month)

    def _go_prev(self) -> None:
        if self._mode == "year":
            self._year -= 1
        else:
            self._year, self._month = _add_months(self._year, self._month, -1)
        self._rebuild_grids()
        self.month_changed.emit(self._year, self._month)

    def _go_next(self) -> None:
        if self._mode == "year":
            self._year += 1
        else:
            self._year, self._month = _add_months(self._year, self._month, 1)
        self._rebuild_grids()
        self.month_changed.emit(self._year, self._month)

    def _go_today(self) -> None:
        today = date.today()
        self._year, self._month = today.year, today.month
        self._selected = today.isoformat()
        self._rebuild_grids()
        self.date_selected.emit(self._selected)
        self.month_changed.emit(self._year, self._month)

    def _jump_to_month(self, year: Optional[int] = None, month: Optional[int] = None) -> None:
        y = year if year is not None else self._year
        m = month if month is not None else self._month
        picked = MonthPickerDialog.get_month(self, y, m)
        if picked:
            self._year, self._month = picked
            if self._mode == "year":
                self._set_mode(self._last_non_year_mode or "3m")
            else:
                self._rebuild_grids()
            self.month_changed.emit(self._year, self._month)

    # ─── Публичное API ──────────────────────────────────────────────────────

    def update_event_dates(self, event_dates: Set[str]) -> None:
        self._event_dates = set(event_dates)
        for grid in self._grids:
            grid.set_event_dates(self._event_dates)

    def set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        self._compact = compact
        for grid in self._grids:
            grid.set_compact(True if self._mode == "year" else compact)

    def set_selected(self, date_str: str) -> None:
        self._selected = date_str
        for grid in self._grids:
            grid.set_selected(date_str)

    def focus_date(self, date_str: str) -> None:
        """Выбирает дату; при необходимости перестраивает видимые месяцы."""
        try:
            d = date.fromisoformat(date_str)
        except (ValueError, TypeError):
            return
        if self._mode == "year":
            self._year, self._month = d.year, d.month
            self._selected = date_str
            self._set_mode(self._last_non_year_mode or "3m")
            self.date_selected.emit(date_str)
            self.month_changed.emit(self._year, self._month)
            return
        start, end = self.visible_range()
        if not (start <= date_str <= end):
            self._year, self._month = d.year, d.month
            self._selected = date_str
            self._rebuild_grids()
        else:
            self.set_selected(date_str)
        self.date_selected.emit(date_str)
        self.month_changed.emit(self._year, self._month)

    @property
    def selected_date(self) -> Optional[str]:
        return self._selected

    @property
    def center_month(self) -> Tuple[int, int]:
        return self._year, self._month

    def visible_range(self) -> Tuple[str, str]:
        if self._mode == "year":
            return (
                date(self._year, 1, 1).isoformat(),
                date(self._year, 12, 31).isoformat(),
            )
        if self._mode == "1m":
            last_day = calendar.monthrange(self._year, self._month)[1]
            return (
                date(self._year, self._month, 1).isoformat(),
                date(self._year, self._month, last_day).isoformat(),
            )
        start_y, start_m = _add_months(self._year, self._month, -1)
        end_y, end_m = _add_months(self._year, self._month, 1)
        start = date(start_y, start_m, 1) - timedelta(days=7)
        last_day = calendar.monthrange(end_y, end_m)[1]
        end = date(end_y, end_m, last_day) + timedelta(days=7)
        return start.isoformat(), end.isoformat()


def _add_months(year: int, month: int, delta: int) -> Tuple[int, int]:
    month += delta
    while month > 12:
        month -= 12
        year += 1
    while month < 1:
        month += 12
        year -= 1
    return year, month
