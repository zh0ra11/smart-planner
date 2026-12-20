"""
sound.py — короткие звуки уведомлений без QtMultimedia.

Звук генерируется один раз в WAV во временной папке. На Windows играется
через стандартный ``winsound``, на остальных платформах — системным beep.
Так в сборку не попадает ни один лишний медиа-модуль.
"""

from __future__ import annotations

import io
import math
import os
import struct
import sys
import tempfile
import wave
from typing import Optional, Tuple

SAMPLE_RATE = 22_050
DEFAULT_VOLUME = 55  # проценты, не громче системного микшера

# id, подпись в меню. Порядок — от нейтрального к выразительному.
SOUND_CHOICES: Tuple[Tuple[str, str], ...] = (
    ("chime", "Дин-дон"),
    ("bell", "Колокольчик"),
    ("soft", "Мягкий"),
    ("drop", "Капля"),
    ("triad", "Три ноты"),
    ("harp", "Арфа"),
    ("gong", "Гонг"),
    ("pulse", "Сигнал"),
    ("glass", "Стекло"),
    ("dawn", "Рассвет"),
    ("toll", "Перезвон"),
)
SOUND_NAMES = dict(SOUND_CHOICES)
DEFAULT_SOUND = "chime"


def _silence(seconds: float) -> bytes:
    return b"\x00\x00" * max(0, int(SAMPLE_RATE * seconds))


def _tone_frames(
    freq: float,
    seconds: float,
    volume: float,
    freq_end: Optional[float] = None,
    harmonic: float = 0.0,
    release: float = 0.030,
) -> bytes:
    """Тон с плавным фронтом и затуханием; опционально глиссандо и обертон."""
    count = max(1, int(SAMPLE_RATE * seconds))
    attack = max(1, int(SAMPLE_RATE * 0.012))
    release_frames = max(1, int(SAMPLE_RATE * release))
    out = bytearray()
    amplitude = 25_000 * volume
    phase = 0.0
    for index in range(count):
        fraction = index / count
        current = (
            freq + (freq_end - freq) * fraction
            if freq_end is not None else freq
        )
        phase += 2.0 * math.pi * current / SAMPLE_RATE
        wave_value = math.sin(phase)
        if harmonic:
            wave_value += harmonic * math.sin(phase * 2.0)
            wave_value /= 1.0 + harmonic
        envelope = 1.0
        if index < attack:
            envelope = index / attack
        elif index > count - release_frames:
            envelope = max(0.0, (count - index) / release_frames)
        sample = int(amplitude * envelope * wave_value)
        out += struct.pack("<h", max(-32_767, min(32_767, sample)))
    return bytes(out)


def _pattern(sound: str, volume: float) -> bytes:
    """Собирает выбранный сигнал из коротких тонов и пауз."""
    if sound == "bell":
        return _tone_frames(1_318.51, 0.52, volume,
                            harmonic=0.35, release=0.20) + _silence(0.025)
    if sound == "soft":
        return (
            _tone_frames(523.25, 0.20, volume, harmonic=0.10, release=0.08)
            + _silence(0.035)
            + _tone_frames(659.25, 0.26, volume, release=0.10)
            + _silence(0.02)
        )
    if sound == "drop":
        return _tone_frames(1_400.0, 0.20, volume, freq_end=650.0) + _silence(0.02)
    if sound == "triad":
        return (
            _tone_frames(523.25, 0.10, volume)
            + _silence(0.012)
            + _tone_frames(659.25, 0.10, volume)
            + _silence(0.012)
            + _tone_frames(783.99, 0.20, volume, release=0.08)
            + _silence(0.02)
        )
    if sound == "harp":
        frames = b""
        for freq, seconds in (
            (523.25, 0.12), (659.25, 0.12),
            (783.99, 0.12), (1_046.50, 0.22),
        ):
            frames += _tone_frames(freq, seconds, volume, release=0.07)
            frames += _silence(0.010)
        return frames
    if sound == "gong":
        return _tone_frames(196.0, 0.85, volume,
                            harmonic=0.45, release=0.35) + _silence(0.02)
    if sound == "pulse":
        return (
            _tone_frames(1_000.0, 0.09, volume)
            + _silence(0.055)
            + _tone_frames(1_000.0, 0.09, volume)
            + _silence(0.02)
        )
    if sound == "glass":
        return (
            _tone_frames(1_567.98, 0.30, volume,
                         harmonic=0.20, release=0.14)
            + _silence(0.025)
            + _tone_frames(2_093.00, 0.34, volume,
                           harmonic=0.15, release=0.16)
            + _silence(0.02)
        )
    if sound == "dawn":
        return (
            _tone_frames(392.00, 0.14, volume, release=0.05)
            + _silence(0.015)
            + _tone_frames(523.25, 0.14, volume, release=0.06)
            + _silence(0.015)
            + _tone_frames(659.25, 0.30, volume, release=0.12)
            + _silence(0.02)
        )
    if sound == "toll":
        # Длинный перезвон: четыре удара с большими паузами.
        frames = b""
        for freq, seconds, pause in (
            (659.25, 0.55, 0.16),
            (523.25, 0.55, 0.16),
            (392.00, 0.65, 0.18),
            (523.25, 0.85, 0.0),
        ):
            frames += _tone_frames(
                freq, seconds, volume,
                harmonic=0.32, release=min(0.30, seconds * 0.55),
            )
            frames += _silence(pause)
        return frames
    # chime — прежний двухтональный сигнал, совместимость с 1.0
    return (
        _tone_frames(880.0, 0.13, volume)
        + _silence(0.035)
        + _tone_frames(1_174.66, 0.15, volume)
        + _silence(0.025)
    )


def _normalize_sound(sound: Optional[str]) -> str:
    return sound if sound in SOUND_NAMES else DEFAULT_SOUND


def wav_bytes(volume_percent: int = DEFAULT_VOLUME,
              sound: str = DEFAULT_SOUND,
              repeat: int = 1) -> bytes:
    """WAV выбранного сигнала; ``repeat`` повторяет его с паузами."""
    volume = max(0.05, min(1.0, volume_percent / 100.0))
    pattern = _pattern(_normalize_sound(sound), volume)
    count = max(1, min(5, int(repeat)))
    frames = b""
    for index in range(count):
        frames += pattern
        if index < count - 1:
            frames += _silence(0.42)

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(frames)
    return buffer.getvalue()


def notification_wav_path(volume_percent: int = DEFAULT_VOLUME,
                          sound: str = DEFAULT_SOUND,
                          repeat: int = 1) -> str:
    """Путь к готовому WAV; файл создаётся при первом обращении."""
    volume = max(5, min(100, int(volume_percent)))
    choice = _normalize_sound(sound)
    count = max(1, min(5, int(repeat)))
    name = (
        f"smartplanner_alert_v4_{choice}_{volume}_{count}.wav"
    )
    path = os.path.join(tempfile.gettempdir(), name)
    try:
        if not os.path.exists(path) or os.path.getsize(path) < 1000:
            with open(path, "wb") as fh:
                fh.write(wav_bytes(volume, choice, count))
    except OSError:
        return ""
    return path


class SoundPlayer:
    """Проигрывает сигнал, соблюдая настройку «звук включён»."""

    def __init__(self, settings=None):
        self.settings = settings

    @property
    def enabled(self) -> bool:
        if self.settings is None:
            return True
        return bool(self.settings.get("sound_enabled", True))

    @property
    def volume(self) -> int:
        if self.settings is None:
            return DEFAULT_VOLUME
        try:
            return max(5, min(100, int(self.settings.get("sound_volume", DEFAULT_VOLUME))))
        except (TypeError, ValueError):
            return DEFAULT_VOLUME

    @property
    def sound(self) -> str:
        if self.settings is None:
            return DEFAULT_SOUND
        return _normalize_sound(self.settings.get("sound_choice", DEFAULT_SOUND))

    @property
    def repeat(self) -> int:
        from .config import SOUND_REPEAT_DEFAULT, SOUND_REPEAT_OPTIONS

        if self.settings is None:
            return SOUND_REPEAT_DEFAULT
        try:
            value = int(self.settings.get("sound_repeat_count",
                                          SOUND_REPEAT_DEFAULT))
        except (TypeError, ValueError):
            return SOUND_REPEAT_DEFAULT
        return value if value in SOUND_REPEAT_OPTIONS else SOUND_REPEAT_DEFAULT

    def play(
        self,
        sound: Optional[str] = None,
        force: bool = False,
        repeat: Optional[int] = None,
    ) -> bool:
        if not self.enabled and not force:
            return False
        choice = _normalize_sound(sound) if sound else self.sound
        count = self.repeat if repeat is None else max(1, min(5, int(repeat)))
        path = notification_wav_path(self.volume, choice, count)
        if sys.platform.startswith("win"):
            if path:
                try:
                    import winsound

                    winsound.PlaySound(
                        path,
                        winsound.SND_FILENAME
                        | winsound.SND_ASYNC
                        | winsound.SND_NODEFAULT,
                    )
                    return True
                except Exception:
                    pass
        elif path and self._play_linux(path):
            return True
        try:
            from PySide6.QtWidgets import QApplication

            if QApplication.instance() is not None:
                QApplication.beep()
                return True
        except Exception:
            pass
        return False


    @staticmethod
    def _play_linux(path: str) -> bool:
        """Linux: paplay/aplay, если установлены; иначе — системный beep."""
        import shutil
        import subprocess

        for command in ("paplay", "aplay"):
            executable = shutil.which(command)
            if not executable:
                continue
            try:
                subprocess.Popen(
                    [executable, path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True
            except OSError:
                continue
        return False


_default_player: Optional[SoundPlayer] = None


def get_sound_player(settings=None) -> SoundPlayer:
    """Один проигрыватель на процесс, чтобы не плодить WAV-файлы."""
    global _default_player
    if settings is not None:
        return SoundPlayer(settings)
    if _default_player is None:
        _default_player = SoundPlayer()
    return _default_player
