"""
icons.py — маленькая библиотека линейных иконок, нарисованных QPainter'ом.

Никаких внешних ассетов и текстовых глифов: иконки одинаково выглядят
на Windows, Linux и в собранном PyInstaller-бинарнике.
"""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

VIEWBOX = 24.0

# ─── Примитивы ───────────────────────────────────────────────────────────────


def _poly(points):
    path = QPainterPath()
    path.moveTo(QPointF(*points[0]))
    for p in points[1:]:
        path.lineTo(QPointF(*p))
    return path


def _draw(painter: QPainter, name: str) -> None:
    """Рисует иконку в системе координат 24×24. Кисть уже настроена."""
    if name in ("chevron-left", "chevron-right"):
        pts = [(15.0, 5.0), (8.0, 12.0), (15.0, 19.0)]
        if name == "chevron-right":
            pts = [(9.0, 5.0), (16.0, 12.0), (9.0, 19.0)]
        painter.drawPath(_poly(pts))
    elif name == "chevron-down":
        painter.drawPath(_poly([(5.5, 9.0), (12.0, 15.5), (18.5, 9.0)]))
    elif name == "chevron-up":
        painter.drawPath(_poly([(5.5, 15.0), (12.0, 8.5), (18.5, 15.0)]))
    elif name == "plus":
        painter.drawLine(QPointF(12, 5), QPointF(12, 19))
        painter.drawLine(QPointF(5, 12), QPointF(19, 12))
    elif name in ("dots", "dots-vertical"):
        painter.setBrush(painter.pen().color())
        painter.setPen(Qt.NoPen)
        for i in range(3):
            if name == "dots":
                painter.drawEllipse(QPointF(6 + i * 6, 12), 1.35, 1.35)
            else:
                painter.drawEllipse(QPointF(12, 6 + i * 6), 1.35, 1.35)
    elif name == "pin":
        painter.drawPath(_poly([(8.5, 4.5), (15.5, 4.5)]))
        painter.drawPath(_poly([(10.0, 4.5), (10.0, 10.5), (7.5, 14.0),
                                (16.5, 14.0), (14.0, 10.5), (14.0, 4.5)]))
        painter.drawLine(QPointF(12, 14.0), QPointF(12, 19.5))
    elif name == "folder":
        painter.drawPath(_poly([
            (3.5, 6.0), (9.5, 6.0), (11.5, 8.5), (20.5, 8.5),
            (20.5, 18.5), (3.5, 18.5), (3.5, 6.0),
        ]))
        painter.drawLine(QPointF(3.5, 9.8), QPointF(20.5, 9.8))
    elif name == "calendar":
        painter.drawRoundedRect(QRectF(4.0, 5.5, 16.0, 14.0), 2.6, 2.6)
        painter.drawLine(QPointF(8.0, 3.5), QPointF(8.0, 7.5))
        painter.drawLine(QPointF(16.0, 3.5), QPointF(16.0, 7.5))
        painter.drawLine(QPointF(4.0, 9.5), QPointF(20.0, 9.5))
        painter.setBrush(painter.pen().color())
        painter.setPen(Qt.NoPen)
        for x in (8.0, 12.0, 16.0):
            painter.drawEllipse(QPointF(x, 13.0), 1.0, 1.0)
        for x in (8.0, 12.0, 16.0):
            painter.drawEllipse(QPointF(x, 16.5), 1.0, 1.0)
    elif name == "clock":
        painter.drawEllipse(QPointF(12, 12), 8.0, 8.0)
        painter.drawPath(_poly([(12.0, 7.5), (12.0, 12.0), (15.5, 14.0)]))
    elif name == "sync":
        # Кольцо из двух стрелок (обновление/синхронизация).
        ring = QRectF(4.5, 4.5, 15.0, 15.0)
        path = QPainterPath()
        path.arcMoveTo(ring, 25.0)
        path.arcTo(ring, 25.0, 135.0)
        painter.drawPath(path)
        painter.drawPath(_poly([(15.2, 3.8), (20.0, 7.4), (15.4, 10.2)]))
        path2 = QPainterPath()
        path2.arcMoveTo(ring, 205.0)
        path2.arcTo(ring, 205.0, 135.0)
        painter.drawPath(path2)
        painter.drawPath(_poly([(8.8, 20.2), (4.0, 16.6), (8.6, 13.8)]))
    elif name == "repeat":
        painter.drawPath(_poly([(5.0, 9.5), (5.0, 8.5)]))
        path = QPainterPath()
        path.moveTo(5.0, 9.5)
        path.cubicTo(5.0, 6.2, 7.4, 4.5, 11.0, 4.5)
        path.lineTo(17.0, 4.5)
        painter.drawPath(path)
        painter.drawPath(_poly([(14.5, 2.0), (17.0, 4.5), (14.5, 7.0)]))
        path2 = QPainterPath()
        path2.moveTo(19.0, 14.5)
        path2.cubicTo(19.0, 17.8, 16.6, 19.5, 13.0, 19.5)
        path2.lineTo(7.0, 19.5)
        painter.drawPath(path2)
        painter.drawPath(_poly([(9.5, 17.0), (7.0, 19.5), (9.5, 22.0)]))
    elif name in ("card", "wallet"):
        painter.drawRoundedRect(QRectF(3.5, 5.5, 17.0, 13.0), 2.6, 2.6)
        painter.drawLine(QPointF(3.5, 9.5), QPointF(20.5, 9.5))
        painter.setBrush(painter.pen().color())
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(16.8, 15.0), 1.1, 1.1)
    elif name == "check":
        painter.drawPath(_poly([(5.0, 12.5), (10.0, 17.5), (19.0, 7.5)]))
    elif name == "trash":
        painter.drawLine(QPointF(4.5, 7.0), QPointF(19.5, 7.0))
        painter.drawPath(_poly([(9.5, 7.0), (9.5, 4.5), (14.5, 4.5), (14.5, 7.0)]))
        painter.drawPath(_poly([(7.0, 7.0), (8.0, 20.0), (16.0, 20.0), (17.0, 7.0)]))
        painter.drawLine(QPointF(10.5, 10.5), QPointF(10.8, 16.5))
        painter.drawLine(QPointF(13.5, 10.5), QPointF(13.2, 16.5))
    elif name in ("pencil", "edit"):
        painter.drawPath(_poly([(4.5, 19.5), (5.5, 15.0), (16.5, 4.0),
                                (20.0, 7.5), (9.0, 18.5), (4.5, 19.5)]))
        painter.drawLine(QPointF(14.0, 6.5), QPointF(17.5, 10.0))
    elif name == "bell":
        path = QPainterPath()
        path.moveTo(12.0, 4.0)
        path.cubicTo(8.6, 4.0, 7.0, 6.6, 7.0, 10.0)
        path.lineTo(7.0, 13.5)
        path.lineTo(5.5, 16.5)
        path.lineTo(18.5, 16.5)
        path.lineTo(17.0, 13.5)
        path.lineTo(17.0, 10.0)
        path.cubicTo(17.0, 6.6, 15.4, 4.0, 12.0, 4.0)
        painter.drawPath(path)
        painter.drawPath(_poly([(10.0, 19.5), (10.7, 20.5), (13.3, 20.5), (14.0, 19.5)]))
    elif name == "x":
        painter.drawLine(QPointF(6.0, 6.0), QPointF(18.0, 18.0))
        painter.drawLine(QPointF(18.0, 6.0), QPointF(6.0, 18.0))
    elif name == "menu":
        for y in (7.0, 12.0, 17.0):
            painter.drawLine(QPointF(4.0, y), QPointF(20.0, y))
    elif name == "import":
        painter.drawPath(_poly([(4.0, 14.5), (4.0, 19.5), (20.0, 19.5), (20.0, 14.5)]))
        painter.drawLine(QPointF(12, 3.5), QPointF(12, 14.0))
        painter.drawPath(_poly([(7.5, 9.5), (12.0, 14.0), (16.5, 9.5)]))
    elif name == "export":
        painter.drawPath(_poly([(4.0, 14.5), (4.0, 19.5), (20.0, 19.5), (20.0, 14.5)]))
        painter.drawLine(QPointF(12, 14.0), QPointF(12, 3.5))
        painter.drawPath(_poly([(7.5, 8.0), (12.0, 3.5), (16.5, 8.0)]))
    elif name == "info":
        painter.drawEllipse(QPointF(12, 12), 8.5, 8.5)
        painter.drawLine(QPointF(12, 10.5), QPointF(12, 16.5))
        painter.setBrush(painter.pen().color())
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(12, 7.8), 1.1, 1.1)
    elif name == "power":
        painter.drawArc(QRectF(5.0, 5.0, 14.0, 14.0), 35 * 16, 290 * 16)
        painter.drawLine(QPointF(12, 3.0), QPointF(12, 11.5))
    elif name == "search":
        painter.drawEllipse(QPointF(10.5, 10.5), 6.0, 6.0)
        painter.drawLine(QPointF(15.0, 15.0), QPointF(20.0, 20.0))
    elif name == "sparkle":
        path = QPainterPath()
        path.moveTo(12.0, 3.5)
        path.lineTo(13.7, 9.4)
        path.lineTo(19.5, 11.0)
        path.lineTo(13.7, 12.6)
        path.lineTo(12.0, 18.5)
        path.lineTo(10.3, 12.6)
        path.lineTo(4.5, 11.0)
        path.lineTo(10.3, 9.4)
        path.closeSubpath()
        painter.drawPath(path)
    elif name == "clip":
        path = QPainterPath()
        path.moveTo(9.0, 17.5)
        path.lineTo(16.5, 10.0)
        path.cubicTo(18.5, 8.0, 18.5, 4.5, 16.0, 3.8)
        path.cubicTo(14.0, 3.2, 12.5, 4.5, 11.0, 6.0)
        path.lineTo(5.5, 11.5)
        path.cubicTo(3.5, 13.5, 3.5, 16.5, 5.5, 18.5)
        path.cubicTo(7.5, 20.5, 10.5, 20.5, 12.5, 18.5)
        path.lineTo(18.0, 13.0)
        painter.drawPath(path)
    elif name == "arrow-right":
        painter.drawLine(QPointF(4.5, 12), QPointF(19.0, 12))
        painter.drawPath(_poly([(13.0, 6.0), (19.0, 12), (13.0, 18.0)]))
    elif name == "clock-plus":
        painter.drawEllipse(QPointF(11, 12), 7.5, 7.5)
        painter.drawPath(_poly([(11.0, 8.0), (11.0, 12.0), (14.0, 13.8)]))
        painter.drawLine(QPointF(18.5, 16.5), QPointF(18.5, 21.5))
        painter.drawLine(QPointF(16.0, 19.0), QPointF(21.0, 19.0))
    elif name == "sun":
        painter.drawEllipse(QPointF(12, 12), 4.2, 4.2)
        for angle in range(0, 360, 45):
            rad = math.radians(angle)
            x1 = 12 + 6.4 * math.cos(rad)
            y1 = 12 + 6.4 * math.sin(rad)
            x2 = 12 + 8.6 * math.cos(rad)
            y2 = 12 + 8.6 * math.sin(rad)
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    elif name == "globe":
        painter.drawEllipse(QPointF(12, 12), 8.0, 8.0)
        painter.drawEllipse(QPointF(12, 12), 3.4, 8.0)
        painter.drawLine(QPointF(4.0, 12.0), QPointF(20.0, 12.0))
        painter.drawArc(QRectF(4.0, 6.0, 16.0, 12.0), 0, 180 * 16)
    elif name == "timer":
        painter.drawEllipse(QPointF(12, 13), 7.0, 7.0)
        painter.drawLine(QPointF(9.0, 3.5), QPointF(15.0, 3.5))
        painter.drawLine(QPointF(12.0, 3.5), QPointF(12.0, 6.0))
        painter.drawPath(_poly([(12.0, 13.0), (12.0, 9.5)]))
        painter.drawPath(_poly([(12.0, 13.0), (15.0, 14.5)]))
    elif name == "stopwatch":
        painter.drawEllipse(QPointF(12, 13), 7.0, 7.0)
        painter.drawLine(QPointF(9.0, 3.5), QPointF(15.0, 3.5))
        painter.drawLine(QPointF(12.0, 3.5), QPointF(12.0, 6.0))
        painter.drawLine(QPointF(12.0, 13.0), QPointF(12.0, 9.5))
        painter.drawLine(QPointF(18.5, 8.0), QPointF(20.5, 6.0))
    else:
        painter.drawEllipse(QPointF(12, 12), 8.0, 8.0)


# ─── Публичный API ───────────────────────────────────────────────────────────


@lru_cache(maxsize=512)
def make_pixmap(name: str, color: str = "#E7EBF0", size: int = 18, dpr: float = 2.0) -> QPixmap:
    px = max(1, int(round(size * dpr)))
    pix = QPixmap(px, px)
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.transparent)

    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    painter.scale(px / VIEWBOX, px / VIEWBOX)

    pen = QPen(QColor(color))
    pen.setWidthF(1.9)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    _draw(painter, name)
    painter.end()
    return pix


@lru_cache(maxsize=512)
def make_icon(name: str, color: str = "#E7EBF0", size: int = 18) -> QIcon:
    icon = QIcon()
    icon.addPixmap(make_pixmap(name, color, size, 1.0))
    icon.addPixmap(make_pixmap(name, color, size, 2.0))
    return icon
