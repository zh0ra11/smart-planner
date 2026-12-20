"""
winwindow.py — нативные переключатели окна Windows.

Панель задач: ``WS_EX_TOOLWINDOW`` убирает кнопку окна из панели и Alt+Tab,
не меняя рамку и не пересоздавая окно. ``WS_EX_APPWINDOW`` возвращает кнопку.
На других ОС функции ничего не делают.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Optional

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020


def taskbar_exstyle(style: int, show_icon: bool) -> int:
    """Возвращает ex-style с кнопкой панели задач или без неё."""
    if show_icon:
        return (int(style) & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW
    return (int(style) | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW


def _user32():
    if sys.platform != "win32":
        return None
    try:
        return ctypes.WinDLL("user32", use_last_error=True)
    except (AttributeError, OSError):
        return None


def apply_taskbar_icon(hwnd: Optional[int], show_icon: bool) -> bool:
    """Применяет стиль к нативному окну. Возвращает False на не-Windows."""
    if sys.platform != "win32" or not hwnd:
        return False
    user32 = _user32()
    if user32 is None:
        return False

    get_long = getattr(user32, "GetWindowLongPtrW", None)
    set_long = getattr(user32, "SetWindowLongPtrW", None)
    if get_long is None or set_long is None:
        get_long = user32.GetWindowLongW
        set_long = user32.SetWindowLongW
    get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
    get_long.restype = ctypes.c_ssize_t
    set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    set_long.restype = ctypes.c_ssize_t

    try:
        current = int(get_long(ctypes.c_void_p(hwnd), GWL_EXSTYLE))
        set_long(
            ctypes.c_void_p(hwnd),
            GWL_EXSTYLE,
            ctypes.c_ssize_t(taskbar_exstyle(current, show_icon)),
        )
        user32.SetWindowPos.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        user32.SetWindowPos.restype = ctypes.c_bool
        user32.SetWindowPos(
            ctypes.c_void_p(hwnd),
            None,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
            | SWP_FRAMECHANGED,
        )
        return True
    except (AttributeError, OSError, ValueError):
        return False
