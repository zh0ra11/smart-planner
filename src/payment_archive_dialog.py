"""
payment_archive_dialog.py — окно «Архив» для завершённых оплат.

Карточки не имеют кнопок: «Восстановить», «Создать копию» и «Удалить»
доступны по правому клику. Список показывает по 50 записей и догружает
следующие при прокрутке.
"""

from __future__ import annotations

from datetime import date
from typing import List, Optional

from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from .icons import make_icon
from .parser import describe_recurrence
from .payment_archive import PaymentArchive, PaymentRecord
from .theme import enable_dark_titlebar, get_palette
from .widgets import ElidedLabel, EmptyState
from .i18n import tr

PAGE_SIZE = 50


def _format_date(value: Optional[str]) -> str:
    if not value:
        return "—"
    try:
        day = date.fromisoformat(value)
    except (ValueError, TypeError):
        return value
    return f"{day.day:02d}.{day.month:02d}.{day.year}"


def _plural(count: int, one: str, few: str, many: str) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return one
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return few
    return many


class ArchiveCard(QFrame):
    """Одна запись истории оплат; действия — в контекстном меню."""

    restore_requested = Signal(str)
    copy_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(
        self,
        record: PaymentRecord,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.record = record
        self.theme = theme
        self.setObjectName("PaymentCard")
        self.setToolTip(
            tr("Правый клик — восстановить, создать копию или удалить")
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(8)
        title = ElidedLabel(record.title or tr("Без названия"))
        title.setObjectName("EventTitle")
        title.setToolTip(record.title)
        top.addWidget(title, 1)
        if record.cost:
            amount_text = record.amount_label
        elif record.kind == "delivery":
            amount_text = tr("Доставка")
        else:
            amount_text = tr("Сумма не указана")
        amount = QLabel(amount_text)
        amount.setObjectName(
            "PaymentAmount" if record.cost else "Faint"
        )
        top.addWidget(amount, 0, Qt.AlignVCenter)
        layout.addLayout(top)

        prefix = tr("Доставка") if record.kind == "delivery" else tr("Оплачено")
        meta_bits = [f"{prefix} {_format_date(record.paid_on)}"]
        if record.due_date and record.due_date != record.paid_on:
            meta_bits.append(tr("за {date}").format(date=_format_date(record.due_date)))
        if record.recurrence:
            meta_bits.append(
                describe_recurrence(record.recurrence).lower()
            )
        meta = QLabel(" · ".join(meta_bits))
        meta.setObjectName("EventMeta")
        layout.addWidget(meta)

        if record.description.strip():
            description = ElidedLabel(" ".join(record.description.split()))
            description.setObjectName("EventDesc")
            description.setToolTip(record.description)
            layout.addWidget(description)

    def _build_menu(self) -> QMenu:
        t = get_palette(self.theme)
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose, True)

        restore = QAction(
            make_icon("import", t["text_muted"], 14),
            tr("Восстановить"),
            menu,
        )
        restore.triggered.connect(
            lambda: self.restore_requested.emit(self.record.id)
        )
        menu.addAction(restore)

        copy = QAction(
            make_icon("plus", t["text_muted"], 14),
            tr("Создать копию"),
            menu,
        )
        copy.triggered.connect(
            lambda: self.copy_requested.emit(self.record.id)
        )
        menu.addAction(copy)

        menu.addSeparator()
        delete = QAction(
            make_icon("trash", t["danger"], 14),
            tr("Удалить"),
            menu,
        )
        delete.triggered.connect(
            lambda: self.delete_requested.emit(self.record.id)
        )
        menu.addAction(delete)
        return menu

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._build_menu().exec(event.globalPos())


class PaymentArchiveDialog(QDialog):
    """Просмотр, восстановление и очистка истории завершённых оплат."""

    def __init__(
        self,
        storage,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.storage = storage
        self.archive: PaymentArchive = storage.payment_archive
        self.theme = theme
        self._records: List[PaymentRecord] = []
        self._shown = 0
        self._loading = False
        self._has_stretch = False
        self.setWindowTitle(tr("Архив"))
        self.setModal(True)
        self.setMinimumWidth(420)
        self.resize(470, 560)
        self._build_ui()
        self._reload()

    def _build_ui(self) -> None:
        t = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(10)

        title = QLabel(tr("Архив"))
        title.setObjectName("DayTitle")
        layout.addWidget(title)
        self._summary = QLabel()
        self._summary.setObjectName("DaySubtitle")
        layout.addWidget(self._summary)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll.verticalScrollBar().valueChanged.connect(
            self._maybe_load_more
        )
        self._container = QWidget()
        self._list_layout = QVBoxLayout(self._container)
        self._list_layout.setContentsMargins(0, 4, 0, 4)
        self._list_layout.setSpacing(6)
        self._scroll.setWidget(self._container)
        layout.addWidget(self._scroll, 1)

        divider = QWidget()
        divider.setFixedHeight(1)
        divider.setStyleSheet(
            f"background-color: {t['border']}; border: none;"
        )
        layout.addWidget(divider)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self._clear_btn = QPushButton(tr("Очистить"))
        self._clear_btn.setObjectName("Danger")
        self._clear_btn.setFixedHeight(34)
        self._clear_btn.clicked.connect(self._clear)
        footer.addWidget(self._clear_btn)
        footer.addStretch(1)
        close_btn = QPushButton(tr("Закрыть"))
        close_btn.setObjectName("Ghost")
        close_btn.setFixedHeight(34)
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

    def _clear_list(self) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._tail = None
        self._has_stretch = False

    def _reload(self) -> None:
        self._clear_list()
        self._records = self.archive.records()
        self._shown = 0
        self._clear_btn.setEnabled(bool(self._records))

        self._tail = QLabel()
        self._tail.setObjectName("Faint")
        self._tail.setWordWrap(True)
        self._list_layout.addWidget(self._tail)

        if not self._records:
            self._summary.setText(tr("Пока пусто"))
            self._tail.hide()
            self._list_layout.insertWidget(
                self._list_layout.count() - 1,
                EmptyState(
                    "folder",
                    tr("Архив пуст"),
                    tr("Завершённые оплаты и доставки с включённой "
                    "«Историей» появятся здесь после отметки."),
                ),
            )
            self._list_layout.addStretch(1)
            self._has_stretch = True
            return

        self._tail.show()
        self._load_next_page()

    def _load_next_page(self) -> None:
        if self._shown >= len(self._records):
            return
        end = min(self._shown + PAGE_SIZE, len(self._records))
        for record in self._records[self._shown:end]:
            card = ArchiveCard(record, self.theme)
            card.restore_requested.connect(self._restore)
            card.copy_requested.connect(self._copy)
            card.delete_requested.connect(self._delete)
            self._list_layout.insertWidget(
                self._list_layout.count() - 1, card
            )
        self._shown = end
        self._update_summary()

    def _update_summary(self) -> None:
        total = len(self._records)
        if not total:
            self._summary.setText(tr("Пока пусто"))
            return
        if self._shown < total:
            self._summary.setText(tr("Показано {shown} из {total}").format(shown=self._shown, total=total))
            self._tail.setText(
                tr("Прокрутите вниз, чтобы загрузить ещё")
            )
        else:
            if all(record.kind == "payment" for record in self._records):
                self._summary.setText(
                    tr("{count} {unit} в истории").format(
                        count=total,
                        unit=_plural(total, tr('оплата'), tr('оплаты'), tr('оплат')),
                    )
                )
            else:
                self._summary.setText(
                    tr("{count} {unit} в истории").format(
                        count=total,
                        unit=_plural(total, tr('запись'), tr('записи'), tr('записей')),
                    )
                )
            self._tail.setText("")
        if self._shown >= total and not self._has_stretch:
            self._list_layout.addStretch(1)
            self._has_stretch = True

    def _maybe_load_more(self, value: int) -> None:
        if self._loading or self._shown >= len(self._records):
            return
        bar = self._scroll.verticalScrollBar()
        if bar.maximum() <= 0 or value >= bar.maximum() - 120:
            self._loading = True
            try:
                self._load_next_page()
            finally:
                self._loading = False

    def _fill_viewport(self) -> None:
        bar = self._scroll.verticalScrollBar()
        while self._shown < len(self._records) and bar.maximum() <= 0:
            self._load_next_page()
            bar = self._scroll.verticalScrollBar()

    def _record(self, record_id: str) -> Optional[PaymentRecord]:
        return next(
            (record for record in self._records if record.id == record_id),
            None,
        )

    def _restore(self, record_id: str) -> None:
        record = self._record(record_id)
        if not record:
            return
        if (
            record.source_event_id
            and self.storage.get(record.source_event_id) is not None
        ):
            QMessageBox.information(
                self,
                tr("Восстановить"),
                tr("Эта оплата ещё есть в расписании: восстановление создаст "
                "дубликат. Используйте «Создать копию», если нужна копия."),
            )
            return
        self.storage.add(record.to_event())
        self.storage.delete_payment_record(record.id)
        self._reload()

    def _copy_event(self, record: PaymentRecord):
        return record.to_event(when=date.today().isoformat())

    def _copy(self, record_id: str) -> None:
        record = self._record(record_id)
        if not record:
            return
        from .event_dialog import EventDialog

        dialog = EventDialog(
            event=self._copy_event(record), parent=self
        )
        if dialog.exec() and dialog.result_event:
            self.storage.add(dialog.result_event)

    def _delete(self, record_id: str) -> None:
        record = self._record(record_id)
        if not record:
            return
        answer = QMessageBox.question(
            self,
            tr("Удалить запись"),
            tr("Удалить «{title}» из истории оплат?").format(title=record.title or tr("Без названия")),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.storage.delete_payment_record(record.id)
            self._reload()

    def _clear(self) -> None:
        answer = QMessageBox.question(
            self,
            tr("Очистить архив"),
            tr("Удалить все записи истории? События и отметки оплат "
            "не изменятся."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.storage.clear_payment_archive()
            self._reload()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        enable_dark_titlebar(self)
        QTimer.singleShot(0, self._fill_viewport)
