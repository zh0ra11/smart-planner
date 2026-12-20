"""
sun_dialog.py — настройка города для вычисляемых восхода и заката.
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from .astro import DEFAULT_CITY, SUN_CITIES
from .theme import enable_dark_titlebar, get_palette
from .i18n import tr


class SunSettingsDialog(QDialog):
    """Выбор города/координат и часового пояса для солнца."""

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(tr("Солнце"))
        self.setModal(True)
        self.setMinimumWidth(380)
        self._build_ui()
        self._load()

    def _build_ui(self) -> None:
        t = get_palette()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel(tr("Восход и закат"))
        title.setObjectName("DayTitle")
        subtitle = QLabel(
            tr("Время считается для выбранной точки и часового пояса. "
            "В events.json эти события больше не хранятся.")
        )
        subtitle.setObjectName("DaySubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        self._enabled = QCheckBox(tr("Показывать восход и закат в агенде"))
        layout.addWidget(self._enabled)

        form = QFormLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(7)

        self._city = QComboBox()
        self._city.addItem(tr("Другой город / вручную"), None)
        for name, (lat, lon, tz) in SUN_CITIES.items():
            self._city.addItem(tr(name), name)
        self._city.currentIndexChanged.connect(self._on_city)

        self._lat = QDoubleSpinBox()
        self._lat.setRange(-90.0, 90.0)
        self._lat.setDecimals(4)
        self._lat.setSingleStep(0.1)
        self._lat.setSuffix("°")

        self._lon = QDoubleSpinBox()
        self._lon.setRange(-180.0, 180.0)
        self._lon.setDecimals(4)
        self._lon.setSingleStep(0.1)
        self._lon.setSuffix("°")

        self._tz = QComboBox()
        from PySide6.QtCore import QTimeZone

        ids = sorted({bytes(x).decode("utf-8")
                      for x in QTimeZone.availableTimeZoneIds()})
        for tz_id in ids:
            self._tz.addItem(tz_id, tz_id)
        if "Europe/Minsk" not in ids:
            self._tz.addItem("Europe/Minsk", "Europe/Minsk")

        form.addRow(tr("Город"), self._city)
        form.addRow(tr("Широта"), self._lat)
        form.addRow(tr("Долгота"), self._lon)
        form.addRow(tr("Часовой пояс"), self._tz)
        layout.addLayout(form)

        hint = QLabel(
            tr("Для Минска: 53.9006, 27.5590, Europe/Minsk. "
            "Полярный день и ночь отмечаются отдельной строкой.")
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton(tr("Отмена"))
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        save = QPushButton(tr("Сохранить"))
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        footer.addWidget(cancel)
        footer.addWidget(save)
        layout.addLayout(footer)
        self._t = t

    def _load(self) -> None:
        self._enabled.setChecked(bool(self.settings.get("sun_enabled", True)))
        city = self.settings.get("sun_city", DEFAULT_CITY)
        idx = self._city.findData(city)
        if idx >= 0:
            self._city.setCurrentIndex(idx)
        else:
            self._city.setCurrentIndex(0)
        self._lat.setValue(float(self.settings.get("sun_lat", 53.9006)))
        self._lon.setValue(float(self.settings.get("sun_lon", 27.5590)))
        tz_id = self.settings.get("sun_tz", "Europe/Minsk")
        tz_idx = self._tz.findData(tz_id)
        if tz_idx >= 0:
            self._tz.setCurrentIndex(tz_idx)

    def _on_city(self, index: int) -> None:
        name = self._city.itemData(index)
        if not name or name not in SUN_CITIES:
            return
        lat, lon, tz = SUN_CITIES[name]
        self._lat.setValue(lat)
        self._lon.setValue(lon)
        tz_idx = self._tz.findData(tz)
        if tz_idx >= 0:
            self._tz.setCurrentIndex(tz_idx)

    def _save(self) -> None:
        city = self._city.currentData() or "custom"
        self.settings.set("sun_enabled", self._enabled.isChecked())
        self.settings.set("sun_city", city)
        self.settings.set("sun_lat", round(self._lat.value(), 4))
        self.settings.set("sun_lon", round(self._lon.value(), 4))
        self.settings.set("sun_tz", self._tz.currentData() or "UTC")
        self.accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        enable_dark_titlebar(self)
