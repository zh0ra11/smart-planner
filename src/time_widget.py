"""
time_widget.py — раздел «Время»: мировые часы, таймер, секундомер,
расчёт даты и проверка точного времени по NTP.

Часовые пояса — Qt QTimeZone, поэтому на Windows не требуется пакет tzdata.
Сеть используется только для NTP-проверки в фоновом потоке.
"""

from __future__ import annotations

import time as _time
from datetime import date, datetime, timedelta
from typing import List, Optional

from PySide6.QtCore import (
    QDate,
    QDateTime,
    QRegularExpression,
    QSize,
    Qt,
    QTime,
    QTimeZone,
    QTimer,
    Signal,
)
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from .icons import make_icon
from .recurrence import add_months, calendar_diff
from .theme import get_palette
from .widgets import EmptyState, IconButton, SegmentedControl, hline, section_title
from .i18n import plural_unit, tr, weekday_short_list

# Город и страна для популярных поясов. Остальные показываются как IANA id.
TIMEZONE_INFO: dict[str, tuple[str, str]] = {
    "Europe/Minsk": ("Минск", "Беларусь"),
    "Europe/Moscow": ("Москва", "Россия"),
    "Europe/Kyiv": ("Киев", "Украина"),
    "Europe/Warsaw": ("Варшава", "Польша"),
    "Europe/Vilnius": ("Вильнюс", "Литва"),
    "Europe/Riga": ("Рига", "Латвия"),
    "Europe/Tallinn": ("Таллин", "Эстония"),
    "Europe/Kaliningrad": ("Калининград", "Россия"),
    "Europe/Berlin": ("Берлин", "Германия"),
    "Europe/Paris": ("Париж", "Франция"),
    "Europe/London": ("Лондон", "Великобритания"),
    "Europe/Lisbon": ("Лиссабон", "Португалия"),
    "Europe/Madrid": ("Мадрид", "Испания"),
    "Europe/Rome": ("Рим", "Италия"),
    "Europe/Amsterdam": ("Амстердам", "Нидерланды"),
    "Europe/Brussels": ("Брюссель", "Бельгия"),
    "Europe/Zurich": ("Цюрих", "Швейцария"),
    "Europe/Vienna": ("Вена", "Австрия"),
    "Europe/Prague": ("Прага", "Чехия"),
    "Europe/Budapest": ("Будапешт", "Венгрия"),
    "Europe/Stockholm": ("Стокгольм", "Швеция"),
    "Europe/Oslo": ("Осло", "Норвегия"),
    "Europe/Copenhagen": ("Копенгаген", "Дания"),
    "Europe/Helsinki": ("Хельсинки", "Финляндия"),
    "Europe/Athens": ("Афины", "Греция"),
    "Europe/Istanbul": ("Стамбул", "Турция"),
    "Europe/Bucharest": ("Бухарест", "Румыния"),
    "Europe/Sofia": ("София", "Болгария"),
    "Europe/Belgrade": ("Белград", "Сербия"),
    "Europe/Zagreb": ("Загреб", "Хорватия"),
    "America/New_York": ("Нью-Йорк", "США"),
    "America/Chicago": ("Чикаго", "США"),
    "America/Denver": ("Денвер", "США"),
    "America/Los_Angeles": ("Лос-Анджелес", "США"),
    "America/Anchorage": ("Анкоридж", "США"),
    "Pacific/Honolulu": ("Гонолулу", "США"),
    "America/Toronto": ("Торонто", "Канада"),
    "America/Mexico_City": ("Мехико", "Мексика"),
    "America/Sao_Paulo": ("Сан-Паулу", "Бразилия"),
    "America/Argentina/Buenos_Aires": ("Буэнос-Айрес", "Аргентина"),
    "America/La_Paz": ("Ла-Пас", "Боливия"),
    "America/Noronha": ("Фернанду-ди-Норонья", "Бразилия"),
    "America/Bogota": ("Богота", "Колумбия"),
    "America/Phoenix": ("Финикс", "США"),
    "Atlantic/Cape_Verde": ("Прая", "Кабо-Верде"),
    "Atlantic/Reykjavik": ("Рейкьявик", "Исландия"),
    "Asia/Dubai": ("Дубай", "ОАЭ"),
    "Asia/Karachi": ("Карачи", "Пакистан"),
    "Asia/Dhaka": ("Дакка", "Бангладеш"),
    "Asia/Tokyo": ("Токио", "Япония"),
    "Asia/Shanghai": ("Шанхай", "Китай"),
    "Asia/Hong_Kong": ("Гонконг", "Китай"),
    "Asia/Singapore": ("Сингапур", "Сингапур"),
    "Asia/Seoul": ("Сеул", "Южная Корея"),
    "Asia/Kolkata": ("Дели", "Индия"),
    "Asia/Bangkok": ("Бангкок", "Таиланд"),
    "Asia/Jakarta": ("Джакарта", "Индонезия"),
    "Asia/Jerusalem": ("Иерусалим", "Израиль"),
    "Africa/Cairo": ("Каир", "Египет"),
    "Africa/Johannesburg": ("Йоханнесбург", "ЮАР"),
    "Africa/Casablanca": ("Касабланка", "Марокко"),
    "Africa/Nairobi": ("Найроби", "Кения"),
    "Australia/Sydney": ("Сидней", "Австралия"),
    "Australia/Melbourne": ("Мельбурн", "Австралия"),
    "Australia/Perth": ("Перт", "Австралия"),
    "Australia/Brisbane": ("Брисбен", "Австралия"),
    "Pacific/Auckland": ("Окленд", "Новая Зеландия"),
    "Pacific/Noumea": ("Нумеа", "Новая Каледония"),
    "Pacific/Fiji": ("Сува", "Фиджи"),
    "Pacific/Tongatapu": ("Нукуалофа", "Тонга"),
    "Pacific/Gambier": ("Гамбье", "Французская Полинезия"),
    "Pacific/Kiritimati": ("Киритимати", "Кирибати"),
    "Pacific/Pago_Pago": ("Паго-Паго", "Американское Самоа"),
    "UTC": ("UTC", ""),
}

TIMEZONE_CITIES: dict[str, str] = {
    key: city for key, (city, _country) in TIMEZONE_INFO.items()
}
TIMEZONE_COUNTRIES: dict[str, str] = {
    key: country for key, (_city, country) in TIMEZONE_INFO.items()
}

TIMEZONE_PRESETS = [
    # Порядок внутри пояса — приоритет показа: не больше трёх на пояс.
    "Europe/Minsk", "Europe/Moscow", "Europe/Kyiv", "Europe/Warsaw",
    "Europe/Berlin", "Europe/Paris", "Europe/Vilnius", "Europe/Riga",
    "Europe/Tallinn", "Europe/Kaliningrad",
    "Europe/London", "Europe/Lisbon", "Europe/Madrid", "Europe/Rome",
    "Europe/Amsterdam", "Europe/Brussels",
    "Europe/Zurich", "Europe/Vienna", "Europe/Prague", "Europe/Budapest",
    "Europe/Stockholm", "Europe/Oslo", "Europe/Copenhagen", "Europe/Helsinki",
    "Europe/Athens", "Europe/Istanbul", "Europe/Bucharest", "Europe/Sofia",
    "Europe/Belgrade", "Europe/Zagreb",
    "America/New_York", "America/Chicago", "America/Denver",
    "America/Los_Angeles", "America/Anchorage", "Pacific/Honolulu",
    "America/Toronto", "America/Mexico_City", "America/Sao_Paulo",
    "America/Argentina/Buenos_Aires", "Atlantic/Reykjavik",
    "Asia/Dubai", "Asia/Tokyo", "Asia/Shanghai", "Asia/Hong_Kong",
    "Asia/Singapore", "Asia/Seoul", "Asia/Kolkata", "Asia/Bangkok",
    "Asia/Jakarta", "Asia/Jerusalem",
    "Africa/Cairo", "Africa/Johannesburg", "Africa/Casablanca",
    "Africa/Nairobi",
    "Australia/Sydney", "Australia/Melbourne", "Australia/Perth",
    "Pacific/Auckland", "Pacific/Kiritimati", "Pacific/Pago_Pago",
    "Asia/Karachi", "Asia/Dhaka", "Australia/Brisbane", "Pacific/Noumea",
    "Pacific/Fiji", "Pacific/Tongatapu", "America/La_Paz",
    "America/Noronha", "Atlantic/Cape_Verde", "America/Phoenix",
    "Pacific/Gambier", "America/Bogota",
]

MAX_TIMEZONES_PER_OFFSET = 3
_PRESET_ORDER = {
    tz_id: index for index, tz_id in enumerate(TIMEZONE_PRESETS)
}

DEFAULT_CLOCKS = ["Europe/Minsk", "Europe/Moscow", "UTC"]

FIXED_PREFIX = "fixed:"
CUSTOM_CLOCK_ID = "__custom__"


def _parse_fixed(tz_id: str) -> Optional[tuple[int, str]]:
    """Разбирает сохранённый «свой» пояс: fixed:<секунды>:<город>."""
    if not tz_id.startswith(FIXED_PREFIX):
        return None
    parts = tz_id.split(":", 2)
    if len(parts) != 3:
        return None
    try:
        offset = int(parts[1])
    except (TypeError, ValueError):
        return None
    label = parts[2].strip()
    if not label or not (-12 * 3600 <= offset <= 14 * 3600):
        return None
    return offset, label


def _city_label(tz_id: str) -> str:
    fixed = _parse_fixed(tz_id)
    if fixed is not None:
        return fixed[1]
    return tr(TIMEZONE_CITIES.get(
        tz_id, tz_id.split("/")[-1].replace("_", " ")
    ))


def _country_label(tz_id: str) -> str:
    if _parse_fixed(tz_id) is not None:
        return ""
    return tr(TIMEZONE_COUNTRIES.get(tz_id, ""))


def _tz(tz_id: str) -> QTimeZone:
    fixed = _parse_fixed(tz_id)
    if fixed is not None:
        tz = QTimeZone(fixed[0])
        return tz if tz.isValid() else QTimeZone(b"UTC")
    tz = QTimeZone(tz_id.encode("utf-8"))
    return tz if tz.isValid() else QTimeZone(b"UTC")


def _offset_text(tz: QTimeZone, now: QDateTime) -> str:
    seconds = int(tz.offsetFromUtc(now))
    sign = "+" if seconds >= 0 else "-"
    seconds = abs(seconds)
    hours, rem = divmod(seconds, 3600)
    minutes = rem // 60
    if minutes:
        return f"UTC{sign}{hours}:{minutes:02d}"
    return f"UTC{sign}{hours}"


def offset_from_city_time(
    local_offset_seconds: int,
    local_minutes: int,
    city_minutes: int,
) -> int:
    """Смещение города по времени в нём и местному времени пользователя.

    Разница берётся по кратчайшей дуге суток, поэтому 23:00 против 01:00 —
    это −2 часа, а не +22. Результат — секунды от UTC.
    """
    diff = (city_minutes - local_minutes) * 60
    while diff > 12 * 3600:
        diff -= 24 * 3600
    while diff < -12 * 3600:
        diff += 24 * 3600
    offset = int(local_offset_seconds) + diff
    return max(-12 * 3600, min(14 * 3600, offset))


def _combo_label(tz_id: str) -> str:
    city = _city_label(tz_id)
    country = _country_label(tz_id)
    name = f"{city}, {country}" if country else city
    offset = _offset_text(_tz(tz_id), QDateTime.currentDateTime())
    return f"{name} · {offset}"


def sorted_timezone_presets(
    now: Optional[QDateTime] = None,
) -> List[str]:
    """Список городов по текущему смещению: от UTC+14 к UTC−11.

    На каждый пояс показывается не больше трёх городов; внутри пояса
    порядок задаёт ``TIMEZONE_PRESETS`` (сначала важные города). Смещение
    берётся на один и тот же момент, поэтому летнее время не перемешивает
    соседние строки.
    """
    moment = now or QDateTime.currentDateTime()
    entries = [
        (
            -int(_tz(tz_id).offsetFromUtc(moment)),
            _PRESET_ORDER[tz_id],
            tz_id,
        )
        for tz_id in TIMEZONE_PRESETS
    ]
    entries.sort()

    result: List[str] = []
    per_offset: dict[int, int] = {}
    for neg_offset, _order, tz_id in entries:
        offset = -neg_offset
        if per_offset.get(offset, 0) >= MAX_TIMEZONES_PER_OFFSET:
            continue
        per_offset[offset] = per_offset.get(offset, 0) + 1
        result.append(tz_id)
    return result


def _format_clock(ms: int, centiseconds: bool = False) -> str:
    ms = max(0, ms)
    total_seconds = ms // 1000
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    if centiseconds:
        cs = (ms % 1000) // 10
        if hours:
            return f"{hours}:{minutes:02d}:{seconds:02d}.{cs:02d}"
        return f"{minutes:02d}:{seconds:02d}.{cs:02d}"
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


class ClockRow(QFrame):
    """Строка мировых часов: город, время, дата и смещение UTC."""

    remove_requested = Signal(str)

    def __init__(self, tz_id: str, theme: str = "dark",
                 removable: bool = True, parent=None):
        super().__init__(parent)
        self.tz_id = tz_id
        self.tz = _tz(tz_id)
        self.setObjectName("ClockRow")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(50)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(11, 7, 8, 7)
        layout.setSpacing(8)

        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        self._city = QLabel(_city_label(tz_id))
        self._city.setObjectName("ClockCity")
        self._meta = QLabel()
        self._meta.setObjectName("ClockMeta")
        text.addWidget(self._city)
        text.addWidget(self._meta)
        layout.addLayout(text, 1)

        self._time = QLabel("--:--")
        self._time.setObjectName("ClockTime")
        self._time.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addWidget(self._time)

        if removable:
            btn = IconButton("x", tr("Убрать часы"), 24, 12)
            btn.clicked.connect(lambda: self.remove_requested.emit(self.tz_id))
            layout.addWidget(btn)

        self.update_time()

    def update_time(self) -> None:
        now = QDateTime.currentDateTime().toTimeZone(self.tz)
        self._time.setText(now.toString("HH:mm"))
        country = _country_label(self.tz_id)
        date_text = (
            f"{weekday_short_list()[now.date().dayOfWeek() - 1]}, "
            f"{now.date().day():02d}.{now.date().month():02d}"
        )
        offset = _offset_text(self.tz, now)
        if country:
            self._meta.setText(f"{country} · {date_text} · {offset}")
        else:
            self._meta.setText(f"{date_text} · {offset}")


class WorldClockWindow(QWidget):
    """Маленькое окно поверх остальных с выбранными часовыми поясами."""

    hidden = Signal()

    def __init__(self, tz_ids: List[str], theme: str = "dark", parent=None):
        super().__init__(parent)
        self.theme = theme
        self._tz_ids = list(tz_ids)
        self._rows: List[ClockRow] = []
        self.setWindowTitle(tr("Мировое время"))
        self.setWindowFlags(Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setMinimumWidth(240)
        self._build_ui()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)
        title = QLabel(tr("Мировое время"))
        title.setObjectName("DayTitle")
        layout.addWidget(title)
        self._container = QWidget()
        self._rows_layout = QVBoxLayout(self._container)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(4)
        layout.addWidget(self._container)
        self._rebuild()

    def set_clocks(self, tz_ids: List[str]) -> None:
        self._tz_ids = list(tz_ids)
        self._rebuild()

    def _rebuild(self) -> None:
        while self._rows_layout.count():
            item = self._rows_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._rows.clear()
        for tz_id in self._tz_ids:
            row = ClockRow(tz_id, self.theme, removable=False)
            self._rows_layout.addWidget(row)
            self._rows.append(row)
        if not self._tz_ids:
            self._rows_layout.addWidget(
                EmptyState("globe", tr("Нет часов"), tr("Добавьте пояс в приложении"))
            )

    def _tick(self) -> None:
        for row in self._rows:
            row.update_time()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._timer.start()
        self._tick()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        event.ignore()
        self.hide()
        self.hidden.emit()


class TimezoneCombo(QComboBox):
    """Комбо мировых часов: перед открытием обновляет смещения UTC."""

    about_to_show = Signal()

    def showPopup(self) -> None:  # noqa: N802
        self.about_to_show.emit()
        super().showPopup()


class CustomClockDialog(QDialog):
    """Свой город: пользователь вводит время в нём, смещение считается само."""

    def __init__(self, theme: str = "dark", parent=None):
        super().__init__(parent)
        self.theme = theme
        self._offset = 0
        self.setWindowTitle(tr("Свои часы"))
        self.setModal(True)
        self.setMinimumWidth(330)
        self._build_ui()
        self._recalc()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)

        title = QLabel(tr("Свой город"))
        title.setObjectName("DayTitle")
        layout.addWidget(title)

        hint = QLabel(
            tr("Введите город и текущее время в нём. Смещение посчитается "
            "по вашим часам — вручную UTC указывать не нужно.")
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        city_row = QHBoxLayout()
        city_row.setSpacing(8)
        city_row.addWidget(QLabel(tr("Город")))
        self._city = QLineEdit()
        self._city.setPlaceholderText(tr("Например, Лиссабон"))
        city_row.addWidget(self._city, 1)
        layout.addLayout(city_row)

        time_row = QHBoxLayout()
        time_row.setSpacing(8)
        time_row.addWidget(QLabel(tr("Время в городе")))
        self._time_edit = QTimeEdit(QTime.currentTime())
        self._time_edit.setDisplayFormat("HH:mm")
        self._time_edit.setFixedWidth(90)
        time_row.addWidget(self._time_edit)
        time_row.addStretch(1)
        layout.addLayout(time_row)

        self._result = QLabel()
        self._result.setObjectName("Muted")
        self._result.setWordWrap(True)
        layout.addWidget(self._result)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton(tr("Отмена"))
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        self._ok = QPushButton(tr("Добавить"))
        self._ok.setObjectName("Primary")
        self._ok.setDefault(True)
        self._ok.clicked.connect(self.accept)
        footer.addWidget(cancel)
        footer.addWidget(self._ok)
        layout.addLayout(footer)

        self._city.textChanged.connect(self._recalc)
        self._time_edit.timeChanged.connect(self._recalc)

    def _recalc(self) -> None:
        local = QDateTime.currentDateTime()
        local_offset = int(local.offsetFromUtc())
        local_minutes = local.time().hour() * 60 + local.time().minute()
        city_time = self._time_edit.time()
        city_minutes = city_time.hour() * 60 + city_time.minute()
        self._offset = offset_from_city_time(
            local_offset, local_minutes, city_minutes
        )
        local_text = _offset_text(QTimeZone(local_offset), local)
        city_text = _offset_text(QTimeZone(self._offset), local)
        diff_minutes = (self._offset - local_offset) // 60
        sign = "+" if diff_minutes >= 0 else "−"
        hours, minutes = divmod(abs(diff_minutes), 60)
        diff_text = tr("{sign}{hours} ч").format(sign=sign, hours=hours)
        if minutes:
            diff_text += tr(" {minutes} мин").format(minutes=f"{minutes:02d}")
        self._result.setText(
            tr("Ваш пояс: {local}. В городе: {city} (разница {diff}).").format(
                local=local_text, city=city_text, diff=diff_text
            )
        )
        self._ok.setEnabled(bool(self._city.text().strip()))

    def values(self) -> tuple[str, int]:
        return self._city.text().strip(), self._offset

    def accept(self) -> None:  # noqa: N802 (Qt API)
        if not self._city.text().strip():
            return
        self._recalc()
        super().accept()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        from .theme import enable_dark_titlebar

        enable_dark_titlebar(self)

    @classmethod
    def get_clock(
        cls, parent: Optional[QWidget], theme: str = "dark"
    ) -> Optional[tuple[str, int]]:
        dlg = cls(theme, parent)
        if dlg.exec() == QDialog.Accepted:
            return dlg.values()
        return None


class TimeWidget(QWidget):
    """Три инструмента: мировые часы, таймер, секундомер."""

    timer_finished = Signal(str)
    focus_mode_changed = Signal(bool)
    detach_requested = Signal(str)

    def __init__(self, settings=None, theme: str = "dark", parent=None):
        super().__init__(parent)
        self.settings = settings
        self.theme = theme
        self._mini: Optional[WorldClockWindow] = None
        self._clock_ids: List[str] = []
        self._clock_rows: List[ClockRow] = []

        # Таймер
        self._timer_running = False
        self._timer_remaining_ms = 5 * 60 * 1000
        self._timer_deadline = 0.0
        self._bound_event_id: Optional[str] = None
        self._bound_event_title = ""
        self._focus_active = False

        # Помодоро
        self._pomo_active = False
        self._pomo_running = False
        self._pomo_phase = "work"
        self._pomo_remaining_ms = 25 * 60 * 1000
        self._pomo_deadline = 0.0
        self._pomo_cycles = 0

        # Секундомер
        self._sw_running = False
        self._sw_elapsed_ms = 0
        self._sw_started = 0.0

        self._build_ui()
        self._load()
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(1000)
        self._tick_timer.timeout.connect(self._tick_clocks)
        self._tick_timer.start()
        self._timer_tick = QTimer(self)
        self._timer_tick.setInterval(100)
        self._timer_tick.timeout.connect(self._on_timer_tick)
        self._pomo_tick = QTimer(self)
        self._pomo_tick.setInterval(200)
        self._pomo_tick.timeout.connect(self._on_pomodoro_tick)
        self._sw_tick = QTimer(self)
        self._sw_tick.setInterval(50)
        self._sw_tick.timeout.connect(self._on_stopwatch_tick)

    # ─── UI ─────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 10)
        layout.setSpacing(8)

        self._tabs = SegmentedControl(
            [tr("Часы"), tr("Таймер"), tr("Секундомер"), tr("Помодоро")], small=True
        )
        self._tabs.currentChanged.connect(self._on_tab_change)
        self._tabs.middleClicked.connect(self._on_tab_middle_clicked)
        layout.addWidget(self._tabs)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_clocks_page())
        self._stack.addWidget(self._build_timer_page())
        self._stack.addWidget(self._build_stopwatch_page())
        self._stack.addWidget(self._build_pomodoro_page())
        layout.addWidget(self._stack, 1)
        layout.addWidget(self._build_date_calc())
        layout.addWidget(self._build_ntp_status())

    def _build_clocks_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(7)

        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(section_title(tr("Мировое время")))
        head.addStretch(1)
        self._order_btn = QPushButton()
        self._order_btn.setObjectName("Pill")
        self._order_btn.setCheckable(True)
        self._order_btn.setFixedSize(28, 28)
        self._order_btn.setCursor(Qt.PointingHandCursor)
        self._order_btn.setAccessibleName(tr("Порядок часов"))
        self._order_btn.setStyleSheet("padding: 4px;")
        self._order_btn.setToolTip(
            tr("Разрешить перетаскивание часов мышью. Повторное нажатие фиксирует.")
        )
        self._order_btn.setIcon(make_icon("clip", get_palette(self.theme)["text_muted"], 15))
        self._order_btn.toggled.connect(self._set_reorder_mode)
        head.addWidget(self._order_btn)
        self._mini_btn = QPushButton(tr("Мини-окно"))
        self._mini_btn.setObjectName("Pill")
        self._mini_btn.setCursor(Qt.PointingHandCursor)
        self._mini_btn.setToolTip(tr("Показывать часы в отдельном окне поверх всех"))
        self._mini_btn.clicked.connect(self._toggle_mini)
        head.addWidget(self._mini_btn)
        layout.addLayout(head)

        self._clocks_list = QListWidget()
        self._clocks_list.setObjectName("ClocksList")
        self._clocks_list.setFrameShape(QFrame.NoFrame)
        self._clocks_list.setSelectionMode(QAbstractItemView.NoSelection)
        self._clocks_list.setFocusPolicy(Qt.NoFocus)
        self._clocks_list.setVerticalScrollMode(
            QAbstractItemView.ScrollPerPixel
        )
        self._clocks_list.setSpacing(5)
        self._clocks_list.setDragDropMode(QAbstractItemView.NoDragDrop)
        self._clocks_list.setDefaultDropAction(Qt.MoveAction)
        self._clocks_list.model().rowsMoved.connect(self._on_clocks_reordered)
        layout.addWidget(self._clocks_list, 1)

        self._clocks_empty = EmptyState(
            "globe", tr("Нет часов"), tr("Добавьте часовой пояс ниже")
        )
        self._clocks_empty.hide()
        layout.addWidget(self._clocks_empty, 1)

        add_row = QHBoxLayout()
        add_row.setSpacing(6)
        self._add_combo = TimezoneCombo()
        self._add_combo.about_to_show.connect(self._fill_timezone_combo)
        self._fill_timezone_combo()
        add_row.addWidget(self._add_combo, 1)
        add = QPushButton(tr("Добавить"))
        add.setObjectName("Pill")
        add.setCursor(Qt.PointingHandCursor)
        add.clicked.connect(self._add_clock)
        add_row.addWidget(add)
        layout.addLayout(add_row)
        return page

    def _build_date_calc(self) -> QWidget:
        box = QFrame()
        box.setObjectName("DateCalc")
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(5)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(4)
        head.addWidget(section_title(tr("Расчёт даты")))
        head.addStretch(1)
        calc_reset = QPushButton(tr("Сброс"))
        calc_reset.setObjectName("Ghost")
        calc_reset.setProperty("mini", True)
        calc_reset.setCursor(Qt.PointingHandCursor)
        calc_reset.setFixedHeight(16)
        calc_reset.setMinimumWidth(0)
        calc_reset.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        calc_reset.setToolTip(
            tr("Обнулить минуты, часы, дни, месяцы и годы и вернуть дату на сегодня")
        )
        calc_reset.clicked.connect(self._calc_reset)
        head.addWidget(calc_reset, 0, Qt.AlignTop | Qt.AlignRight)
        self._calc_reset_btn = calc_reset
        layout.addLayout(head)

        # Группа 1: сдвиг от текущего времени.
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(5)
        grid.setVerticalSpacing(2)
        self._calc_fields = {}
        for column, (label, key) in enumerate((
            (tr("Минута"), "minutes"),
            (tr("Час"), "hours"),
            (tr("День"), "days"),
            (tr("Месяц"), "months"),
            (tr("Год"), "years"),
        )):
            caption = QLabel(label)
            caption.setObjectName("Faint")
            caption.setAlignment(Qt.AlignCenter)
            grid.addWidget(caption, 0, column)
            edit = QLineEdit()
            edit.setPlaceholderText("0")
            edit.setMaxLength(4)
            edit.setMinimumWidth(38)
            edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            edit.setAlignment(Qt.AlignCenter)
            edit.setValidator(
                QRegularExpressionValidator(QRegularExpression(r"\d{0,4}"), self)
            )
            edit.setToolTip(tr("Пустое поле считается нулём"))
            grid.addWidget(edit, 1, column)
            grid.setColumnStretch(column, 1)
            self._calc_fields[key] = edit
        layout.addLayout(grid)

        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(5)
        past = QPushButton(tr("Было до"))
        past.setObjectName("Pill")
        past.setCursor(Qt.PointingHandCursor)
        past.setMinimumWidth(0)
        past.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        past.setToolTip(tr("Вычесть минуты, часы, дни, месяцы и годы из текущего времени"))
        past.clicked.connect(self._calc_past)
        buttons.addWidget(past, 1)
        self._calc_past_btn = past

        future = QPushButton(tr("Будет после"))
        future.setObjectName("Pill")
        future.setCursor(Qt.PointingHandCursor)
        future.setMinimumWidth(0)
        future.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        future.setToolTip(tr("Прибавить минуты, часы, дни, месяцы и годы к текущему времени"))
        future.clicked.connect(self._calc_future)
        buttons.addWidget(future, 1)
        self._calc_future_btn = future
        layout.addLayout(buttons)

        divider = hline()
        divider.setObjectName("CalcDivider")
        layout.addWidget(divider)
        self._calc_divider = divider

        # Группа 2: дата и прошедшее от неё время — одной строкой.
        date_row = QHBoxLayout()
        date_row.setContentsMargins(0, 0, 0, 0)
        date_row.setSpacing(5)
        date_caption = QLabel(tr("Дата"))
        date_caption.setObjectName("Faint")
        date_row.addWidget(date_caption, 0, Qt.AlignVCenter)
        self._calc_date_label = date_caption
        self._calc_date = QDateEdit(QDate.currentDate())
        self._calc_date.setCalendarPopup(True)
        self._calc_date.setDisplayFormat("dd.MM.yyyy")
        self._calc_date.setMinimumWidth(120)
        self._calc_date.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        date_tip = tr("Дата для «Прошло времени»")
        self._calc_date.setToolTip(date_tip)
        self._calc_date.setAccessibleName(date_tip)
        date_row.addWidget(self._calc_date, 1)

        elapsed = QPushButton(tr("Прошло времени"))
        elapsed.setObjectName("Pill")
        elapsed.setCursor(Qt.PointingHandCursor)
        elapsed.setMinimumWidth(0)
        elapsed.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        elapsed.setToolTip(tr("Сколько прошло от выбранной даты до сегодня"))
        elapsed.clicked.connect(self._calc_elapsed)
        date_row.addWidget(elapsed, 1)
        layout.addLayout(date_row)
        self._calc_elapsed_btn = elapsed

        self._calc_result = QLabel(tr("Введите значения и нажмите кнопку."))
        self._calc_result.setObjectName("Muted")
        self._calc_result.setWordWrap(True)
        layout.addWidget(self._calc_result)
        return box

    @staticmethod
    def _field_value(edit: QLineEdit) -> int:
        text = edit.text().strip()
        try:
            return min(9999, max(0, int(text))) if text else 0
        except ValueError:
            return 0

    def _calc_offsets(self) -> tuple[int, int, int, int, int]:
        return tuple(
            self._field_value(self._calc_fields[key])
            for key in ("minutes", "hours", "days", "months", "years")
        )

    @staticmethod
    def _shift_datetime(
        moment: datetime,
        minutes: int = 0,
        hours: int = 0,
        days: int = 0,
        months: int = 0,
        years: int = 0,
    ) -> datetime:
        shifted = add_months(moment, years * 12 + months)
        return shifted + timedelta(
            days=days, hours=hours, minutes=minutes
        )

    def _calc_reset(self) -> None:
        """Обнулить поля расчёта и вернуть дату «Прошло времени» на сегодня."""
        for edit in self._calc_fields.values():
            edit.setText("0")
        self._calc_date.setDate(QDate.currentDate())
        self._calc_result.setText(tr("Введите значения и нажмите кнопку."))

    def _calc_past(self) -> None:
        minutes, hours, days, months, years = self._calc_offsets()
        try:
            moment = self._shift_datetime(
                datetime.now(),
                minutes=-minutes,
                hours=-hours,
                days=-days,
                months=-months,
                years=-years,
            )
        except (ValueError, OverflowError):
            self._calc_result.setText(tr("Слишком большой интервал."))
            return
        self._calc_result.setText(
            tr("Было до: {value}").format(value=moment.strftime('%H:%M, %d.%m.%Y'))
        )

    def _calc_future(self) -> None:
        minutes, hours, days, months, years = self._calc_offsets()
        try:
            moment = self._shift_datetime(
                datetime.now(),
                minutes=minutes,
                hours=hours,
                days=days,
                months=months,
                years=years,
            )
        except (ValueError, OverflowError):
            self._calc_result.setText(tr("Слишком большой интервал."))
            return
        self._calc_result.setText(
            tr("Будет после: {value}").format(value=moment.strftime('%H:%M, %d.%m.%Y'))
        )

    def _calc_elapsed(self) -> None:
        qdate = self._calc_date.date()
        start = date(qdate.year(), qdate.month(), qdate.day())
        today = date.today()
        if start > today:
            self._calc_result.setText(tr("Дата ещё не наступила."))
            return
        diff = calendar_diff(start, today)
        if diff is None:
            self._calc_result.setText(tr("Дата ещё не наступила."))
            return
        years, months, days = diff
        parts = []
        for value, one, few, many in (
            (years, "год", "года", "лет"),
            (months, "месяц", "месяца", "месяцев"),
            (days, "день", "дня", "дней"),
        ):
            if value:
                parts.append(f"{value} {plural_unit(value, one, few, many)}")
        text = " ".join(parts) if parts else tr("0 дней")
        self._calc_result.setText(tr("Прошло времени: {value}").format(value=text))

    @staticmethod
    def _plural(value: int, one: str, few: str, many: str) -> str:
        value = abs(int(value))
        if value % 10 == 1 and value % 100 != 11:
            return one
        if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
            return few
        return many

    def _build_ntp_status(self) -> QWidget:
        self._ntp_label = QLabel(tr("Точное время: ещё не проверялось"))
        self._ntp_label.setObjectName("NtpStatus")
        self._ntp_label.setProperty("level", "muted")
        self._ntp_label.setWordWrap(True)
        self._ntp_label.setMinimumHeight(36)
        self._ntp_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        return self._ntp_label

    def set_ntp_status(self, text: str, level: str = "muted") -> None:
        """Показать результат проверки NTP в чёрном поле."""
        if not hasattr(self, "_ntp_label"):
            return
        self._ntp_label.setText(text)
        self._ntp_label.setProperty("level", level)
        self._ntp_label.style().unpolish(self._ntp_label)
        self._ntp_label.style().polish(self._ntp_label)

    def _fill_timezone_combo(self) -> None:
        combo = self._add_combo
        previous = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for tz_id in sorted_timezone_presets():
            combo.addItem(_combo_label(tz_id), tz_id)
        combo.addItem(tr("Свой город / указать время…"), CUSTOM_CLOCK_ID)
        if previous:
            index = combo.findData(previous)
            if index >= 0:
                combo.setCurrentIndex(index)
        combo.blockSignals(False)

    def _build_timer_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(9)
        layout.addStretch(1)

        self._timer_label = QLabel("05:00")
        self._timer_label.setObjectName("TimeBig")
        self._timer_label.setAlignment(Qt.AlignCenter)
        self._timer_label.setFixedHeight(78)
        layout.addWidget(self._timer_label)

        presets = QHBoxLayout()
        presets.setSpacing(5)
        for minutes in (5, 15, 30, 60):
            btn = QPushButton(tr("{minutes} мин").format(minutes=minutes))
            btn.setObjectName("Pill")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, m=minutes: self._set_timer_preset(m))
            presets.addWidget(btn)
        layout.addLayout(presets)

        custom = QHBoxLayout()
        custom.setSpacing(6)
        custom.addWidget(QLabel(tr("Своё время")))
        self._timer_min = QSpinBox()
        self._timer_min.setRange(0, 999)
        self._timer_min.setSuffix(tr(" мин"))
        self._timer_min.setValue(5)
        self._timer_min.valueChanged.connect(self._on_timer_inputs)
        self._timer_sec = QSpinBox()
        self._timer_sec.setRange(0, 59)
        self._timer_sec.setSuffix(tr(" с"))
        self._timer_sec.valueChanged.connect(self._on_timer_inputs)
        custom.addWidget(self._timer_min)
        custom.addWidget(self._timer_sec)
        custom.addStretch(1)
        layout.addLayout(custom)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self._timer_start_btn = QPushButton(tr("Старт"))
        self._timer_start_btn.setObjectName("Primary")
        self._timer_start_btn.clicked.connect(self._timer_start_pause)
        reset = QPushButton(tr("Сброс"))
        reset.setObjectName("Ghost")
        reset.clicked.connect(self._timer_reset)
        actions.addWidget(self._timer_start_btn, 1)
        actions.addWidget(reset)
        layout.addLayout(actions)

        self._focus_check = QCheckBox(tr("Не беспокоить во время таймера"))
        self._focus_check.setToolTip(
            tr("Напоминания о событиях не будут появляться, пока идёт отсчёт.")
        )
        layout.addWidget(self._focus_check)
        layout.addStretch(1)
        return page

    def _build_pomodoro_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(8)

        self._pomo_phase_lbl = QLabel(tr("Работа"))
        self._pomo_phase_lbl.setObjectName("TimerPhase")
        self._pomo_phase_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._pomo_phase_lbl)

        self._pomo_label = QLabel("25:00")
        self._pomo_label.setObjectName("TimeBig")
        self._pomo_label.setAlignment(Qt.AlignCenter)
        self._pomo_label.setFixedHeight(78)
        layout.addWidget(self._pomo_label)

        settings_row = QHBoxLayout()
        settings_row.setSpacing(6)
        settings_row.addWidget(QLabel(tr("Работа")))
        self._pomo_work = QSpinBox()
        self._pomo_work.setRange(1, 180)
        self._pomo_work.setSuffix(tr(" мин"))
        self._pomo_work.setValue(25)
        self._pomo_work.valueChanged.connect(self._on_pomodoro_inputs)
        settings_row.addWidget(self._pomo_work, 1)
        settings_row.addWidget(QLabel(tr("Отдых")))
        self._pomo_rest = QSpinBox()
        self._pomo_rest.setRange(1, 60)
        self._pomo_rest.setSuffix(tr(" мин"))
        self._pomo_rest.setValue(5)
        self._pomo_rest.valueChanged.connect(self._on_pomodoro_inputs)
        settings_row.addWidget(self._pomo_rest, 1)
        layout.addLayout(settings_row)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self._pomo_start_btn = QPushButton(tr("Старт"))
        self._pomo_start_btn.setObjectName("Primary")
        self._pomo_start_btn.clicked.connect(self._pomodoro_start_pause)
        skip = QPushButton(tr("Пропустить"))
        skip.setObjectName("Pill")
        skip.clicked.connect(self._pomodoro_skip)
        reset = QPushButton(tr("Сброс"))
        reset.setObjectName("Ghost")
        reset.clicked.connect(self._pomodoro_reset)
        actions.addWidget(self._pomo_start_btn, 1)
        actions.addWidget(skip)
        actions.addWidget(reset)
        layout.addLayout(actions)

        self._pomo_cycles_lbl = QLabel(tr("Кругов: 0"))
        self._pomo_cycles_lbl.setObjectName("Muted")
        self._pomo_cycles_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._pomo_cycles_lbl)

        hint = QLabel(
            tr("После работы автоматически начинается отдых, после отдыха — "
            "следующий круг.")
        )
        hint.setObjectName("Faint")
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)
        return page

    def _build_stopwatch_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(9)

        self._sw_label = QLabel("00:00.00")
        self._sw_label.setObjectName("TimeBig")
        self._sw_label.setAlignment(Qt.AlignCenter)
        self._sw_label.setFixedHeight(78)
        layout.addWidget(self._sw_label)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self._sw_start_btn = QPushButton(tr("Старт"))
        self._sw_start_btn.setObjectName("Primary")
        self._sw_start_btn.clicked.connect(self._sw_start_pause)
        lap = QPushButton(tr("Круг"))
        lap.setObjectName("Pill")
        lap.clicked.connect(self._sw_lap)
        reset = QPushButton(tr("Сброс"))
        reset.setObjectName("Ghost")
        reset.clicked.connect(self._sw_reset)
        actions.addWidget(self._sw_start_btn, 1)
        actions.addWidget(lap)
        actions.addWidget(reset)
        layout.addLayout(actions)

        self._laps_hint = QLabel(tr("Круги появятся после старта"))
        self._laps_hint.setObjectName("Muted")
        self._laps_hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._laps_hint)

        self._laps = QListWidget()
        self._laps.setObjectName("Laps")
        self._laps.setMaximumHeight(150)
        self._laps.hide()
        layout.addWidget(self._laps)
        layout.addStretch(1)
        return page

    # ─── Данные ─────────────────────────────────────────────────────────────

    def _load(self) -> None:
        clock_ids = []
        if self.settings is not None:
            raw = self.settings.get("world_clocks", DEFAULT_CLOCKS)
            if isinstance(raw, list):
                clock_ids = [x for x in raw if isinstance(x, str) and _tz(x).isValid()]
        if not clock_ids:
            clock_ids = list(DEFAULT_CLOCKS)
        self._clock_ids = clock_ids
        self._rebuild_clocks()
        try:
            idx = int(self.settings.get("time_tab", 0)) if self.settings else 0
        except (TypeError, ValueError):
            idx = 0
        idx = max(0, min(3, idx))
        self._tabs.setCurrentIndex(idx)
        self._stack.setCurrentIndex(idx)

        if self.settings is not None:
            try:
                work = int(self.settings.get("pomodoro_work", 25))
            except (TypeError, ValueError):
                work = 25
            try:
                rest = int(self.settings.get("pomodoro_rest", 5))
            except (TypeError, ValueError):
                rest = 5
            self._pomo_work.setValue(max(1, min(180, work)))
            self._pomo_rest.setValue(max(1, min(60, rest)))
        self._pomo_remaining_ms = self._pomo_work.value() * 60 * 1000
        self._pomo_label.setText(_format_clock(self._pomo_remaining_ms))

    def _save_clocks(self) -> None:
        if self.settings is not None:
            self.settings.set("world_clocks", list(self._clock_ids))
        if self._mini is not None:
            self._mini.set_clocks(self._clock_ids)

    def _rebuild_clocks(self) -> None:
        for row in self._clock_rows:
            row.deleteLater()
        self._clock_rows.clear()
        self._clocks_list.blockSignals(True)
        self._clocks_list.clear()
        for tz_id in self._clock_ids:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, tz_id)
            item.setSizeHint(QSize(0, 54))
            item.setFlags(
                Qt.ItemIsEnabled
                | Qt.ItemIsSelectable
                | Qt.ItemIsDragEnabled
                | Qt.ItemIsDropEnabled
            )
            self._clocks_list.addItem(item)
            row = ClockRow(tz_id, self.theme)
            row.remove_requested.connect(self._remove_clock)
            if self._order_btn.isChecked():
                row.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            self._clocks_list.setItemWidget(item, row)
            self._clock_rows.append(row)
        self._clocks_list.blockSignals(False)
        has_clocks = bool(self._clock_ids)
        self._clocks_list.setVisible(has_clocks)
        self._clocks_empty.setVisible(not has_clocks)

    def _on_clocks_reordered(self, *_args) -> None:
        order = [
            self._clocks_list.item(index).data(Qt.UserRole)
            for index in range(self._clocks_list.count())
            if self._clocks_list.item(index).data(Qt.UserRole)
        ]
        if order and order != self._clock_ids:
            self._clock_ids = order
            self._save_clocks()
        self._clocks_list.clearSelection()

    def _set_reorder_mode(self, active: bool) -> None:
        palette = get_palette(self.theme)
        self._order_btn.setIcon(
            make_icon(
                "clip",
                palette["accent"] if active else palette["text_muted"],
                15,
            )
        )
        self._order_btn.setToolTip(
            tr("Перетащите часы мышью, затем нажмите скрепку ещё раз.")
            if active else
            tr("Разрешить перетаскивание часов мышью. Повторное нажатие фиксирует.")
        )
        self._clocks_list.setDragDropMode(
            QAbstractItemView.InternalMove if active
            else QAbstractItemView.NoDragDrop
        )
        self._clocks_list.setSelectionMode(
            QAbstractItemView.SingleSelection if active
            else QAbstractItemView.NoSelection
        )
        self._clocks_list.setDragEnabled(active)
        self._clocks_list.setAcceptDrops(active)
        self._clocks_list.setDropIndicatorShown(active)
        self._clocks_list.setCursor(
            Qt.OpenHandCursor if active else Qt.ArrowCursor
        )
        self._clocks_list.setToolTip(
            tr("Перетащите строку, чтобы изменить порядок") if active else ""
        )
        for row in self._clock_rows:
            row.setAttribute(Qt.WA_TransparentForMouseEvents, active)

    def _add_clock(self) -> None:
        tz_id = self._add_combo.currentData()
        if tz_id == CUSTOM_CLOCK_ID:
            self._add_custom_clock()
            return
        if not tz_id or tz_id in self._clock_ids:
            return
        self._clock_ids.append(tz_id)
        self._save_clocks()
        self._rebuild_clocks()

    def _add_custom_clock(self) -> None:
        picked = CustomClockDialog.get_clock(self, self.theme)
        if not picked:
            return
        label, offset = picked
        tz_id = f"{FIXED_PREFIX}{offset}:{label}"
        if tz_id in self._clock_ids:
            return
        self._clock_ids.append(tz_id)
        self._save_clocks()
        self._rebuild_clocks()
        self._add_combo.setCurrentIndex(0)

    def _remove_clock(self, tz_id: str) -> None:
        if tz_id in self._clock_ids:
            self._clock_ids.remove(tz_id)
            self._save_clocks()
            self._rebuild_clocks()

    def _tick_clocks(self) -> None:
        for row in self._clock_rows:
            row.update_time()

    def _toggle_mini(self) -> None:
        if self._mini is None:
            self._mini = WorldClockWindow(self._clock_ids, self.theme, parent=None)
            self._mini.hidden.connect(self._sync_mini_button)
        if self._mini.isVisible():
            self._mini.hide()
        else:
            self._mini.set_clocks(self._clock_ids)
            self._mini.show()
            self._mini.raise_()
        self._sync_mini_button()

    def _sync_mini_button(self) -> None:
        active = self._mini is not None and self._mini.isVisible()
        self._mini_btn.setText(tr("Скрыть мини-окно") if active else tr("Мини-окно"))
        self._mini_btn.setToolTip(
            tr("Мини-окно открыто поверх всех окон") if active
            else tr("Показывать часы в отдельном окне поверх всех")
        )

    def _on_tab_change(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        if self.settings is not None:
            self.settings.set("time_tab", index)

    def _on_tab_middle_clicked(self, index: int) -> None:
        modes = ("clocks", "timer", "stopwatch", "pomodoro")
        if 0 <= index < len(modes):
            self.detach_requested.emit("time:" + modes[index])

    # ─── Таймер ─────────────────────────────────────────────────────────────

    def _timer_total_ms(self) -> int:
        return (self._timer_min.value() * 60 + self._timer_sec.value()) * 1000

    def _on_timer_inputs(self) -> None:
        if self._timer_running:
            return
        self._timer_remaining_ms = self._timer_total_ms()
        self._timer_label.setText(_format_clock(self._timer_remaining_ms))
        self._timer_start_btn.setEnabled(self._timer_remaining_ms > 0)

    def _set_timer_preset(self, minutes: int) -> None:
        self._timer_min.setValue(minutes)
        self._timer_sec.setValue(0)
        self._timer_reset()

    def _timer_start_pause(self) -> None:
        if self._timer_running:
            self._timer_remaining_ms = max(
                0, int((self._timer_deadline - _time.monotonic()) * 1000)
            )
            self._timer_running = False
            self._timer_tick.stop()
            self._timer_start_btn.setText(tr("Продолжить"))
            self._set_focus(False)
            return
        if self._timer_remaining_ms <= 0:
            return
        self._timer_deadline = _time.monotonic() + self._timer_remaining_ms / 1000
        self._timer_running = True
        self._timer_tick.start()
        self._timer_start_btn.setText(tr("Пауза"))
        if self._focus_check.isChecked():
            self._set_focus(True)

    def _timer_reset(self) -> None:
        self._timer_running = False
        self._timer_tick.stop()
        self._set_focus(False)
        self._bound_event_id = None
        self._bound_event_title = ""
        self._timer_remaining_ms = self._timer_total_ms()
        self._timer_label.setText(_format_clock(self._timer_remaining_ms))
        self._timer_start_btn.setText(tr("Старт"))
        self._timer_start_btn.setEnabled(self._timer_remaining_ms > 0)

    def _on_timer_tick(self) -> None:
        if not self._timer_running:
            return
        remaining = int((self._timer_deadline - _time.monotonic()) * 1000)
        self._timer_remaining_ms = max(0, remaining)
        self._timer_label.setText(_format_clock(self._timer_remaining_ms))
        if remaining <= 0:
            self._timer_running = False
            self._timer_tick.stop()
            self._timer_remaining_ms = 0
            self._timer_label.setText("00:00")
            self._timer_start_btn.setText(tr("Старт"))
            self._timer_start_btn.setEnabled(False)
            self._set_focus(False)
            if self._bound_event_title:
                message = tr("Таймер: «{title}» завершён").format(
                    title=self._bound_event_title
                )
            else:
                message = tr("Таймер завершён")
            self.timer_finished.emit(message)

    def start_timer_for_event(self, event) -> None:
        """Запускает обратный отсчёт на длительность события."""
        minutes = event.duration_minutes or 60
        minutes = max(1, min(999, int(minutes)))
        self._set_timer_preset(minutes)
        self._bound_event_id = event.id
        self._bound_event_title = event.title
        self._select_tab(1)
        self._timer_start_pause()

    def extend_current(self, minutes: int = 5) -> None:
        """Продлевает текущий таймер (кнопка «Ещё 5 минут»)."""
        if self._pomo_active:
            self._pomodoro_extend(minutes)
            return
        minutes = max(1, min(999, int(minutes)))
        if self._timer_running:
            self._timer_deadline += minutes * 60
            self._timer_remaining_ms = max(
                0, int((self._timer_deadline - _time.monotonic()) * 1000)
            )
            self._timer_label.setText(_format_clock(self._timer_remaining_ms))
            return
        self._timer_min.setValue(minutes)
        self._timer_sec.setValue(0)
        # Если спинбоксы уже стояли на 5:00, valueChanged не сработает —
        # пересчитываем остаток и включаем «Старт» явно.
        self._on_timer_inputs()
        self._timer_start_pause()

    def _select_tab(self, index: int) -> None:
        index = max(0, min(3, index))
        self._tabs.setCurrentIndex(index)
        self._stack.setCurrentIndex(index)
        if self.settings is not None:
            self.settings.set("time_tab", index)

    def _set_focus(self, active: bool) -> None:
        active = bool(active)
        if active == self._focus_active:
            return
        self._focus_active = active
        self.focus_mode_changed.emit(active)

    # ─── Помодоро ───────────────────────────────────────────────────────────

    def _pomodoro_work_ms(self) -> int:
        return max(1, self._pomo_work.value()) * 60 * 1000

    def _pomodoro_rest_ms(self) -> int:
        return max(1, self._pomo_rest.value()) * 60 * 1000

    def _pomodoro_phase_ms(self) -> int:
        return (
            self._pomodoro_work_ms()
            if self._pomo_phase == "work"
            else self._pomodoro_rest_ms()
        )

    def _on_pomodoro_inputs(self) -> None:
        if self.settings is not None:
            self.settings.set("pomodoro_work", self._pomo_work.value())
            self.settings.set("pomodoro_rest", self._pomo_rest.value())
        if not self._pomo_active:
            self._pomo_remaining_ms = self._pomodoro_phase_ms()
            self._pomo_label.setText(_format_clock(self._pomo_remaining_ms))

    def _pomodoro_start_pause(self) -> None:
        if self._pomo_running:
            self._pomo_remaining_ms = max(
                0, int((self._pomo_deadline - _time.monotonic()) * 1000)
            )
            self._pomo_running = False
            self._pomo_tick.stop()
            self._pomo_start_btn.setText(tr("Продолжить"))
            self._pomo_phase_lbl.setText(
                tr("Работа · пауза") if self._pomo_phase == "work" else tr("Отдых · пауза")
            )
            return
        if not self._pomo_active:
            self._pomo_active = True
            self._pomo_phase = "work"
            self._pomo_remaining_ms = self._pomodoro_work_ms()
        if self._pomo_remaining_ms <= 0:
            self._pomo_remaining_ms = self._pomodoro_phase_ms()
        self._pomo_deadline = (
            _time.monotonic() + self._pomo_remaining_ms / 1000
        )
        self._pomo_running = True
        self._pomo_tick.start()
        self._pomo_start_btn.setText(tr("Пауза"))
        self._pomo_phase_lbl.setText(
            tr("Работа") if self._pomo_phase == "work" else tr("Отдых")
        )
        self._pomo_label.setText(_format_clock(self._pomo_remaining_ms))

    def _pomodoro_skip(self) -> None:
        if not self._pomo_active:
            return
        self._pomodoro_advance(completed=False)

    def _pomodoro_reset(self) -> None:
        self._pomo_active = False
        self._pomo_running = False
        self._pomo_tick.stop()
        self._pomo_phase = "work"
        self._pomo_cycles = 0
        self._pomo_remaining_ms = self._pomodoro_work_ms()
        self._pomo_label.setText(_format_clock(self._pomo_remaining_ms))
        self._pomo_phase_lbl.setText(tr("Работа"))
        self._pomo_start_btn.setText(tr("Старт"))
        self._pomo_cycles_lbl.setText(tr("Кругов: 0"))

    def _on_pomodoro_tick(self) -> None:
        if not self._pomo_running:
            return
        remaining = int((self._pomo_deadline - _time.monotonic()) * 1000)
        self._pomo_remaining_ms = max(0, remaining)
        self._pomo_label.setText(_format_clock(self._pomo_remaining_ms))
        if remaining <= 0:
            self._pomodoro_advance(completed=True)

    def _pomodoro_advance(self, completed: bool) -> None:
        if self._pomo_phase == "work":
            if completed:
                self._pomo_cycles += 1
            self._pomo_phase = "rest"
            message = tr("Помодоро: работа завершена — перерыв {minutes} мин").format(
                minutes=self._pomo_rest.value()
            )
        else:
            self._pomo_phase = "work"
            message = tr("Помодоро: перерыв окончен — работа {minutes} мин").format(
                minutes=self._pomo_work.value()
            )

        self._pomo_active = True
        self._pomo_running = True
        self._pomo_remaining_ms = self._pomodoro_phase_ms()
        self._pomo_deadline = (
            _time.monotonic() + self._pomo_remaining_ms / 1000
        )
        self._pomo_tick.start()
        self._pomo_label.setText(_format_clock(self._pomo_remaining_ms))
        self._pomo_phase_lbl.setText(
            tr("Работа") if self._pomo_phase == "work" else tr("Отдых")
        )
        self._pomo_start_btn.setText(tr("Пауза"))
        self._pomo_cycles_lbl.setText(
            tr("Кругов: {count}").format(count=self._pomo_cycles)
        )
        self.timer_finished.emit(message)

    def _pomodoro_extend(self, minutes: int = 5) -> None:
        extra = max(1, int(minutes)) * 60 * 1000
        if not self._pomo_active:
            self._pomo_active = True
            self._pomo_phase = "work"
            self._pomo_remaining_ms = self._pomodoro_work_ms()
        self._pomo_remaining_ms += extra
        self._pomo_deadline = (
            _time.monotonic() + self._pomo_remaining_ms / 1000
        )
        self._pomo_running = True
        self._pomo_tick.start()
        self._pomo_start_btn.setText(tr("Пауза"))
        self._pomo_label.setText(_format_clock(self._pomo_remaining_ms))

    # ─── Секундомер ─────────────────────────────────────────────────────────

    def _sw_start_pause(self) -> None:
        if self._sw_running:
            self._sw_elapsed_ms += int((_time.monotonic() - self._sw_started) * 1000)
            self._sw_running = False
            self._sw_tick.stop()
            self._sw_start_btn.setText(tr("Продолжить"))
            return
        self._sw_started = _time.monotonic()
        self._sw_running = True
        self._sw_tick.start()
        self._sw_start_btn.setText(tr("Пауза"))

    def _sw_reset(self) -> None:
        self._sw_running = False
        self._sw_tick.stop()
        self._sw_elapsed_ms = 0
        self._sw_label.setText("00:00.00")
        self._sw_start_btn.setText(tr("Старт"))
        self._laps.clear()
        self._laps.hide()
        self._laps_hint.show()

    def _sw_lap(self) -> None:
        if not self._sw_running:
            return
        total = self._sw_elapsed_ms + int(
            (_time.monotonic() - self._sw_started) * 1000
        )
        self._laps.insertItem(
            0,
            tr("Круг {number}  ·  {time}").format(
                number=self._laps.count() + 1,
                time=_format_clock(total, centiseconds=True),
            ),
        )
        if self._laps.count() > 50:
            self._laps.takeItem(self._laps.count() - 1)
        self._laps_hint.hide()
        self._laps.show()

    def _on_stopwatch_tick(self) -> None:
        if not self._sw_running:
            return
        total = self._sw_elapsed_ms + int(
            (_time.monotonic() - self._sw_started) * 1000
        )
        self._sw_label.setText(_format_clock(total, centiseconds=True))

    # ─── Служебное ──────────────────────────────────────────────────────────

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._tick_clocks()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
