"""
detached_window.py — отдельные окна разделов Smart Planner.

Средняя кнопка мыши на кнопке раздела / подраздела переносит уже
существующий виджет из главного окна в небольшое независимое окно
(``Qt.Tool``): оно не блокирует ввод, не показывает кнопку в панели задач и
сохраняет общие данные, таймеры и сигналы. На месте виджета в главном окне
остаётся заглушка с кнопкой возврата.
"""

from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .config import (
    APP_NAME,
    DETACHED_MIN_HEIGHT,
    DETACHED_MIN_WIDTH,
    get_icon_path,
)
from .i18n import tr
from .theme import enable_dark_titlebar
from .widgets import IconButton


class DetachedPlaceholder(QWidget):
    """Заглушка на месте раздела, открытого в отдельном окне."""

    return_requested = Signal()

    def __init__(self, title: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)
        layout.addStretch(1)

        heading = QLabel(
            tr("Раздел «{title}» открыт в отдельном окне").format(
                title=tr(title)
            )
        )
        heading.setObjectName("EmptyTitle")
        heading.setAlignment(Qt.AlignCenter)
        heading.setWordWrap(True)
        layout.addWidget(heading)

        hint = QLabel(
            tr("Закройте отдельное окно или верните раздел сюда.")
        )
        hint.setObjectName("EmptyText")
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        button = QPushButton(tr("Вернуть в главное окно"))
        button.setObjectName("Pill")
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(self.return_requested.emit)
        layout.addWidget(button, 0, Qt.AlignHCenter)

        layout.addStretch(1)


class DetachedViewWindow(QMainWindow):
    """Небольшое немодальное окно с перенесённым виджетом раздела."""

    closed = Signal(str)
    geometry_changed = Signal()

    def __init__(
        self,
        view_id: str,
        title: str,
        content: QWidget,
        settings=None,
        always_on_top: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.view_id = view_id
        self.settings = settings
        self.snap_side: Optional[str] = None
        self._content: Optional[QWidget] = content
        self._closed_emitted = False

        flags = (
            Qt.Tool
            | Qt.WindowTitleHint
            | Qt.WindowSystemMenuHint
            | Qt.WindowCloseButtonHint
        )
        if always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setWindowTitle(f"{APP_NAME} — {title}")
        icon_path = get_icon_path("app_icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self.setMinimumSize(DETACHED_MIN_WIDTH, DETACHED_MIN_HEIGHT)

        central = QWidget()
        central.setObjectName("Root")
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._root_layout = layout
        self.setCentralWidget(central)

        content.setParent(None)
        layout.addWidget(content)
        content.show()

    def take_content(self) -> Optional[QWidget]:
        """Отдаёт виджет обратно (для возврата в главное окно)."""
        widget = self._content
        if widget is None:
            return None
        self._content = None
        self._root_layout.removeWidget(widget)
        widget.setParent(None)
        return widget

    def prepare_close(self) -> None:
        """Закрытие по инициативе главного окна — без сигнала closed."""
        self._closed_emitted = True

    def set_always_on_top(self, enabled: bool) -> None:
        flag = Qt.WindowStaysOnTopHint
        if bool(self.windowFlags() & flag) == bool(enabled):
            return
        visible = self.isVisible()
        self.setWindowFlag(flag, bool(enabled))
        if visible:
            self.show()

    def refresh_theme(self) -> None:
        for button in self.findChildren(IconButton):
            button.refresh_theme()
        if self.isVisible():
            enable_dark_titlebar(self)
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        enable_dark_titlebar(self)
        if self._content is not None:
            self._content.show()

    def moveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().moveEvent(event)
        self.geometry_changed.emit()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self.geometry_changed.emit()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if not self._closed_emitted:
            self._closed_emitted = True
            self.closed.emit(self.view_id)
        event.accept()
