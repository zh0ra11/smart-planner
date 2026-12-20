"""
io_manager.py — Импорт и экспорт данных
Smart Planner 1.0 by z.h.0.r.a
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFileDialog, QMessageBox, QWidget,
)
from .i18n import tr


def export_events(storage, parent: QWidget = None) -> bool:
    """Открывает диалог сохранения файла и экспортирует события в JSON."""
    from datetime import datetime
    default_name = f"smart_planner_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    path, _ = QFileDialog.getSaveFileName(
        parent,
        tr("Экспорт событий"),
        default_name,
        tr("JSON файлы (*.json);;Все файлы (*)"),
    )
    if not path:
        return False
    try:
        storage.export_json(path)
        QMessageBox.information(
            parent,
            tr("Экспорт завершён"),
            tr("События успешно сохранены в:\n{path}").format(path=path),
        )
        return True
    except Exception as e:
        QMessageBox.critical(
            parent,
            tr("Ошибка экспорта"),
            tr("Не удалось сохранить файл:\n{error}").format(error=e),
        )
        return False


def import_ics(storage, parent: QWidget = None) -> bool:
    """Открывает диалог выбора .ics файла и импортирует события."""
    path, _ = QFileDialog.getOpenFileName(
        parent,
        tr("Импорт календаря (.ics)"),
        "",
        tr("iCalendar файлы (*.ics);;All Files (*)"),
    )
    if not path:
        return False

    try:
        from .ics_parser import ICSParser, apply_ics_events
        parser = ICSParser()
        ics_events = parser.parse_file(path)
    except Exception as e:
        QMessageBox.critical(
            parent,
            tr("Ошибка чтения .ics"),
            tr("Не удалось прочитать файл:\n{error}").format(error=e),
        )
        return False

    if not ics_events:
        QMessageBox.information(
            parent,
            tr("Импорт .ics"),
            tr("В файле не найдено ни одного события (VEVENT)."),
        )
        return False

    # Одинаковые названия считаются одним событием: новые даты/описания
    # перезаписывают существующую запись вместо создания дубликата.
    added, updated, skipped = apply_ics_events(storage, ics_events)

    msg = tr("Добавлено: {count}.").format(count=added)
    if updated:
        msg += tr("\nОбновлено: {count}.").format(count=updated)
    if skipped:
        msg += tr("\nБез изменений: {count}.").format(count=skipped)

    QMessageBox.information(parent, tr("Импорт .ics завершён"), msg)
    return bool(added or updated)


def import_events(storage, parent: QWidget = None) -> bool:
    """Открывает диалог выбора файла и импортирует события из JSON."""
    path, _ = QFileDialog.getOpenFileName(
        parent,
        tr("Импорт событий"),
        "",
        tr("JSON файлы (*.json);;Все файлы (*)"),
    )
    if not path:
        return False

    # Спросить: объединить или заменить?
    box = QMessageBox(parent)
    box.setWindowTitle(tr("Режим импорта"))
    box.setIcon(QMessageBox.Question)
    box.setText(tr("Как объединить данные?"))
    box.setInformativeText(
        tr("«Объединить» добавит новые события, не трогая существующие.\n"
        "«Заменить» удалит текущие события и загрузит события из файла "
        "(перед заменой создаётся резервная копия).")
    )
    merge_btn = box.addButton(tr("Объединить"), QMessageBox.AcceptRole)
    replace_btn = box.addButton(tr("Заменить"), QMessageBox.DestructiveRole)
    replace_btn.setStyleSheet(
        "QPushButton { color: #F2708A; border: 1px solid #F2708A;"
        " background: transparent; border-radius: 8px; padding: 7px 12px; }"
        "QPushButton:hover { background: #F2708A; color: #ffffff; }"
    )
    box.addButton(tr("Отмена"), QMessageBox.RejectRole)
    box.setDefaultButton(merge_btn)
    box.exec()
    clicked = box.clickedButton()
    if clicked is merge_btn:
        merge = True
    elif clicked is replace_btn:
        merge = False
    else:
        return False

    try:
        count = storage.import_json(path, merge=merge)
        QMessageBox.information(
            parent,
            tr("Импорт завершён"),
            tr("Импортировано событий: {count}").format(count=count),
        )
        return True
    except Exception as e:
        QMessageBox.critical(
            parent,
            tr("Ошибка импорта"),
            tr("Не удалось прочитать файл:\n{error}").format(error=e),
        )
        return False
