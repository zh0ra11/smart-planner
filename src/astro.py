"""
astro.py — восход и закат без хранения событий в events.json.

Считается по упрощённой формуле солнечного транзита (NOAA / Wikipedia,
точность около 1–2 минут для умеренных широт). Часовой пояс берётся из
Qt QTimeZone, поэтому на Windows не нужен пакет tzdata.

Главная идея: восход/закат — не событие пользователя, а вычисляемая
функция от даты, координат и часового пояса. В файле событий их быть не
должно.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Tuple

from PySide6.QtCore import QDate, QDateTime, QTime, QTimeZone

from .i18n import tr

# Города: подпись → (широта, долгота, IANA time zone)
SUN_CITIES: dict[str, Tuple[float, float, str]] = {
    "Минск": (53.9006, 27.5590, "Europe/Minsk"),
    "Москва": (55.7558, 37.6173, "Europe/Moscow"),
    "Санкт-Петербург": (59.9343, 30.3351, "Europe/Moscow"),
    "Калининград": (54.7104, 20.4522, "Europe/Kaliningrad"),
    "Киев": (50.4501, 30.5234, "Europe/Kyiv"),
    "Варшава": (52.2297, 21.0122, "Europe/Warsaw"),
    "Вильнюс": (54.6872, 25.2797, "Europe/Vilnius"),
    "Рига": (56.9496, 24.1052, "Europe/Riga"),
    "Таллин": (59.4370, 24.7536, "Europe/Tallinn"),
    "Берлин": (52.5200, 13.4050, "Europe/Berlin"),
    "Париж": (48.8566, 2.3522, "Europe/Paris"),
    "Лондон": (51.5074, -0.1278, "Europe/London"),
    "Нью-Йорк": (40.7128, -74.0060, "America/New_York"),
    "Лос-Анджелес": (34.0522, -118.2437, "America/Los_Angeles"),
    "Анкоридж": (61.2181, -149.9003, "America/Anchorage"),
    "Рейкьявик": (64.1466, -21.9426, "Atlantic/Reykjavik"),
    "Мурманск": (68.9585, 33.0827, "Europe/Moscow"),
    "Дубай": (25.2048, 55.2708, "Asia/Dubai"),
    "Токио": (35.6762, 139.6503, "Asia/Tokyo"),
    "Сидней": (-33.8688, 151.2093, "Australia/Sydney"),
}

DEFAULT_CITY = "Минск"

# Солнечный диск: восход/закат считаются по верхнему краю с рефракцией.
_SUN_ALTITUDE = -0.833
_OBLIQUITY = math.radians(23.4397)


@dataclass(frozen=True)
class SunTimes:
    sunrise: Optional[str]        # "HH:MM" или None
    sunset: Optional[str]         # "HH:MM" или None
    day_length_minutes: Optional[int]
    polar: Optional[str] = None   # "day" | "night" | None


def _julian_day(day: date) -> float:
    """Юлианская дата на 00:00 UTC указанного дня."""
    return day.toordinal() + 1721424.5


def _solar_events_utc(day: date, lat: float, lon: float):
    """Возвращает (восход, закат) как datetime UTC или None."""
    # J2000 считается от полудня, поэтому к юлианской дате на 00:00
    # прибавляем 0.5 суток.
    n = _julian_day(day) + 0.5 - 2451545.0 + 0.0008
    mean_solar_time = n - lon / 360.0
    m = math.radians((357.5291 + 0.98560028 * mean_solar_time) % 360.0)
    c = (1.9148 * math.sin(m) + 0.0200 * math.sin(2 * m)
         + 0.0003 * math.sin(3 * m))
    ecliptic_lon = math.radians((math.degrees(m) + c + 180.0 + 102.9372) % 360.0)
    transit = (2451545.0 + mean_solar_time + 0.0053 * math.sin(m)
               - 0.0069 * math.sin(2 * ecliptic_lon))
    declination = math.asin(math.sin(ecliptic_lon) * math.sin(_OBLIQUITY))
    lat_rad = math.radians(lat)
    cos_omega = (
        math.sin(math.radians(_SUN_ALTITUDE))
        - math.sin(lat_rad) * math.sin(declination)
    ) / (math.cos(lat_rad) * math.cos(declination))

    if cos_omega > 1.0:
        return None, None, "night"
    if cos_omega < -1.0:
        return None, None, "day"

    omega = math.degrees(math.acos(cos_omega))
    rise_jd = transit - omega / 360.0
    set_jd = transit + omega / 360.0

    def jd_to_dt(jd: float) -> datetime:
        # Unix epoch = JD 2440587.5
        return datetime.fromtimestamp(
            (jd - 2440587.5) * 86400.0, tz=timezone.utc
        )

    return jd_to_dt(rise_jd), jd_to_dt(set_jd), None


def _qt_tz(tz_id: str) -> QTimeZone:
    tz = QTimeZone(tz_id.encode("utf-8"))
    if not tz.isValid():
        tz = QTimeZone(b"UTC")
    return tz


def _offset_seconds(tz: QTimeZone, day: date) -> int:
    dt = QDateTime(QDate(day.year, day.month, day.day), QTime(12, 0), tz)
    return int(tz.offsetFromUtc(dt))


def sun_times(day: date, lat: float, lon: float,
              tz_id: str = "Europe/Minsk") -> SunTimes:
    """Восход/закат для локальной даты и координат."""
    tz = _qt_tz(tz_id)
    rise_utc, set_utc, polar = _solar_events_utc(day, lat, lon)
    if rise_utc is None or set_utc is None:
        return SunTimes(None, None, None, polar)

    offset = timedelta(seconds=_offset_seconds(tz, day))
    rise_local = rise_utc + offset
    set_local = set_utc + offset
    length = int((set_local - rise_local).total_seconds() // 60)
    return SunTimes(
        rise_local.strftime("%H:%M"),
        set_local.strftime("%H:%M"),
        length,
        None,
    )


def city_sun_times(day: date, city: str = DEFAULT_CITY) -> SunTimes:
    lat, lon, tz = SUN_CITIES.get(
        city, SUN_CITIES[DEFAULT_CITY]
    )
    return sun_times(day, lat, lon, tz)


def format_day_length(minutes: Optional[int]) -> str:
    if minutes is None:
        return ""
    hours, mins = divmod(max(0, minutes), 60)
    return tr("{hours} ч {mins:02d} мин").format(hours=hours, mins=mins)


def sun_summary(day: date, lat: float, lon: float,
                tz_id: str = "Europe/Minsk") -> str:
    """Короткая строка для агенды: «Восход 08:12 · Закат 17:45»."""
    times = sun_times(day, lat, lon, tz_id)
    if times.polar == "day":
        return tr("Полярный день — солнце не заходит")
    if times.polar == "night":
        return tr("Полярная ночь — солнце не восходит")
    if not times.sunrise or not times.sunset:
        return ""
    return tr("Восход {sunrise} · Закат {sunset} · {length}").format(
        sunrise=times.sunrise,
        sunset=times.sunset,
        length=format_day_length(times.day_length_minutes),
    )
