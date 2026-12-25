"""
sync_dialog.py — окно «Синхронизация с Android».

Показывает адрес(а) ПК в локальной сети, 6-значный код пары с обратным
отсчётом и кнопки запуска/остановки временного LAN-сервера
[sync_server.SyncServer]. Сервер запускается только по кнопке и гарантированно
останавливается при закрытии окна. Никаких сетевых вызовов из GUI-потока,
кроме локального bind в ``start()``.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .i18n import tr
from .sync_server import SYNC_PORT, SyncServer
from .theme import enable_dark_titlebar, get_palette


class SyncDialog(QDialog):
    """Управление сервером синхронизации: статус, адреса, код пары."""

    changed = Signal()

    def __init__(
        self,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
        data_dir: Optional[str] = None,
        port: int = SYNC_PORT,
        storage=None,
        server: Optional[SyncServer] = None,
        settings=None,
    ):
        super().__init__(parent)
        self.theme = theme
        self._settings = settings
        self._auto_start = bool(
            settings.get("sync_auto_start", False)
        ) if settings is not None else False
        self._background = bool(
            settings.get("sync_background", False)
        ) if settings is not None else False
        self._server = server or SyncServer(
            data_dir=data_dir,
            port=port,
            storage=storage,
            parent=self,
            settings=settings,
        )
        # Сервер, запущенный шапкой/автозапуском, не должен останавливаться
        # закрытием окна; остановка — только если стартовал сам диалог
        # (или нажата кнопка «Остановить»).
        self._started_here = False
        if hasattr(self._server, "set_pairing_open"):
            # Код пары принимается только при открытом окне синхронизации.
            self._server.set_pairing_open(True)
        self.setWindowTitle(tr("Синхронизация с Android"))
        self.setMinimumWidth(480)
        self.resize(520, 560)
        self._build_ui()

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._tick)

        # Сигналы из HTTP-потока приходят через очередь Qt — GUI не блокируется.
        self._server.changed.connect(self.changed)
        self._server.code_changed.connect(self._on_code_changed)
        if hasattr(self._server, "state_changed"):
            self._server.state_changed.connect(self._refresh)
        self._refresh()

    # ─── UI ──────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        t = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 16)
        layout.setSpacing(9)

        title = QLabel(tr("Синхронизация с Android"))
        title.setObjectName("DayTitle")
        layout.addWidget(title)

        self._status_label = QLabel("")
        self._status_label.setObjectName("Muted")
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        self._error_label = QLabel("")
        self._error_label.setVisible(False)
        self._error_label.setWordWrap(True)
        self._error_label.setStyleSheet(
            f"color: {t['danger']}; padding: 4px 8px;"
            f"background-color: {t['danger_soft']}; border-radius: 6px;"
        )
        layout.addWidget(self._error_label)

        divider = QWidget()
        divider.setFixedHeight(1)
        divider.setStyleSheet(
            f"background-color: {t['border']}; border: none;"
        )
        layout.addWidget(divider)

        caption = QLabel(tr("Адрес компьютера в локальной сети:"))
        caption.setObjectName("Muted")
        layout.addWidget(caption)

        self._urls_label = QLabel("—")
        self._urls_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        self._urls_label.setWordWrap(True)
        self._urls_label.setStyleSheet(
            f"color: {t['text']}; font-size: 14px; padding: 2px 0px;"
        )
        layout.addWidget(self._urls_label)

        code_caption = QLabel(tr("Код пары:"))
        code_caption.setObjectName("Muted")
        layout.addWidget(code_caption)

        code_row = QHBoxLayout()
        code_row.setSpacing(12)
        self._code_label = QLabel("—")
        self._code_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._code_label.setStyleSheet(
            f"color: {t['accent']}; font-size: 38px; font-weight: 700;"
            f"letter-spacing: 8px;"
        )
        code_row.addWidget(self._code_label)
        code_row.addStretch(1)
        self._code_timer_label = QLabel("—")
        self._code_timer_label.setObjectName("Faint")
        self._code_timer_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        code_row.addWidget(self._code_timer_label)
        layout.addLayout(code_row)

        steps = QLabel(
            tr("Как подключить:") + "\n"
            + tr(
                "1. Нажмите «Запустить синхронизацию» в этом окне или "
                "кнопку синхронизации в верхней панели."
            ) + "\n"
            + tr("2. Подключите телефон и ПК к одной Wi-Fi сети.") + "\n"
            + tr(
                "3. В приложении Smart Planner на Android откройте "
                "«Настройки → Синхронизация с ПК», нажмите «Найти ПК» "
                "(или введите адрес) и введите код."
            )
        )
        steps.setObjectName("EventMeta")
        steps.setWordWrap(True)
        layout.addWidget(steps)

        warnings = QLabel(
            tr(
                "При первом запуске Windows Firewall может спросить про порты "
                "{port} и {udp} — разрешите доступ только для частной сети."
            ).format(port=self._server.port, udp=self._server.udp_port)
            + "\n"
            + tr(
                "Сервер работает, пока приложение запущено; с галочкой "
                "«Работать в фоне» — и после закрытия этого окна."
            )
        )
        warnings.setObjectName("Faint")
        warnings.setWordWrap(True)
        layout.addWidget(warnings)

        self._auto_start_check = QCheckBox(tr("Запускать автоматически"))
        self._auto_start_check.setChecked(self._auto_start)
        self._auto_start_check.setToolTip(
            tr("Запускать сервер синхронизации при запуске приложения.")
        )
        self._auto_start_check.toggled.connect(self._on_auto_start_toggled)
        layout.addWidget(self._auto_start_check)

        self._background_check = QCheckBox(tr("Работать в фоне"))
        self._background_check.setChecked(self._background)
        self._background_check.setToolTip(
            tr(
                "Сервер продолжает работать после закрытия окна "
                "синхронизации, пока приложение запущено."
            )
        )
        self._background_check.toggled.connect(self._on_background_toggled)
        layout.addWidget(self._background_check)

        layout.addStretch(1)

        divider2 = QWidget()
        divider2.setFixedHeight(1)
        divider2.setStyleSheet(
            f"background-color: {t['border']}; border: none;"
        )
        layout.addWidget(divider2)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self._toggle_btn = QPushButton(tr("Запустить синхронизацию"))
        self._toggle_btn.setObjectName("Primary")
        self._toggle_btn.setFixedHeight(34)
        self._toggle_btn.setCursor(Qt.PointingHandCursor)
        self._toggle_btn.clicked.connect(self._toggle)
        footer.addWidget(self._toggle_btn)

        self._new_code_btn = QPushButton(tr("Новый код"))
        self._new_code_btn.setObjectName("Ghost")
        self._new_code_btn.setFixedHeight(34)
        self._new_code_btn.setCursor(Qt.PointingHandCursor)
        self._new_code_btn.setEnabled(False)
        self._new_code_btn.clicked.connect(self._rotate_code)
        footer.addWidget(self._new_code_btn)

        footer.addStretch(1)
        close_btn = QPushButton(tr("Закрыть"))
        close_btn.setObjectName("Ghost")
        close_btn.setFixedHeight(34)
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

    # ─── Состояние ───────────────────────────────────────────────────────────

    @property
    def server(self) -> SyncServer:
        return self._server

    def _refresh(self) -> None:
        running = self._server.running
        if running:
            self._status_label.setText(
                tr("Слушает порт {port}").format(port=self._server.port)
            )
            urls = self._server.urls
            self._urls_label.setText(
                "\n".join(urls)
                if urls
                else tr(
                    "Активной локальной сети не найдено. Подключите ПК к "
                    "Wi-Fi и остановите/запустите синхронизацию заново."
                )
            )
            self._code_label.setText(self._server.pairing_code or "—")
            self._update_code_timer()
            self._tick_timer.start()
        else:
            self._tick_timer.stop()
            self._status_label.setText(tr("Синхронизация выключена"))
            self._urls_label.setText("—")
            self._code_label.setText("—")
            self._code_timer_label.setText("—")
        self._toggle_btn.setText(
            tr("Остановить") if running else tr("Запустить синхронизацию")
        )
        self._new_code_btn.setEnabled(running)

    def _update_code_timer(self) -> None:
        seconds = self._server.pairing_code_seconds_left()
        minutes, rest = divmod(max(0, seconds), 60)
        self._code_timer_label.setText(
            tr("Код действует ещё {time}").format(
                time=f"{minutes}:{rest:02d}"
            )
        )

    def _tick(self) -> None:
        if not self._server.running:
            self._refresh()
            return
        self._update_code_timer()

    def _on_code_changed(self, code: str) -> None:
        if self._server.running:
            self._code_label.setText(code or "—")
            self._update_code_timer()

    # ─── Действия ────────────────────────────────────────────────────────────

    def _toggle(self) -> None:
        self._error_label.setVisible(False)
        if self._server.running:
            self._server.stop()
            self._started_here = False
        else:
            ok, message = self._server.start()
            if ok:
                self._started_here = True
            else:
                self._error_label.setText(message)
                self._error_label.setVisible(True)
        self._refresh()

    def _rotate_code(self) -> None:
        if not self._server.running:
            return
        # new_pairing_code() эмитит code_changed в этом же потоке —
        # метка обновится через _on_code_changed.
        self._server.new_pairing_code()
        self._update_code_timer()

    def _on_auto_start_toggled(self, checked: bool) -> None:
        self._auto_start = bool(checked)
        if self._settings is not None:
            self._settings.set("sync_auto_start", self._auto_start)

    def _on_background_toggled(self, checked: bool) -> None:
        self._background = bool(checked)
        if self._settings is not None:
            self._settings.set("sync_background", self._background)

    # ─── Закрытие: при «Работать в фоне» сервер остаётся жить ────────────────

    def _shutdown_server(self, force: bool = False) -> None:
        self._tick_timer.stop()
        if hasattr(self._server, "set_pairing_open"):
            self._server.set_pairing_open(False)
        should_stop = force or ((not self._background) and self._started_here)
        if should_stop:
            self._started_here = False
            try:
                self._server.stop()
            except Exception:
                pass

    def done(self, result: int) -> None:
        self._shutdown_server()
        super().done(result)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._shutdown_server()
        super().closeEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        enable_dark_titlebar(self)
