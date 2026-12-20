"""
i18n.py — English/Russian localization for Smart Planner.

Russian source strings are used as gettext-style keys.  English is the
product default; Russian is kept as a second language.  The UI language is
stored in ``settings.json`` under ``language`` as ``en``, ``ru`` or
``system`` (auto-detect from the operating system locale).
"""

from __future__ import annotations

import locale
import os
import sys
from typing import Optional

DEFAULT_LANGUAGE = "en"
LANGUAGE_SETTING_DEFAULT = "en"
SUPPORTED_LANGUAGES = ("en", "ru")
LANGUAGE_SETTINGS = ("en", "ru", "system")
LANGUAGE_LABELS = {
    "en": "English",
    "ru": "Русский",
    "system": "System language",
}


def _locale_language() -> str:
    """Best-effort OS/system language code (without importing Qt)."""
    env_locale = (
        os.environ.get("LC_ALL")
        or os.environ.get("LC_MESSAGES")
        or os.environ.get("LANG")
        or ""
    ).lower()
    if env_locale.startswith("ru"):
        return "ru"
    if sys.platform == "win32":
        try:
            import ctypes

            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            primary = int(lang_id) & 0x03FF
            if primary == 0x01:  # LANG_RUSSIAN
                return "ru"
        except Exception:  # pragma: no cover - defensive
            pass
    try:
        code = locale.getlocale()[0] or ""
    except Exception:
        code = ""
    if code.lower().startswith("ru"):
        return "ru"
    return "en"


def system_language() -> str:
    return _locale_language()


def normalize_language(value: Optional[str]) -> str:
    """Return one of en/ru for a concrete setting, resolving ``system``."""
    raw = str(value or "").strip().lower()
    if raw in ("system", "auto", "os"):
        return system_language()
    if raw.startswith("ru"):
        return "ru"
    if raw in ("en", "english", "en-us", "en-gb") or raw.startswith("en"):
        return "en"
    return DEFAULT_LANGUAGE


def resolve_language(setting: Optional[str]) -> str:
    raw = str(setting or DEFAULT_LANGUAGE).strip().lower()
    if raw in ("system", "auto", "os"):
        return system_language()
    return normalize_language(raw)


def _initial_language() -> str:
    # Dedicated env override is used by tests/selftest and automation.
    env = os.environ.get("SMARTPLANNER_LANGUAGE")
    if env:
        return normalize_language(env)
    return DEFAULT_LANGUAGE


_current_language = _initial_language()


def current_language() -> str:
    return _current_language


def set_language(setting: Optional[str]) -> str:
    """Set the active language (``en``, ``ru`` or ``system``)."""
    global _current_language
    _current_language = resolve_language(setting)
    return _current_language


def trans(text: str, **kwargs) -> str:
    """Translate a Russian source string to the active language."""
    if _current_language == "en":
        result = EN_TRANSLATIONS.get(text, text)
    else:
        result = text
    if kwargs:
        try:
            return result.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return result
    return result


# Short alias used throughout UI modules.
tr = trans


# ─── Date / calendar helpers ─────────────────────────────────────────────────

MONTH_NAMES_RU = {
    1: "Январь", 2: "Февраль", 3: "Март",
    4: "Апрель", 5: "Май", 6: "Июнь",
    7: "Июль", 8: "Август", 9: "Сентябрь",
    10: "Октябрь", 11: "Ноябрь", 12: "Декабрь",
}
MONTH_GEN_RU = {
    1: "января", 2: "февраля", 3: "марта", 4: "апреля",
    5: "мая", 6: "июня", 7: "июля", 8: "августа",
    9: "сентября", 10: "октября", 11: "ноября", 12: "декабря",
}
MONTH_NAMES_EN = {
    1: "January", 2: "February", 3: "March", 4: "April",
    5: "May", 6: "June", 7: "July", 8: "August",
    9: "September", 10: "October", 11: "November", 12: "December",
}
MONTH_GEN_EN = dict(MONTH_NAMES_EN)
WEEKDAY_FULL_RU = [
    "Понедельник", "Вторник", "Среда", "Четверг",
    "Пятница", "Суббота", "Воскресенье",
]
WEEKDAY_FULL_EN = [
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday",
]
WEEKDAY_SHORT_RU = ["ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ", "ВС"]
WEEKDAY_SHORT_EN = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


def month_name(month: int) -> str:
    if current_language() == "en":
        return MONTH_NAMES_EN.get(month, "")
    return MONTH_NAMES_RU.get(month, "")


def month_gen(month: int) -> str:
    if current_language() == "en":
        return MONTH_GEN_EN.get(month, "")
    return MONTH_GEN_RU.get(month, "")


def weekday_full(weekday: int) -> str:
    names = WEEKDAY_FULL_EN if current_language() == "en" else WEEKDAY_FULL_RU
    return names[int(weekday) % 7]
def plural_unit(value: int, one: str, few: str, many: str) -> str:
    """Russian plural form in ru; translated singular/plural in en.

    The source keys are the Russian nominative forms used across the app,
    e.g. ``plural_unit(n, "день", "дня", "дней")``.
    """
    number = abs(int(value))
    if current_language() == "en":
        return tr(one) if number == 1 else tr(few)
    if number % 10 == 1 and number % 100 != 11:
        return one
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return few
    return many




def weekday_short_list() -> list[str]:
    return list(WEEKDAY_SHORT_EN if current_language() == "en" else WEEKDAY_SHORT_RU)


def format_day_month(d, include_year: bool = False) -> str:
    """Human date: ``15 December`` / ``15 декабря`` (+ year when asked)."""
    text = f"{d.day} {month_gen(d.month)}"
    if include_year:
        text += f" {d.year}"
    return text


def format_weekday_date(d) -> str:
    """Full weekday + day/month used in the header and day panel."""
    return f"{weekday_full(d.weekday())}, {d.day} {month_gen(d.month)}"


# Translation table (Russian source -> English).  Imported last so the
# helpers above remain usable even if the table is being regenerated.
from .i18n_en import EN_TRANSLATIONS  # noqa: E402
