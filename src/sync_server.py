"""
sync_server.py — временный HTTP-сервер синхронизации с Android по LAN.

Включается только по явному действию пользователя («Синхронизация с
телефоном»), слушает ``0.0.0.0:8766`` (только локальная сеть, без выхода в
интернет). Протокол v1:

  GET  /v1/ping[?device=<id>&nonce=<hex>] → {app, version[, proof]}
  POST /v1/pair  {code, device_name} → {token, device_id}
  GET  /v1/status?rev=<rev>&wait=<сек>  Authorization: Bearer <token>
       → {rev, changed}  (long-poll до 25 с; rev — SHA-256 данных)
  POST /v1/sync  Authorization: Bearer <token>
       {sync_id, files: {events.json: …, …}, applied_sync_id?, origin?}
       → {sync_id, files: {...}, summary: {...}, rev}

Слияние делает [sync_merge.merge_snapshots] на ПК; телефон только отправляет
свои файлы и применяет полученный снимок. Перед записью merged-файлов
делается копия в ``data/sync/backup-…``; ``base`` устройства сдвигается
только вместе с сохранённым ответом для ``sync_id`` (идемпотентность).
Секреты (токены) не пишутся в лог и не возвращаются в URL/теле.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socket
import threading
import time
import uuid
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional
from urllib.parse import parse_qs, urlsplit

from PySide6.QtCore import QObject, Signal

from .config import APP_NAME, APP_VERSION, get_data_dir
from .json_io import save_json_atomic
from .sync_merge import merge_snapshots

# Файлы, которые синхронизируются в обе стороны (телефон → ПК и обратно).
TWO_WAY_FILES = (
    "events.json",
    "notes.json",
    "deliveries.json",
    "payment_archive.json",
)
# Файлы, которые ПК в v1 только отдаёт телефону (read-only на телефоне).
ONE_WAY_FILES = (
    "holidays.json",
    "templates.json",
)

MAX_SYNC_BODY = 20 * 1024 * 1024
MAX_PAIR_BODY = 16 * 1024
STATUS_WAIT_MAX = 25.0
REV_SETTLE_SECONDS = 1.5
BACKUP_KEEP = 30
LOG_MAX_BYTES = 1_000_000
PING_NONCE_RE = re.compile(r"^[0-9a-fA-F]{8,128}$")
BODY_DRAIN_CAP = 1024 * 1024
PAIR_CODE_TTL = timedelta(minutes=5)
PAIR_MAX_ATTEMPTS = 5
SYNC_PORT = 8766
DISCOVERY_PORT = 8767
DISCOVERY_REQUEST = b"SMARTPLANNER_DISCOVER_V1"
# Часы ПК по умолчанию (как в time_widget.DEFAULT_CLOCKS / storage.Settings).
DEFAULT_WORLD_CLOCKS = ("Europe/Minsk", "Europe/Moscow", "UTC")

_DEVICE_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class _SyncHTTPServer(ThreadingHTTPServer):
    """На Windows SO_REUSEADDR позволяет второму процессу занять тот же
    порт (и перехватить трафик) — отключаем; на POSIX оставляем."""

    allow_reuse_address = os.name != "nt"


def _now_iso() -> str:
    return datetime.now().isoformat()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _device_id() -> str:
    return uuid.uuid4().hex


def _lan_ipv4() -> list[str]:
    """IPv4-адреса этой машины в локальных сетях (без внешних запросов)."""
    result: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            address = info[4][0]
            if address and not address.startswith("127.") and address not in result:
                result.append(address)
    except OSError:
        pass
    # Дополнительно адрес исходящего маршрута (UDP connect не шлёт пакеты).
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.2)
            sock.connect(("10.255.255.255", 1))
            address = sock.getsockname()[0]
            if address and not address.startswith("127.") and address not in result:
                result.insert(0, address)
    except OSError:
        pass
    return result


class SyncServer(QObject):
    """HTTP-сервер синхронизации. ``changed`` — после успешного merge."""

    changed = Signal()
    code_changed = Signal(str)
    state_changed = Signal()

    def __init__(
        self,
        data_dir: Optional[str] = None,
        port: int = SYNC_PORT,
        parent=None,
        storage=None,
        discovery_port: int = DISCOVERY_PORT,
        settings=None,
    ):
        super().__init__(parent)
        self.data_dir = data_dir or get_data_dir()
        self._storage = storage
        self._settings = settings
        self.sync_dir = os.path.join(self.data_dir, "sync")
        self.peers_file = os.path.join(self.sync_dir, "peers.json")
        self.state_dir = os.path.join(self.sync_dir, "state")
        self.log_file = os.path.join(self.sync_dir, "log.jsonl")
        self._port = int(port)
        self._discovery_port = int(discovery_port)
        self._udp_sock: Optional[socket.socket] = None
        self._udp_thread: Optional[threading.Thread] = None
        self._udp_stop = threading.Event()
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()
        self._code: Optional[str] = None
        self._code_expires: Optional[datetime] = None
        self._pair_attempts: dict[tuple[str, str], int] = {}
        # Код пары принимается только при открытом окне синхронизации
        # (MainWindow/SyncDialog переключают флаг; прямой SyncServer — True).
        self._pairing_open = True
        self._stop_event = threading.Event()
        self._waiters: dict[str, threading.Event] = {}
        self._rev_cache: dict = {}
        self.rev_settle_seconds = REV_SETTLE_SECONDS
        # Последний origin (manual/auto) — GUI не показывает тост для авто.
        self.last_sync_origin = "manual"

    # ─── Состояние сервера ──────────────────────────────────────────────────

    @property
    def running(self) -> bool:
        return self._httpd is not None

    @property
    def port(self) -> int:
        return self._port

    @property
    def udp_port(self) -> int:
        """Фактический порт UDP-поиска (настроенный, если сокет не открыт)."""
        sock = self._udp_sock
        if sock is None:
            return int(self._discovery_port)
        try:
            return int(sock.getsockname()[1])
        except OSError:
            return int(self._discovery_port)

    @property
    def urls(self) -> list[str]:
        return [f"http://{address}:{self._port}" for address in _lan_ipv4()]

    @property
    def pairing_code(self) -> str:
        """Текущий 6-значный код пары (генерируется при старте/ротации)."""
        with self._lock:
            self._ensure_code_locked()
            return self._code or ""

    def pairing_code_seconds_left(self) -> int:
        with self._lock:
            self._ensure_code_locked()
            if not self._code_expires:
                return 0
            return max(0, int((self._code_expires - datetime.now()).total_seconds()))

    def _ensure_code_locked(self) -> None:
        now = datetime.now()
        if self._code is None or (
            self._code_expires is not None and now >= self._code_expires
        ):
            self._code = f"{secrets.randbelow(1_000_000):06d}"
            self._code_expires = now + PAIR_CODE_TTL
            self._pair_attempts.clear()
            code = self._code
            # Сигнал из HTTP-потока доставится в GUI-поток очередью.
            try:
                self.code_changed.emit(code)
            except RuntimeError:
                pass

    def new_pairing_code(self) -> str:
        """Принудительно выпустить новый код (старый сгорает)."""
        with self._lock:
            self._code = None
            self._code_expires = None
            self._ensure_code_locked()
            return self._code or ""

    def set_pairing_open(self, opened: bool) -> None:
        """Разрешить/запретить приём кода пары (открыто ли окно синхронизации)."""
        with self._lock:
            self._pairing_open = bool(opened)

    # ─── Запуск/остановка ───────────────────────────────────────────────────

    def start(self, port: Optional[int] = None) -> tuple[bool, str]:
        if self._httpd is not None:
            return True, f"Синхронизация уже слушает порт {self._port}"
        try:
            requested = int(port if port is not None else self._port)
        except (TypeError, ValueError):
            requested = SYNC_PORT
        with self._lock:
            self._ensure_code_locked()
        server = self

        class Handler(BaseHTTPRequestHandler):
            # Таймаут сокета: медленный клиент не держит поток вечно.
            timeout = 30

            def log_message(self, _format, *args):  # noqa: A003
                return

            def do_GET(self):  # noqa: N802
                server._handle_get(self)

            def do_POST(self):  # noqa: N802
                server._handle_post(self)

        self._stop_event.clear()
        try:
            httpd = _SyncHTTPServer(("0.0.0.0", requested), Handler)
            httpd.daemon_threads = True
        except OSError as error:
            return False, f"Не удалось открыть порт {requested}: {error}"
        self._httpd = httpd
        self._port = httpd.server_address[1]
        self._thread = threading.Thread(
            target=httpd.serve_forever, name="smartplanner-sync", daemon=True
        )
        self._thread.start()
        discovery = self._start_discovery()
        message = f"Синхронизация доступна на порту {self._port}"
        if not discovery:
            message += (
                f" (поиск ПК недоступен: UDP-порт {self._discovery_port} занят "
                "или не открылся)"
            )
        self._emit_state_changed()
        return True, message

    def _start_discovery(self) -> bool:
        """UDP-отвечик «Найти ПК»: телефон шлёт broadcast, получает порт."""
        if self._udp_sock is not None:
            return True
        self._udp_stop.clear()
        sock: Optional[socket.socket] = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            # На Windows SO_REUSEADDR позволяет второму сокету сесть на тот
            # же UDP-порт и перехватывать поиск — не ставим его там.
            if os.name != "nt":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            except OSError:
                pass
            sock.bind(("0.0.0.0", self._discovery_port))
            sock.settimeout(0.3)
        except OSError:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
            return False
        self._udp_sock = sock
        self._udp_thread = threading.Thread(
            target=self._discovery_loop, name="smartplanner-discovery", daemon=True
        )
        self._udp_thread.start()
        return True

    def _discovery_loop(self) -> None:
        sock = self._udp_sock
        if sock is None:
            return
        try:
            host = socket.gethostname()
        except OSError:
            host = "PC"
        while not self._udp_stop.is_set():
            try:
                raw, address = sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            if raw.strip() != DISCOVERY_REQUEST:
                continue
            payload = json.dumps(
                {
                    "service": "smartplanner",
                    "version": 1,
                    "port": self._port,
                    "name": host,
                },
                ensure_ascii=False,
            ).encode("utf-8")
            try:
                sock.sendto(payload, address)
            except OSError:
                continue

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            waiters = list(self._waiters.values())
            self._waiters.clear()
        for event in waiters:
            event.set()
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
        self._udp_stop.set()
        sock = self._udp_sock
        self._udp_sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        udp_thread = self._udp_thread
        self._udp_thread = None
        if udp_thread is not None and udp_thread.is_alive():
            udp_thread.join(timeout=1.0)
        with self._lock:
            self._code = None
            self._code_expires = None
            self._pair_attempts.clear()
        self._emit_state_changed()

    def _emit_state_changed(self) -> None:
        try:
            self.state_changed.emit()
        except RuntimeError:
            pass

    # ─── HTTP-обработчики ───────────────────────────────────────────────────

    @staticmethod
    def _send_json(handler, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        try:
            handler.wfile.write(body)
        except OSError:
            # Клиент закрыл соединение (оборвался long-poll) — не шумим.
            pass

    @staticmethod
    def _send_error(handler, status: int, message: str) -> None:
        SyncServer._send_json(handler, status, {"error": message})

    @staticmethod
    def _read_json(
        handler, limit: int
    ) -> tuple[Optional[dict], Optional[str], int]:
        raw_length = handler.headers.get("Content-Length")
        try:
            length = int(raw_length or 0)
        except (TypeError, ValueError):
            return None, "Некорректный Content-Length", 400
        if length < 0:
            return None, "Некорректный Content-Length", 400
        if length > limit:
            # Дочитываем тело (в разумном пределе), иначе при закрытии
            # соединения Windows присылает RST и клиент не видит 413.
            remaining = min(length, BODY_DRAIN_CAP)
            while remaining > 0:
                chunk = handler.rfile.read(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
            handler.close_connection = True
            return None, "Слишком большой запрос", 413
        raw = handler.rfile.read(length) if length else b""
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, UnicodeDecodeError):
            return None, "Некорректный JSON", 400
        if not isinstance(data, dict):
            return None, "Ожидался объект JSON", 400
        return data, None, 200

    def _effective_world_clocks(self) -> list[str]:
        """Мировые часы ПК (``world_clocks``) для телефона: live settings,
        иначе settings.json в data_dir, иначе значения по умолчанию."""
        raw = None
        settings = self._settings
        if settings is not None:
            try:
                raw = settings.get("world_clocks", None)
            except Exception:  # noqa: BLE001 — настройки не должны ронять сервер
                raw = None
        if not isinstance(raw, list):
            try:
                with open(
                    os.path.join(self.data_dir, "settings.json"),
                    "r",
                    encoding="utf-8",
                ) as handle:
                    stored = json.load(handle)
                if isinstance(stored, dict):
                    raw = stored.get("world_clocks")
            except (OSError, ValueError, UnicodeDecodeError):
                raw = None
        if isinstance(raw, list):
            result: list[str] = []
            seen: set[str] = set()
            for item in raw:
                if not isinstance(item, str):
                    continue
                value = item.strip()
                if not value or value in seen:
                    continue
                seen.add(value)
                result.append(value)
                if len(result) >= 100:
                    break
            if result:
                return result
        return list(DEFAULT_WORLD_CLOCKS)

    def _data_rev_unlocked(self) -> str:
        """SHA-256 канонического JSON данных sync + мировых часов.

        Вызывать под storage._lock (если есть) и self._lock. Кэш по
        (mtime_ns, size) файлов и списку часов: long-poll раз в секунду
        делает только stat, а не читает файлы.
        """
        signature = []
        for name in TWO_WAY_FILES + ONE_WAY_FILES:
            path = os.path.join(self.data_dir, name)
            try:
                stat = os.stat(path)
                signature.append((name, stat.st_mtime_ns, stat.st_size))
            except OSError:
                signature.append((name, None, None))
        clocks = tuple(self._effective_world_clocks())
        cache = self._rev_cache
        if cache.get("signature") == signature and cache.get("clocks") == clocks:
            cached = cache.get("rev")
            if isinstance(cached, str) and cached:
                return cached
        payload = {}
        for name in TWO_WAY_FILES + ONE_WAY_FILES:
            try:
                payload[name] = self._read_pc_file(name)
            except (OSError, ValueError, UnicodeDecodeError):
                payload[name] = None
        payload["world_clocks"] = list(clocks)
        canonical = json.dumps(
            payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        rev = hashlib.sha256(canonical).hexdigest()
        self._rev_cache = {
            "signature": signature,
            "clocks": clocks,
            "rev": rev,
        }
        return rev

    def _data_rev(self) -> str:
        storage_lock = getattr(self._storage, "_lock", None)
        if storage_lock is not None:
            storage_lock.acquire()
        try:
            with self._lock:
                return self._data_rev_unlocked()
        finally:
            if storage_lock is not None:
                storage_lock.release()

    def _ping_proof(self, query: dict) -> Optional[str]:
        """HMAC-SHA256(sha256hex(token), nonce) для paired device из query."""
        device = (query.get("device") or [""])[0]
        nonce = (query.get("nonce") or [""])[0]
        if not _DEVICE_ID_RE.fullmatch(device) or not PING_NONCE_RE.fullmatch(nonce):
            return None
        with self._lock:
            peers = self._load_peers_locked().get("peers", {})
            peer = peers.get(device)
        if not isinstance(peer, dict):
            return None
        key = str(peer.get("token_hash") or "")
        if not key:
            return None
        return hmac.new(
            key.encode("ascii"), nonce.encode("ascii"), hashlib.sha256
        ).hexdigest()

    def _handle_get(self, handler) -> None:
        split = urlsplit(handler.path)
        path = split.path.rstrip("/") or "/"
        query = parse_qs(split.query, keep_blank_values=True)
        if path == "/v1/ping":
            payload = {"app": APP_NAME, "version": APP_VERSION}
            proof = self._ping_proof(query)
            if proof:
                payload["proof"] = proof
            self._send_json(handler, 200, payload)
            return
        if path == "/v1/world_clocks":
            if self._authorized_peer(handler) is None:
                self._send_error(handler, 401, "Нужна авторизация")
                return
            self._send_json(
                handler, 200, {"world_clocks": self._effective_world_clocks()}
            )
            return
        if path == "/v1/status":
            self._handle_status(handler, query)
            return
        self._send_error(handler, 404, "Не найдено")

    def _handle_status(self, handler, query: dict) -> None:
        """Long-poll ревизии: телефон спит, пока данные ПК не изменились."""
        peer = self._authorized_peer(handler)
        if peer is None:
            self._send_error(handler, 401, "Нужна авторизация")
            return
        device_id = str(peer.get("device_id") or "")
        if not _DEVICE_ID_RE.fullmatch(device_id):
            self._send_error(handler, 401, "Нужна авторизация")
            return
        rev = (query.get("rev") or [""])[0]
        if len(rev) > 128:
            self._send_error(handler, 400, "Слишком длинная ревизия")
            return
        try:
            wait = float((query.get("wait") or ["0"])[0])
        except (TypeError, ValueError):
            wait = 0.0
        wait = max(0.0, min(STATUS_WAIT_MAX, wait))
        current = self._data_rev()
        if not rev or wait <= 0:
            self._send_json(
                handler,
                200,
                {"rev": current, "changed": (not rev) or current != rev},
            )
            return
        event = threading.Event()
        with self._lock:
            previous = self._waiters.get(device_id)
            if previous is not None:
                previous.set()
            self._waiters[device_id] = event
        deadline = time.monotonic() + wait
        changed_since: Optional[float] = None
        result_rev = current
        changed = False
        try:
            while not self._stop_event.is_set():
                current = self._data_rev()
                now = time.monotonic()
                if current != rev:
                    if changed_since is None:
                        changed_since = now
                    elif now - changed_since >= self.rev_settle_seconds:
                        result_rev = current
                        changed = True
                        break
                else:
                    changed_since = None
                remaining = deadline - now
                if remaining <= 0:
                    result_rev = current
                    changed = current != rev
                    break
                event.wait(timeout=min(1.0, remaining))
                if event.is_set():
                    event.clear()
            else:
                result_rev = rev
                changed = False
        finally:
            with self._lock:
                if self._waiters.get(device_id) is event:
                    self._waiters.pop(device_id, None)
        self._send_json(
            handler, 200, {"rev": result_rev, "changed": changed}
        )

    def _handle_post(self, handler) -> None:
        path = handler.path.split("?", 1)[0].rstrip("/") or "/"
        try:
            if path == "/v1/pair":
                self._handle_pair(handler)
            elif path == "/v1/sync":
                self._handle_sync(handler)
            else:
                self._send_error(handler, 404, "Не найдено")
        except Exception:  # noqa: BLE001 — не раскрываем внутренности в LAN
            self._send_error(handler, 500, "Внутренняя ошибка сервера")

    def _client_ip(self, handler) -> str:
        return str(getattr(handler, "client_address", ("",))[0] or "")

    # ─── Пара ───────────────────────────────────────────────────────────────

    def _handle_pair(self, handler) -> None:
        data, error, status = self._read_json(handler, MAX_PAIR_BODY)
        if data is None:
            self._send_error(handler, status, error or "Некорректный запрос")
            return
        code = data.get("code")
        device_name = str(data.get("device_name") or "Android").strip()[:80]
        if not isinstance(code, str) or not code.strip():
            self._send_error(handler, 400, "Нужен код пары")
            return
        code = code.strip()
        ip = self._client_ip(handler)
        with self._lock:
            if not self._pairing_open:
                self._send_error(
                    handler, 403, "Откройте окно синхронизации на ПК"
                )
                return
            self._ensure_code_locked()
            attempt_key = (self._code or "", ip)
            attempts = self._pair_attempts.get(attempt_key, 0)
            valid = (
                self._code is not None
                and len(code) == 6
                and code.isascii()
                and secrets.compare_digest(code, self._code)
            )
            if not valid:
                attempts += 1
                self._pair_attempts[attempt_key] = attempts
                if attempts >= PAIR_MAX_ATTEMPTS:
                    # Код сгорает после 5 неудач; выдаём новый.
                    self._code = None
                    self._code_expires = None
                    self._ensure_code_locked()
                    self._send_error(handler, 403, "Код сгорел, введите новый")
                else:
                    self._send_error(handler, 403, "Неверный или истёкший код")
                return
            # Успешная пара: код одноразовый.
            token = secrets.token_urlsafe(32)
            device = _device_id()
            self._save_peer_locked(device, device_name, _token_hash(token))
            self._code = None
            self._code_expires = None
            self._pair_attempts.clear()
            self._ensure_code_locked()
        warnings = self._clock_warning(data.get("client_time"))
        payload = {"token": token, "device_id": device}
        if warnings:
            payload["warnings"] = warnings
        self._send_json(handler, 200, payload)

    @staticmethod
    def _clock_warning(client_time) -> Optional[str]:
        if not isinstance(client_time, str) or not client_time:
            return None
        try:
            phone = datetime.fromisoformat(client_time)
        except ValueError:
            return None
        if phone.tzinfo is not None:
            phone = phone.replace(tzinfo=None)
        diff = abs((datetime.now() - phone).total_seconds())
        if diff > 60:
            return (
                f"Время телефона отличается от ПК на {int(diff)} с; "
                "при равных updated_at побеждает ПК"
            )
        return None

    def _load_peers_locked(self) -> dict:
        try:
            with open(self.peers_file, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except FileNotFoundError:
            return {"peers": {}}
        except (OSError, ValueError):
            return {"peers": {}}
        if not isinstance(raw, dict) or not isinstance(raw.get("peers"), dict):
            return {"peers": {}}
        return raw

    def _save_peer_locked(
        self, device_id: str, device_name: str, token_hash: str
    ) -> None:
        os.makedirs(self.sync_dir, exist_ok=True)
        peers = self._load_peers_locked()
        peers["peers"][device_id] = {
            "device_id": device_id,
            "name": device_name,
            "token_hash": token_hash,
            "paired_at": _now_iso(),
        }
        save_json_atomic(self.peers_file, peers)

    def _peer_for_token(self, token: str) -> Optional[dict]:
        if not token:
            return None
        digest = _token_hash(token)
        with self._lock:
            peers = self._load_peers_locked().get("peers", {})
            for peer in peers.values():
                if not isinstance(peer, dict):
                    continue
                stored = str(peer.get("token_hash") or "")
                if stored and secrets.compare_digest(stored, digest):
                    return peer
        return None

    def _authorized_peer(self, handler) -> Optional[dict]:
        header = handler.headers.get("Authorization", "")
        if not header.lower().startswith("bearer "):
            return None
        token = header[7:].strip()
        return self._peer_for_token(token)

    # ─── Синхронизация ──────────────────────────────────────────────────────

    def _read_pc_file(self, name: str):
        path = os.path.join(self.data_dir, name)
        if not os.path.exists(path):
            return None
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)

    def _state_file(self, device_id: str) -> str:
        return os.path.join(self.state_dir, f"{device_id}.json")

    def _load_state(self, device_id: str) -> dict:
        path = self._state_file(device_id)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except FileNotFoundError:
            return {"base": {}, "last": None}
        except (OSError, ValueError):
            return {"base": {}, "last": None}
        if not isinstance(raw, dict):
            return {"base": {}, "last": None}
        if not isinstance(raw.get("base"), dict):
            raw["base"] = {}
        return raw

    def _backup_files(self, names: list[str]) -> Optional[str]:
        existing = [
            name for name in names
            if os.path.exists(os.path.join(self.data_dir, name))
        ]
        if not existing:
            return None
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup_dir = os.path.join(self.sync_dir, f"backup-{stamp}")
        counter = 1
        while os.path.exists(backup_dir):
            backup_dir = os.path.join(self.sync_dir, f"backup-{stamp}-{counter}")
            counter += 1
        os.makedirs(backup_dir, exist_ok=True)
        for name in existing:
            source = os.path.join(self.data_dir, name)
            try:
                shutil.copy2(source, os.path.join(backup_dir, name))
            except OSError:
                pass
        self._prune_backups()
        return backup_dir

    def _prune_backups(self) -> None:
        """Оставляем последние BACKUP_KEEP резервных копий."""
        try:
            dirs = sorted(
                entry
                for entry in os.listdir(self.sync_dir)
                if entry.startswith("backup-")
            )
        except OSError:
            return
        extra = len(dirs) - BACKUP_KEEP
        for name in dirs[:max(0, extra)]:
            shutil.rmtree(os.path.join(self.sync_dir, name), ignore_errors=True)

    def _write_log_locked(self, entry: dict) -> None:
        try:
            os.makedirs(self.sync_dir, exist_ok=True)
            try:
                if os.path.getsize(self.log_file) > LOG_MAX_BYTES:
                    os.replace(self.log_file, self.log_file + ".1")
            except OSError:
                pass
            with open(self.log_file, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _handle_sync(self, handler) -> None:
        peer = self._authorized_peer(handler)
        if peer is None:
            self._send_error(handler, 401, "Нужна авторизация")
            return
        device_id = str(peer.get("device_id") or "")
        if not _DEVICE_ID_RE.fullmatch(device_id):
            self._send_error(handler, 401, "Нужна авторизация")
            return
        data, error, status = self._read_json(handler, MAX_SYNC_BODY)
        if data is None:
            self._send_error(handler, status, error or "Некорректный запрос")
            return
        sync_id = data.get("sync_id")
        if not isinstance(sync_id, str) or not sync_id.strip() or len(sync_id) > 200:
            self._send_error(handler, 400, "Нужен sync_id")
            return
        raw_files = data.get("files")
        if not isinstance(raw_files, dict):
            self._send_error(handler, 400, "files должен быть объектом")
            return
        remote: dict[str, Optional[dict]] = {}
        for name in TWO_WAY_FILES:
            value = raw_files.get(name)
            if value is not None and not isinstance(value, dict):
                self._send_error(handler, 400, f"{name}: ожидался объект")
                return
            remote[name] = value
        applied_sync_id = data.get("applied_sync_id")
        if applied_sync_id is not None and (
            not isinstance(applied_sync_id, str) or len(applied_sync_id) > 200
        ):
            self._send_error(handler, 400, "applied_sync_id должен быть строкой")
            return
        origin = data.get("origin")
        if origin not in (None, "auto", "manual"):
            self._send_error(handler, 400, "origin: ожидалось auto или manual")
            return
        if origin is None:
            origin = "manual"

        try:
            payload = self._perform_sync(
                device_id, sync_id, remote, applied_sync_id, origin
            )
        except ValueError as exc:
            self._send_error(handler, 400, str(exc))
            return
        except OSError:
            self._send_error(handler, 500, "Не удалось сохранить данные")
            return
        warnings = self._clock_warning(data.get("client_time"))
        if warnings:
            payload = dict(payload)
            payload["warnings"] = list(payload.get("warnings") or []) + [warnings]
        self._send_json(handler, 200, payload)

    def _perform_sync(
        self,
        device_id: str,
        sync_id: str,
        remote: dict[str, Optional[dict]],
        applied_sync_id: Optional[str] = None,
        origin: str = "manual",
    ) -> dict:
        storage_lock = getattr(self._storage, "_lock", None)
        if storage_lock is not None:
            storage_lock.acquire()
        try:
            return self._perform_sync_locked(
                device_id, sync_id, remote, applied_sync_id, origin
            )
        finally:
            if storage_lock is not None:
                storage_lock.release()

    @staticmethod
    def _choose_base_snapshot(
        state: dict, applied_sync_id: Optional[str]
    ) -> tuple[dict[str, Optional[dict]], bool]:
        """Выбор базы трёхстороннего слияния по ``applied_sync_id``.

        Возвращает (base_snapshot, store_acked). Старый APK 0.3.2 поля не
        шлёт (None) — поведение v1 как раньше: state.base. Неизвестный id —
        пустая база (объединение без удалений), чтобы потерянный ответ не
        откатывал данные ПК.
        """
        base = state.get("base") if isinstance(state.get("base"), dict) else {}
        acked = state.get("acked")
        last = state.get("last")

        def snapshot(source: Optional[dict]) -> dict[str, Optional[dict]]:
            source = source if isinstance(source, dict) else {}
            return {
                name: source.get(name) if isinstance(source.get(name), dict) else None
                for name in TWO_WAY_FILES
            }

        if applied_sync_id is None:
            return snapshot(base), False
        if isinstance(last, dict) and last.get("sync_id") == applied_sync_id:
            chosen = snapshot(base)
        elif (
            isinstance(acked, dict)
            and acked.get("sync_id") == applied_sync_id
            and isinstance(acked.get("base"), dict)
        ):
            chosen = snapshot(acked.get("base"))
        elif applied_sync_id == "" and not isinstance(acked, dict):
            chosen = snapshot(base)
        else:
            chosen = snapshot({})
        return chosen, True

    def _perform_sync_locked(
        self,
        device_id: str,
        sync_id: str,
        remote: dict[str, Optional[dict]],
        applied_sync_id: Optional[str] = None,
        origin: str = "manual",
    ) -> dict:
        with self._lock:
            os.makedirs(self.state_dir, exist_ok=True)
            state = self._load_state(device_id)
            last = state.get("last")
            if (
                isinstance(last, dict)
                and last.get("sync_id") == sync_id
                and isinstance(last.get("response"), dict)
            ):
                return last["response"]

            local: dict[str, Optional[dict]] = {}
            for name in TWO_WAY_FILES:
                local[name] = self._read_pc_file(name)
            base_snapshot, store_acked = self._choose_base_snapshot(
                state, applied_sync_id
            )
            result = merge_snapshots(base_snapshot, local, remote)
            merged = dict(result.files)
            for name in TWO_WAY_FILES:
                if name not in merged and local.get(name) is not None:
                    merged[name] = local[name]

            changed_names = [
                name for name in TWO_WAY_FILES
                if name in merged and merged.get(name) != local.get(name)
            ]
            for name in ONE_WAY_FILES:
                try:
                    one_way = self._read_pc_file(name)
                except (OSError, ValueError):
                    one_way = None
                if one_way is not None:
                    merged[name] = one_way

            if changed_names:
                self._backup_files(changed_names)
            for name in changed_names:
                save_json_atomic(
                    os.path.join(self.data_dir, name), merged[name]
                )

            # Инвалидируем кэш ревизии: файлы только что перезаписаны.
            self._rev_cache = {}
            rev = self._data_rev_unlocked()
            response = {
                "sync_id": sync_id,
                "files": merged,
                "summary": result.summary,
                # Мировые часы ПК: телефон забирает их при sync и по кнопке
                # «Синхронизировать с ПК» (GET /v1/world_clocks).
                "world_clocks": self._effective_world_clocks(),
                "rev": rev,
            }
            if result.details:
                response["conflicts"] = result.details
            new_state = {
                "base": {
                    name: merged.get(name) for name in TWO_WAY_FILES
                },
                "last": {"sync_id": sync_id, "response": response},
            }
            if store_acked:
                # Пара (applied_sync_id, выбранная база): если ответ
                # потеряется, следующий sync с тем же applied_sync_id
                # продолжит с той же базы, а не с уже сдвинутой.
                new_state["acked"] = {
                    "sync_id": applied_sync_id,
                    "base": base_snapshot,
                }
            save_json_atomic(self._state_file(device_id), new_state)
            self._write_log_locked({
                "at": _now_iso(),
                "device_id": device_id,
                "sync_id": sync_id,
                "applied_sync_id": applied_sync_id or "",
                "origin": origin,
                "rev": rev,
                "changed": bool(result.changed or changed_names),
                "summary": result.summary,
            })
        if changed_names:
            self.last_sync_origin = origin
            self.changed.emit()
        return response
