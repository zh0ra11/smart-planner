"""
storage.py — Локальное JSON-хранилище событий
Smart Planner 1.0 by z.h.0.r.a
"""

from __future__ import annotations

import calendar as _calendar
import functools
import json
import os
import re
import shutil
import threading
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Dict, Iterator, List, Optional

from .config import (
    CONFLICT_DEFAULT_MINUTES,
    get_data_file,
    get_settings_file,
)
from .data_lock import DataLock, DataLockError
from .i18n import tr
from .json_io import backup_corrupt_file, backup_file, save_json_atomic
from .models import Event, normalize_cost
from .description_clean import first_sentence
from .delivery import DeliveryStore
from .payment_archive import PaymentArchive, PaymentRecord
from .recurrence import (
    dates_between as custom_dates_between,
    matches_date as custom_matches_date,
    next_datetime as custom_next_datetime,
    occurrence_on_date as custom_occurrence_on_date,
    parse_custom_recurrence,
)


def _locked(method):
    """Все операции с коллекцией — под одним RLock (GUI + локальный API)."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


def _time_to_minutes(value: Optional[str]) -> Optional[int]:
    if not value:
        return None
    try:
        hour, minute = value.split(":")[:2]
        hour_i, minute_i = int(hour), int(minute)
    except (ValueError, TypeError):
        return None
    if not (0 <= hour_i <= 23 and 0 <= minute_i <= 59):
        return None
    return hour_i * 60 + minute_i


def _minutes_to_time(value: int) -> str:
    value = max(0, min(24 * 60 - 1, value))
    return f"{value // 60:02d}:{value % 60:02d}"


def _recurrence_step(recurrence: Optional[str], prefix: str) -> int:
    """Положительный шаг из ``prefix:N`` или 0, если формат не тот."""
    if not recurrence or not recurrence.startswith(prefix + ":"):
        return 0
    try:
        value = int(recurrence.split(":", 1)[1])
    except (IndexError, ValueError):
        return 0
    return value if value > 0 else 0


_COST_PATTERN = re.compile(
    r"(?:(?P<cur_before>\$|€|₽)\s*(?P<amount_before>\d+(?:[.,]\d{1,2})?)"
    r"|(?P<amount_after>\d+(?:[.,]\d{1,2})?)\s*"
    r"(?P<cur_after>\$|€|₽|USD|EUR|BYN|RUB|руб\.?))",
    re.IGNORECASE,
)


def _parse_description_cost(text: str) -> Optional[tuple[str, str]]:
    """Ищет стоимость в описании: «10 USD», «10$», «€15», «500 руб.».

    Возвращает ``(сумма, валюта)`` или None. Нужно для разового переноса
    старых подписок, где стоимость записана в описании.
    """
    match = _COST_PATTERN.search(text or "")
    if not match:
        return None
    amount = match.group("amount_before") or match.group("amount_after") or ""
    if not amount:
        return None
    raw = (match.group("cur_before") or match.group("cur_after") or "").lower()
    if raw in ("$", "usd"):
        currency = "USD"
    elif raw in ("€", "eur"):
        currency = "EUR"
    elif raw in ("₽", "rub", "руб", "руб."):
        currency = "RUB"
    elif raw in ("byn", "бел. руб", "бел.руб"):
        currency = "BYN"
    else:
        currency = "USD"
    return normalize_cost(amount), currency


def _event_origin_dt(event: "Event") -> Optional[datetime]:
    """Первый момент события как datetime; None для события без даты."""
    if not event.date:
        return None
    try:
        return datetime.fromisoformat(
            f"{event.date}T{event.time or '00:00'}"
        )
    except (ValueError, TypeError):
        return None


_SOLAR_TITLE_RE = re.compile(
    r"^\s*(?:Sunrise|Sunset|Восход|Закат)\s*:\s*\d{1,2}[:.]\d{2}",
    re.IGNORECASE,
)

# Маркеры миграций, которые уже применены к новому файлу. Для нового
# пользователя они ставятся сразу, чтобы отложенные миграции не изменили
# его собственные события при следующем запуске.
KNOWN_MIGRATIONS = (
    "payments-1",
    "recurring-done-1",
    "holiday-descriptions-1",
)

_HOLIDAY_TITLE_RE = re.compile(
    r"(?i)(беларус|республик[аи]\s+беларус|праздник|празднован|"
    r"день\s+памяти|день\s+(?:святого|святителя|празднования)|"
    r"рождеств|пасх|крещен|сочельник|благовещ|преображен|успен|"
    r"покров|воздвижен|введен|сретени|троиц|икон[ыа]|свят(?:ой|ая|итель)|"
    r"великомучен|мученик|собор|пост|индикт|новолетие|громниц|сороки|"
    r"купалье|зажинки|пилиповка)"
)


class StorageAccessError(OSError):
    """Файл данных нельзя прочитать или безопасно перезаписать."""


# Пропущенное вхождение повторяющейся задачи держим в «Предстоящих», пока
# оно не старше этого срока; более давнее пропускаем к следующему будущему.
RECURRING_OVERDUE_DAYS = 30


class EventStorage:
    """Загружает, сохраняет и управляет коллекцией Event-объектов.

    В памяти держим три представления:
      * `_index` — обычные события по дате;
      * `_recurring` — только повторяющиеся;
      * `_undated` — планы без даты.
    Так `for_date()` не перебирает весь файл на каждый день календаря.
    """

    def __init__(self, data_file: Optional[str] = None,
                 archive_file: Optional[str] = None,
                 lock: bool = False,
                 lock_timeout: float = 0.0):
        self._file = data_file or get_data_file()
        archive_path = archive_file
        if archive_path is None and data_file is not None:
            archive_path = os.path.join(
                os.path.dirname(os.path.abspath(data_file)),
                "payment_archive.json",
            )
        self._archive = PaymentArchive(archive_path)
        delivery_path = os.path.join(
            os.path.dirname(os.path.abspath(self._file)),
            "deliveries.json",
        )
        self._deliveries = DeliveryStore(delivery_path)
        self._lock = threading.RLock()
        self._events: Dict[str, Event] = {}
        self._index: Dict[str, List[Event]] = {}
        self._recurring: List[Event] = []
        self._undated: List[Event] = []
        self._migrations: set[str] = set()
        self.quarantined: List[dict] = []
        self._load_error: Optional[str] = None
        self._save_blocked_reason: Optional[str] = None
        self._instance_lock: Optional[DataLock] = None
        if lock:
            lock_file = os.path.join(
                os.path.dirname(os.path.abspath(self._file)),
                ".smartplanner.lock",
            )
            data_lock = DataLock(lock_file)
            try:
                data_lock.acquire(timeout=lock_timeout)
            except DataLockError:
                raise
            self._instance_lock = data_lock
        try:
            self.load()
        except Exception:
            self.close()
            raise

    @property
    def load_error(self) -> Optional[str]:
        """Ошибка чтения/защиты файла; при ней запись в файл запрещена."""
        return self._load_error or self._save_blocked_reason

    def close(self) -> None:
        lock = self._instance_lock
        self._instance_lock = None
        if lock is not None:
            lock.release()

    @property
    def payment_archive(self) -> PaymentArchive:
        """История завершённых оплат."""
        return self._archive

    @property
    def deliveries(self) -> DeliveryStore:
        """Планы доставки."""
        return self._deliveries

    # ─── I/O ─────────────────────────────────────────────────────────────────

    @_locked
    def load(self) -> None:
        self._load_error = None
        self._save_blocked_reason = None
        self.quarantined = []
        if not os.path.exists(self._file):
            self._events = {}
            self._migrations = set(KNOWN_MIGRATIONS)
            self._rebuild_index()
            return

        try:
            with open(self._file, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except OSError as error:
            # Файл занят/недоступен (антивирус, сетевой диск, права):
            # это не порча JSON. Ничего не очищаем и не перезаписываем.
            self._load_error = str(error)
            self._events = {}
            self._migrations = set()
            self._rebuild_index()
            return
        except (ValueError, TypeError, UnicodeDecodeError) as error:
            self._mark_corrupt(error)
            self._rebuild_index()
            return

        try:
            if not isinstance(raw, dict):
                raise ValueError(tr("events.json: ожидался объект"))
            items = raw.get("events", [])
            if not isinstance(items, list):
                raise ValueError(tr("events.json: events должен быть списком"))
            migrations = raw.get("migrations") or []
            if not isinstance(migrations, (list, tuple, set)):
                migrations = []
        except (ValueError, TypeError) as error:
            self._mark_corrupt(error)
            self._rebuild_index()
            return

        loaded = {}
        rejected = []
        for item in items:
            if not isinstance(item, dict):
                rejected.append(item)
                continue
            raw_id = item.get("id")
            raw_title = item.get("title")
            if (
                not isinstance(raw_id, str)
                or not raw_id.strip()
                or not isinstance(raw_title, str)
            ):
                rejected.append(item)
                continue
            try:
                event = Event.from_dict(item)
            except Exception:  # noqa: BLE001 — плохая запись не рушит файл
                rejected.append(item)
                continue
            loaded[event.id] = event

        self._events = loaded
        self._migrations = {str(name) for name in migrations}
        if rejected:
            self._quarantine_rejected(rejected)
        self._rebuild_index()
        self._migrate_payments()
        self._migrate_recurring_done()
        self._clean_holiday_descriptions()

    def _mark_corrupt(self, error) -> None:
        backup = backup_corrupt_file(self._file)
        if backup is None:
            self._save_blocked_reason = tr(
                "Файл данных повреждён, резервную копию создать не удалось: "
                "{error}"
            ).format(error=error)
        self._events = {}
        self._migrations = set()

    def _quarantine_rejected(self, rejected: list) -> None:
        """Сохраняет плохие записи отдельным файлом, не теряя хорошие."""
        self.quarantined = list(rejected)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = f"{self._file}.rejected-{stamp}.json"
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "rejected_at": datetime.now().isoformat(),
                        "records": rejected,
                    },
                    handle,
                    ensure_ascii=False,
                    indent=2,
                )
        except OSError:
            pass

    @_locked
    def _finish_migration(self, name: str) -> None:
        self._migrations.add(name)
        if os.path.exists(self._file):
            try:
                self.save()
            except Exception:
                pass

    @_locked
    def _migrate_payments(self) -> int:
        """Разово переносит старые подписки в оплаты.

        Событие с тегом «оплата» и стоимостью в описании получает
        ``payment=True``, сумму и валюту; дата и повторение сохраняются.
        Перед записью — резервная копия.
        Маркер ``payments-1`` в файле гарантирует, что миграция выполняется
        один раз: если пользователь потом снимет галочку «Оплата», она не
        вернётся.
        """
        if "payments-1" in self._migrations:
            return 0
        pending = []
        for event in self._events.values():
            if event.payment:
                continue
            tags = {
                str(tag).strip().casefold().lstrip("#")
                for tag in event.tags
            }
            if "оплата" not in tags:
                continue
            parsed = _parse_description_cost(event.description)
            if parsed is None:
                continue
            pending.append((event, parsed[0], parsed[1]))
        if not pending:
            self._finish_migration("payments-1")
            return 0
        if os.path.exists(self._file):
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            try:
                shutil.copy2(self._file, f"{self._file}.bak-{stamp}")
            except OSError:
                # Без резервной копии данные не меняем.
                return 0
        for event, amount, currency in pending:
            event.payment = True
            if not event.cost:
                event.cost = amount
            event.currency = currency
            event.touch()
        self._migrations.add("payments-1")
        self.save()
        return len(pending)

    @_locked
    def _migrate_recurring_done(self) -> int:
        """Переносит старую общую отметку «Готово» повторов в журнал дат.

        Раньше статус «Готово» у повторяющегося события скрывал все его
        вхождения навсегда. Теперь выполнение хранится по датам в
        ``habit_log``; старой отметке соответствует дата самого события
        (первое вхождение). Маркер ``recurring-done-1`` делает миграцию
        одноразовой, перед записью создаётся резервная копия.
        """
        from .config import STATUS_DONE, STATUS_TODO

        if "recurring-done-1" in self._migrations:
            return 0
        pending = []
        for event in self._events.values():
            if (
                event.recurrence
                and not event.habit
                and not event.payment
                and event.status == STATUS_DONE
                and not event.habit_log
                and event.date
            ):
                try:
                    date.fromisoformat(event.date)
                except (ValueError, TypeError):
                    continue
                pending.append(event)
        if not pending:
            self._finish_migration("recurring-done-1")
            return 0
        if os.path.exists(self._file):
            if backup_file(self._file, "bak") is None:
                return 0
        for event in pending:
            event.habit_log = [event.date]
            event.status = STATUS_TODO
            event.touch()
        self._migrations.add("recurring-done-1")
        self.save()
        return len(pending)

    @_locked
    def _clean_holiday_descriptions(self) -> int:
        """Чистит обрезанные описания праздников, импортированных из .ics.

        calend.ru отдаёт DESCRIPTION длиной ~240–250 символов, обрезанным
        на полуслове. Оставляем первое законченное предложение, а если его
        нет — очищаем описание. Маркер ``holiday-descriptions-1`` делает
        миграцию одноразовой; перед записью — резервная копия.
        """
        if "holiday-descriptions-1" in self._migrations:
            return 0
        pending = []
        for event in self._events.values():
            description = event.description or ""
            if (
                event.recurrence != "yearly"
                or len(description) < 150
                or event.important
                or event.payment
                or event.habit
                or not _HOLIDAY_TITLE_RE.search(event.title or "")
            ):
                continue
            # Оставляем только первое законченное предложение, даже если
            # источник оборвался на границе предложения и успел добавить
            # ещё пару.
            cleaned = first_sentence(description)
            if cleaned != description:
                pending.append((event, cleaned))
        if not pending:
            self._finish_migration("holiday-descriptions-1")
            return 0
        if os.path.exists(self._file):
            if backup_file(self._file, "bak") is None:
                return 0
        for event, cleaned in pending:
            event.description = cleaned
            event.touch()
        self._migrations.add("holiday-descriptions-1")
        self.save()
        return len(pending)

    @_locked
    def save(self) -> None:
        reason = self._load_error or self._save_blocked_reason
        if reason:
            raise StorageAccessError(reason)
        data = {"events": [e.to_dict() for e in self._events.values()]}
        if self._migrations:
            data["migrations"] = sorted(self._migrations)
        save_json_atomic(self._file, data)

    def _rebuild_index(self) -> None:
        self._index = {}
        self._recurring = []
        self._undated = []
        for ev in self._events.values():
            if not ev.date:
                self._undated.append(ev)
            elif ev.recurrence:
                self._recurring.append(ev)
            else:
                self._index.setdefault(ev.date, []).append(ev)

    # ─── CRUD ────────────────────────────────────────────────────────────────

    @_locked
    def add(self, event: Event) -> Event:
        self._events[event.id] = event
        self._rebuild_index()
        self.save()
        return event

    @_locked
    def update(self, event: Event) -> Event:
        event.touch()
        self._events[event.id] = event
        self._rebuild_index()
        self.save()
        return event

    @_locked
    def delete(self, event_id: str) -> bool:
        if event_id in self._events:
            del self._events[event_id]
            self._rebuild_index()
            self.save()
            return True
        return False

    def _remove_event(self, event_id: str) -> None:
        """Убирает событие из памяти без записи; вызывающий сохраняет сам."""
        self._events.pop(event_id, None)
        self._rebuild_index()

    @_locked
    def get(self, event_id: str) -> Optional[Event]:
        return self._events.get(event_id)

    @_locked
    def all(self) -> List[Event]:
        return list(self._events.values())

    @_locked
    def snapshot(self) -> List[dict]:
        """Снимок для локального API: словари, без ссылок на живые объекты."""
        return [event.to_dict() for event in self._events.values()]

    # ─── Фильтрация ──────────────────────────────────────────────────────────

    @_locked
    def for_date(self, target_date: str) -> List[Event]:
        """Возвращает события на заданную дату (YYYY-MM-DD)."""
        result = list(self._index.get(target_date, ()))
        for ev in self._recurring:
            if self._matches_recurrence(ev, target_date):
                interval = parse_custom_recurrence(ev.recurrence)
                if interval is not None:
                    origin = _event_origin_dt(ev)
                    if origin is not None:
                        occurrence = custom_occurrence_on_date(
                            origin, interval,
                            date.fromisoformat(target_date),
                        )
                        if occurrence is not None:
                            result.append(self._occurrence_copy(ev, occurrence))
                elif self.is_time_recurrence(ev.recurrence):
                    occurrence = self._time_occurrence_on(ev, target_date)
                    if occurrence is not None:
                        result.append(self._occurrence_copy(ev, occurrence))
                else:
                    result.append(ev)
        return sorted(result, key=lambda e: (e.time or "99:99", e.title))

    @_locked
    def undated(self) -> List[Event]:
        """События без даты."""
        return list(self._undated)

    @_locked
    def planner_undated(self) -> List[Event]:
        """Планы без даты; привычки и оплаты без даты идут в свои разделы."""
        return [
            event for event in self._undated
            if not event.habit and not event.payment
        ]

    @_locked
    def upcoming(self, days: int = 30) -> List[Event]:
        """Предстоящие события в течение N дней.

        Если days < 0, возвращает все будущие события (режим ALL).
        Повторяющиеся события и yearly-дни рождения включаются по ближайшему
        вхождению, даже если исходная дата была много лет назад.
        """
        today = date.today()
        result = []

        if days < 0:
            cutoff = date.max  # режим «Все» — без ограничения горизонта
        else:
            cutoff = today + timedelta(days=days)

        for ev in self._events.values():
            if ev.recurrence:
                if self.is_time_recurrence(ev.recurrence):
                    next_dt = self.next_occurrence_datetime(ev, datetime.now())
                    if next_dt and today <= next_dt.date() <= cutoff:
                        result.append(
                            (next_dt.date(), self._occurrence_copy(ev, next_dt))
                        )
                    continue
                if ev.payment:
                    # Повторяющаяся оплата живёт по ближайшему незакрытому
                    # сроку (payment_due_date): закрытые ранней оплатой
                    # вхождения не попадают в «Предстоящие» и не сдвигают
                    # сортировку назад.
                    next_occ = self._coerce_day(self.payment_due_date(ev, today))
                elif ev.habit:
                    next_occ = self.next_occurrence(ev, today)
                else:
                    next_occ = self.recurring_due_date(ev, today)
                if next_occ and (next_occ < today or next_occ <= cutoff):
                    result.append((next_occ, ev))
            elif ev.date_obj:
                if today <= ev.date_obj <= cutoff:
                    result.append((ev.date_obj, ev))

        result.sort(key=lambda pair: (
            pair[0].isoformat(),
            pair[1].time or "99:99",
            pair[1].title,
        ))
        return [ev for _occ, ev in result]

    @_locked
    def past(self) -> List[Event]:
        """Прошедшие события: дата раньше сегодняшней и без повторения.

        Импортированные из Google Calendar дни рождения часто приходят
        обычными событиями со старой датой и без RRULE — этот режим
        показывает их все. Повторяющиеся события сюда не попадают: их
        ближайшее вхождение и так видно в «Предстоящих».
        """
        today = date.today()
        result = [
            event for event in self._events.values()
            if not event.payment
            and not event.recurrence
            and event.date_obj is not None
            and event.date_obj < today
        ]
        result.sort(key=lambda event: (
            -event.date_obj.toordinal(),
            event.time or "99:99",
            event.title.casefold(),
        ))
        return result

    @staticmethod
    def recurring_due_date(
        event: "Event", today: Optional[date] = None
    ) -> "Optional[date]":
        """Ближайшее невыполненное вхождение повторяющейся задачи.

        Если у события уже есть отметки в ``habit_log``, следующее должное
        вхождение считается после последней отметки — поэтому пропущенный
        вчера срок остаётся видимым (не старше ``RECURRING_OVERDUE_DAYS``),
        а не перескакивает через него к следующему будущему. Без отметок
        поведение прежнее: ближайшее вхождение от сегодняшнего дня.
        """
        if not event.date or not event.recurrence:
            return None
        start = today or date.today()
        done_days = []
        for raw_day in event.habit_log:
            try:
                parsed = date.fromisoformat(str(raw_day))
            except (ValueError, TypeError):
                continue
            done_days.append(parsed)
        if done_days:
            last_done = max(done_days)
            candidate = EventStorage.next_occurrence(
                event, last_done + timedelta(days=1)
            )
            if candidate is not None:
                if candidate >= start:
                    return candidate
                if (start - candidate).days <= RECURRING_OVERDUE_DAYS:
                    return candidate
        return EventStorage.next_occurrence(event, start)

    @staticmethod
    def next_occurrence(event: "Event", from_date=None) -> "Optional[date]":
        """Ближайшее вхождение события начиная с from_date (включительно)."""
        import calendar as _calendar

        if not event.date:
            return None
        try:
            od = date.fromisoformat(event.date)
        except (ValueError, TypeError):
            return None

        start = from_date or date.today()
        if start < od:
            return od

        rec = event.recurrence
        if not rec:
            return od

        if rec == "yearly":
            return EventStorage._next_yearly_occurrence(event, start)

        if rec == "daily":
            return start

        if rec == "weekly":
            delta = (od.weekday() - start.weekday()) % 7
            return start + timedelta(days=delta)

        if rec == "biweekly":
            diff = (start - od).days
            rem = diff % 14
            return start + timedelta(days=0 if rem == 0 else 14 - rem)

        if rec.startswith("every_days:"):
            step = _recurrence_step(rec, "every_days")
            if step <= 0:
                return None
            diff = (start - od).days
            rem = diff % step
            return start + timedelta(days=0 if rem == 0 else step - rem)

        if rec.startswith("every_hours:"):
            next_dt = EventStorage.next_occurrence_datetime(
                event, datetime.combine(start, datetime.min.time())
            )
            return next_dt.date() if next_dt else None

        interval = parse_custom_recurrence(rec)
        if interval is not None:
            origin_dt = _event_origin_dt(event)
            if origin_dt is None:
                return None
            next_dt = custom_next_datetime(
                origin_dt, interval,
                datetime.combine(start, datetime.min.time()),
            )
            return next_dt.date() if next_dt else None

        day_num = None
        if rec == "monthly":
            day_num = od.day
        elif rec.startswith("day_of_month:"):
            try:
                day_num = int(rec.split(":")[1])
            except (IndexError, ValueError):
                return None

        if day_num is not None:
            year, month = start.year, start.month
            for _ in range(24):
                last = _calendar.monthrange(year, month)[1]
                if day_num <= last:
                    candidate = date(year, month, day_num)
                    if candidate >= start:
                        return candidate
                month += 1
                if month > 12:
                    month = 1
                    year += 1
            return None

        return None

    def notification_occurrence(
        self, event: "Event", now: Optional[datetime] = None
    ) -> Optional[datetime]:
        """Вхождение для уведомления: допускаем событие, прошедшее до минуты.

        Для повторяющейся оплаты берётся самый ранний незакрытый срок
        (``payment_due_date``): закрытые ранней оплатой вхождения не
        напоминают, а следующее открытое вхождение не сдвигается назад.
        """
        moment = now or datetime.now()
        if event.payment and event.recurrence:
            due = self.payment_due_date(event, moment.date())
            if not due:
                return None
            try:
                due_day = date.fromisoformat(due)
            except (ValueError, TypeError):
                return None
            origin = _event_origin_dt(event)
            at_time = origin.time() if origin is not None else datetime.min.time()
            occurrence = datetime.combine(due_day, at_time)
            if occurrence < moment - timedelta(minutes=1):
                # Срок уже просрочен и не закрыт: сам он не напоминает,
                # но следующие периоды напоминают по обычному расписанию.
                return EventStorage.next_occurrence_datetime(
                    event, moment - timedelta(minutes=1)
                )
            return occurrence
        return EventStorage.next_occurrence_datetime(
            event, moment - timedelta(minutes=1)
        )

    @staticmethod
    def next_occurrence_datetime(
        event: "Event", from_dt: Optional[datetime] = None
    ) -> Optional[datetime]:
        """Ближайшее вхождение события как datetime (для уведомлений и карточек)."""
        origin = _event_origin_dt(event)
        if origin is None:
            return None
        start = from_dt or datetime.now()
        rec = event.recurrence
        if not rec:
            return origin

        if rec.startswith("every_hours:"):
            step = _recurrence_step(rec, "every_hours")
            if step <= 0:
                return None
            if start <= origin:
                return origin
            step_seconds = step * 3600
            elapsed = int((start - origin).total_seconds())
            jumps = elapsed // step_seconds
            occurrence = origin + timedelta(seconds=jumps * step_seconds)
            if occurrence < start:
                occurrence += timedelta(seconds=step_seconds)
            return occurrence

        interval = parse_custom_recurrence(rec)
        if interval is not None:
            return custom_next_datetime(origin, interval, start)

        occurrence_date = EventStorage.next_occurrence(event, start.date())
        if occurrence_date is None:
            return None
        candidate = datetime.combine(occurrence_date, origin.time())
        if candidate < start:
            advance = occurrence_date + timedelta(days=1)
            occurrence_date = EventStorage.next_occurrence(event, advance)
            if occurrence_date is None:
                return None
            candidate = datetime.combine(occurrence_date, origin.time())
        return candidate

    @staticmethod
    def is_time_recurrence(recurrence: Optional[str]) -> bool:
        """Повторение с временем, для которого нужна копия вхождения."""
        if not recurrence:
            return False
        if recurrence.startswith("every_hours:"):
            return True
        interval = parse_custom_recurrence(recurrence)
        return bool(interval and interval.has_time_shift)

    @staticmethod
    def _time_occurrence_on(
        event: "Event", target_date: str
    ) -> Optional[datetime]:
        """Вхождение с временем в указанную дату."""
        rec = event.recurrence or ""
        if rec.startswith("every_hours:"):
            return EventStorage._hourly_occurrence_on(event, target_date)
        interval = parse_custom_recurrence(rec)
        if interval is None or not interval.has_time_shift:
            return None
        origin = _event_origin_dt(event)
        if origin is None:
            return None
        try:
            target = date.fromisoformat(target_date)
        except (ValueError, TypeError):
            return None
        return custom_occurrence_on_date(origin, interval, target)

    @staticmethod
    def _hourly_occurrence_on(
        event: "Event", target_date: str
    ) -> Optional[datetime]:
        """Ближайшее вхождение часового повтора в указанную дату."""
        origin = _event_origin_dt(event)
        step = _recurrence_step(event.recurrence, "every_hours")
        if origin is None or step <= 0:
            return None
        try:
            target = date.fromisoformat(target_date)
        except (ValueError, TypeError):
            return None
        day_start = datetime.combine(target, datetime.min.time())
        if day_start + timedelta(days=1) <= origin:
            return None

        step_seconds = step * 3600
        anchor = max(day_start, origin)
        elapsed = max(0, int((anchor - origin).total_seconds()))
        jumps = (elapsed + step_seconds - 1) // step_seconds
        occurrence = origin + timedelta(seconds=jumps * step_seconds)
        if occurrence.date() != target:
            return None

        # Для сегодняшнего дня показываем ближайшее будущее вхождение.
        now = datetime.now()
        if target == now.date() and occurrence < now:
            elapsed = int((now - origin).total_seconds())
            jumps = (elapsed + step_seconds - 1) // step_seconds
            later = origin + timedelta(seconds=jumps * step_seconds)
            if later.date() == target:
                occurrence = later
        return occurrence

    @staticmethod
    def _occurrence_copy(event: "Event", occurrence: datetime) -> "Event":
        """Копия события с датой и временем конкретного вхождения."""
        clone = Event.from_dict(event.to_dict())
        clone.date = occurrence.date().isoformat()
        clone.time = occurrence.strftime("%H:%M")
        return clone

    @staticmethod
    def _next_yearly_occurrence(event: "Event", from_date) -> "Optional[date]":
        """Возвращает ближайшее вхождение yearly события начиная с from_date."""
        try:
            od = date.fromisoformat(event.date)
        except (ValueError, TypeError):
            return None
        # Пробуем текущий год
        year = from_date.year
        for attempt in range(9):  # текущий и следующие годы (запас для 29 февраля)
            try:
                candidate = date(year + attempt, od.month, od.day)
            except ValueError:
                # 29 февраля в невисокосный год
                continue
            if candidate >= from_date:
                return candidate
        return None

    def _effective_date_for_sort(self, event: "Event", today) -> "Optional[str]":
        """Дата для сортировки: ближайшее вхождение для повторяющихся."""
        if event.recurrence:
            occ = self.next_occurrence(event, today)
            if occ:
                return occ.isoformat()
        return event.date

    @staticmethod
    def _coerce_day(value) -> Optional[date]:
        """date / datetime / ISO-строка → date (или None)."""
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        try:
            return date.fromisoformat(str(value))
        except (TypeError, ValueError):
            return None

    def _payment_closed_occurrences(self, event: "Event") -> set:
        """Даты сроков повторяющейся оплаты, уже закрытые отметкой/архивом.

        Архив хранит ``due_date`` (какой срок закрыт) отдельно от
        ``paid_on`` (когда заплатили). Отметки без архива (``История``
        выключена или включена позже) распределяются по порядку на
        ближайшие незакрытые вхождения, начиная с даты события.
        """
        if not event.recurrence:
            return set()
        closed: set = set()
        archive_paid_counts: Counter = Counter()
        for record in self._archive.records():
            if record.source_event_id != event.id:
                continue
            occ = self._coerce_day(record.due_date)
            if occ is None:
                paid = self._coerce_day(record.paid_on)
                if paid is not None:
                    occ = self.next_occurrence(event, paid)
            if occ is not None:
                closed.add(occ)
                paid_on = str(record.paid_on or "")
                if paid_on:
                    archive_paid_counts[paid_on] += 1

        marks = []
        for raw_day in event.habit_log:
            mark = self._coerce_day(raw_day)
            if mark is not None:
                marks.append(mark.isoformat())
        remaining = []
        for mark in sorted(marks):
            if archive_paid_counts.get(mark, 0) > 0:
                archive_paid_counts[mark] -= 1
                continue
            remaining.append(mark)
        if remaining and event.date:
            try:
                origin = date.fromisoformat(event.date)
            except (ValueError, TypeError):
                origin = None
            if origin is not None:
                for _mark in remaining:
                    occ = origin
                    guard = 0
                    while occ in closed and guard < 10000:
                        nxt = self.next_occurrence(
                            event, occ + timedelta(days=1)
                        )
                        if nxt is None:
                            break
                        occ = nxt
                        guard += 1
                    closed.add(occ)
        return closed

    def payment_due_date(self, event: "Event", today=None) -> "Optional[str]":
        """Текущий срок оплаты — самый ранний незакрытый.

        Просроченный срок остаётся текущим, пока его не оплатят: оплата
        после срока закрывает именно просрочку, а не следующий период.
        Ранняя оплата закрывает ближайший будущий срок. Удаление записи
        архива/отметки снова открывает этот срок.
        """
        if not event or not getattr(event, "payment", False):
            return getattr(event, "date", None)
        if not event.date or not event.recurrence:
            return event.date
        try:
            origin = date.fromisoformat(event.date)
        except (ValueError, TypeError):
            return event.date
        closed = self._payment_closed_occurrences(event)
        occurrence = origin
        guard = 0
        while occurrence in closed and guard < 10000:
            next_occ = self.next_occurrence(
                event, occurrence + timedelta(days=1)
            )
            if next_occ is None or next_occ <= occurrence:
                break
            occurrence = next_occ
            guard += 1
        return occurrence.isoformat() if occurrence else event.date

    def effective_date(self, event: "Event", from_date=None) -> "Optional[str]":
        """Дата ближайшего вхождения события в формате YYYY-MM-DD.

        Для повторяющихся оплат учитывает закрытые ранними отметками сроки
        (см. ``payment_due_date``). Для обычных повторяющихся задач без
        явной ``from_date`` учитывает отметки выполнения по датам и
        пропущенный свежий срок (см. ``recurring_due_date``).
        """
        if event.payment and event.recurrence:
            return self.payment_due_date(event, from_date)
        if (
            event.recurrence
            and not event.habit
            and not event.payment
            and from_date is None
        ):
            occ = self.recurring_due_date(event)
        else:
            occ = self.next_occurrence(event, from_date)
        return occ.isoformat() if occ else event.date

    @_locked
    def event_dates_between(self, start, end) -> set:
        """Все даты с событиями в диапазоне (включая повторения и yearly).

        Один проход по событиям вместо `for_date()` на каждый день.
        """
        if isinstance(start, str):
            start = date.fromisoformat(start)
        if isinstance(end, str):
            end = date.fromisoformat(end)
        if end < start:
            return set()

        dates = set()
        for d_str in self._index:
            try:
                if start <= date.fromisoformat(d_str) <= end:
                    dates.add(d_str)
            except ValueError:
                continue
        for ev in self._recurring:
            for occ in self._occurrences_between(ev, start, end):
                dates.add(occ.isoformat())
        return dates

    @staticmethod
    def _occurrences_between(event: Event, start: date, end: date) -> Iterator[date]:
        """Даты повторяющегося события в диапазоне [start, end]."""
        if not event.date or not event.recurrence:
            return
        try:
            origin = date.fromisoformat(event.date)
        except (ValueError, TypeError):
            return
        if end < origin:
            return

        rec = event.recurrence
        first = max(start, origin)

        if rec == "daily":
            day = first
            while day <= end:
                yield day
                day += timedelta(days=1)
            return

        if rec.startswith("every_days:"):
            step = _recurrence_step(rec, "every_days")
            if step <= 0:
                return
            rem = (first - origin).days % step
            day = first if rem == 0 else first + timedelta(days=step - rem)
            while day <= end:
                yield day
                day += timedelta(days=step)
            return

        if rec.startswith("every_hours:"):
            origin_dt = _event_origin_dt(event)
            step = _recurrence_step(rec, "every_hours")
            if origin_dt is None or step <= 0:
                return
            step_seconds = step * 3600
            start_dt = max(
                datetime.combine(first, datetime.min.time()), origin_dt
            )
            elapsed = max(0, int((start_dt - origin_dt).total_seconds()))
            jumps = (elapsed + step_seconds - 1) // step_seconds
            occurrence = origin_dt + timedelta(seconds=jumps * step_seconds)
            last_day = None
            while occurrence.date() <= end:
                if occurrence.date() >= start and occurrence.date() != last_day:
                    yield occurrence.date()
                    last_day = occurrence.date()
                occurrence += timedelta(seconds=step_seconds)
            return

        interval = parse_custom_recurrence(rec)
        if interval is not None:
            origin_dt = _event_origin_dt(event)
            if origin_dt is not None:
                for day in custom_dates_between(origin_dt, interval, start, end):
                    yield day
            return

        if rec in ("weekly", "biweekly"):
            step = 7 if rec == "weekly" else 14
            rem = (first - origin).days % step
            day = first if rem == 0 else first + timedelta(days=step - rem)
            while day <= end:
                yield day
                day += timedelta(days=step)
            return

        day_num = None
        if rec == "monthly":
            day_num = origin.day
        elif rec.startswith("day_of_month:"):
            try:
                day_num = int(rec.split(":")[1])
            except (IndexError, ValueError):
                return
        if day_num is not None:
            year, month = first.year, first.month
            while (year, month) <= (end.year, end.month):
                last = _calendar.monthrange(year, month)[1]
                if day_num <= last:
                    candidate = date(year, month, day_num)
                    if first <= candidate <= end:
                        yield candidate
                month += 1
                if month > 12:
                    month = 1
                    year += 1
            return

        if rec == "yearly":
            for year in range(first.year, end.year + 1):
                try:
                    candidate = date(year, origin.month, origin.day)
                except ValueError:
                    continue
                if first <= candidate <= end:
                    yield candidate

    @_locked
    def due_for_notification(self) -> List[Event]:
        """События, которым нужно показать уведомление прямо сейчас.

        События «весь день» считаются от 00:00 (их вхождение —
        полночь). После «Отложить» повторный показ наступает по
        ``snoozed_until`` независимо от того, прошло ли время события.
        """
        from .config import NOTIFICATION_LEAD_MINUTES

        now = datetime.now()
        result = []
        for ev in self._events.values():
            if not ev.notify or not ev.date:
                continue
            snooze_dt = ev.snoozed_until_dt
            dt = self.notification_occurrence(ev, now)
            if snooze_dt is not None:
                if now < snooze_dt:
                    continue
                occurrence_date = (
                    dt.date().isoformat() if dt is not None else ev.date
                )
                if ev.date and ev.done_on(occurrence_date):
                    continue
                result.append(ev)
                continue
            if dt is None:
                continue
            if ev.done_on(dt.date()):
                continue
            # Используем lead-time из настройки события
            lead = getattr(ev, "notify_before_minutes", NOTIFICATION_LEAD_MINUTES)
            # Событие через lead минут от сейчас
            delta = (dt - now).total_seconds() / 60
            if -1 <= delta <= lead:
                result.append(ev)
        return result

    # ─── Импорт / Экспорт ────────────────────────────────────────────────────

    @_locked
    def export_json(self, path: str) -> None:
        data = {
            "app": "Smart Planner",
            "version": "1.0",
            "exported_at": datetime.now().isoformat(),
            "events": [e.to_dict() for e in self._events.values()],
        }
        save_json_atomic(path, data)

    def backup(self, tag: str = "bak") -> Optional[str]:
        """Резервная копия events.json рядом с файлом (None — не удалось)."""
        if not os.path.exists(self._file):
            return None
        return backup_file(self._file, tag)

    @_locked
    def import_json(self, path: str, merge: bool = True) -> int:
        """Импортирует события из JSON. Возвращает количество импортированных."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        events_raw = data.get("events", data) if isinstance(data, dict) else data
        if not isinstance(events_raw, list):
            raise ValueError(tr("Неверный формат файла импорта"))
        parsed = []
        for raw in events_raw:
            if not isinstance(raw, dict):
                continue
            try:
                ev = Event.from_dict(raw)
            except Exception:
                continue
            if (
                ev.delivery_plan_id
                and self._deliveries.get(ev.delivery_plan_id) is None
            ):
                # Планы доставки не входят в экспорт событий:
                # не оставляем событие «запертым» без плана.
                ev.delivery_plan_id = ""
                ev.delivery_kind = ""
            parsed.append(ev)
        if not merge and self._events:
            if backup_file(self._file, "bak") is None:
                raise StorageAccessError(
                    tr("Не удалось создать резервную копию перед заменой")
                )
            self._events = {}
        count = 0
        for ev in parsed:
            if merge and ev.id in self._events:
                continue
            self._events[ev.id] = ev
            count += 1
        self._rebuild_index()
        self.save()
        return count

    # ─── Служебные события солнца ────────────────────────────────────────────

    @staticmethod
    def is_solar_event(event: Event) -> bool:
        """Служебная запись «Sunrise: 6:25am, Sunset: 1:58pm» из импорта.

        Такие события больше не хранятся: восход и закат считаются на лету
        для выбранного города и даты. Признак — только точный заголовок
        служебной записи с временем; пользовательские события с словом
        Sunrise/Sunset в описании не трогаем.
        """
        title = (event.title or "").strip()
        return bool(_SOLAR_TITLE_RE.match(title))

    @_locked
    def solar_event_count(self) -> int:
        return sum(1 for ev in self._events.values() if self.is_solar_event(ev))

    @_locked
    def purge_solar_events(self, backup: bool = True) -> int:
        """Удаляет сохранённые восходы/закаты. Возвращает число удалённых.

        Перед изменением делает резервную копию рядом с events.json.
        """
        victims = [eid for eid, ev in self._events.items()
                   if self.is_solar_event(ev)]
        if not victims:
            return 0
        if backup and os.path.exists(self._file):
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            try:
                shutil.copy2(self._file, f"{self._file}.bak-{stamp}")
            except OSError:
                # Без резервной копии данные не трогаем: лучше оставить
                # служебные события, чем потерять файл.
                return 0
        for eid in victims:
            del self._events[eid]
        self._rebuild_index()
        self.save()
        return len(victims)

    # ─── Вспомогательное ─────────────────────────────────────────────────────

    @staticmethod
    def _matches_recurrence(event: Event, target_date: str) -> bool:

        try:
            td = date.fromisoformat(target_date)
            od = date.fromisoformat(event.date)  # type: ignore[arg-type]
        except (ValueError, TypeError):
            return False

        if td < od:
            return False

        rec = event.recurrence
        if rec == "daily":
            return True
        if rec == "weekly":
            return (td - od).days % 7 == 0
        if rec == "biweekly":
            return (td - od).days % 14 == 0
        if rec.startswith("every_days:"):
            step = _recurrence_step(rec, "every_days")
            return step > 0 and (td - od).days % step == 0
        if rec.startswith("every_hours:"):
            return EventStorage._hourly_occurrence_on(
                event, target_date
            ) is not None
        interval = parse_custom_recurrence(rec)
        if interval is not None:
            origin_dt = _event_origin_dt(event)
            if origin_dt is None:
                return False
            return custom_matches_date(origin_dt, interval, td)
        if rec == "monthly":
            return td.day == od.day
        if rec == "yearly":
            # Совпадение по месяцу и дню
            return td.month == od.month and td.day == od.day
        if rec and rec.startswith("day_of_month:"):
            try:
                day_num = int(rec.split(":")[1])
                return td.day == day_num
            except (IndexError, ValueError):
                return False
        return False


    # ─── Поиск ───────────────────────────────────────────────────────────────

    @_locked
    def search(self, query: str, limit: int = 200) -> List[tuple]:
        """Поиск по названию, описанию, месту, тегам, дате и времени.

        Возвращает пары ``(дата_показа, событие)``. Будущие и ближайшие
        повторения идут первыми, прошедшие — после них, планы без даты — в конце.
        """
        needle = (query or "").strip().casefold()
        if not needle:
            return []
        today = date.today()
        found = []
        for event in self._events.values():
            if needle in event.search_blob:
                display = self.effective_date(event) or event.date or ""
                found.append((display, event))

        def sort_key(pair):
            iso, event = pair
            if not iso:
                return (2, 0, event.title.casefold())
            try:
                day = date.fromisoformat(iso)
            except ValueError:
                return (2, 0, event.title.casefold())
            if day >= today:
                return (0, day.toordinal(), event.time or "99:99",
                        event.title.casefold())
            return (1, -day.toordinal(), event.time or "99:99",
                    event.title.casefold())

        found.sort(key=sort_key)
        return found[:max(1, limit)]

    # ─── Конфликты и буфер ───────────────────────────────────────────────────

    @_locked
    def find_conflicts(
        self, event: Event, buffer_minutes: int = 0
    ) -> List[tuple]:
        """Пересечения события с другими событиями дня.

        Возвращает ``(другое_событие, вид, зазор_минут)``, где вид —
        ``"overlap"`` (пересекаются) или ``"buffer"`` (между ними меньше
        заданного буфера). Событие без даты или времени не проверяется.
        """
        if not event.date or not event.time:
            return []
        day = self.effective_date(event) or event.date
        start = _time_to_minutes(event.time)
        if start is None:
            return []
        try:
            day_obj = date.fromisoformat(day)
        except (ValueError, TypeError):
            return []
        end = start + (event.duration_minutes or CONFLICT_DEFAULT_MINUTES)

        conflicts = []
        for other in self.for_date(day_obj.isoformat()):
            if (
                other.id == event.id
                or not other.time
                or other.done_on(day_obj.isoformat())
            ):
                continue
            other_start = _time_to_minutes(other.time)
            if other_start is None:
                continue
            other_end = other_start + (
                other.duration_minutes or CONFLICT_DEFAULT_MINUTES
            )
            if start < other_end and other_start < end:
                conflicts.append((other, "overlap", 0))
                continue
            if buffer_minutes > 0:
                gap = max(other_start - end, start - other_end)
                if 0 <= gap < buffer_minutes:
                    conflicts.append((other, "buffer", gap))

        conflicts.sort(key=lambda item: item[0].time or "99:99")
        return conflicts

    @_locked
    def shift_to_free(
        self, event: Event, conflicts: List[tuple], buffer_minutes: int = 0
    ) -> bool:
        """Сдвигает событие после последнего конфликта (или на завтра)."""
        if not conflicts or not event.date or not event.time:
            return False
        start = _time_to_minutes(event.time)
        if start is None:
            return False
        latest_end = start
        for other, _kind, _gap in conflicts:
            other_start = _time_to_minutes(other.time)
            if other_start is None:
                continue
            latest_end = max(
                latest_end,
                other_start + (other.duration_minutes or CONFLICT_DEFAULT_MINUTES),
            )
        new_start = latest_end + max(0, int(buffer_minutes))
        if new_start >= 24 * 60:
            try:
                day = date.fromisoformat(
                    self.effective_date(event) or event.date
                )
            except (ValueError, TypeError):
                return False
            event.date = (day + timedelta(days=1)).isoformat()
            new_start = 9 * 60
        event.time = _minutes_to_time(new_start)
        event.snoozed_until = None
        event.touch()
        return True

    # ─── Привычки ────────────────────────────────────────────────────────────

    @_locked
    def set_done_on(self, event: Event, day: str, done: bool) -> bool:
        """Ставит/снимает выполнение на конкретную дату.

        Для привычки, оплаты и повторяющегося события это отметка в
        ``habit_log`` (выполнение отдельного вхождения); для разового
        события — общий статус. Возвращает новое состояние.
        """
        from .config import STATUS_DONE, STATUS_TODO

        target = day
        try:
            target_date = date.fromisoformat(target)
        except (ValueError, TypeError):
            return False
        if event.payment:
            return self.toggle_payment(event.id, target)
        if event.habit or event.recurrence:
            if done:
                if target not in event.habit_log:
                    event.habit_log.append(target)
                    event.habit_log.sort()
            else:
                if target in event.habit_log:
                    event.habit_log.remove(target)
            if target_date == date.today():
                event.status = STATUS_DONE if done else STATUS_TODO
        else:
            event.status = STATUS_DONE if done else STATUS_TODO
        event.touch()
        self.save()
        if event.delivery_plan_id and event.delivery_kind == "delivery":
            self._deliveries.complete_delivery(self, event, target, bool(done))
        return bool(done)

    @_locked
    def habits(self) -> List[Event]:
        return sorted(
            (event for event in self._events.values() if event.habit),
            key=lambda event: event.title.casefold(),
        )

    @_locked
    def payments(self) -> List[Event]:
        """Оплаты: сначала ближайшие по дате, затем без даты."""
        def key(event: Event):
            iso = self.effective_date(event)
            try:
                due = date.fromisoformat(iso) if iso else None
            except (ValueError, TypeError):
                due = None
            return (due is None, due or date.max, event.title.casefold())

        return sorted(
            (event for event in self._events.values() if event.payment),
            key=key,
        )

    @_locked
    def important(self) -> List[Event]:
        """Важные события по дате; без даты — в конце.

        Каждое событие возвращается один раз, независимо от повторения и
        статуса: раздел «Важное» группирует их по месяцу даты.
        """
        def key(event: Event):
            try:
                due = event.date_obj
            except (ValueError, TypeError):
                due = None
            return (
                due is None,
                due or date.max,
                event.time or "99:99",
                event.title.casefold(),
            )

        return sorted(
            (event for event in self._events.values() if event.important),
            key=key,
        )

    @_locked
    def toggle_habit(self, event_id: str, day: Optional[str] = None) -> bool:
        """Ставит/снимает отметку привычки на дату. Возвращает новое состояние."""
        event = self._events.get(event_id)
        if not event or not event.habit:
            return False
        return self._toggle_tracked(event, day)

    @_locked
    def toggle_payment(
        self, event_id: str, day: Optional[str] = None,
        due_date: Optional[str] = None,
    ) -> bool:
        """Ставит/снимает отметку оплаты и ведёт архив.

        ``day`` — когда оплатили (``paid_on``), а не срок. Для
        повторяющихся оплат срок (``due_date``) определяется как самый
        ранний незакрытый период: просрочка закрывается оплатой после
        срока, а не следующий период. Две оплаты в один день допустимы,
        если остаётся ещё один просроченный/будущий период.
        """
        event = self._events.get(event_id)
        if not event or not event.payment:
            return False
        target = day or date.today().isoformat()
        try:
            target_date = date.fromisoformat(target)
        except (ValueError, TypeError):
            return False
        linked_payment = bool(
            event.delivery_plan_id and event.delivery_kind == "payment"
        )
        # День плана — источник истины; отметка «сегодня» для оплаты
        # с другой датой должна завершать именно день плана.
        plan_day_date = event.date if linked_payment else target
        if linked_payment:
            plan = self._deliveries.get(event.delivery_plan_id)
            if plan is None or plan.day(plan_day_date, "payment") is None:
                return False

        from .config import STATUS_DONE, STATUS_TODO

        if not event.recurrence:
            return self._toggle_one_time_payment(
                event, target, linked_payment, plan_day_date
            )

        closed = self._payment_closed_occurrences(event)
        due = due_date
        if due is None:
            due = self.payment_due_date(event, target_date) or event.date
        try:
            due_obj = date.fromisoformat(str(due))
        except (ValueError, TypeError):
            due_obj = None

        records_on_target = [
            record
            for record in self._archive.records()
            if record.source_event_id == event.id
            and record.paid_on == target
        ]
        marks_on_target = [d for d in event.habit_log if d == target]

        unmark = False
        if due_date is not None:
            if due_obj is not None and due_obj in closed:
                unmark = True
        elif marks_on_target or records_on_target:
            # Если после сегодняшней оплаты остаётся ещё один срок не позже
            # сегодняшнего дня (просрочка), следующий клик оплачивает его.
            # Иначе поведение прежнее — клик снимает сегодняшнюю отметку.
            if due_obj is None or due_obj > target_date:
                unmark = True

        if unmark:
            record_to_remove = None
            if due_date is not None and due_obj is not None:
                candidates = [
                    record
                    for record in self._archive.records()
                    if record.source_event_id == event.id
                    and self._coerce_day(record.due_date) == due_obj
                ]
            else:
                candidates = records_on_target
            if candidates:
                record_to_remove = max(
                    candidates,
                    key=lambda record: (
                        str(record.due_date or ""),
                        str(record.archived_at or ""),
                    ),
                )
                self._archive.remove(record_to_remove.id)
            if target in event.habit_log:
                event.habit_log.remove(target)
            if target == date.today().isoformat() and target not in event.habit_log:
                event.status = STATUS_TODO
            event.touch()
            self.save()
            if linked_payment:
                self._deliveries.complete_payment(
                    self, event, plan_day_date, False
                )
            return False

        event.habit_log.append(target)
        event.habit_log.sort()
        if target == date.today().isoformat():
            event.status = STATUS_DONE
        if event.payment_history:
            self._archive.add(
                PaymentRecord.from_event(event, target, due)
            )
        if linked_payment:
            self._deliveries.complete_payment(
                self, event, plan_day_date, True
            )
        event.touch()
        self.save()
        return True

    def _toggle_one_time_payment(
        self, event: Event, target: str, linked_payment: bool,
        plan_day_date: str,
    ) -> bool:
        from .config import STATUS_DONE, STATUS_TODO

        if target in event.habit_log:
            event.habit_log.remove(target)
            self._archive.remove_for(event.id, target)
            if target == date.today().isoformat():
                event.status = STATUS_TODO
            event.touch()
            self.save()
            if linked_payment:
                self._deliveries.complete_payment(
                    self, event, plan_day_date, False
                )
            return False

        due = event.date
        event.habit_log.append(target)
        event.habit_log.sort()
        if target == date.today().isoformat():
            event.status = STATUS_DONE
        if event.payment_history:
            self._archive.add(PaymentRecord.from_event(event, target, due))
        if linked_payment:
            self._deliveries.complete_payment(
                self, event, plan_day_date, True
            )
        self._remove_event(event.id)
        self.save()
        return True

    def _sync_archive_record_removed(self, record, save: bool = True) -> bool:
        """Удалить отметку оплаты, когда её запись убрали из архива."""
        event = self._events.get(getattr(record, "source_event_id", ""))
        if event is None or not event.payment:
            return False
        paid_on = str(getattr(record, "paid_on", "") or "")
        if not paid_on or paid_on not in event.habit_log:
            return False
        event.habit_log.remove(paid_on)
        if paid_on == date.today().isoformat():
            from .config import STATUS_TODO

            event.status = STATUS_TODO
        event.touch()
        if save:
            self.save()
        return True

    @_locked
    def delete_payment_record(self, record_id: str) -> bool:
        """Удалить запись архива и синхронизировать отметку события."""
        record = next(
            (
                item
                for item in self._archive.records()
                if item.id == record_id
            ),
            None,
        )
        if record is None:
            return False
        if not self._archive.remove(record_id):
            return False
        self._sync_archive_record_removed(record)
        return True

    @_locked
    def clear_payment_archive(self) -> int:
        """Очистить архив и снять соответствующие отметки у событий."""
        records = list(self._archive.records())
        if not records:
            return 0
        self._archive.clear()
        changed = False
        for record in records:
            if self._sync_archive_record_removed(record, save=False):
                changed = True
        if changed:
            self.save()
        return len(records)

    def _toggle_tracked(self, event: Event, day: Optional[str] = None) -> bool:
        target = day or date.today().isoformat()
        try:
            date.fromisoformat(target)
        except (ValueError, TypeError):
            return False
        if target in event.habit_log:
            event.habit_log.remove(target)
            done = False
        else:
            event.habit_log.append(target)
            event.habit_log.sort()
            done = True
        if target == date.today().isoformat():
            from .config import STATUS_DONE, STATUS_TODO
            event.status = STATUS_DONE if done else STATUS_TODO
        event.touch()
        self.save()
        return done

    @staticmethod
    def habit_streak(event: Event, today: Optional[date] = None) -> int:
        """Текущая серия: сегодня (или вчера, если сегодня ещё не отмечено)."""
        done = set(event.habit_log)
        cursor = today or date.today()
        if cursor.isoformat() not in done:
            cursor -= timedelta(days=1)
        count = 0
        while cursor.isoformat() in done:
            count += 1
            cursor -= timedelta(days=1)
        return count

    @staticmethod
    def habit_week(
        event: Event, end_day: Optional[date] = None
    ) -> List[tuple]:
        """Последние 7 дней, сегодня — последним (справа).

        Окно скользит вместе с календарём: вчерашний день уходит слева,
        новый текущий появляется справа. Обновляется при смене даты.
        """
        anchor = end_day or date.today()
        done = set(event.habit_log)
        return [
            (anchor - timedelta(days=offset),
             (anchor - timedelta(days=offset)).isoformat() in done)
            for offset in range(6, -1, -1)
        ]

    @staticmethod
    def habit_total(event: Event, end_day: Optional[date] = None) -> int:
        """Всего дней с начала привычки по сегодня включительно.

        Считается от даты события (или даты создания, если даты нет),
        а не по отметкам: пропуски не уменьшают «Всего дней».
        """
        return EventStorage.habit_age_days(event, end_day)

    @staticmethod
    def habit_mark_count(event: Event) -> int:
        """Всего отметок за всё время — уникальные отмеченные даты.

        Не зависит от текущей серии: пропуск обнуляет серию, но не
        уменьшает общее число отмеченных дней.
        """
        return len({str(day) for day in event.habit_log if day})

    @staticmethod
    def habit_started(event: Event) -> Optional[date]:
        """Дата начала привычки: дата события, иначе дата создания."""
        if event.date:
            try:
                return date.fromisoformat(event.date)
            except (ValueError, TypeError):
                pass
        raw = (event.created_at or "").strip()
        if raw:
            try:
                return datetime.fromisoformat(raw).date()
            except (ValueError, TypeError):
                pass
        if event.habit_log:
            try:
                return date.fromisoformat(min(event.habit_log))
            except (ValueError, TypeError):
                pass
        return None

    @staticmethod
    def habit_age_days(event: Event, end_day: Optional[date] = None) -> int:
        """Сколько дней привычка существует, включая сегодняшний."""
        start = EventStorage.habit_started(event)
        if start is None:
            return 1
        end = end_day or date.today()
        return max(1, (end - start).days + 1)

    @staticmethod
    def habit_done_in(event: Event, days: int = 7,
                      end_day: Optional[date] = None) -> int:
        end = end_day or date.today()
        done = set(event.habit_log)
        return sum(
            1 for offset in range(max(0, days))
            if (end - timedelta(days=offset)).isoformat() in done
        )


# ─── Настройки приложения ────────────────────────────────────────────────────

class Settings:
    """Простое key-value хранилище настроек в JSON."""

    DEFAULTS = {
        "theme": "dark",
        "theme_preset": "graphite",
        "accent_color": "",
        "event_dot_color": "",
        "event_dots": True,
        "country": "BY",   # устаревшее: страна по умолчанию для праздников
        "language": "en",  # en, ru или system
        "notification_enabled": True,
        "sound_repeat_count": 3,
        "window_geometry": None,
        "always_on_top": True,
        "show_taskbar_icon": True,
        "ui_scale": 100,
        "tooltips_enabled": True,
        "detached_snap": True,
        "detached_geometry": {},
        "detached_autostretch": False,
        "detached_restore": False,
        "detached_open": [],
        "sun_enabled": True,
        "sun_city": "Минск",
        "sun_lat": 53.9006,
        "sun_lon": 27.5590,
        "sun_tz": "Europe/Minsk",
        "world_clocks": ["Europe/Minsk", "Europe/Moscow", "UTC"],
        "time_tab": 0,
        "planner_page_size": 200,
        "planner_period": 1,
        "planner_show_done": False,
        "calendar_mode": "3m",
        "calendar_split_manual": False,
        "calendar_split_by_mode": {},
        "calendar_resize_locked": False,
        # Звук и уведомления
        "sound_enabled": True,
        "sound_volume": 55,
        "sound_choice": "chime",
        "notification_repeat_sound": True,
        # Точное время по NTP
        "ntp_enabled": True,
        "ntp_daily": True,
        "ntp_server": "pool.ntp.org",
        "ntp_last_check": "",
        "ntp_last_offset": None,
        # Конфликты
        "conflict_check_enabled": True,
        "conflict_buffer_minutes": 15,
        # Помодоро
        "pomodoro_work": 25,
        "pomodoro_rest": 5,
        # Планировщик дня
        "planner_day_start": "09:00",
        "planner_day_end": "21:00",
        "planner_slot_minutes": 30,
        "planner_buffer_minutes": 10,
        "planner_peak": "any",
        # Локальный API и плагины
        "api_enabled": False,
        "api_port": 8765,
        "api_token": "",
        # Синхронизация с Android (окно «Синхронизация с Android»)
        "sync_auto_start": False,
        "sync_background": False,
        "plugins_enabled": False,
    }

    def __init__(self):
        self._file = get_settings_file()
        self._data = dict(self.DEFAULTS)
        self._load_error: Optional[str] = None
        self._save_blocked_reason: Optional[str] = None
        self.load()

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error or self._save_blocked_reason

    def load(self) -> None:
        self._load_error = None
        self._save_blocked_reason = None
        if os.path.exists(self._file):
            try:
                with open(self._file, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
            except OSError as error:
                self._load_error = str(error)
                return
            except (ValueError, TypeError, UnicodeDecodeError) as error:
                backup = backup_corrupt_file(self._file)
                if backup is None:
                    self._save_blocked_reason = tr(
                        "settings.json повреждён, резервную копию создать "
                        "не удалось: {error}"
                    ).format(error=error)
                return
            if not isinstance(loaded, dict):
                backup = backup_corrupt_file(self._file)
                if backup is None:
                    self._save_blocked_reason = tr(
                        "settings.json: ожидался объект"
                    )
                return
            self._data.update(loaded)

    def save(self) -> None:
        reason = self._load_error or self._save_blocked_reason
        if reason:
            raise StorageAccessError(reason)
        save_json_atomic(self._file, self._data)

    def get(self, key: str, default=None):
        return self._data.get(key, self.DEFAULTS.get(key, default))

    def set(self, key: str, value) -> None:
        self._data[key] = value
        self.save()
