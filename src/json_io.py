"""
json_io.py — атомарная запись JSON и резервные копии файлов данных.

Перед заменой файла данные сбрасываются на диск (fsync), чтобы сбой питания
не оставил пустой/обрезанный JSON. Повреждённый файл перед началом работы с
пустым хранилищем копируется рядом как ``*.corrupt-YYYYMMDD-HHMMSS``: даже
если пользователь сразу добавит новое событие, старые байты останутся для
восстановления.
"""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime


def backup_file(path: str, tag: str = "bak") -> str | None:
    """Копирует существующий файл рядом с суффиксом ``.<tag>-<stamp>``."""
    if not path or not os.path.exists(path):
        return None
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = f"{path}.{tag}-{stamp}"
    counter = 1
    while os.path.exists(candidate):
        candidate = f"{path}.{tag}-{stamp}-{counter}"
        counter += 1
    try:
        shutil.copy2(path, candidate)
    except OSError:
        return None
    return candidate


def backup_corrupt_file(path: str) -> str | None:
    """Сохраняет копию файла, который не удалось разобрать."""
    return backup_file(path, tag="corrupt")


def save_json_atomic(path: str, data, indent: int = 2) -> None:
    """Пишет JSON через временный файл, fsync и os.replace."""
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}"
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=indent)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        try:
            if os.path.exists(tmp):
                os.unlink(tmp)
        except OSError:
            pass
    if os.name != "nt" and directory:
        try:
            dir_fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
