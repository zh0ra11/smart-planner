"""
io_manager.py — Импорт и экспорт данных
Smart Planner 1.0 by z.h.0.r.a
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtWidgets import (
    QFileDialog, QMessageBox, QWidget,
)
from .config import get_data_dir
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
        from .ics_parser import (
            ICSParser, apply_ics_events, find_ics_collisions,
        )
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

    mode = "update"
    collisions = find_ics_collisions(storage, ics_events)
    if collisions:
        lines = []
        for group in collisions[:8]:
            old_dates = ", ".join(
                event.date or tr("без даты") for event in group["existing"][:3]
            )
            new_dates = ", ".join(
                event.date_str or tr("без даты")
                for event in group["incoming"][:3]
            )
            lines.append(
                tr("«{title}»: было {old} → станет {new}").format(
                    title=group["title"], old=old_dates, new=new_dates
                )
            )
        if len(collisions) > 8:
            lines.append(tr("…и ещё {count}").format(count=len(collisions) - 8))

        box = QMessageBox(parent)
        box.setWindowTitle(tr("Импорт .ics"))
        box.setIcon(QMessageBox.Question)
        box.setText(
            tr(
                "В файле есть события с названиями, которые уже есть в "
                "базе. Что сделать?"
            )
        )
        box.setInformativeText("\n".join(lines))
        update_btn = box.addButton(
            tr("Обновить совпадающие"), QMessageBox.AcceptRole
        )
        add_btn = box.addButton(
            tr("Оставить все как новые"), QMessageBox.ActionRole
        )
        box.addButton(tr("Отмена"), QMessageBox.RejectRole)
        box.setDefaultButton(update_btn)
        box.exec()
        clicked = box.clickedButton()
        if clicked is update_btn:
            mode = "update"
        elif clicked is add_btn:
            mode = "add_all"
        else:
            return False

    # Импорт меняет файл: без резервной копии не продолжаем.
    if storage.backup("bak") is None and storage.all():
        QMessageBox.critical(
            parent,
            tr("Импорт .ics"),
            tr("Не удалось создать резервную копию данных. Импорт отменён."),
        )
        return False

    try:
        added, updated, skipped = apply_ics_events(
            storage, ics_events, mode=mode
        )
    except Exception as e:
        QMessageBox.critical(
            parent,
            tr("Ошибка импорта .ics"),
            tr("Не удалось импортировать события:\n{error}").format(error=e),
        )
        return False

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


def export_sp_bundle(
    storage, parent: QWidget = None, data_dir: str | None = None
) -> bool:
    """Экспортирует все данные в архив .sp для Android (файловый обмен)."""
    from .sp_bundle import export_sp

    folder = data_dir or get_data_dir()
    default_name = (
        f"smart_planner_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sp"
    )
    path, _ = QFileDialog.getSaveFileName(
        parent,
        tr("Экспорт для Android (.sp)"),
        default_name,
        tr("Архив Smart Planner (*.sp);;Все файлы (*)"),
    )
    if not path:
        return False
    if not path.lower().endswith(".sp"):
        path += ".sp"
    try:
        names = export_sp(folder, path)
    except Exception as error:
        QMessageBox.critical(
            parent,
            tr("Ошибка экспорта"),
            tr("Не удалось сохранить архив:\n{error}").format(error=error),
        )
        return False
    QMessageBox.information(
        parent,
        tr("Экспорт завершён"),
        tr("Файлов в архиве: {count}.\n{path}").format(
            count=len(names), path=path
        ),
    )
    return True


def import_sp_bundle(
    storage, parent: QWidget = None, data_dir: str | None = None,
    on_imported=None,
) -> bool:
    """Импортирует .sp с телефона слиянием с текущими данными ПК.

    Перед изменением файлов создаются резервные копии (внутри
    ``sp_bundle.import_sp_into_data``); после — вызывается ``on_imported``
    для перезагрузки GUI (заметок и видов).
    """
    from .sp_bundle import SpBundleError, import_sp_into_data

    folder = data_dir or get_data_dir()
    path, _ = QFileDialog.getOpenFileName(
        parent,
        tr("Импорт с телефона (.sp)"),
        "",
        tr("Архив Smart Planner (*.sp);;Все файлы (*)"),
    )
    if not path:
        return False
    box = QMessageBox(parent)
    box.setWindowTitle(tr("Импорт с телефона (.sp)"))
    box.setIcon(QMessageBox.Question)
    box.setText(tr("Слить данные из архива с данными на этом ПК?"))
    box.setInformativeText(
        tr(
            "Новые записи будут добавлены, изменённые — выбраны по "
            "времени изменения (при равенстве остаётся ПК), отметки "
            "выполнения и архив оплат объединяются. Перед изменением "
            "создаются резервные копии."
        )
    )
    merge_btn = box.addButton(tr("Объединить"), QMessageBox.AcceptRole)
    box.addButton(tr("Отмена"), QMessageBox.RejectRole)
    box.setDefaultButton(merge_btn)
    box.exec()
    if box.clickedButton() is not merge_btn:
        return False
    try:
        details, summary = import_sp_into_data(folder, path)
    except SpBundleError as error:
        QMessageBox.critical(
            parent,
            tr("Ошибка импорта"),
            tr("Архив не импортирован:\n{error}").format(error=error),
        )
        return False
    except Exception as error:
        QMessageBox.critical(
            parent,
            tr("Ошибка импорта"),
            tr("Не удалось импортировать архив:\n{error}").format(error=error),
        )
        return False
    try:
        storage.load()
        storage.payment_archive.load()
        storage.deliveries.load()
    except Exception:
        pass
    if callable(on_imported):
        try:
            on_imported()
        except Exception:
            pass
    total = 0
    for counts in (summary.values() if isinstance(summary, dict) else []):
        if isinstance(counts, dict):
            total += sum(
                int(counts.get(key, 0) or 0)
                for key in ("added", "updated", "deleted")
            )
    message = tr("Изменений: {count}.").format(count=total)
    if details:
        message += tr("\nКонфликтов: {count}.").format(count=len(details))
    QMessageBox.information(parent, tr("Импорт завершён"), message)
    return True
