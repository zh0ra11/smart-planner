"""
sync_merge.py — трёхстороннее слияние снимков (base/local/remote) для
Wi‑Fi sync и файла ``.sp`` (docs/PLAN-ANDROID-APK.md §6.1).

Чистый модуль: без Qt, без чтения/записи файлов и глобального состояния.
Вход — словари ``{имя_файла: разобранный JSON или None}`` для
``events.json``, ``notes.json``, ``deliveries.json``,
``payment_archive.json``; ``None`` (или значение, не являющееся объектом)
означает «файл отсутствует». Выход — :class:`MergeResult` с итоговыми
снимками; живой ``data/`` модуль не трогает.

Соглашения (местами — уточнения плана, где он допускает два чтения):
- ``local`` — ПК, ``remote`` — телефон; при равных ``updated_at`` ПК
  (local) побеждает. Timestamp'ы сравниваются как ISO-строки
  лексикографически; отсутствующий ``updated_at``/``archived_at`` — пустая
  строка, поле не фабрикуется.
- Сущности сравниваются по строковому ``id``. Записи без ``id``
  игнорируются и в результат не попадают.
- Уровень файла: если файла нет на одной стороне и есть на другой —
  используется та сторона, где он есть (отсутствие файла — не массовое
  удаление). Если файла нет ни там, ни там — его нет в ``files``.
  Исключение — транзакция ``events.json`` + ``payment_archive.json``:
  если хотя бы один из них есть на какой-то стороне, в ``files``
  возвращаются оба (пустой — с сохранённой структурой корня).
- Скалярные поля при конфликте — LWW по ``updated_at``; ``habit_log``
  событий объединяется множеством дат, ``days`` планов доставки —
  объединением по ключу ``(date, kind)`` (дни победителя сначала,
  недостающие дни проигравшего дописаны отсортированными).
- ``payment_archive.json`` — union по ``id``: удаление записей не
  распространяется; при разных данных одного ``id`` — LWW по
  ``archived_at`` (при равенстве local), это считается конфликтом.
- ``migrations`` в ``events.json`` — объединение множеств (sorted, без
  дублей); неизвестные ключи верхнего уровня сохраняются с приоритетом
  local > remote > base; неизвестные поля записей сохраняются как есть.
- ``holidays.json``/``templates.json``/``settings.json`` и любые другие
  имена в v1 не сливаются: значение из ``local`` передаётся как есть,
  из ``remote`` — игнорируется (однонаправленно ПК→телефон).
- Счётчики ``summary`` по файлу считаются относительно ``local``:
  ``added`` — появилось, ``deleted`` — исчезло, ``updated`` — тот же id
  с другим содержимым, ``conflicts`` — число записей в ``details`` для
  файла. ``changed`` — итог хоть в одном файле структурно отличается от
  ``local`` (создание пустой структуры пары-файла изменением не считается).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

EVENTS_FILE = "events.json"
NOTES_FILE = "notes.json"
DELIVERIES_FILE = "deliveries.json"
ARCHIVE_FILE = "payment_archive.json"

# Файлы двустороннего merge в v1.
MERGED_FILES = (EVENTS_FILE, NOTES_FILE, DELIVERIES_FILE, ARCHIVE_FILE)
# Файлы, возвращаемые всегда парой (одна транзакция merge).
TRANSACTION_FILES = (EVENTS_FILE, ARCHIVE_FILE)


@dataclass
class MergeResult:
    """Итог слияния снимков."""

    files: dict = field(default_factory=dict)
    summary: dict = field(default_factory=dict)
    details: list = field(default_factory=list)
    changed: bool = False


# ─── Вспомогательное ─────────────────────────────────────────────────────────


def _as_container(snapshot: Any) -> dict:
    """Снимок-словарь файлов; не-словарь — как пустой набор файлов."""
    return snapshot if isinstance(snapshot, dict) else {}


def _snap(value: Any) -> Optional[dict]:
    """Снимок одного файла: словарь или None (отсутствует/битый не-объект)."""
    return value if isinstance(value, dict) else None


def _entries(snapshot: Any, root_key: str) -> list:
    if not isinstance(snapshot, dict):
        return []
    raw = snapshot.get(root_key)
    return raw if isinstance(raw, list) else []


def _index(snapshot: Any, root_key: str) -> tuple[dict, list]:
    """{id: запись} и порядок id; не-словари и записи без id пропускаются."""
    out: dict[str, dict] = {}
    order: list[str] = []
    for item in _entries(snapshot, root_key):
        if not isinstance(item, dict):
            continue
        ident = item.get("id")
        if not isinstance(ident, str) or not ident.strip():
            continue
        if ident not in out:
            order.append(ident)
        out[ident] = item
    return out, order


def _ts(entry: Optional[dict], key: str = "updated_at") -> str:
    if not isinstance(entry, dict):
        return ""
    value = entry.get(key)
    return value if isinstance(value, str) else ""


def _migration_set(snapshot: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(snapshot, dict):
        raw = snapshot.get("migrations")
        if isinstance(raw, (list, tuple, set)):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    out.add(item)
    return out


def _has_migrations_key(*snapshots: Any) -> bool:
    return any(
        isinstance(s, dict) and "migrations" in s for s in snapshots if s is not None
    )


def _merge_top_keys(base: Any, local: Any, remote: Any, reserved: set) -> dict:
    """Неизвестные ключи верхнего уровня: приоритет local > remote > base."""
    out: dict = {}
    for snapshot in (local, remote, base):
        if not isinstance(snapshot, dict):
            continue
        for key, value in snapshot.items():
            if key in reserved or key in out:
                continue
            out[key] = copy.deepcopy(value)
    return out


def _ensure_root(snapshot: dict, root_key: str) -> None:
    if not isinstance(snapshot.get(root_key), list):
        snapshot[root_key] = []


def _date_set(value: Any) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {item for item in value if isinstance(item, str) and item.strip()}


def _union_habit_log(entry: dict, other: dict) -> None:
    """Объединение отмеченных дат из обеих версий одного события."""
    dates = _date_set(entry.get("habit_log")) | _date_set(other.get("habit_log"))
    if "habit_log" in entry or "habit_log" in other or dates:
        entry["habit_log"] = sorted(dates)


def _day_key(day: dict) -> tuple:
    date_value = day.get("date")
    kind_value = day.get("kind")
    return (
        date_value if isinstance(date_value, str) else "",
        kind_value if isinstance(kind_value, str) and kind_value else "delivery",
    )


def _union_plan_days(entry: dict, other: dict) -> None:
    """Union дней плана по (date, kind): дни победителя, затем недостающие."""
    own = entry.get("days") if isinstance(entry.get("days"), list) else None
    lost = other.get("days") if isinstance(other.get("days"), list) else None
    if own is None and lost is None:
        return
    kept = [day for day in (own or []) if isinstance(day, dict)]
    used = {_day_key(day) for day in kept}
    extras: list[dict] = []
    for day in lost or []:
        if not isinstance(day, dict):
            continue
        key = _day_key(day)
        if key in used:
            continue
        used.add(key)
        extras.append(copy.deepcopy(day))
    extras.sort(key=_day_key)
    entry["days"] = kept + extras


def _diff_counts(local: Any, result: Any, root_key: str) -> dict:
    """added/updated/deleted итогового снимка относительно local."""
    before, _ = _index(local, root_key)
    after, _ = _index(result, root_key)
    return {
        "added": sum(1 for ident in after if ident not in before),
        "updated": sum(
            1 for ident in after if ident in before and after[ident] != before[ident]
        ),
        "deleted": sum(1 for ident in before if ident not in after),
    }


# ─── Ядерное трёхстороннее слияние ───────────────────────────────────────────


def _three_way_entities(
    name: str,
    root_key: str,
    union: Optional[Callable[[dict, dict], None]],
    base: dict,
    local: dict,
    remote: dict,
) -> tuple[dict, list]:
    b_map, _ = _index(base, root_key)
    l_map, l_order = _index(local, root_key)
    r_map, r_order = _index(remote, root_key)

    reserved = {root_key}
    if name == EVENTS_FILE:
        reserved.add("migrations")
    result = _merge_top_keys(base, local, remote, reserved)

    details: list[dict] = []
    merged: dict[str, dict] = {}
    order = list(l_order) + [ident for ident in r_order if ident not in l_map]
    for ident in order:
        b_ent = b_map.get(ident)
        l_ent = l_map.get(ident)
        r_ent = r_map.get(ident)

        pick: Optional[dict] = None
        winner = "local"
        is_conflict = False
        delete_conflict = False

        if l_ent == b_ent:
            # Local не менял (включая удаление) — берём remote.
            pick = r_ent
        elif r_ent == b_ent:
            # Remote не менял — оставляем local.
            pick = l_ent
        elif l_ent == r_ent:
            # Одинаковые правки с обеих сторон — без конфликта.
            pick = l_ent
        else:
            is_conflict = True
            if l_ent is None:
                pick, winner, delete_conflict = r_ent, "remote", True
            elif r_ent is None:
                pick, winner, delete_conflict = l_ent, "local", True
            elif _ts(r_ent) > _ts(l_ent):
                pick, winner = r_ent, "remote"
            else:
                pick, winner = l_ent, "local"
            details.append(
                {
                    "file": name,
                    "id": ident,
                    "resolution": (
                        "delete_vs_modified" if delete_conflict else "updated_at_lww"
                    ),
                    "winner": winner,
                }
            )

        if pick is None:
            continue
        entry = copy.deepcopy(pick)
        if (
            is_conflict
            and union is not None
            and l_ent is not None
            and r_ent is not None
        ):
            # Два устройства могли отметить разные даты: скаляры — у
            # победителя, отметки — объединением из обеих версий.
            union(entry, l_ent if winner == "remote" else r_ent)
        merged[ident] = entry

    result[root_key] = [merged[ident] for ident in order if ident in merged]
    if name == EVENTS_FILE:
        if _has_migrations_key(base, local, remote):
            migrations = (
                _migration_set(base) | _migration_set(local) | _migration_set(remote)
            )
            result["migrations"] = sorted(migrations)
        else:
            result.pop("migrations", None)
    return result, details


def _three_way_archive(base: dict, local: dict, remote: dict) -> tuple[dict, list]:
    """Append-only union архива оплат по id; дубли одного id — LWW."""
    l_map, l_order = _index(local, "records")
    r_map, r_order = _index(remote, "records")

    result = _merge_top_keys(base, local, remote, {"records"})
    details: list[dict] = []
    merged: dict[str, dict] = {}
    order = list(l_order) + [ident for ident in r_order if ident not in l_map]
    for ident in order:
        l_ent = l_map.get(ident)
        r_ent = r_map.get(ident)
        if l_ent is not None and r_ent is not None and l_ent != r_ent:
            if _ts(r_ent, "archived_at") > _ts(l_ent, "archived_at"):
                pick, winner = r_ent, "remote"
            else:
                pick, winner = l_ent, "local"
            details.append(
                {
                    "file": ARCHIVE_FILE,
                    "id": ident,
                    "resolution": "archived_at_lww",
                    "winner": winner,
                }
            )
        else:
            pick = l_ent if l_ent is not None else r_ent
        merged[ident] = copy.deepcopy(pick)

    result["records"] = [merged[ident] for ident in order if ident in merged]
    return result, details


# Что с каким корнем и списком отметок сливать.
_ENTITY_SPECS = {
    EVENTS_FILE: ("events", _union_habit_log),
    NOTES_FILE: ("notes", None),
    DELIVERIES_FILE: ("plans", _union_plan_days),
}


def _empty_structure(name: str, base: Optional[dict]) -> dict:
    """Пустая, но валидная структура файла (для транзакции пары)."""
    root_key = _ENTITY_SPECS[name][0] if name != ARCHIVE_FILE else "records"
    snapshot: dict = {root_key: []}
    if name == EVENTS_FILE:
        migrations = _migration_set(base)
        if base is None or _has_migrations_key(base):
            snapshot["migrations"] = sorted(migrations)
    return snapshot


def _merge_file(
    name: str,
    base: Optional[dict],
    local: Optional[dict],
    remote: Optional[dict],
) -> tuple[dict, list]:
    """Снимок одного merge-файла. Возвращает (итог, details-конфликты)."""
    if name == ARCHIVE_FILE:
        root_key, union = "records", None
    else:
        root_key, union = _ENTITY_SPECS[name]

    if local is None and remote is None:
        return _empty_structure(name, base), []
    if local is None:
        result = copy.deepcopy(remote)
        _ensure_root(result, root_key)
        return result, []
    if remote is None:
        result = copy.deepcopy(local)
        _ensure_root(result, root_key)
        return result, []
    if remote == base:
        # Remote не менялся — no-op, файл остаётся локальным как есть.
        return copy.deepcopy(local), []

    b = base if isinstance(base, dict) else {}
    if name == ARCHIVE_FILE:
        return _three_way_archive(b, local, remote)
    return _three_way_entities(name, root_key, union, b, local, remote)


# ─── Публичный API ───────────────────────────────────────────────────────────


def merge_snapshots(base: dict, local: dict, remote: dict) -> MergeResult:
    """Трёхстороннее слияние снимков; ``local`` — ПК, ``remote`` — телефон.

    ``base`` — снимок после прошлой синхронизации этой пары (или None/пусто
    при первом sync). Файлы вне списка ``MERGED_FILES`` не сливаются и
    передаются из ``local`` как есть.
    """
    base = _as_container(base)
    local = _as_container(local)
    remote = _as_container(remote)

    snaps = {
        name: (
            _snap(base.get(name)),
            _snap(local.get(name)),
            _snap(remote.get(name)),
        )
        for name in MERGED_FILES
    }
    # Транзакция: events.json и payment_archive.json возвращаются парой,
    # если хотя бы один из них есть на локальной или удалённой стороне.
    pair_present = any(
        snaps[name][1] is not None or snaps[name][2] is not None
        for name in TRANSACTION_FILES
    )

    files: dict = {}
    summary: dict = {}
    details: list[dict] = []
    changed = False

    for name in MERGED_FILES:
        b, l, r = snaps[name]
        if name in TRANSACTION_FILES and not pair_present:
            continue
        if name not in TRANSACTION_FILES and l is None and r is None:
            # Файла нет ни на одной живой стороне — не создаём и не сливаем.
            continue

        result, file_details = _merge_file(name, b, l, r)
        root_key = "records" if name == ARCHIVE_FILE else _ENTITY_SPECS[name][0]

        counters = _diff_counts(l, result, root_key)
        counters["conflicts"] = len(file_details)
        summary[name] = counters
        details.extend(file_details)
        files[name] = result

        if result != l:
            # Создание пустой структуры отсутствующего файла — не изменение.
            if l is None and not _entries(result, root_key):
                pass
            else:
                changed = True

    # holidays.json / templates.json / settings.json и прочие имена —
    # однонаправленно ПК→телефон: передаём local как есть, remote игнорируем.
    for name, value in local.items():
        if name in MERGED_FILES:
            continue
        files.setdefault(name, copy.deepcopy(value))

    return MergeResult(files=files, summary=summary, details=details, changed=changed)
