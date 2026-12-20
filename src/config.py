"""
config.py — константы и настройки Smart Planner 1.0
by z.h.0.r.a
"""

import os
import sys

APP_NAME = "Smart Planner"
APP_VERSION = "1.0"
APP_AUTHOR = "z.h.0.r.a"
APP_DESCRIPTION = "Умный планировщик: календарь, оплаты, привычки"

# Поддержка проекта: ссылки открываются в браузере, крипто-адреса копируются.
DONATE_LINKS = [
    ("Boosty", "https://boosty.to/zh0ra"),
    ("Donate.stream", "https://donate.stream/zh0ra"),
]

DONATE_CRYPTO = [
    ("TON/GRAM", "UQAswo2jh7Tzq8vZtL-QycrE5US-XOOh6409rkj_nFaXfIBH"),
]

# ─── Размеры окна ───────────────────────────────────────────────────────────
# Боковая панель: ~24% ширины экрана (минимум 400, максимум 520)
SIDEBAR_WIDTH_RATIO = 0.24
SIDEBAR_MIN_WIDTH = 400
SIDEBAR_MAX_WIDTH = 520
SIDEBAR_MIN_HEIGHT = 680

# Отдельные окна разделов: небольшой всплывающий виджет у грани главного окна.
DETACHED_DEFAULT_WIDTH = 400
DETACHED_MIN_WIDTH = 340
DETACHED_MIN_HEIGHT = 420

# ─── Масштаб интерфейса ─────────────────────────────────────────────────────
UI_SCALE_OPTIONS = (75, 100, 125, 150)
PLANNER_NARROW_WIDTH = 500

# ─── Путь к данным ──────────────────────────────────────────────────────────
def _fallback_data_dir() -> str:
    """Запасной путь, если папка рядом с программой недоступна для записи."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "SmartPlanner")
    legacy = os.path.join(base, "SmartCalendarPlanner")
    # Если новый каталог ещё не создан, а старый уже есть — не теряем данные.
    if not os.path.isdir(path) and os.path.isdir(legacy):
        return legacy
    os.makedirs(path, exist_ok=True)
    return path


def get_data_dir() -> str:
    """Возвращает путь к директории данных рядом с исполняемым файлом."""
    override = (
        os.environ.get("SMARTPLANNER_DATA_DIR")
        or os.environ.get("SMARTCALENDAR_DATA_DIR")
    )
    if override:
        os.makedirs(override, exist_ok=True)
        return override
    if getattr(sys, "frozen", False):
        # PyInstaller: рядом с .exe
        base = os.path.dirname(sys.executable)
    else:
        # Разработка: рядом со скриптом main.py
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(base, "data")
    try:
        os.makedirs(data_dir, exist_ok=True)
    except OSError:
        return _fallback_data_dir()
    return data_dir


def get_data_file() -> str:
    return os.path.join(get_data_dir(), "events.json")


def get_settings_file() -> str:
    return os.path.join(get_data_dir(), "settings.json")


def get_notes_file() -> str:
    return os.path.join(get_data_dir(), "notes.json")


def get_payment_archive_file() -> str:
    return os.path.join(get_data_dir(), "payment_archive.json")


def get_deliveries_file() -> str:
    return os.path.join(get_data_dir(), "deliveries.json")


def get_resources_dir() -> str:
    if getattr(sys, "frozen", False):
        base = sys._MEIPASS  # type: ignore[attr-defined]
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "resources")


def get_icon_path(name: str = "app_icon.png") -> str:
    return os.path.join(get_resources_dir(), "icons", name)


# ─── Интервалы уведомлений (минуты) ─────────────────────────────────────────
SNOOZE_OPTIONS = [
    ("+ 30 мин", 30),
    ("+ 2 ч", 120),
    ("+ 6 ч", 360),
    ("+ 1 день", 1440),
]

SNOOZE_DEFAULT_MINUTES = 120  # +2 часа (кнопка «Отложить +2ч»)

# ─── Статусы событий ────────────────────────────────────────────────────────
STATUS_TODO = "Не готово"
STATUS_DONE = "Готово"
STATUSES = [STATUS_TODO, STATUS_DONE]

# ─── Уведомления ─────────────────────────────────────────────────────────────
SOUND_REPEAT_OPTIONS = (1, 2, 3, 5)
SOUND_REPEAT_DEFAULT = 3
NOTIFICATION_CHECK_INTERVAL_MS = 30_000   # каждые 30 секунд
NOTIFICATION_LEAD_MINUTES = 10            # напоминать за 10 минут (default fallback)
# Карточка висит две минуты, звук повторяется раз в минуту, пока её не закрыли.
NOTIFICATION_AUTO_CLOSE_MS = 120_000
NOTIFICATION_SOUND_REPEAT_MS = 60_000

# ─── Конфликты и планировщик дня ─────────────────────────────────────────────
CONFLICT_DEFAULT_MINUTES = 30   # длительность встречи, если она не указана
DEFAULT_DAY_START = "09:00"
DEFAULT_DAY_END = "21:00"
DEFAULT_SLOT_MINUTES = 30

# Варианты выбора времени уведомления в диалоге события
NOTIFY_OPTIONS = [
    ("В момент события",   0),
    ("За 10 минут",        10),
    ("За 30 минут",        30),
    ("За 1 час",           60),
    ("За 12 часов",        720),
    ("За 1 день",          1440),
    ("За 3 дня",           4320),
    ("За 7 дней",          10080),
]

# ─── Цвета (совместимость со старыми виджетами) ─────────────────────────────
COLOR_TODAY = "#4FD1C5"
COLOR_WEEKEND = "#C08A5E"
COLOR_HOLIDAY = "#E879B8"
COLOR_SELECTED = "#4FD1C5"
COLOR_DONE = "#6FCF97"
COLOR_UNDONE = "#A3ACBA"
