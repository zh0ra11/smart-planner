"""
sound_dialog.py — одно окно со всеми звуками уведомления.

Пользователь видит десять сигналов сразу: нажатие на строку выбирает и
проигрывает звук, кнопка «▶» только прослушивает. Выбор пишется в
``settings.sound_choice`` и сразу используется уведомлениями.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .sound import (
    DEFAULT_SOUND,
    SOUND_CHOICES,
    SOUND_NAMES,
    get_sound_player,
)
from .i18n import tr


class SoundPickerDialog(QDialog):
    """Все десять звуков в одном списке, с выбором и прослушиванием."""

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._player = get_sound_player(settings)
        self._rows = {}
        self._buttons = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        current = str(settings.get("sound_choice", DEFAULT_SOUND))
        if current not in SOUND_NAMES:
            current = DEFAULT_SOUND

        self.setWindowTitle(tr("Звук уведомления"))
        self.setModal(True)
        self.setMinimumWidth(350)
        self.resize(370, 610)
        self._build_ui(current)

    def _build_ui(self, current: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)

        title = QLabel(tr("Звук уведомления"))
        title.setObjectName("DayTitle")
        layout.addWidget(title)

        hint = QLabel(
            tr("Нажмите на название, чтобы выбрать и услышать сигнал. "
            "Кнопка ▶ прослушивает, не меняя выбор.")
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        container = QWidget()
        rows_layout = QVBoxLayout(container)
        rows_layout.setContentsMargins(0, 0, 4, 0)
        rows_layout.setSpacing(5)

        for sound_id, label in SOUND_CHOICES:
            row = QFrame()
            row.setObjectName("SoundRow")
            row.setProperty("selected", sound_id == current)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(10, 6, 7, 6)
            row_layout.setSpacing(6)

            radio = QRadioButton(tr(label))
            radio.setChecked(sound_id == current)
            radio.toggled.connect(
                lambda checked, sid=sound_id: self._choose(sid)
                if checked else None
            )
            self._group.addButton(radio)
            row_layout.addWidget(radio, 1)

            preview = QPushButton("▶")
            preview.setObjectName("Ghost")
            preview.setToolTip(tr("Прослушать: {label}").format(label=tr(label)))
            preview.setCursor(Qt.PointingHandCursor)
            preview.setFixedSize(30, 26)
            preview.clicked.connect(
                lambda checked=False, sid=sound_id: self._preview(sid)
            )
            row_layout.addWidget(preview)

            self._rows[sound_id] = row
            self._buttons[sound_id] = radio
            rows_layout.addWidget(row)

        rows_layout.addStretch(1)
        scroll.setWidget(container)
        layout.addWidget(scroll, 1)

        self._status = QLabel(tr("Выбран: ") + tr(SOUND_NAMES[current]))
        self._status.setObjectName("Muted")
        layout.addWidget(self._status)

        footer = QHBoxLayout()
        footer.addStretch(1)
        done = QPushButton(tr("Готово"))
        done.setObjectName("Primary")
        done.setDefault(True)
        done.clicked.connect(self.accept)
        footer.addWidget(done)
        layout.addLayout(footer)

    # ─── Действия ────────────────────────────────────────────────────────────

    def _mark_selected(self, sound_id: str) -> None:
        for key, row in self._rows.items():
            selected = key == sound_id
            if row.property("selected") != selected:
                row.setProperty("selected", selected)
                row.style().unpolish(row)
                row.style().polish(row)

    def _choose(self, sound_id: str) -> None:
        if sound_id not in SOUND_NAMES:
            return
        button = self._buttons.get(sound_id)
        if button is not None and not button.isChecked():
            button.blockSignals(True)
            button.setChecked(True)
            button.blockSignals(False)
        self.settings.set("sound_choice", sound_id)
        self._mark_selected(sound_id)
        self._status.setText(tr("Выбран: ") + tr(SOUND_NAMES[sound_id]))
        self._player.play(sound_id, force=True, repeat=1)

    def _preview(self, sound_id: str) -> None:
        if sound_id not in SOUND_NAMES:
            return
        self._status.setText(tr("Прослушивание: ") + tr(SOUND_NAMES[sound_id]))
        self._player.play(sound_id, force=True, repeat=1)
