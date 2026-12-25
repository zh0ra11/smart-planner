"""
notifications.py — всплывающие напоминания о событиях.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Callable, Dict, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .config import (
    NOTIFICATION_AUTO_CLOSE_MS,
    NOTIFICATION_SOUND_REPEAT_MS,
    SNOOZE_DEFAULT_MINUTES,
    SNOOZE_OPTIONS,
)
from .icons import make_icon
from .models import Event
from .sound import get_sound_player
from .theme import get_palette
from .widgets import ElidedLabel, IconButton
from .i18n import month_gen, tr


def _relative_time(event: Event, display_date: Optional[str] = None) -> str:
    iso = display_date or event.date
    if not iso:
        return tr("Без даты")
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return iso

    today = date.today()
    if d == today:
        prefix = tr("Сегодня")
    elif d == today + timedelta(days=1):
        prefix = tr("Завтра")
    else:
        prefix = f"{d.day} {month_gen(d.month)}"

    return tr("{prefix} в {time}").format(prefix=prefix, time=event.time) if event.time else prefix


class NotificationPopup(QWidget):
    """Карточка напоминания в правом нижнем углу."""

    _stack: list["NotificationPopup"] = []
    _GAP = 8
    _MARGIN = 16
    _BOTTOM = 48

    def __init__(
        self,
        event: Event,
        on_snooze: Callable[[str, int], None],
        on_dismiss: Callable[[str], None],
        theme: str = "dark",
        display_date: Optional[str] = None,
        parent: Optional[QWidget] = None,
        sound_player=None,
        snooze_options=None,
        snooze_label: Optional[str] = None,
        done_text: Optional[str] = None,
        icon_name: str = "bell",
        subtitle: Optional[str] = None,
        auto_close_ms: Optional[int] = None,
        repeat_sound: bool = True,
    ):
        super().__init__(
            parent,
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint,
        )
        self.event_data = event
        self._on_snooze = on_snooze
        self._on_dismiss = on_dismiss
        self.theme = theme
        self._display_date = display_date
        self._sound = sound_player or get_sound_player()
        self._snooze_options = list(snooze_options or SNOOZE_OPTIONS)
        self._snooze_label = snooze_label if snooze_label is not None else tr("Отложить")
        self._done_text = done_text if done_text is not None else tr("Понятно")
        self._icon_name = icon_name
        self._subtitle = subtitle
        self._repeat_sound = bool(repeat_sound)

        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedWidth(336)

        self._build_ui()
        self.adjustSize()

        self._auto_close = QTimer(self)
        self._auto_close.setSingleShot(True)
        self._auto_close.timeout.connect(self._dismiss)
        self._auto_close.start(auto_close_ms or NOTIFICATION_AUTO_CLOSE_MS)

        self._repeat_timer = QTimer(self)
        self._repeat_timer.setInterval(NOTIFICATION_SOUND_REPEAT_MS)
        self._repeat_timer.timeout.connect(self._repeat_sound_tick)

    # ─── UI ─────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        t = get_palette(self.theme)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(0)

        card = QFrame()
        card.setObjectName("NotificationPopup")
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 150))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)

        accent = QFrame()
        accent.setObjectName("NotificationAccent")
        accent.setFixedWidth(3)
        card_layout.addWidget(accent)

        content = QVBoxLayout()
        content.setContentsMargins(13, 12, 13, 12)
        content.setSpacing(8)
        card_layout.addLayout(content, 1)

        # Шапка
        head = QHBoxLayout()
        head.setSpacing(8)

        bell = QLabel()
        bell.setPixmap(make_icon(self._icon_name, t["accent"], 16).pixmap(16, 16))
        bell.setFixedSize(18, 18)
        head.addWidget(bell, 0, Qt.AlignTop)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title = ElidedLabel(self.event_data.title)
        title.setObjectName("NotificationTitle")
        title.setTextFormat(Qt.PlainText)
        title.setToolTip(
            (self.event_data.title or "").replace("&", "&amp;")
            .replace("<", "&lt;").replace(">", "&gt;")
        )
        title_col.addWidget(title)

        time_lbl = QLabel(
            self._subtitle or _relative_time(self.event_data, self._display_date)
        )
        time_lbl.setObjectName("NotificationTime")
        time_lbl.setTextFormat(Qt.PlainText)
        title_col.addWidget(time_lbl)

        head.addLayout(title_col, 1)

        close_btn = IconButton("x", tr("Закрыть"), 24, 13)
        close_btn.clicked.connect(self._dismiss)
        head.addWidget(close_btn, 0, Qt.AlignTop)

        content.addLayout(head)

        if self.event_data.description:
            desc = QLabel(self.event_data.description)
            desc.setObjectName("NotificationBody")
            desc.setTextFormat(Qt.PlainText)
            desc.setWordWrap(True)
            desc.setMaximumHeight(48)
            content.addWidget(desc)

        # Отложить / продлить
        snooze_lbl = QLabel(self._snooze_label)
        snooze_lbl.setObjectName("Faint")
        content.addWidget(snooze_lbl)

        snooze_row = QHBoxLayout()
        snooze_row.setSpacing(4)
        for label, minutes in self._snooze_options:
            btn = QPushButton(tr(label))
            btn.setObjectName("Primary" if minutes == SNOOZE_DEFAULT_MINUTES else "Pill")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(26)
            btn.clicked.connect(lambda checked=False, m=minutes: self._snooze(m))
            snooze_row.addWidget(btn)
        content.addLayout(snooze_row)

        done = QPushButton(self._done_text)
        done.setObjectName("Primary")
        done.setFixedHeight(30)
        done.setCursor(Qt.PointingHandCursor)
        done.clicked.connect(self._dismiss)
        content.addWidget(done)

    # ─── Поведение ──────────────────────────────────────────────────────────

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self not in NotificationPopup._stack:
            NotificationPopup._stack.append(self)
        self._reflow()
        self._play_sound()
        if self._repeat_sound and self._sound.enabled:
            self._repeat_timer.start()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._auto_close.stop()
        self._repeat_timer.stop()
        if self in NotificationPopup._stack:
            NotificationPopup._stack.remove(self)
        super().closeEvent(event)
        QTimer.singleShot(0, NotificationPopup._reflow_all)

    def _play_sound(self) -> bool:
        try:
            return bool(self._sound.play())
        except Exception:
            return False

    def _repeat_sound_tick(self) -> None:
        if not self.isVisible():
            self._repeat_timer.stop()
            return
        if not self._sound.enabled:
            self._repeat_timer.stop()
            return
        self._play_sound()

    @classmethod
    def _reflow_all(cls) -> None:
        cls._reflow()

    @classmethod
    def _reflow(cls) -> None:
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if not screen:
            return
        rect = screen.availableGeometry()
        bottom = rect.bottom() - cls._BOTTOM
        right = rect.right() - cls._MARGIN
        for popup in reversed(cls._stack):
            popup.adjustSize()
            h = popup.sizeHint().height()
            popup.move(right - popup.width(), bottom - h)
            popup.raise_()
            bottom -= h + cls._GAP

    def _snooze(self, minutes: int) -> None:
        self._auto_close.stop()
        self._repeat_timer.stop()
        self._on_snooze(self.event_data.id, minutes)
        self.close()

    def _dismiss(self) -> None:
        self._auto_close.stop()
        self._repeat_timer.stop()
        self._on_dismiss(self.event_data.id)
        self.close()


class TimerPopup(NotificationPopup):
    """Полноценная карточка завершения таймера, как у события."""

    def __init__(
        self,
        message: str,
        on_extend: Callable[[int], None],
        theme: str = "dark",
        sound_player=None,
        parent: Optional[QWidget] = None,
    ):
        self._on_extend = on_extend
        fake = Event(
            title=tr("Таймер завершён"),
            description="",
            date=date.today().isoformat(),
            time=datetime.now().strftime("%H:%M"),
        )
        super().__init__(
            event=fake,
            on_snooze=self._extend,
            on_dismiss=lambda _event_id: None,
            theme=theme,
            display_date=fake.date,
            parent=parent,
            sound_player=sound_player,
            snooze_options=[(tr("Ещё 5 минут"), 5)],
            snooze_label=tr("Нужно ещё время?"),
            done_text=tr("Понятно"),
            icon_name="timer",
            subtitle=message,
        )

    def _extend(self, _event_id: str, minutes: int) -> None:
        self._on_extend(minutes)


class NotificationManager(QObject):
    """Таймер проверки событий и показ напоминаний."""

    changed = Signal()

    def __init__(
        self,
        storage,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
        settings=None,
    ):
        super().__init__(parent)
        self.storage = storage
        self.theme = theme
        self._parent = parent
        self._settings = settings
        self._sound = get_sound_player(settings)
        self._last_shown: Dict[str, str] = {}
        self._snoozed: Dict[str, datetime] = {}
        self.paused = False

        from .config import NOTIFICATION_CHECK_INTERVAL_MS

        self._timer = QTimer()
        self._timer.setInterval(NOTIFICATION_CHECK_INTERVAL_MS)
        self._timer.timeout.connect(self._check)
        self._timer.start()

        QTimer.singleShot(5_000, self._check)
        QTimer.singleShot(15_000, self._check)

    def _check(self) -> None:
        if self.paused:
            return
        now = datetime.now()
        for ev in self.storage.due_for_notification():
            if ev.id in self._snoozed:
                if now < self._snoozed[ev.id]:
                    continue
                self._snoozed.pop(ev.id, None)
            occurrence = self.storage.notification_occurrence(ev, now)
            key = occurrence.isoformat() if occurrence else ""
            if self._last_shown.get(ev.id) == key:
                continue
            self._last_shown[ev.id] = key
            # Пауза отработана: убираем её, чтобы после перезапуска не
            # показывать то же напоминание снова.
            if ev.snoozed_until:
                ev.snoozed_until = None
                self.storage.update(ev)
            self._show(ev)

    def _show(self, event: Event) -> None:
        popup = NotificationPopup(
            event=event,
            on_snooze=self._on_snooze,
            on_dismiss=self._on_dismiss,
            theme=self.theme,
            display_date=self.storage.effective_date(event),
            parent=None,
            sound_player=self._sound,
            repeat_sound=bool(
                self._settings.get("notification_repeat_sound", True)
                if self._settings is not None else True
            ),
        )
        popup.show()

    def _on_snooze(self, event_id: str, minutes: int) -> None:
        ev = self.storage.get(event_id)
        if ev:
            ev.snooze(minutes)
            self.storage.update(ev)
            self.changed.emit()
        self._snoozed[event_id] = datetime.now() + timedelta(minutes=minutes)
        # Ключ показанного вхождения сбрасываем: после паузы событие
        # должно всплыть снова, даже если время события уже прошло.
        self._last_shown.pop(event_id, None)

    def _on_dismiss(self, event_id: str) -> None:
        # Ключ вхождения уже записан в _check: до следующего вхождения
        # повторно не показываем.
        return

    def reset_shown(self) -> None:
        self._last_shown.clear()
        self._snoozed.clear()

    def stop(self) -> None:
        self._timer.stop()
