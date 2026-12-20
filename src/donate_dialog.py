"""
donate_dialog.py — окно «Поддержать проект».
"""

from __future__ import annotations

from typing import Iterable, Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .config import DONATE_CRYPTO, DONATE_LINKS
from .icons import make_icon
from .theme import enable_dark_titlebar, get_palette
from .i18n import tr


class DonateDialog(QDialog):
    """Ссылки и крипто-адреса для добровольной поддержки проекта."""

    def __init__(
        self,
        links: Optional[Iterable[tuple[str, str]]] = None,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
        crypto: Optional[Iterable[tuple[str, str]]] = None,
    ):
        super().__init__(parent)
        self.links = list(links if links is not None else DONATE_LINKS)
        self.crypto = list(crypto if crypto is not None else DONATE_CRYPTO)
        self.theme = theme
        self.setWindowTitle(tr("Поддержать проект"))
        self.setModal(True)
        self.setMinimumWidth(440)
        self.resize(500, 390)
        self._build_ui()

    def _build_ui(self) -> None:
        t = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(10)

        title = QLabel(tr("Поддержать проект"))
        title.setObjectName("DayTitle")
        layout.addWidget(title)

        text = QLabel(
            tr("SmartPlanner — бесплатный локальный проект. Если он экономит "
            "вам время, можно поддержать разработку: это помогает выпускать "
            "обновления и новые функции.")
        )
        text.setObjectName("EventMeta")
        text.setWordWrap(True)
        layout.addWidget(text)

        note = QLabel(
            tr("Поддержка добровольная — все функции календаря остаются "
            "доступны без неё.")
        )
        note.setObjectName("Faint")
        note.setWordWrap(True)
        layout.addWidget(note)

        if self.links:
            for label, url in self.links:
                row = QHBoxLayout()
                row.setSpacing(8)
                button = QPushButton(label)
                button.setObjectName("Primary")
                button.setFixedHeight(34)
                button.setCursor(Qt.PointingHandCursor)
                button.setIcon(make_icon("sparkle", t["on_accent"], 14))
                button.clicked.connect(
                    lambda checked=False, link=url:
                    QDesktopServices.openUrl(QUrl(link))
                )
                row.addWidget(button)
                address = QLabel(url)
                address.setObjectName("EventMeta")
                address.setTextInteractionFlags(
                    Qt.TextSelectableByMouse
                )
                row.addWidget(address, 1)
                layout.addLayout(row)

        if self.crypto:
            caption = QLabel(tr("Криптовалюта"))
            caption.setObjectName("Muted")
            layout.addWidget(caption)
            self._copy_status = QLabel("")
            self._copy_status.setObjectName("Faint")
            for label, address in self.crypto:
                row = QHBoxLayout()
                row.setSpacing(8)
                address_lbl = QLabel(address)
                address_lbl.setObjectName("EventMeta")
                address_lbl.setTextInteractionFlags(
                    Qt.TextSelectableByMouse
                )
                address_lbl.setToolTip(f"{label}: {address}")
                row.addWidget(address_lbl, 1)
                copy_btn = QPushButton(tr("Скопировать {label}").format(label=label))
                copy_btn.setObjectName("Pill")
                copy_btn.setFixedHeight(30)
                copy_btn.setCursor(Qt.PointingHandCursor)
                copy_btn.setToolTip(tr("Скопировать адрес {label}").format(label=label))
                copy_btn.clicked.connect(
                    lambda checked=False, name=label, addr=address:
                    self._copy_address(name, addr)
                )
                row.addWidget(copy_btn)
                layout.addLayout(row)
            layout.addWidget(self._copy_status)

        if not self.links and not self.crypto:
            empty = QLabel(tr("Ссылки на поддержку пока не настроены."))
            empty.setObjectName("Faint")
            layout.addWidget(empty)

        layout.addStretch(1)

        divider = QWidget()
        divider.setFixedHeight(1)
        divider.setStyleSheet(
            f"background-color: {t['border']}; border: none;"
        )
        layout.addWidget(divider)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton(tr("Закрыть"))
        close_btn.setObjectName("Ghost")
        close_btn.setFixedHeight(34)
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

    def _copy_address(self, label: str, address: str) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(address)
        if hasattr(self, "_copy_status"):
            self._copy_status.setText(tr("Адрес {label} скопирован").format(label=label))

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        enable_dark_titlebar(self)
