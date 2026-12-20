"""
scaling.py — масштаб интерфейса через QT_SCALE_FACTOR.

Qt читает переменную окружения до создания QApplication, поэтому смена
масштаба применяется после перезапуска. Масштабируются все размеры сразу,
а не только шрифт: отступы, иконки и фиксированные высоты остаются
согласованными.
"""

from __future__ import annotations

import os
from typing import MutableMapping, Optional

from .config import UI_SCALE_OPTIONS


def normalized_scale(value) -> int:
    try:
        percent = int(value)
    except (TypeError, ValueError):
        return 100
    return percent if percent in UI_SCALE_OPTIONS else 100


def scale_factor_value(percent) -> Optional[str]:
    """Строка для QT_SCALE_FACTOR; None для 100% (системный DPI)."""
    normalized = normalized_scale(percent)
    if normalized == 100:
        return None
    return f"{normalized / 100:g}"


def apply_ui_scale(
    settings,
    environ: Optional[MutableMapping[str, str]] = None,
) -> Optional[str]:
    """Выставляет QT_SCALE_FACTOR по настройке приложения.

    Настройка приложения важнее унаследованной переменной: при перезапуске
    процесс не должен получить старый масштаб. Для 100% переменная удаляется.
    """
    env = os.environ if environ is None else environ
    value = scale_factor_value(settings.get("ui_scale", 100))
    if value is None:
        env.pop("QT_SCALE_FACTOR", None)
        return None
    env["QT_SCALE_FACTOR"] = value
    return value
