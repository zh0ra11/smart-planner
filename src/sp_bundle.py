"""
sp_bundle.py — файловый обмен с Android без Wi‑Fi: архив ``.sp``.

``.sp`` — обычный ZIP:
  manifest.json  {"app": "Smart Planner", "version": …, "exported_at": …, "files": [...]}
  data/<name>.json — JSON-файлы каталога данных (как есть, байт-в-байт).

Экспорт на ПК кладёт в архив все *.json из data/ (кроме settings.json и
резервных копий). Импорт с телефона разбирает архив целиком (fail closed:
битый JSON отменяет импорт), затем сливает четыре двусторонних файла с
текущими данными через [sync_merge.merge_snapshots] с ``base = {}``:
новые записи добавляются, изменённые разрешаются по ``updated_at``,
``habit_log``/``payment_archive`` объединяются, удаления на телефоне без
общей базы не воскрешают чужие данные. ``holidays.json``/``templates.json``
и ``settings*.json`` из телефона на ПК не применяются (в v1 они
однонаправленны ПК→телефон).
"""

from __future__ import annotations

import json
import os
import re
import zipfile
from datetime import datetime

from .config import APP_NAME, APP_VERSION
from .json_io import backup_file, save_json_atomic
from .sync_merge import MERGED_FILES, merge_snapshots

MANIFEST_NAME = "manifest.json"
DATA_PREFIX = "data/"
SAFE_JSON_NAME = re.compile(r"^[A-Za-z0-9_.\-]+\.json$")
MAX_ENTRY_BYTES = 100 * 1024 * 1024
MAX_TOTAL_BYTES = 300 * 1024 * 1024


class SpBundleError(Exception):
    """Архив .sp не прочитан или не прошёл проверку."""


def _list_data_json(data_dir: str) -> list[str]:
    if not os.path.isdir(data_dir):
        return []
    names = []
    for name in sorted(os.listdir(data_dir)):
        if not name.endswith(".json"):
            continue
        if name == "settings.json" or name == "settings.mobile.json":
            continue
        if not SAFE_JSON_NAME.fullmatch(name):
            continue
        if not os.path.isfile(os.path.join(data_dir, name)):
            continue
        names.append(name)
    return names


def export_sp(data_dir: str, target_path: str) -> list[str]:
    """Собирает ``.sp`` из JSON-файлов ``data_dir``; возвращает имена файлов.

    Запись атомарная: сначала ``<target>.tmp``, затем ``os.replace``.
    Исключение [SpBundleError]/[OSError] — целевой файл не тронут.
    """
    names = _list_data_json(data_dir)
    manifest = {
        "app": APP_NAME,
        "version": APP_VERSION,
        "exported_at": datetime.now().isoformat(),
        "files": names,
    }
    target_dir = os.path.dirname(os.path.abspath(target_path)) or "."
    os.makedirs(target_dir, exist_ok=True)
    tmp_path = f"{target_path}.tmp.{os.getpid()}"
    try:
        with zipfile.ZipFile(
            tmp_path, "w", compression=zipfile.ZIP_DEFLATED
        ) as archive:
            archive.writestr(
                MANIFEST_NAME,
                json.dumps(manifest, ensure_ascii=False, indent=2),
            )
            for name in names:
                source = os.path.join(data_dir, name)
                with open(source, "rb") as handle:
                    raw = handle.read()
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError) as error:
                    raise SpBundleError(
                        f"{name}: некорректный JSON ({error})"
                    ) from error
                if not isinstance(parsed, (dict, list)):
                    raise SpBundleError(f"{name}: ожидался объект или список")
                archive.writestr(DATA_PREFIX + name, raw)
        os.replace(tmp_path, target_path)
    finally:
        try:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except OSError:
            pass
    return names


def read_sp(path: str) -> dict:
    """Читает и проверяет ``.sp`` целиком; возвращает ``{имя: JSON}``.

    ``settings.json``/``settings.mobile.json`` пропускаются; небезопасные
    имена, битый JSON и превышение лимитов — [SpBundleError].
    """
    files: dict = {}
    total = 0
    try:
        with zipfile.ZipFile(path, "r") as archive:
            names = archive.namelist()
            if MANIFEST_NAME in names:
                try:
                    manifest = json.loads(
                        archive.read(MANIFEST_NAME).decode("utf-8")
                    )
                except (ValueError, UnicodeDecodeError) as error:
                    raise SpBundleError(
                        f"manifest.json: некорректный JSON ({error})"
                    ) from error
                if not isinstance(manifest, dict):
                    raise SpBundleError("manifest.json: ожидался объект")
            for info in archive.infolist():
                if info.is_dir() or not info.filename.startswith(DATA_PREFIX):
                    continue
                if not info.filename.endswith(".json"):
                    continue
                name = info.filename[len(DATA_PREFIX):]
                if (
                    name in ("settings.json", "settings.mobile.json")
                    or ".bak-" in name or ".corrupt-" in name
                ):
                    continue
                if not SAFE_JSON_NAME.fullmatch(name):
                    raise SpBundleError(f"небезопасное имя файла: {name}")
                if info.file_size > MAX_ENTRY_BYTES:
                    raise SpBundleError(f"{name}: файл слишком большой")
                with archive.open(info, "r") as handle:
                    raw = handle.read(MAX_ENTRY_BYTES + 1)
                if len(raw) > MAX_ENTRY_BYTES:
                    raise SpBundleError(f"{name}: файл слишком большой")
                total += len(raw)
                if total > MAX_TOTAL_BYTES:
                    raise SpBundleError("архив слишком большой")
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError) as error:
                    raise SpBundleError(
                        f"{name}: некорректный JSON ({error})"
                    ) from error
                if not isinstance(parsed, (dict, list)):
                    raise SpBundleError(f"{name}: ожидался объект или список")
                files[name] = parsed
    except zipfile.BadZipFile as error:
        raise SpBundleError(f"не архив .sp: {error}") from error
    return files


def _read_local_snapshot(data_dir: str, names) -> dict:
    snapshot: dict = {}
    for name in names:
        path = os.path.join(data_dir, name)
        if not os.path.exists(path):
            snapshot[name] = None
            continue
        try:
            with open(path, "r", encoding="utf-8") as handle:
                value = json.load(handle)
        except (OSError, ValueError, UnicodeDecodeError) as error:
            raise SpBundleError(f"{name}: не удалось прочитать ({error})") from error
        snapshot[name] = value if isinstance(value, dict) else None
    return snapshot


def import_sp_into_data(
    data_dir: str, archive_path: str
) -> tuple[list[dict], dict]:
    """Сливает двусторонние файлы из ``.sp`` в ``data_dir``.

    Возвращает ``(details, summary)`` из [merge_snapshots]. Перед
    перезаписью изменённых файлов создаётся ``.bak-*`` (существующий
    ``backup_file``); запись атомарная. Если менять нечего — файлы не
    трогаются.
    """
    incoming = read_sp(archive_path)
    local = _read_local_snapshot(data_dir, MERGED_FILES)
    remote: dict = {}
    for name in MERGED_FILES:
        value = incoming.get(name)
        remote[name] = value if isinstance(value, dict) else None
    result = merge_snapshots({}, local, remote)
    merged = result.files
    to_write: list[tuple[str, dict]] = []
    for name in MERGED_FILES:
        value = merged.get(name)
        if not isinstance(value, dict):
            continue
        if value == local.get(name):
            continue
        to_write.append((name, value))
    if to_write:
        os.makedirs(data_dir, exist_ok=True)
        for name, _value in to_write:
            if os.path.exists(os.path.join(data_dir, name)):
                backup_file(os.path.join(data_dir, name), "bak")
        for name, value in to_write:
            save_json_atomic(os.path.join(data_dir, name), value)
    return result.details, result.summary
