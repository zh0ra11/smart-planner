"""
widgets.py — переиспользуемые элементы интерфейса.

Здесь живут кнопки с иконками, сегментированные переключатели, кнопка
статуса, сжимающиеся подписи, пустые состояния и тост.
"""

from __future__ import annotations

from typing import Iterable, List, Optional

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import icons
from .theme import get_palette
from .i18n import tr

TEXT = "#E7EBF0"
MUTED = "#A3ACBA"
FAINT = "#6B7484"
ACCENT = "#4FD1C5"
SURFACE_3 = "#222833"


class ScrollPreserver:
    """Сохраняет вертикальную прокрутку QScrollArea при пересборке списка.

    Виджеты списков («Планы», «Важное», «Оплаты», «Привычки», «Доставка»,
    день календаря) при изменении отметки очищают контейнер и строят
    карточки заново. Если удаляется сфокусированная карточка, Qt может
    увести полосу прокрутки вниз; позиция восстанавливается сразу и ещё
    раз через очередь событий — после перестройки layout.
    """

    def __init__(self, scroll_area):
        self._scroll = scroll_area
        self._value: Optional[int] = None

    def capture(self) -> None:
        try:
            self._value = int(self._scroll.verticalScrollBar().value())
        except RuntimeError:
            self._value = None

    def restore(self, reset: bool = False) -> None:
        value = 0 if reset else self._value
        if value is None:
            return
        self._apply(value)
        QTimer.singleShot(0, lambda v=value: self._apply(v))

    def _apply(self, value: int) -> None:
        try:
            bar = self._scroll.verticalScrollBar()
            bar.setValue(max(bar.minimum(), min(value, bar.maximum())))
        except RuntimeError:
            pass


class TooltipGate(QObject):
    """Глобальный выключатель всплывающих подсказок.

    Устанавливается фильтром на ``QApplication``; при ``enabled=False``
    события ``QEvent.ToolTip`` поглощаются и подсказка не появляется.
    """

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.enabled = True

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if not self.enabled and event.type() == QEvent.ToolTip:
            return True
        return False


class MiddleClickFilter(QObject):
    """Ловит среднюю кнопку мыши на кнопке-разделе (открыть в окне)."""

    triggered = Signal()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.MiddleButton:
            self.triggered.emit()
            return True
        if event.type() == QEvent.MouseButtonDblClick and event.button() == Qt.MiddleButton:
            return True
        return False


def attach_middle_click(widget: QWidget, callback) -> MiddleClickFilter:
    """Вызывает ``callback`` по нажатию средней кнопки мыши на ``widget``."""
    handler = MiddleClickFilter(widget)
    handler.triggered.connect(callback)
    widget.installEventFilter(handler)
    return handler


# ─── Иконки ──────────────────────────────────────────────────────────────────


class IconButton(QToolButton):
    """Квадратная кнопка-иконка без текста."""

    def __init__(
        self,
        icon_name: str,
        tooltip: str = "",
        size: int = 30,
        icon_size: int = 18,
        color: Optional[str] = None,
        checkable: bool = False,
        accent_color: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        palette = get_palette()
        self._icon_name = icon_name
        self._color_override = color
        self._accent_override = accent_color
        self._color = color or palette["text_muted"]
        self._accent_color = accent_color or palette["accent"]
        self.setObjectName("IconButton")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(size, size)
        self.setIconSize(QSize(icon_size, icon_size))
        self.setToolTip(tooltip)
        self.setCheckable(checkable)
        self._refresh_icon()
        if checkable:
            self.toggled.connect(self._on_toggled)

    def _refresh_icon(self) -> None:
        color = self._accent_color if self.isChecked() else self._color
        self.setIcon(icons.make_icon(self._icon_name, color, self.iconSize().width()))

    def refresh_theme(self) -> None:
        """Перечитать цвета палитры после смены оттенка/акцента."""
        palette = get_palette()
        self._color = self._color_override or palette["text_muted"]
        self._accent_color = self._accent_override or palette["accent"]
        self._refresh_icon()
        self.update()

    def _on_toggled(self, checked: bool) -> None:
        self._refresh_icon()

    def set_icon_name(self, name: str) -> None:
        self._icon_name = name
        self._refresh_icon()


# ─── Сегментированный переключатель ─────────────────────────────────────────


class SegmentedControl(QWidget):
    """Компактный переключатель из 2–4 равных сегментов."""

    currentChanged = Signal(int)
    middleClicked = Signal(int)

    def __init__(
        self,
        items: Iterable[str],
        small: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("Segmented")
        self._small = small
        self._buttons: List[QPushButton] = []
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)

        for index, label in enumerate(items):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setObjectName("SegBtnSmall" if small else "SegBtn")
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            if small:
                btn.setFixedHeight(24)
            else:
                btn.setFixedHeight(30)
            self._group.addButton(btn, index)
            attach_middle_click(
                btn, lambda i=index: self.middleClicked.emit(i)
            )
            layout.addWidget(btn, 1)
            self._buttons.append(btn)

        self._group.idClicked.connect(self.currentChanged.emit)
        if self._buttons:
            self.setCurrentIndex(0)

    def currentIndex(self) -> int:
        return self._group.checkedId()

    def setCurrentIndex(self, index: int, emit: bool = False) -> None:
        if 0 <= index < len(self._buttons):
            self._buttons[index].setChecked(True)
            if emit:
                self.currentChanged.emit(index)

    def setToolTipFor(self, index: int, text: str) -> None:
        if 0 <= index < len(self._buttons):
            self._buttons[index].setToolTip(text)

    def setLabels(self, labels: Iterable[str]) -> None:
        labels = list(labels)
        for button, label in zip(self._buttons, labels):
            button.setText(str(label))
        self.updateGeometry()


# ─── Кнопка-статус ───────────────────────────────────────────────────────────


class StatusButton(QAbstractButton):
    """Круглая кнопка «выполнено / не выполнено» с собственной отрисовкой."""

    def __init__(self, checked: bool = False, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(20, 20)
        self.setAttribute(Qt.WA_Hover, True)
        self._hover = False
        self._refresh_tooltip()

    def _refresh_tooltip(self) -> None:
        self.setToolTip(
            tr("Вернуть в работу") if self.isChecked() else tr("Отметить выполненным")
        )

    def setChecked(self, checked: bool) -> None:  # noqa: N802 (Qt API)
        super().setChecked(checked)
        self._refresh_tooltip()
        self.update()

    def enterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        palette = get_palette()
        accent = palette["accent"]
        rect = self.rect().adjusted(2, 2, -2, -2)
        if self.isChecked():
            p.setBrush(QColor(accent))
            p.setPen(Qt.NoPen)
            p.drawEllipse(rect)
            pix = icons.make_pixmap(
                "check", palette.get("on_accent", "#06201E"), 11, 2.0
            )
            p.drawPixmap(
                rect.center().x() - pix.width() / (2 * pix.devicePixelRatio()) + 0.5,
                rect.center().y() - pix.height() / (2 * pix.devicePixelRatio()) + 0.5,
                pix,
            )
        else:
            color = QColor(accent if self._hover else palette["text_faint"])
            pen = QPen(color)
            pen.setWidthF(1.5)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(rect)

        p.end()


# ─── Сжимающаяся подпись ────────────────────────────────────────────────────


class ElidedLabel(QLabel):
    """QLabel с многоточием вместо обрезки текста."""

    def __init__(self, text: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        super().setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full_text = text
        self._update_elided()

    def text(self) -> str:  # noqa: N802
        return self._full_text

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_elided()

    def _update_elided(self) -> None:
        metrics = self.fontMetrics()
        width = max(0, self.width() - 2)
        elided = metrics.elidedText(self._full_text, Qt.ElideRight, width)
        super().setText(elided)


# ─── Заголовки и разделители ────────────────────────────────────────────────


def section_title(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setObjectName("SectionTitle")
    return label


def hline() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.HLine)
    line.setFixedHeight(1)
    line.setStyleSheet(f"background-color: {get_palette()['border']}; border: none;")
    return line


# ─── Пустое состояние ───────────────────────────────────────────────────────


class EmptyState(QWidget):
    def __init__(
        self,
        icon_name: str = "calendar",
        title: Optional[str] = None,
        text: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        if title is None:
            title = tr("Пусто")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(6)
        layout.addStretch(1)

        self._icon = QLabel()
        self._icon.setAlignment(Qt.AlignCenter)
        self._icon.setPixmap(icons.make_pixmap(icon_name, FAINT, 26, 2.0))
        layout.addWidget(self._icon)

        self._title = QLabel(title)
        self._title.setObjectName("EmptyTitle")
        self._title.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._title)

        self._text = QLabel(text)
        self._text.setObjectName("EmptyText")
        self._text.setAlignment(Qt.AlignCenter)
        self._text.setWordWrap(True)
        layout.addWidget(self._text)
        layout.addStretch(1)

    def set_content(self, icon_name: str, title: str, text: str = "") -> None:
        self._icon.setPixmap(icons.make_pixmap(icon_name, FAINT, 26, 2.0))
        self._title.setText(title)
        self._text.setText(text)


# ─── Тост ───────────────────────────────────────────────────────────────────


class Toast(QLabel):
    """Короткое сообщение поверх нижней части окна."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._bottom_offset = 76

    def show_message(self, text: str, msec: int = 2200) -> None:
        self.setText(text)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(msec)

    def set_bottom_offset(self, offset: int) -> None:
        self._bottom_offset = offset

    def reposition(self) -> None:
        parent = self.parentWidget()
        if not parent:
            return
        self.adjustSize()
        x = (parent.width() - self.width()) // 2
        y = parent.height() - self.height() - self._bottom_offset
        self.move(max(8, x), max(8, y))


# ─── Мелкие помощники ───────────────────────────────────────────────────────


def make_icon_label(name: str, color: str = MUTED, size: int = 14) -> QLabel:
    label = QLabel()
    label.setPixmap(icons.make_pixmap(name, color, size, 2.0))
    label.setFixedSize(size, size)
    return label


def set_strikeout(label: QLabel, enabled: bool) -> None:
    font = QFont(label.font())
    font.setStrikeOut(enabled)
    label.setFont(font)


def confirm_delete(parent: QWidget, title: str) -> bool:
    """Русский диалог подтверждения удаления с опасной кнопкой."""
    box = QMessageBox(parent)
    box.setWindowTitle(tr("Удалить событие"))
    box.setIcon(QMessageBox.Warning)
    box.setText(tr("Удалить «{title}»?").format(title=title))
    box.setInformativeText(tr("Это действие нельзя отменить."))
    delete_btn = box.addButton(tr("Удалить"), QMessageBox.DestructiveRole)
    delete_btn.setObjectName("Danger")
    delete_btn.setStyleSheet(
        "QPushButton { color: #F2708A; border: 1px solid #F2708A;"
        " background: transparent; border-radius: 8px; padding: 7px 12px; }"
        "QPushButton:hover { background: #F2708A; color: #ffffff; }"
    )
    cancel_btn = box.addButton(tr("Отмена"), QMessageBox.RejectRole)
    box.setDefaultButton(cancel_btn)
    box.exec()
    return box.clickedButton() is delete_btn
