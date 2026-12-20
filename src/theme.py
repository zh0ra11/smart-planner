"""
theme.py — дизайн-система Smart Planner 1.0

Готовые оттенки (графит, чёрная OLED, светлее, светлая), акцент, цвет
точек и единый QSS. Все цвета собраны в одном месте, чтобы виджеты не
изобретали собственные стили.
"""

from __future__ import annotations

import ctypes
import os
import re
import sys
from functools import lru_cache

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from .config import get_resources_dir

# ─── Токены ──────────────────────────────────────────────────────────────────

DARK = {
    # Поверхности
    "bg": "#0E1014",
    "surface": "#14171C",
    "surface_2": "#1A1E25",
    "surface_3": "#222833",
    "surface_4": "#2A3140",
    "border": "#272D38",
    "border_strong": "#343C4A",
    # Текст
    "text": "#E7EBF0",
    "text_muted": "#A3ACBA",
    "text_faint": "#6B7484",
    # Акцент
    "accent": "#4FD1C5",
    "accent_hover": "#6FE3D8",
    "accent_pressed": "#37B3A8",
    "accent_soft": "rgba(79, 209, 197, 0.12)",
    "accent_soft_2": "rgba(79, 209, 197, 0.20)",
    "accent_line": "rgba(79, 209, 197, 0.42)",
    "on_accent": "#06201E",
    # Семантика
    "danger": "#F2708A",
    "danger_soft": "rgba(242, 112, 138, 0.12)",
    "warning": "#F0A35E",
    "warning_soft": "rgba(240, 163, 94, 0.12)",
    "success": "#6FCF97",
    "success_soft": "rgba(111, 207, 151, 0.12)",
    "holiday": "#E879B8",
    "weekend": "#C08A5E",
    # Прочее
    "scrollbar": "#2A303A",
    "scrollbar_hover": "#3B4554",
    "shadow": "rgba(0, 0, 0, 0.45)",
}

# Светлая тема — один из готовых пресетов («Светлая»).
LIGHT = dict(DARK)
LIGHT.update({
    "bg": "#F4F5F7",
    "surface": "#FFFFFF",
    "surface_2": "#F7F8FA",
    "surface_3": "#EDF0F4",
    "surface_4": "#E2E6EC",
    "border": "#DFE3E9",
    "border_strong": "#C9D0DA",
    "text": "#14171C",
    "text_muted": "#5B6474",
    "text_faint": "#939CAB",
    "accent": "#0E8C82",
    "accent_hover": "#0B7A71",
    "accent_pressed": "#08665F",
    "accent_soft": "rgba(14, 140, 130, 0.10)",
    "accent_soft_2": "rgba(14, 140, 130, 0.18)",
    "accent_line": "rgba(14, 140, 130, 0.38)",
    "on_accent": "#FFFFFF",
    "weekend": "#A9663A",
    "holiday": "#C2478F",
    "scrollbar": "#C7CED8",
    "scrollbar_hover": "#AEB8C6",
    "shadow": "rgba(0, 0, 0, 0.18)",
})

# ─── Готовые оттенки ─────────────────────────────────────────────────────────

THEME_PRESETS = {
    "graphite": DARK,
    "black": dict(DARK, **{
        "bg": "#000000",
        "surface": "#08090C",
        "surface_2": "#0D0F14",
        "surface_3": "#151821",
        "surface_4": "#1E222C",
        "border": "#1B2029",
        "border_strong": "#2B3240",
        "scrollbar": "#1F242D",
        "scrollbar_hover": "#2E3541",
        "shadow": "rgba(0, 0, 0, 0.70)",
    }),
    "soft": dict(DARK, **{
        "bg": "#171B22",
        "surface": "#1E232B",
        "surface_2": "#252B35",
        "surface_3": "#2F3642",
        "surface_4": "#3A4250",
        "border": "#333B48",
        "border_strong": "#465062",
        "scrollbar": "#343C49",
        "scrollbar_hover": "#485263",
    }),
    "light": LIGHT,
}

PRESET_NAMES = {
    "graphite": "Графит",
    "black": "Чёрная (OLED)",
    "soft": "Светлее",
    "light": "Светлая",
}

# hex, подпись. Пустой hex — «как в теме».
ACCENT_CHOICES = (
    ("", "Как в теме"),
    ("#4FD1C5", "Бирюза"),
    ("#5B9DFF", "Синий"),
    ("#8B7BFF", "Фиолетовый"),
    ("#A78BFA", "Лаванда"),
    ("#F472B6", "Розовый"),
    ("#F87171", "Красный"),
    ("#F0A35E", "Оранжевый"),
    ("#6FCF97", "Зелёный"),
    ("#E5C07B", "Золотой"),
)

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# Активные настройки. Виджеты читают их через get_palette(), поэтому смена
# темы применяется без пересоздания окон.
_active_preset = "graphite"
_active_accent = ""
_active_dot_color = ""
_active_dots = True


def _valid_hex(value) -> bool:
    return bool(value) and bool(_HEX_RE.match(str(value)))


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def _mix(first: str, second: str, ratio: float) -> str:
    """Смешивает два цвета: ratio=0 → first, ratio=1 → second."""
    a = _hex_to_rgb(first)
    b = _hex_to_rgb(second)
    return _rgb_to_hex(tuple(
        round(a[i] + (b[i] - a[i]) * ratio) for i in range(3)
    ))


def _rgba(value: str, alpha: float) -> str:
    red, green, blue = _hex_to_rgb(value)
    return f"rgba({red}, {green}, {blue}, {alpha:.2f})"


def _luminance(value: str) -> float:
    red, green, blue = _hex_to_rgb(value)
    return (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255


def _accent_variants(base: str, dark_theme: bool) -> dict:
    if dark_theme:
        hover = _mix(base, "#FFFFFF", 0.16)
        pressed = _mix(base, "#000000", 0.18)
    else:
        hover = _mix(base, "#000000", 0.10)
        pressed = _mix(base, "#000000", 0.20)
    on_accent = "#07110F" if _luminance(base) > 0.5 else "#FFFFFF"
    return {
        "accent": base,
        "accent_hover": hover,
        "accent_pressed": pressed,
        "accent_soft": _rgba(base, 0.12),
        "accent_soft_2": _rgba(base, 0.20),
        "accent_line": _rgba(base, 0.42),
        "on_accent": on_accent,
    }


def _resolve_palette(
    preset: str,
    accent: str = "",
    dot_color: str = "",
    dots: bool = True,
) -> dict:
    base = dict(THEME_PRESETS.get(preset, DARK))
    dark_theme = _luminance(base["bg"]) < 0.5
    chosen_accent = accent if _valid_hex(accent) else base["accent"]
    base.update(_accent_variants(chosen_accent, dark_theme))
    base["event_dot"] = dot_color if _valid_hex(dot_color) else chosen_accent
    base["event_dots"] = bool(dots)
    base["preset"] = preset if preset in THEME_PRESETS else "graphite"
    return base


@lru_cache(maxsize=32)
def _cached_palette(
    preset: str, accent: str, dot_color: str, dots: bool
) -> dict:
    return _resolve_palette(preset, accent, dot_color, dots)


def configure_theme(
    preset: str = "graphite",
    accent: str = "",
    dot_color: str = "",
    dots: bool = True,
) -> dict:
    """Запоминает оттенок, акцент и точки; get_palette() отдаёт их сразу."""
    global _active_preset, _active_accent, _active_dot_color, _active_dots
    _active_preset = preset if preset in THEME_PRESETS else "graphite"
    _active_accent = accent if _valid_hex(accent) else ""
    _active_dot_color = dot_color if _valid_hex(dot_color) else ""
    _active_dots = bool(dots)
    return get_theme_options()


def get_theme_options() -> dict:
    return {
        "preset": _active_preset,
        "accent": _active_accent,
        "dot_color": _active_dot_color,
        "dots": _active_dots,
    }


def preview_palette(
    preset: str,
    accent: str = "",
    dot_color: str = "",
    dots: bool = True,
) -> dict:
    """Палитра для предпросмотра, без изменения активной темы."""
    key = preset if preset in THEME_PRESETS else "graphite"
    return dict(_cached_palette(
        key,
        accent if _valid_hex(accent) else "",
        dot_color if _valid_hex(dot_color) else "",
        bool(dots),
    ))


def get_palette(theme: str = "dark") -> dict:
    preset = "light" if theme == "light" else _active_preset
    if preset not in THEME_PRESETS:
        preset = "graphite"
    return _cached_palette(
        preset, _active_accent, _active_dot_color, _active_dots
    )


# ─── Геометрия и типографика ─────────────────────────────────────────────────

RADIUS_SM = 6
RADIUS_MD = 9
RADIUS_LG = 12
SPACE_XS = 4
SPACE_SM = 8
SPACE_MD = 12
SPACE_LG = 16
SPACE_XL = 20

FONT_FAMILY = '"Segoe UI Variable Text", "Segoe UI", "Inter", "Noto Sans", "DejaVu Sans", sans-serif'


def _asset(name: str) -> str:
    path = os.path.join(get_resources_dir(), "icons", name)
    return path.replace("\\", "/")


def build_stylesheet(theme: str = "dark") -> str:
    t = get_palette(theme)
    chevron = _asset("chevron-down.svg")
    check = _asset("check.svg")
    check_muted = _asset("check-muted.svg")
    check_accent = _asset("check-accent.svg")

    return f"""
/* ════════════════════════════════════════════════════════════
   Smart Planner — {theme.upper()} THEME
   ════════════════════════════════════════════════════════════ */

* {{
    outline: none;
}}

QWidget {{
    background: transparent;
    color: {t['text']};
    font-family: {FONT_FAMILY};
    font-size: 13px;
}}

QMainWindow, #Root, #Sidebar {{
    background-color: {t['bg']};
}}

QDialog, QMessageBox {{
    background-color: {t['surface']};
}}

/* ── Шапка ─────────────────────────────────────────────── */
#Header {{
    background-color: {t['surface']};
    border-bottom: 1px solid {t['border']};
}}
#HeaderLogo {{
    background: transparent;
}}
#HeaderTitle {{
    color: {t['text']};
    font-size: 14px;
    font-weight: 700;
    letter-spacing: 0.2px;
}}
#HeaderSubtitle {{
    color: {t['text_faint']};
    font-size: 10px;
    font-weight: 500;
}}

/* ── Сегментированный переключатель разделов ───────────── */
#Segmented {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 11px;
}}
#SegBtn {{
    background: transparent;
    border: none;
    border-radius: 8px;
    color: {t['text_muted']};
    font-size: 12px;
    font-weight: 600;
    padding: 6px 16px;
}}
#SegBtn:hover {{
    color: {t['text']};
    background-color: {t['surface_3']};
}}
#SegBtn:checked {{
    color: {t['accent']};
    background-color: {t['accent_soft']};
}}
#SegBtn:checked:hover {{
    color: {t['accent_hover']};
    background-color: {t['accent_soft_2']};
}}
#SegBtnSmall {{
    background: transparent;
    border: none;
    border-radius: 7px;
    color: {t['text_muted']};
    font-size: 11px;
    font-weight: 600;
    padding: 4px 10px;
}}
#SegBtnSmall:hover {{
    color: {t['text']};
    background-color: {t['surface_3']};
}}
#SegBtnSmall:checked {{
    color: {t['accent']};
    background-color: {t['accent_soft']};
}}

/* ── Кнопки ────────────────────────────────────────────── */
QPushButton {{
    background-color: {t['surface_2']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: {t['surface_3']};
    border-color: {t['border_strong']};
}}
QPushButton:pressed {{
    background-color: {t['surface_4']};
}}
QPushButton:disabled {{
    color: {t['text_faint']};
    background-color: {t['surface_2']};
    border-color: {t['border']};
}}
QPushButton#Primary {{
    background-color: {t['accent']};
    color: {t['on_accent']};
    border: none;
    font-weight: 700;
}}
QPushButton#Primary:hover {{
    background-color: {t['accent_hover']};
}}
QPushButton#Primary:pressed {{
    background-color: {t['accent_pressed']};
}}
QPushButton#Ghost {{
    background: transparent;
    border: none;
    color: {t['text_muted']};
    padding: 6px 10px;
}}
QPushButton#Ghost:hover {{
    background-color: {t['surface_3']};
    color: {t['text']};
}}
QPushButton#Ghost[mini="true"] {{
    padding: 0 3px;
    font-size: 9px;
    font-weight: 500;
    color: {t['text_faint']};
}}
QPushButton#Ghost[mini="true"]:hover {{
    color: {t['text']};
    background-color: {t['surface_3']};
}}
QPushButton#Danger {{
    background: transparent;
    border: none;
    color: {t['danger']};
}}
QPushButton#Danger:hover {{
    background-color: {t['danger_soft']};
}}
QPushButton#Pill {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 13px;
    padding: 4px 11px;
    font-size: 11px;
    font-weight: 600;
    color: {t['text_muted']};
}}
QPushButton#Pill:hover {{
    background-color: {t['surface_3']};
    color: {t['text']};
}}
QPushButton#Pill[compact="true"] {{
    padding: 3px 5px;
    font-size: 10px;
    border-radius: 11px;
}}
QPushButton#Pill[narrow="true"] {{
    padding: 2px 4px;
    font-size: 9px;
    border-radius: 10px;
}}
QPushButton#Pill:checked {{
    background-color: {t['accent_soft']};
    border-color: {t['accent_line']};
    color: {t['accent']};
}}
QPushButton#Link {{
    background: transparent;
    border: none;
    color: {t['accent']};
    padding: 0;
    font-size: 12px;
}}
QPushButton#Link:hover {{
    color: {t['accent_hover']};
}}

QToolButton {{
    background: transparent;
    border: none;
    border-radius: 8px;
    color: {t['text_muted']};
    padding: 4px;
}}
QToolButton:hover {{
    background-color: {t['surface_3']};
    color: {t['text']};
}}
QToolButton:pressed {{
    background-color: {t['surface_4']};
}}
QToolButton#IconButton {{
    padding: 5px;
}}
QToolButton#IconButton:checked {{
    background-color: {t['accent_soft']};
}}

/* ── Поля ввода ────────────────────────────────────────── */
QLineEdit, QTextEdit, QPlainTextEdit, QDateEdit, QTimeEdit, QSpinBox {{
    background-color: {t['surface_2']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 9px;
    padding: 7px 10px;
    selection-background-color: {t['accent']};
    selection-color: {t['on_accent']};
}}
QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover,
QDateEdit:hover, QTimeEdit:hover, QSpinBox:hover {{
    border-color: {t['border_strong']};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QDateEdit:focus, QTimeEdit:focus, QSpinBox:focus {{
    border-color: {t['accent']};
    background-color: {t['surface_3']};
}}
QLineEdit:disabled, QTextEdit:disabled, QDateEdit:disabled, QTimeEdit:disabled {{
    color: {t['text_faint']};
    background-color: {t['surface']};
}}
QLineEdit#Search {{
    padding-left: 12px;
}}

QDateEdit::drop-down, QTimeEdit::drop-down {{
    border: none;
    width: 24px;
}}
QDateEdit::down-arrow {{
    image: url("{chevron}");
    width: 10px;
    height: 10px;
}}
QTimeEdit::up-button, QTimeEdit::down-button {{
    width: 0;
    border: none;
}}
QDateEdit::up-button, QDateEdit::down-button {{
    width: 0;
    border: none;
}}
QCalendarWidget QWidget {{
    background-color: {t['surface_2']};
    color: {t['text']};
}}
QCalendarWidget QToolButton {{
    color: {t['text']};
    background: transparent;
    border-radius: 6px;
    padding: 4px 8px;
}}
QCalendarWidget QToolButton:hover {{
    background-color: {t['surface_3']};
}}
QCalendarWidget QAbstractItemView {{
    background-color: {t['surface_2']};
    color: {t['text']};
    selection-background-color: {t['accent']};
    selection-color: {t['on_accent']};
    outline: none;
}}
QCalendarWidget QSpinBox {{
    background-color: {t['surface_2']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 6px;
}}

/* ── Комбобокс ─────────────────────────────────────────── */
QComboBox {{
    background-color: {t['surface_2']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 9px;
    padding: 7px 30px 7px 10px;
    min-height: 18px;
}}
QComboBox:hover {{
    border-color: {t['border_strong']};
}}
QComboBox#CurrencyCombo {{
    padding: 7px 20px 7px 8px;
}}
QComboBox:focus {{
    border-color: {t['accent']};
}}
QComboBox::drop-down {{
    border: none;
    width: 26px;
}}
QComboBox::down-arrow {{
    image: url("{chevron}");
    width: 10px;
    height: 10px;
}}
QComboBox QAbstractItemView {{
    background-color: {t['surface_2']};
    color: {t['text']};
    border: 1px solid {t['border']};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {t['accent_soft_2']};
    selection-color: {t['accent']};
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    min-height: 26px;
    padding: 3px 8px;
    border-radius: 5px;
}}

/* ── Чекбоксы ──────────────────────────────────────────── */
QCheckBox {{
    spacing: 7px;
    color: {t['text_muted']};
    font-size: 12px;
}}
QCheckBox:hover {{
    color: {t['text']};
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {t['border_strong']};
    border-radius: 4px;
    background-color: {t['surface_2']};
}}
QCheckBox::indicator:hover {{
    border-color: {t['accent']};
}}
QCheckBox::indicator:checked {{
    background-color: {t['accent']};
    border-color: {t['accent']};
    image: url("{check}");
}}
QCheckBox::indicator:checked:disabled {{
    background-color: {t['surface_4']};
    border-color: {t['border_strong']};
    image: url("{check_muted}");
}}
QCheckBox:disabled {{
    color: {t['text_faint']};
}}

/* ── Радиокнопки ───────────────────────────────────────── */
QRadioButton {{
    spacing: 7px;
    color: {t['text_muted']};
    font-size: 12px;
    padding: 4px 2px;
}}
QRadioButton:hover {{
    color: {t['text']};
}}
QRadioButton::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {t['border_strong']};
    border-radius: 8px;
    background-color: {t['surface_2']};
}}
QRadioButton::indicator:hover {{
    border-color: {t['accent']};
}}
QRadioButton::indicator:checked {{
    background-color: {t['accent']};
    border-color: {t['accent']};
}}
QRadioButton:disabled {{
    color: {t['text_faint']};
}}

/* ── Скроллбары ────────────────────────────────────────── */
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {t['scrollbar']};
    border-radius: 3px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {t['scrollbar_hover']};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 8px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {t['scrollbar']};
    border-radius: 3px;
    min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {t['scrollbar_hover']};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}

QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}

/* ── Меню ──────────────────────────────────────────────── */
QMenu {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 10px;
    padding: 6px;
    color: {t['text']};
}}
QMenu::item {{
    background: transparent;
    border-radius: 6px;
    padding: 7px 28px 7px 12px;
    font-size: 12px;
}}
QMenu::item:selected {{
    background-color: {t['accent_soft']};
    color: {t['accent']};
}}
QMenu::item:disabled {{
    color: {t['text_faint']};
}}
QMenu::separator {{
    height: 1px;
    background-color: {t['border']};
    margin: 6px 8px;
}}
QMenu::icon {{
    padding-left: 8px;
}}
QMenu::indicator {{
    width: 14px;
    height: 14px;
    margin-left: 8px;
}}
QMenu::indicator:checked {{
    image: url("{check_accent}");
}}

/* ── Подсказки ─────────────────────────────────────────── */
QToolTip {{
    background-color: {t['surface_3']};
    color: {t['text']};
    border: 1px solid {t['border_strong']};
    border-radius: 6px;
    padding: 6px 9px;
    font-size: 11px;
}}

/* ── Время: часы, таймер, секундомер ──────────────────── */
#ClockRow {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 10px;
}}
#ClockCity {{
    color: {t['text']};
    font-size: 12px;
    font-weight: 600;
}}
#ClockTime {{
    color: {t['accent']};
    font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 18px;
    font-weight: 700;
    letter-spacing: 0.3px;
}}
#ClockMeta {{
    color: {t['text_muted']};
    font-size: 10px;
}}
#TimeBig {{
    color: {t['text']};
    font-family: "Cascadia Mono", "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 42px;
    font-weight: 700;
    letter-spacing: 1px;
    padding: 10px 0 4px 0;
}}
#Laps {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 10px;
    color: {t['text_muted']};
    font-size: 11px;
    padding: 4px;
}}
#DateCalc {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 10px;
}}
#NtpStatus {{
    background-color: #000000;
    border: 1px solid {t['border_strong']};
    border-radius: 9px;
    color: {t['text_faint']};
    font-size: 11px;
    padding: 7px 10px;
}}
#NtpStatus[level="ok"] {{
    color: {t['success']};
    border-color: {t['success']};
}}
#NtpStatus[level="warn"] {{
    color: {t['warning']};
    border-color: {t['warning']};
}}
#NtpStatus[level="muted"] {{
    color: {t['text_faint']};
}}

/* ── Выбор звука ───────────────────────────────────────── */
#SoundRow {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 9px;
}}
#SoundRow:hover {{
    background-color: {t['surface_3']};
    border-color: {t['border_strong']};
}}
#SoundRow[selected="true"] {{
    background-color: {t['accent_soft']};
    border-color: {t['accent_line']};
}}

/* ── Карточка события ──────────────────────────────────── */
#EventCard {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 11px;
}}
#EventCard:hover {{
    background-color: {t['surface_3']};
    border-color: {t['border_strong']};
}}
#EventCardDone {{
    background-color: {t['surface']};
    border: 1px solid {t['border']};
    border-radius: 11px;
}}
#EventCardDone:hover {{
    background-color: {t['surface_2']};
    border-color: {t['border_strong']};
}}
#EventTitle {{
    color: {t['text']};
    font-size: 12px;
    font-weight: 600;
}}
#EventTitleDone {{
    color: {t['text_faint']};
    font-size: 12px;
    font-weight: 500;
    text-decoration: line-through;
}}
#EventMeta {{
    color: {t['text_muted']};
    font-size: 10px;
    font-weight: 500;
}}
#EventMetaAccent {{
    color: {t['accent']};
    font-size: 10px;
    font-weight: 600;
}}
#EventDesc {{
    color: {t['text_faint']};
    font-size: 11px;
}}

/* ── Заголовки и подписи ───────────────────────────────── */
#SectionTitle {{
    color: {t['text_faint']};
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 1.2px;
    padding: 8px 0 4px 0;
}}
#DateHeader {{
    color: {t['text_muted']};
    font-size: 11px;
    font-weight: 600;
    padding: 8px 0 3px 0;
}}
#DateHeaderToday {{
    color: {t['accent']};
    font-size: 11px;
    font-weight: 700;
    padding: 8px 0 3px 0;
}}
#DayTitle {{
    color: {t['text']};
    font-size: 15px;
    font-weight: 700;
}}
#DaySubtitle {{
    color: {t['text_faint']};
    font-size: 10px;
    font-weight: 500;
}}
#HolidayLabel {{
    color: {t['holiday']};
    font-size: 10px;
    font-weight: 600;
}}
#Muted {{
    color: {t['text_muted']};
    font-size: 11px;
}}
#Faint {{
    color: {t['text_faint']};
    font-size: 11px;
}}
#CountBadge {{
    background-color: {t['surface_3']};
    color: {t['text_muted']};
    border-radius: 8px;
    padding: 1px 7px;
    font-size: 9px;
    font-weight: 700;
}}
#EmptyTitle {{
    color: {t['text_muted']};
    font-size: 12px;
    font-weight: 600;
}}
#EmptyText {{
    color: {t['text_faint']};
    font-size: 10px;
}}

/* ── Календарь ─────────────────────────────────────────── */
#CalNavTitle {{
    color: {t['text']};
    font-size: 15px;
    font-weight: 700;
    background: transparent;
    border: none;
    padding: 2px 6px;
    border-radius: 7px;
}}
#CalNavTitle:hover {{
    background-color: {t['surface_3']};
}}
#Weekday {{
    color: {t['text_faint']};
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 0.7px;
}}
#WeekdayYear {{
    color: {t['text_faint']};
    font-size: 8px;
    font-weight: 700;
    letter-spacing: 0px;
}}
#CalMonthTitle {{
    color: {t['text_muted']};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.4px;
}}
#CalMonthTitleCurrent {{
    color: {t['accent']};
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.4px;
}}
#CalScroll {{
    background: transparent;
    border: none;
}}

/* ── Быстрое добавление ────────────────────────────────── */
#QuickAddBar {{
    background-color: {t['surface']};
    border-top: 1px solid {t['border']};
}}

#SunStrip {{
    background-color: {t['surface_2']};
    border-bottom: 1px solid {t['border']};
}}
#SunText {{
    color: {t['text_muted']};
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.1px;
}}
#QuickHint {{
    color: {t['accent']};
    font-size: 10px;
    font-weight: 600;
    padding-left: 2px;
}}
#QuickInput {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 10px;
    padding: 8px 12px;
}}
#QuickInput:focus {{
    border-color: {t['accent_line']};
    background-color: {t['surface_3']};
}}

/* ── Тосты ─────────────────────────────────────────────── */
#Toast {{
    background-color: {t['surface_3']};
    color: {t['text']};
    border: 1px solid {t['border_strong']};
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 11px;
    font-weight: 500;
}}

/* ── Уведомление ───────────────────────────────────────── */
#NotificationPopup {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border_strong']};
    border-radius: 14px;
}}
#NotificationAccent {{
    background-color: {t['accent']};
    border-radius: 2px;
}}
#NotificationTitle {{
    color: {t['text']};
    font-size: 13px;
    font-weight: 700;
}}
#NotificationTime {{
    color: {t['accent']};
    font-size: 10px;
    font-weight: 600;
}}
#NotificationBody {{
    color: {t['text_muted']};
    font-size: 11px;
}}

/* ── Новое: теги, поиск, привычки, помодоро ─────────────── */
#TagChip {{
    background-color: {t['surface_3']};
    color: {t['text_muted']};
    border-radius: 7px;
    padding: 1px 6px;
    font-size: 9px;
    font-weight: 600;
}}
#SearchInput {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 9px;
    padding: 6px 10px;
    font-size: 11px;
}}
#SearchInput:focus {{
    border-color: {t['accent_line']};
    background-color: {t['surface_3']};
}}
#HabitCard {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 11px;
}}
#HabitCard:hover {{
    border-color: {t['border_strong']};
}}
#PaymentCard {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 11px;
}}
#PaymentCard:hover {{
    border-color: {t['border_strong']};
}}
#DeliveryCard {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 11px;
}}
#DeliveryCard:hover {{
    border-color: {t['border_strong']};
}}
#DeliveryCalendarCard {{
    background-color: {t['surface_2']};
    border: 1px solid {t['border']};
    border-radius: 12px;
}}
#DeliveryMonth {{
    color: {t['text']};
    font-size: 13px;
    font-weight: 700;
}}
#DeliveryCount {{
    color: {t['text_muted']};
    font-size: 11px;
    font-weight: 600;
}}
#DeliveryLegend {{
    color: {t['text_faint']};
    font-size: 10px;
}}
#PaymentAmount {{
    color: {t['accent']};
    font-size: 12px;
    font-weight: 700;
}}
#HabitStreak {{
    color: {t['warning']};
    font-size: 10px;
    font-weight: 700;
}}
#HabitDays {{
    color: {t['text_muted']};
    font-size: 10px;
    font-weight: 600;
}}
#HabitDot {{
    background-color: transparent;
    border: 1px solid {t['border_strong']};
    border-radius: 10px;
}}
#HabitDot:hover {{
    border-color: {t['accent']};
}}
#HabitDot:checked {{
    background-color: {t['success']};
    border-color: {t['success']};
}}
#TimerPhase {{
    color: {t['accent']};
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
}}

/* ── Сплиттер ──────────────────────────────────────────── */
QSplitter::handle {{
    background: transparent;
}}
QSplitter::handle:vertical {{
    height: 8px;
}}
QSplitter::handle:hover {{
    background-color: {t['surface_3']};
}}

/* ── Прочее ────────────────────────────────────────────── */
QFrame[frameShape="4"], QFrame[frameShape="5"] {{
    color: {t['border']};
}}
QListWidget {{
    background: transparent;
    border: none;
    outline: none;
}}
QListWidget#ClocksList::item {{
    padding: 0;
    border: none;
}}
QListWidget::item {{
    padding: 4px 6px;
    border-radius: 5px;
}}
QListWidget::item:selected {{
    background-color: {t['accent_soft']};
    color: {t['accent']};
}}
QLabel#NoteCount {{
    color: {t['text_faint']};
    font-size: 11px;
}}
QLabel#NoteCount[overLimit="true"] {{
    color: {t['danger']};
    font-weight: 600;
}}
QLabel#NoteTagMark {{
    color: {t['accent']};
    font-size: 12px;
    font-weight: 700;
}}
QLineEdit#NoteTags {{
    padding: 4px 7px;
    font-size: 11px;
    border-radius: 7px;
}}
QTextEdit#NoteEditor {{
    font-size: 13px;
}}
QProgressBar {{
    background-color: {t['surface_3']};
    border: none;
    border-radius: 2px;
    height: 3px;
}}
QProgressBar::chunk {{
    background-color: {t['accent']};
    border-radius: 2px;
}}
"""


def _build_palette(theme: str = "dark") -> QPalette:
    t = get_palette(theme)
    p = QPalette()
    p.setColor(QPalette.Window, QColor(t["bg"]))
    p.setColor(QPalette.WindowText, QColor(t["text"]))
    p.setColor(QPalette.Base, QColor(t["surface_2"]))
    p.setColor(QPalette.AlternateBase, QColor(t["surface"]))
    p.setColor(QPalette.ToolTipBase, QColor(t["surface_3"]))
    p.setColor(QPalette.ToolTipText, QColor(t["text"]))
    p.setColor(QPalette.Text, QColor(t["text"]))
    p.setColor(QPalette.Button, QColor(t["surface_2"]))
    p.setColor(QPalette.ButtonText, QColor(t["text"]))
    p.setColor(QPalette.BrightText, QColor(t["danger"]))
    p.setColor(QPalette.Highlight, QColor(t["accent"]))
    p.setColor(QPalette.HighlightedText, QColor(t["on_accent"]))
    p.setColor(QPalette.Link, QColor(t["accent"]))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor(t["text_faint"]))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(t["text_faint"]))
    p.setColor(QPalette.Disabled, QPalette.WindowText, QColor(t["text_faint"]))
    return p


def apply_theme(app: QApplication, theme: str = "dark") -> None:
    """Применяет палитру, шрифт и QSS ко всему приложению."""
    app.setStyle("Fusion")
    app.setPalette(_build_palette(theme))
    font = QFont("Segoe UI Variable Text")
    if not font.exactMatch():
        font = QFont("Segoe UI")
    if not font.exactMatch():
        font = QFont("Noto Sans")
    font.setPointSizeF(9.5)
    app.setFont(font)
    app.setStyleSheet(build_stylesheet(theme))


def enable_dark_titlebar(widget) -> None:
    """Заголовок окна в тон теме (безопасно игнорируется вне Windows)."""
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        dwmapi = ctypes.windll.dwmapi
        dark = _luminance(get_palette()["bg"]) < 0.5
        value = ctypes.c_int(1 if dark else 0)
        # DWMWA_USE_IMMERSIVE_DARK_MODE: 20 на Win10 20H1+, 19 на более старых
        for attr in (20, 19):
            if dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            ) == 0:
                break
    except Exception:
        pass
