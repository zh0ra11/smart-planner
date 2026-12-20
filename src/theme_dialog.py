"""
theme_dialog.py — окно «Оттенки»: готовые темы, цвет кнопок и точек.

Превью рисуется той же палитрой, которую получит приложение. Сохранение
пишет настройки и вызывает on_apply, чтобы главное окно перерисовало
календарь без перезапуска.
"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .theme import (
    ACCENT_CHOICES,
    PRESET_NAMES,
    THEME_PRESETS,
    preview_palette,
)
from .i18n import tr

CUSTOM_VALUE = "__custom__"
AUTO_DOT_LABEL = "Как у кнопок"


class ThemePreview(QWidget):
    """Небольшая карточка: фон, текст, кнопка и точки событий."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._palette = preview_palette("graphite")
        self.setMinimumHeight(132)

    def set_palette_data(self, palette: dict) -> None:
        self._palette = palette
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        t = self._palette
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(t["border"]), 1))
        p.setBrush(QColor(t["bg"]))
        p.drawRoundedRect(outer, 11, 11)

        card = outer.adjusted(12, 12, -12, -12)
        p.setPen(QPen(QColor(t["border"]), 1))
        p.setBrush(QColor(t["surface"]))
        p.drawRoundedRect(card, 9, 9)

        inner = card.adjusted(12, 10, -12, -10)
        title = QFont(self.font())
        title.setPixelSize(11)
        title.setWeight(QFont.DemiBold)
        p.setFont(title)
        p.setPen(QColor(t["text"]))
        p.drawText(QRectF(inner.left(), inner.top(), inner.width(), 18),
                   Qt.AlignLeft | Qt.AlignVCenter, tr("Неделя"))

        strip_y = inner.top() + 28
        cell = 26.0
        gap = 6.0
        x = inner.left()
        labels = [tr("Пн"), tr("Вт"), tr("Ср"), tr("Чт"), tr("Пт")]
        day_font = QFont(self.font())
        day_font.setPixelSize(9)
        day_font.setWeight(QFont.DemiBold)
        for index, label in enumerate(labels):
            cell_rect = QRectF(x, strip_y, cell, cell)
            if index == 2:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t["accent"]))
                p.drawRoundedRect(cell_rect, 6, 6)
                p.setPen(QColor(t["on_accent"]))
            else:
                p.setPen(QPen(QColor(t["border"]), 1))
                p.setBrush(QColor(t["surface_2"]))
                p.drawRoundedRect(cell_rect, 6, 6)
                p.setPen(QColor(t["text_muted"]))
            p.setFont(day_font)
            p.drawText(cell_rect, Qt.AlignCenter, label[:1])
            if t.get("event_dots", True) and index in (1, 3):
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t.get("event_dot") or t["accent"]))
                p.drawEllipse(
                    QRectF(x + cell / 2 - 2, strip_y + cell + 3, 4, 4)
                )
            x += cell + gap

        # Строка-макет: текст и кнопка
        line_y = strip_y + cell + 12
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t["text_faint"]))
        p.drawRoundedRect(
            QRectF(inner.left(), line_y, inner.width() * 0.42, 5), 2.5, 2.5
        )
        p.setBrush(QColor(t["text_muted"]))
        p.drawRoundedRect(
            QRectF(inner.left(), line_y + 10, inner.width() * 0.30, 5),
            2.5, 2.5,
        )

        button = QRectF(inner.right() - 76, line_y - 3, 76, 24)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t["accent"]))
        p.drawRoundedRect(button, 7, 7)
        p.setPen(QColor(t["on_accent"]))
        btn_font = QFont(self.font())
        btn_font.setPixelSize(9)
        btn_font.setWeight(QFont.Bold)
        p.setFont(btn_font)
        p.drawText(button, Qt.AlignCenter, tr("Кнопка"))
        p.end()


class ThemeDialog(QDialog):
    """Выбор готового оттенка, акцента и точек событий."""

    def __init__(self, settings, on_apply=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._on_apply = on_apply
        self._preset = str(settings.get("theme_preset", "graphite") or "")
        if self._preset not in THEME_PRESETS:
            self._preset = "graphite"
        self._accent = str(settings.get("accent_color", "") or "")
        self._dot_color = str(settings.get("event_dot_color", "") or "")
        self._dots = bool(settings.get("event_dots", True))
        self._swatches = {}

        self.setWindowTitle(tr("Оттенки"))
        self.setModal(True)
        self.setMinimumWidth(380)
        self._build_ui()
        self._refresh_preview()

    # ─── UI ──────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)

        title = QLabel(tr("Оттенки"))
        title.setObjectName("DayTitle")
        layout.addWidget(title)

        hint = QLabel(
            tr("Готовая тема меняет фон и поверхности целиком. Цвет кнопок и "
            "точек можно выбрать отдельно, точки — выключить. После "
            "«Сохранить» всё применяется сразу, без перезапуска.")
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        preset_row.addWidget(QLabel(tr("Тема")))
        self._preset_combo = QComboBox()
        for key, name in PRESET_NAMES.items():
            self._preset_combo.addItem(tr(name), key)
        index = self._preset_combo.findData(self._preset)
        if index >= 0:
            self._preset_combo.setCurrentIndex(index)
        self._preset_combo.currentIndexChanged.connect(self._refresh_preview)
        preset_row.addWidget(self._preset_combo, 1)
        layout.addLayout(preset_row)

        self._preview = ThemePreview()
        layout.addWidget(self._preview)

        accent_row = QHBoxLayout()
        accent_row.setSpacing(8)
        accent_row.addWidget(QLabel(tr("Цвет кнопок")))
        self._accent_combo = QComboBox()
        for value, name in ACCENT_CHOICES:
            self._accent_combo.addItem(tr(name), value)
        self._ensure_custom_item(self._accent_combo, self._accent)
        self._select_data(self._accent_combo, self._accent)
        self._accent_combo.currentIndexChanged.connect(
            lambda _index: self._on_color_combo(self._accent_combo, "accent")
        )
        accent_row.addWidget(self._accent_combo, 1)
        self._swatches["accent"] = self._make_swatch()
        accent_row.addWidget(self._swatches["accent"])
        layout.addLayout(accent_row)

        self._dots_check = QCheckBox(tr("Показывать точки на датах"))
        self._dots_check.setChecked(self._dots)
        self._dots_check.toggled.connect(self._refresh_preview)
        layout.addWidget(self._dots_check)

        dot_row = QHBoxLayout()
        dot_row.setSpacing(8)
        self._dot_label = QLabel(tr("Цвет точек"))
        dot_row.addWidget(self._dot_label)
        self._dot_combo = QComboBox()
        self._dot_combo.addItem(tr(AUTO_DOT_LABEL), "")
        for value, name in ACCENT_CHOICES[1:]:
            self._dot_combo.addItem(tr(name), value)
        self._ensure_custom_item(self._dot_combo, self._dot_color)
        self._select_data(self._dot_combo, self._dot_color)
        self._dot_combo.currentIndexChanged.connect(
            lambda _index: self._on_color_combo(self._dot_combo, "dot")
        )
        dot_row.addWidget(self._dot_combo, 1)
        self._swatches["dot"] = self._make_swatch()
        dot_row.addWidget(self._swatches["dot"])
        layout.addLayout(dot_row)

        layout.addStretch(1)

        footer = QHBoxLayout()
        footer.setSpacing(6)
        reset = QPushButton(tr("Сбросить"))
        reset.setObjectName("Ghost")
        reset.clicked.connect(self._reset)
        cancel = QPushButton(tr("Отмена"))
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        save = QPushButton(tr("Сохранить"))
        save.setObjectName("Primary")
        save.setDefault(True)
        save.clicked.connect(self._save)
        footer.addWidget(reset)
        footer.addStretch(1)
        footer.addWidget(cancel)
        footer.addWidget(save)
        layout.addLayout(footer)

    @staticmethod
    def _make_swatch() -> QLabel:
        swatch = QLabel()
        swatch.setFixedSize(24, 24)
        return swatch

    @staticmethod
    def _select_data(combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        if index < 0:
            index = 0
        combo.blockSignals(True)
        combo.setCurrentIndex(index)
        combo.blockSignals(False)

    @staticmethod
    def _ensure_custom_item(combo: QComboBox, value: str) -> None:
        """Добавляет пункт «Свой цвет», если в настройках нестандартный hex."""
        known = {combo.itemData(index) for index in range(combo.count())}
        if value and value not in known:
            combo.addItem(tr("Свой цвет"), value)
        combo.addItem(tr("Другой цвет…"), CUSTOM_VALUE)

    def _current_preset(self) -> str:
        return self._preset_combo.currentData() or "graphite"

    def _current_accent(self) -> str:
        value = self._accent_combo.currentData()
        return "" if not value or value == CUSTOM_VALUE else value

    def _current_dot(self) -> str:
        value = self._dot_combo.currentData()
        return "" if not value or value == CUSTOM_VALUE else value

    # ─── Цвета и предпросмотр ────────────────────────────────────────────────

    def _on_color_combo(self, combo: QComboBox, target: str) -> None:
        if combo.currentData() != CUSTOM_VALUE:
            self._refresh_preview()
            return
        initial = QColor(self._current_accent() if target == "accent"
                         else self._current_dot())
        if not initial.isValid():
            initial = QColor(self._palette()["accent"])
        title = tr("Цвет кнопок") if target == "accent" else tr("Цвет точек")
        color = QColorDialog.getColor(initial, self, title)
        if not color.isValid():
            previous = self._accent if target == "accent" else self._dot_color
            self._select_data(combo, previous)
            return
        value = color.name()
        insert_at = combo.count() - 1
        combo.blockSignals(True)
        combo.insertItem(insert_at, tr("Свой цвет"), value)
        combo.setCurrentIndex(insert_at)
        combo.blockSignals(False)
        if target == "accent":
            self._accent = value
        else:
            self._dot_color = value
        self._refresh_preview()

    def _palette(self) -> dict:
        return preview_palette(
            self._current_preset(),
            self._current_accent(),
            self._current_dot(),
            self._dots_check.isChecked(),
        )

    def _refresh_preview(self) -> None:
        palette = self._palette()
        self._preview.set_palette_data(palette)
        accent = self._current_accent() or palette["accent"]
        dot = self._current_dot() or accent
        self._paint_swatch(self._swatches["accent"], accent)
        self._paint_swatch(self._swatches["dot"], dot)
        self._dot_combo.setEnabled(self._dots_check.isChecked())
        self._dot_label.setEnabled(self._dots_check.isChecked())

    @staticmethod
    def _paint_swatch(swatch: QLabel, color: str) -> None:
        swatch.setStyleSheet(
            "QLabel {"
            f"background-color: {color};"
            "border: 1px solid rgba(255, 255, 255, 0.35);"
            "border-radius: 7px;"
            "}"
        )

    # ─── Кнопки ──────────────────────────────────────────────────────────────

    def _reset(self) -> None:
        self._accent = ""
        self._dot_color = ""
        self._preset_combo.setCurrentIndex(
            self._preset_combo.findData("graphite")
        )
        self._select_data(self._accent_combo, "")
        self._select_data(self._dot_combo, "")
        self._dots_check.setChecked(True)
        self._refresh_preview()

    def values(self) -> dict:
        return {
            "preset": self._current_preset(),
            "accent": self._current_accent(),
            "dot_color": self._current_dot(),
            "dots": self._dots_check.isChecked(),
        }

    def _save(self) -> None:
        values = self.values()
        self.settings.set("theme_preset", values["preset"])
        self.settings.set("accent_color", values["accent"])
        self.settings.set("event_dot_color", values["dot_color"])
        self.settings.set("event_dots", bool(values["dots"]))
        if callable(self._on_apply):
            self._on_apply(values)
        self.accept()
