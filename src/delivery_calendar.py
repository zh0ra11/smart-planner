"""
delivery_calendar.py — календарь плана доставки с тремя типами отметок.

Типы:
* доставка — точка в правом нижнем углу дня;
* оплата — тонкое кольцо вокруг числа;
* использование — заливка всего дня акцентом.

Виджет рисуется вручную (как и основной календарь), поэтому одинаково
масштабируется в редакторе и в окне просмотра.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional, Set

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from .delivery import KIND_DELIVERY, KIND_PAYMENT, KIND_USAGE
from .theme import get_palette
from .i18n import weekday_short_list

WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def _color(value: str, alpha: Optional[float] = None) -> QColor:
    color = QColor(value)
    if not color.isValid():
        color = QColor("#4FD1C5")
    if alpha is not None:
        color.setAlphaF(alpha)
    return color


class DeliveryMonthGrid(QWidget):
    """Один месяц плана доставки."""

    day_clicked = Signal(str)
    day_right_clicked = Signal(str)

    HEADER = 22
    ROW_HEIGHT = 36
    GAP = 2
    MARGIN = 4

    def __init__(
        self,
        year: int,
        month: int,
        theme: str = "dark",
        marks: Optional[dict] = None,
        done: Optional[Set[tuple]] = None,
        interactive: bool = True,
        compact: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.year = year
        self.month = month
        self.theme = theme
        self.compact = compact
        self.row_height = 28 if compact else self.ROW_HEIGHT
        self.header_height = 18 if compact else self.HEADER
        self.marks = {key: set(value) for key, value in (marks or {}).items()}
        self.done = set(done or ())
        self.interactive = interactive
        self._hover: Optional[date] = None
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    # ─── API ─────────────────────────────────────────────────────────────────

    def set_month(self, year: int, month: int) -> None:
        self.year = year
        self.month = month
        self.updateGeometry()
        self.update()

    def set_data(self, marks: dict, done: Optional[Set[tuple]] = None) -> None:
        self.marks = {key: set(value) for key, value in (marks or {}).items()}
        self.done = set(done or ())
        self.update()

    def _cells(self):
        first = date(self.year, self.month, 1)
        start = first - timedelta(days=first.weekday())
        return [start + timedelta(days=index) for index in range(42)]

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(280, self.header_height + 6 * self.row_height + 8)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(220, self.header_height + 6 * self.row_height + 8)

    # ─── Геометрия ───────────────────────────────────────────────────────────

    def _cell_rect(self, row: int, column: int) -> QRectF:
        width = (self.width() - 2 * self.MARGIN - 6 * self.GAP) / 7.0
        x = self.MARGIN + column * (width + self.GAP)
        y = self.header_height + self.MARGIN + row * self.row_height
        return QRectF(x, y, width, self.row_height - self.GAP)

    def _date_at(self, pos) -> Optional[date]:
        if pos.y() < self.header_height + self.MARGIN:
            return None
        row = int(
            (pos.y() - self.header_height - self.MARGIN) / self.row_height
        )
        if not 0 <= row < 6:
            return None
        width = (self.width() - 2 * self.MARGIN - 6 * self.GAP) / 7.0
        column = int((pos.x() - self.MARGIN) / (width + self.GAP))
        if not 0 <= column < 7:
            return None
        rect = self._cell_rect(row, column)
        if not rect.contains(pos):
            return None
        return self._cells()[row * 7 + column]

    # ─── Отрисовка ───────────────────────────────────────────────────────────

    def paintEvent(self, event) -> None:  # noqa: N802
        _ = event
        palette = get_palette(self.theme)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        width = (self.width() - 2 * self.MARGIN - 6 * self.GAP) / 7.0
        header_font = QFont(self.font())
        header_font.setPointSizeF(max(7.0, header_font.pointSizeF() - 2))
        header_font.setBold(True)
        painter.setFont(header_font)
        painter.setPen(_color(palette["text_faint"]))
        for column, label in enumerate(weekday_short_list()):
            rect = QRectF(
                self.MARGIN + column * (width + self.GAP),
                2,
                width,
                self.header_height - 4,
            )
            painter.drawText(rect, Qt.AlignCenter, label)

        day_font = QFont(self.font())
        day_font.setPointSizeF(max(8.0, day_font.pointSizeF() - 1))
        today = date.today()
        cells = self._cells()

        for index, day in enumerate(cells):
            row, column = divmod(index, 7)
            rect = self._cell_rect(row, column)
            in_month = day.month == self.month and day.year == self.year
            date_str = day.isoformat()
            kinds = self.marks.get(date_str, set()) if in_month else set()

            if in_month and day == self._hover and self.interactive:
                painter.setPen(Qt.NoPen)
                painter.setBrush(_color(palette["surface_3"]))
                painter.drawRoundedRect(rect, 7, 7)

            if in_month and KIND_USAGE in kinds:
                painter.setPen(QPen(_color(palette["accent"], 0.55), 1.0))
                painter.setBrush(_color(palette["accent"], 0.24))
                painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)

            if in_month and day == today:
                painter.setPen(QPen(_color(palette["accent"]), 1.2))
                painter.setBrush(Qt.NoBrush)
                painter.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8), 6, 6)

            if in_month:
                color = palette["text"]
                if day.weekday() >= 5:
                    color = palette["weekend"]
                if self.done and (date_str, KIND_DELIVERY) in self.done:
                    color = palette["text_faint"]
            else:
                color = palette["text_faint"]
            painter.setFont(day_font)
            painter.setPen(_color(color, 1.0 if in_month else 0.35))
            painter.drawText(rect, Qt.AlignCenter, str(day.day))

            if not in_month:
                continue

            center = rect.center()
            if KIND_PAYMENT in kinds:
                radius = min(rect.width(), rect.height()) * 0.30
                painter.setPen(QPen(_color(palette["warning"]), 1.4))
                painter.setBrush(Qt.NoBrush)
                painter.drawEllipse(center, radius, radius)

            if KIND_DELIVERY in kinds:
                dot = QRectF(
                    rect.right() - 8.0,
                    rect.bottom() - 8.0,
                    5.0,
                    5.0,
                )
                painter.setPen(Qt.NoPen)
                painter.setBrush(_color(palette["accent"]))
                painter.drawEllipse(dot)

            if self.done and (
                (date_str, KIND_DELIVERY) in self.done
                or (date_str, KIND_PAYMENT) in self.done
            ):
                painter.setPen(QPen(_color(palette["success"]), 1.6))
                x = rect.left() + 6.0
                y = rect.bottom() - 7.0
                painter.drawLine(x, y, x + 2.4, y + 2.4)
                painter.drawLine(x + 2.4, y + 2.4, x + 7.0, y - 3.0)

        painter.end()

    # ─── Мышь ────────────────────────────────────────────────────────────────

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self.interactive:
            return
        day = self._date_at(event.position())
        if day != self._hover:
            self._hover = day
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        _ = event
        if self._hover is not None:
            self._hover = None
            self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self.interactive:
            return
        day = self._date_at(event.position())
        if day is None or day.month != self.month:
            return
        if event.button() == Qt.RightButton:
            self.day_right_clicked.emit(day.isoformat())
        elif event.button() == Qt.LeftButton:
            self.day_clicked.emit(day.isoformat())

