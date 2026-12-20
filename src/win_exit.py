"""
win_exit.py — завершение процесса Windows без диалога «Ошибка приложения».

Qt 6.12 при выгрузке DLL иногда падает с 0xC0000005 (чтение по нулевому
адресу) уже после того, как все данные сохранены. Падение происходит в
DllMain(DLL_PROCESS_DETACH), поэтому:

* ``sys.exit()`` и обычный возврат из ``main()`` доходят до выгрузки DLL;
* ``os._exit()`` вызывает ExitProcess, который тоже выполняет detach, —
  он не спасает;
* ``TerminateProcess(GetCurrentProcess(), code)`` завершает процесс сразу,
  без DllMain, Python-финализации и atexit. Код выхода сохраняется.

Перед завершением обязательно сохранить данные и вызвать ``flush()``.
``SetErrorMode`` дополнительно убирает системный диалог, если падение
случится раньше — во время работы.
"""

from __future__ import annotations

import sys

# SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX | SEM_NOOPENFILEERRORBOX
_ERROR_MODE = 0x0001 | 0x0002 | 0x8000


def suppress_windows_error_dialogs() -> None:
    """Запрещает Windows показывать диалоги о падении процесса."""
    if sys.platform != "win32":
        return
    import ctypes

    ctypes.windll.kernel32.SetErrorMode(_ERROR_MODE)


def hard_exit(code: int = 0) -> None:
    """Выход с кодом ``code`` без финализации Python и выгрузки Qt DLL."""
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:  # noqa: BLE001 — потоки могли быть уже закрыты
        pass

    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        kernel32.TerminateProcess.restype = ctypes.c_int
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), int(code) & 0xFFFFFFFF)
        # TerminateProcess не возвращается; строки ниже — страховка.
        return

    raise SystemExit(code)
