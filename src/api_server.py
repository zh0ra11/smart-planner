"""
api_server.py — локальный HTTP API на 127.0.0.1 с токеном.

Нужен для плагинов, скриптов и внешних read-only панелей. Сервер слушает
только loopback, данные не покидают машину. Запись идёт через тот же
EventStorage, что и GUI, поэтому коллекция защищена общим RLock.
"""

from __future__ import annotations

import json
import secrets
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional
from urllib.parse import parse_qs, urlparse

from PySide6.QtCore import QObject, Signal

from .config import APP_NAME, APP_VERSION
from .models import Event
from .parser import parse_input
from .i18n import tr


class ApiServer(QObject):
    """HTTP API. ``changed`` приходит в GUI-поток после записи."""

    changed = Signal()

    def __init__(self, storage, settings, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.settings = settings
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._port = 0

    @property
    def running(self) -> bool:
        return self._httpd is not None

    @property
    def port(self) -> int:
        return self._port

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._port}"

    @property
    def token(self) -> str:
        token = str(self.settings.get("api_token", "") or "")
        if not token:
            token = secrets.token_urlsafe(18)
            self.settings.set("api_token", token)
        return token

    def start(self, port: Optional[int] = None) -> tuple:
        if self._httpd is not None:
            return True, tr("API уже слушает {url}").format(url=self.url)
        try:
            requested = int(
                port if port is not None
                else self.settings.get("api_port", 8765)
            )
        except (TypeError, ValueError):
            requested = 8765

        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, _format, *args):  # noqa: A003
                return

            def do_GET(self):  # noqa: N802
                server._handle_get(self)

            def do_POST(self):  # noqa: N802
                server._handle_post(self)

        # Токен создаём заранее в GUI-потоке, чтобы HTTP-поток только читал его.
        self.token

        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", requested), Handler)
            httpd.daemon_threads = True
        except OSError as error:
            return False, tr("Не удалось открыть порт: {error}").format(error=error)

        self._httpd = httpd
        self._port = httpd.server_address[1]
        self._thread = threading.Thread(
            target=httpd.serve_forever, name="smartplanner-api", daemon=True
        )
        self._thread.start()
        return True, tr("API доступен на {url}").format(url=self.url)

    def stop(self) -> None:
        httpd = self._httpd
        self._httpd = None
        if httpd is not None:
            try:
                httpd.shutdown()
                httpd.server_close()
            except Exception:
                pass
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.0)

    # ─── Обработчики ────────────────────────────────────────────────────────

    def _authorized(self, handler) -> bool:
        header = handler.headers.get("Authorization", "")
        supplied = ""
        if header.lower().startswith("bearer "):
            supplied = header[7:].strip()
        if not supplied:
            query = parse_qs(urlparse(handler.path).query)
            supplied = (query.get("token") or [""])[0]
        return bool(supplied) and secrets.compare_digest(
            supplied, self.token
        )

    @staticmethod
    def _send_json(handler, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(body)

    def _handle_get(self, handler) -> None:
        try:
            parsed = urlparse(handler.path)
            path = parsed.path.rstrip("/") or "/"
            query = parse_qs(parsed.query)

            if path == "/health":
                self._send_json(handler, 200, {
                    "ok": True,
                    "app": APP_NAME,
                    "version": APP_VERSION,
                })
                return

            if not self._authorized(handler):
                self._send_json(handler, 401, {"error": tr("Нужен токен API")})
                return

            if path == "/events":
                date_param = (query.get("date") or [""])[0]
                limit = _limit(query)
                if date_param:
                    events = self.storage.for_date(date_param)
                else:
                    events = self.storage.all()
                payload = [event.to_dict() for event in events[:limit]]
                self._send_json(handler, 200, {
                    "events": payload,
                    "count": len(payload),
                    "date": date_param or None,
                })
                return

            if path == "/search":
                needle = (query.get("q") or [""])[0]
                limit = _limit(query)
                results = self.storage.search(needle, limit=limit)
                self._send_json(handler, 200, {
                    "query": needle,
                    "results": [
                        {"date": display, "event": event.to_dict()}
                        for display, event in results
                    ],
                    "count": len(results),
                })
                return

            if path == "/habits":
                habits = self.storage.habits()
                self._send_json(handler, 200, {
                    "habits": [
                        {
                            "event": event.to_dict(),
                            "streak": self.storage.habit_streak(event),
                            "marks": self.storage.habit_mark_count(event),
                            "days": self.storage.habit_total(event),
                            "done_today": (
                                date.today().isoformat() in event.habit_log
                            ),
                        }
                        for event in habits
                    ]
                })
                return

            self._send_json(handler, 404, {"error": tr("Неизвестный путь")})
        except Exception as error:  # noqa: BLE001 — API не должно ронять приложение
            try:
                self._send_json(handler, 500, {"error": str(error)})
            except Exception:
                pass

    def _handle_post(self, handler) -> None:
        try:
            if not self._authorized(handler):
                self._send_json(handler, 401, {"error": tr("Нужен токен API")})
                return

            parsed = urlparse(handler.path)
            path = parsed.path.rstrip("/") or "/"
            length = int(handler.headers.get("Content-Length") or 0)
            if length > 1_000_000:
                self._send_json(handler, 413, {"error": tr("Слишком большой запрос")})
                return
            raw = handler.rfile.read(length) if length > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8") or "{}")
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send_json(handler, 400, {"error": tr("Некорректный JSON")})
                return
            if not isinstance(data, dict):
                self._send_json(handler, 400, {"error": tr("Ожидался объект")})
                return

            if path == "/events":
                try:
                    event = _event_from_payload(data)
                except ValueError as error:
                    self._send_json(handler, 400, {"error": str(error)})
                    return
                if not event.title:
                    self._send_json(handler, 400, {"error": tr("Нужно название")})
                    return
                self.storage.add(event)
                self.changed.emit()
                self._send_json(handler, 201, {"event": event.to_dict()})
                return

            if path.startswith("/habits/") and path.endswith("/toggle"):
                event_id = path.split("/")[2]
                day = data.get("date") or None
                done = self.storage.toggle_habit(event_id, day)
                self.changed.emit()
                self._send_json(handler, 200, {"done": done})
                return

            self._send_json(handler, 404, {"error": tr("Неизвестный путь")})
        except Exception as error:  # noqa: BLE001
            try:
                self._send_json(handler, 500, {"error": str(error)})
            except Exception:
                pass


def _limit(query: dict) -> int:
    try:
        value = int((query.get("limit") or ["500"])[0])
    except (TypeError, ValueError):
        return 500
    return max(1, min(2000, value))


def _to_int(value, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _event_from_payload(data: dict) -> Event:
    text = str(data.get("text") or "").strip()
    parsed = parse_input(text) if text else None
    source = data.get("event") if isinstance(data.get("event"), dict) else data

    title = str(source.get("title") or (parsed.title if parsed else "") or "")
    event = Event(title=title)
    raw_date = source.get("date") or (parsed.date if parsed else None)
    if raw_date:
        try:
            date.fromisoformat(str(raw_date))
        except (ValueError, TypeError) as error:
            raise ValueError(tr("Некорректная дата (нужен YYYY-MM-DD)")) from error
        event.date = str(raw_date)
    raw_time = source.get("time") or (parsed.time if parsed else None)
    if raw_time:
        try:
            hour, minute = str(raw_time).split(":")[:2]
            hour_i, minute_i = int(hour), int(minute)
            if not (0 <= hour_i <= 23 and 0 <= minute_i <= 59):
                raise ValueError
        except (ValueError, TypeError) as error:
            raise ValueError(tr("Некорректное время (нужен HH:MM)")) from error
        event.time = f"{hour_i:02d}:{minute_i:02d}"
    event.description = str(source.get("description") or "")
    event.location = str(
        source.get("location") or (parsed.location if parsed else "") or ""
    )
    tags = source.get("tags") or (parsed.tags if parsed else []) or []
    if not isinstance(tags, (list, tuple)):
        raise ValueError(tr("Некорректные теги (нужен список)"))
    event.tags = [str(tag).lstrip("#") for tag in tags if str(tag).strip()]
    event.duration_minutes = _to_int(
        source.get("duration_minutes")
        or (parsed.duration_minutes if parsed else 0)
        or 0
    )
    recurrence = source.get("recurrence") or (
        parsed.recurrence if parsed else None
    )
    if recurrence is not None and not isinstance(recurrence, str):
        raise ValueError(tr("Некорректное повторение"))
    event.recurrence = recurrence or None
    event.notify = bool(source.get("notify", True))
    event.habit = bool(source.get("habit", False))
    if event.habit and not event.recurrence:
        event.recurrence = "daily"
    return event
