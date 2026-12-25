"""
data_lock.py — межпроцессная блокировка каталога данных Smart Planner.

Один экземпляр приложения (GUI или ``--add``) держит эксклюзивную
блокировку файла ``.smartplanner.lock`` рядом с ``events.json``. Второй
процесс не открывает данные на запись и не затирает чужие изменения.
"""

from __future__ import annotations

import atexit
import os
import time

try:  # POSIX
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

try:  # Windows
    import msvcrt
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None


class DataLockError(RuntimeError):
    """Каталог данных уже занят другим экземпляром."""


class DataLock:
    """Эксклюзивная блокировка файла (flock на POSIX, locking на Windows)."""

    def __init__(self, lock_file: str):
        self.lock_file = lock_file
        self._handle = None
        self._released = False

    def acquire(self, timeout: float = 0.0) -> "DataLock":
        directory = os.path.dirname(os.path.abspath(self.lock_file))
        if directory:
            os.makedirs(directory, exist_ok=True)
        handle = open(self.lock_file, "a+b")
        try:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
        except OSError:
            pass
        deadline = time.monotonic() + max(0.0, float(timeout or 0.0))
        while True:
            try:
                self._lock_handle(handle)
            except OSError as error:
                handle.close()
                if time.monotonic() < deadline:
                    time.sleep(0.1)
                    handle = open(self.lock_file, "a+b")
                    handle.seek(0)
                    continue
                raise DataLockError(
                    f"каталог данных уже используется другим экземпляром: {error}"
                ) from error
            self._handle = handle
            self._released = False
            atexit.register(self.release)
            return self

    @staticmethod
    def _lock_handle(handle) -> None:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        elif msvcrt is not None:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:  # pragma: no cover - неизвестная платформа
            raise DataLockError("блокировка файлов не поддерживается платформой")

    @staticmethod
    def _unlock_handle(handle) -> None:
        if fcntl is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        elif msvcrt is not None:
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        handle = self._handle
        self._handle = None
        if handle is None:
            return
        try:
            self._unlock_handle(handle)
        finally:
            try:
                handle.close()
            except OSError:
                pass
            try:
                atexit.unregister(self.release)
            except Exception:
                pass

    def __enter__(self) -> "DataLock":
        return self.acquire()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()

    def __del__(self):
        try:
            self.release()
        except Exception:
            pass
