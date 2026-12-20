"""restart_env.py — очистка окружения PyInstaller при перезапуске.

В onefile-сборке PyInstaller дочерний процесс с тем же exe наследует
переменные ``_PYI_*`` и ``_MEI*`` и переиспользует временную папку
родителя (``sys._MEIPASS``). Если родитель сразу завершается, его
bootloader удаляет эту папку — у нового процесса пропадают ресурсы
(иконки, SVG-галочки), а следующий перезапуск падает. Поэтому перед
запуском новой копии приложения переменные окружения очищаются, чтобы
bootloader распаковал свежий экземпляр.
"""

from __future__ import annotations

import os
import sys

_PYI_PREFIXES = ("_PYI_", "_MEI")
_LIBRARY_PATH_KEYS = ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "LIBPATH")


def clean_restart_environment(
    environ: dict[str, str] | None = None,
    meipass: str | None = None,
) -> dict[str, str]:
    """Return a copy of ``environ`` safe for launching a fresh frozen app."""
    env = dict(os.environ if environ is None else environ)
    if meipass is None:
        meipass = getattr(sys, "_MEIPASS", None)

    for key in list(env):
        upper = key.upper()
        if upper.startswith(_PYI_PREFIXES) or upper == "_MEIPASS2":
            env.pop(key, None)

    library_keys = {key.upper() for key in _LIBRARY_PATH_KEYS}
    for key in list(env):
        if not key.upper().endswith("_ORIG"):
            continue
        base = key.upper()[: -len("_ORIG")]
        if base not in library_keys:
            continue
        orig = env.pop(key, "")
        existing = next(
            (name for name in env if name.upper() == base), None
        )
        if orig:
            if existing is None:
                existing = base
            env[existing] = orig
        elif existing is not None:
            env.pop(existing, None)

    if meipass:
        for key in list(env):
            if key.upper() not in library_keys:
                continue
            parts = [
                part
                for part in env.get(key, "").split(os.pathsep)
                if part and os.path.normpath(part) != os.path.normpath(meipass)
            ]
            if parts:
                env[key] = os.pathsep.join(parts)
            else:
                env.pop(key, None)

    return env
