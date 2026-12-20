"""
ntp.py — проверка точности системных часов по NTP.

Запрос идёт по UDP/123 в фоновом потоке. Сравнивается UTC-время сервера
с локальными часами; расхождение больше 10 секунд показывается в поле
«Время» главного окна.
"""

from __future__ import annotations

from .i18n import plural_unit, tr

import socket
import struct
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from PySide6.QtCore import QThread, Signal

DEFAULT_NTP_SERVER = "pool.ntp.org"
FALLBACK_NTP_SERVERS = ("time.cloudflare.com", "time.google.com")
NTP_PORT = 123
NTP_EPOCH_OFFSET = 2_208_988_800
NTP_TIMEOUT_SECONDS = 1.6
NTP_TOTAL_BUDGET_SECONDS = 3.5
NTP_WARNING_SECONDS = 10.0


@dataclass(frozen=True)
class NtpResult:
    server: str
    offset: float          # сервер − локальные часы, секунды
    ntp_epoch: float       # Unix-время по серверу
    local_epoch: float     # Unix-время по локальным часам
    checked_at: datetime


def _ntp_to_unix(seconds: int, fraction: int) -> float:
    return (
        seconds - NTP_EPOCH_OFFSET
        + fraction / 2**32
    )


def parse_ntp_response(
    data: bytes, sent_at: float, received_at: float, server: str = ""
) -> NtpResult:
    """Разбирает 48-байтный ответ NTP и считает расхождение часов."""
    if len(data) < 48:
        raise ValueError(tr("короткий ответ NTP"))
    seconds, fraction = struct.unpack("!II", data[40:48])
    if seconds == 0:
        raise ValueError(tr("пустая метка времени NTP"))
    if seconds < NTP_EPOCH_OFFSET:
        raise ValueError(tr("некорректная метка времени NTP"))
    ntp_epoch = _ntp_to_unix(seconds, fraction)
    local_epoch = (sent_at + received_at) / 2.0
    return NtpResult(
        server=server,
        offset=ntp_epoch - local_epoch,
        ntp_epoch=ntp_epoch,
        local_epoch=local_epoch,
        checked_at=datetime.now(),
    )


def _query_address(server: str, timeout: float) -> NtpResult:
    packet = b"\x1b" + b"\x00" * 47  # LI=0, VN=3, Mode=3 (client)
    infos = socket.getaddrinfo(
        server, NTP_PORT, type=socket.SOCK_DGRAM
    )
    deadline = time.monotonic() + max(0.2, timeout)
    last_error: Optional[Exception] = None
    for family, socktype, proto, _canon, address in infos[:3]:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        sock = socket.socket(family, socktype, proto)
        sock.settimeout(max(0.1, min(timeout, remaining)))
        try:
            sent_at = time.time()
            sock.sendto(packet, address)
            data, _peer = sock.recvfrom(512)
            received_at = time.time()
            return parse_ntp_response(
                data, sent_at, received_at, server=server
            )
        except (OSError, ValueError) as exc:
            last_error = exc
        finally:
            sock.close()
    if last_error is not None:
        raise last_error
    raise OSError(tr("не удалось разрешить {server}").format(server=server))


def query_ntp(
    server: str = DEFAULT_NTP_SERVER,
    timeout: float = NTP_TIMEOUT_SECONDS,
) -> NtpResult:
    """Запрашивает время; для стандартного сервера есть запасные адреса."""
    server = (server or DEFAULT_NTP_SERVER).strip() or DEFAULT_NTP_SERVER
    candidates = [server]
    if server == DEFAULT_NTP_SERVER:
        candidates.extend(FALLBACK_NTP_SERVERS)
    errors = []
    deadline = time.monotonic() + NTP_TOTAL_BUDGET_SECONDS
    for candidate in candidates:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            errors.append(tr("{candidate}: превышен общий лимит времени").format(candidate=candidate))
            break
        try:
            return _query_address(candidate, min(timeout, remaining))
        except (OSError, ValueError) as exc:
            errors.append(f"{candidate}: {exc}")
    raise OSError("; ".join(errors) or tr("NTP недоступен"))




def format_span(seconds: float) -> str:
    """Человеческое «30 секунд», «2 часа», «56 лет» (localized)."""
    value = abs(float(seconds))
    if value < 1:
        return tr("меньше секунды")
    if value < 60:
        amount = max(1, int(round(value)))
        unit = plural_unit(amount, "секунда", "секунды", "секунд")
    elif value < 3600:
        amount = max(1, int(round(value / 60)))
        unit = plural_unit(amount, "минута", "минуты", "минут")
    elif value < 86_400:
        amount = max(1, int(round(value / 3600)))
        unit = plural_unit(amount, "час", "часа", "часов")
    else:
        days = value / 86_400
        if days < 30:
            amount = max(1, int(round(days)))
            unit = plural_unit(amount, "день", "дня", "дней")
        elif days < 365:
            amount = max(1, int(round(days / 30.44)))
            unit = plural_unit(amount, "месяц", "месяца", "месяцев")
        else:
            amount = max(1, int(round(days / 365.25)))
            unit = plural_unit(amount, "год", "года", "лет")
    return f"{amount} {unit}"


def drift_text(offset: float) -> tuple[str, str]:
    """Текст для поля NTP и уровень оформления: ok / warn."""
    if abs(offset) <= NTP_WARNING_SECONDS:
        return (
            tr("Время точное · расхождение {seconds} с").format(
                seconds=f"{abs(offset):.1f}"
            ),
            "ok",
        )
    direction = tr("отстают") if offset > 0 else tr("спешат")
    return (
        tr("Ваши часы {direction}\nна {span}").format(
            direction=direction, span=format_span(offset)
        ),
        "warn",
    )


class NtpCheckThread(QThread):
    """Фоновая проверка, чтобы UDP-таймаут не подвешивал интерфейс."""

    checked = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        server: str = DEFAULT_NTP_SERVER,
        timeout: float = NTP_TIMEOUT_SECONDS,
        parent=None,
    ):
        super().__init__(parent)
        self.server = server
        self.timeout = timeout

    def run(self) -> None:  # noqa: D401 (Qt API)
        try:
            result = query_ntp(self.server, self.timeout)
        except Exception as exc:  # сеть бывает любой
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.checked.emit(result)
