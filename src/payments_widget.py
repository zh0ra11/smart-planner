"""
payments_widget.py — раздел «Оплаты»: подписки и платежи с отметкой.

Оплата — обычное событие с флагом ``payment``. Отметки хранятся в том же
``habit_log`` по датам, поэтому «оплачено» в «Планах», календаре и
«Оплатах» — одно и то же состояние.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icons import make_icon
from .models import Event
from .parser import describe_recurrence
from .theme import get_palette
from .widgets import ElidedLabel, EmptyState, ScrollPreserver, confirm_delete
from .i18n import tr


def normalize_payment_tag(tag) -> str:
    """Тег оплаты без решётки и лишних пробелов."""
    return " ".join(str(tag or "").strip().lstrip("#").split())


def normalize_payment_tags(tags) -> list[str]:
    """Уникальные теги оплаты без учёта регистра, порядок сохраняется."""
    result: list[str] = []
    seen: set[str] = set()
    for raw in tags or []:
        tag = normalize_payment_tag(raw)
        if not tag:
            continue
        key = tag.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(tag)
    return result


def payment_tag_groups(payments) -> list[tuple[str, list]]:
    """Папки оплат по тегам: ``[(тег, [оплаты...]), ...]``.

    Оплата с двумя тегами попадает в обе папки. Регистр при объединении не
    важен, для подписи берётся первое встреченное написание.
    """
    groups: dict[str, tuple[str, list]] = {}
    for payment in payments:
        for tag in normalize_payment_tags(getattr(payment, "tags", [])):
            key = tag.casefold()
            if key not in groups:
                groups[key] = (tag, [])
            groups[key][1].append(payment)
    return sorted(groups.values(), key=lambda item: item[0].casefold())


def payment_matches_tag(payment, tag_key: Optional[str]) -> bool:
    """Подходит ли оплата выбранной папке (``None`` — «Все»)."""
    if not tag_key:
        return True
    return any(
        tag.casefold() == tag_key
        for tag in normalize_payment_tags(getattr(payment, "tags", []))
    )


def payment_tag_label(tag: str) -> str:
    shown = normalize_payment_tag(tag)
    return tr("доставка") if shown.casefold() == "доставка" else shown


class _FlowLayout(QLayout):
    """Простая раскладка кнопок в строку с переносом на следующую."""

    def __init__(self, parent=None, h_spacing: int = 4, v_spacing: int = 4):
        super().__init__(parent)
        self._items = []
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing

    def addItem(self, item) -> None:  # noqa: N802 - Qt API
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):  # noqa: N802 - Qt API
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):  # noqa: N802 - Qt API
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):  # noqa: N802 - Qt API
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802 - Qt API
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 - Qt API
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802 - Qt API
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt API
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802 - Qt API
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        size += QSize(
            margins.left() + margins.right(),
            margins.top() + margins.bottom(),
        )
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(
            margins.left(),
            margins.top(),
            -margins.right(),
            -margins.bottom(),
        )
        x = effective.x()
        y = effective.y()
        line_height = 0
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            item_size = item.sizeHint()
            next_x = x + item_size.width() + self._h_spacing
            if next_x - self._h_spacing > effective.right() and line_height > 0:
                x = effective.x()
                y += line_height + self._v_spacing
                next_x = x + item_size.width() + self._h_spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item_size))
            x = next_x
            line_height = max(line_height, item_size.height())
        return y + line_height - rect.y() + margins.bottom()


class PaymentCard(QFrame):
    """Карточка оплаты: сумма, ближайшая дата и отметка «оплачено»."""

    toggle_requested = Signal(str, str)
    edit_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(
        self,
        event: Event,
        storage,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.event_data = event
        self.storage = storage
        self.theme = theme
        self.setObjectName("PaymentCard")

        t = get_palette(theme)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 9, 8, 9)
        root.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(8)
        title = ElidedLabel(event.title)
        title.setObjectName("EventTitle")
        title.setToolTip(event.title)
        top.addWidget(title, 1)

        amount = QLabel(event.cost_label or tr("Сумма не указана"))
        amount.setObjectName(
            "PaymentAmount" if event.cost else "Faint"
        )
        amount.setToolTip(tr("Стоимость оплаты"))
        top.addWidget(amount, 0, Qt.AlignVCenter)

        menu_btn = QToolButton()
        menu_btn.setObjectName("IconButton")
        menu_btn.setIcon(make_icon("dots", t["text_faint"], 15))
        menu_btn.setFixedSize(22, 22)
        menu_btn.setCursor(Qt.PointingHandCursor)
        menu_btn.setToolTip(tr("Действия"))
        menu_btn.clicked.connect(self._open_menu)
        top.addWidget(menu_btn)
        root.addLayout(top)

        meta_bits = []
        if event.date:
            iso = storage.effective_date(event) or event.date
            try:
                due = date.fromisoformat(iso)
                meta_bits.append(f"{due.day:02d}.{due.month:02d}.{due.year}")
            except (ValueError, TypeError):
                pass
        else:
            meta_bits.append(tr("Без даты"))
        if event.recurrence:
            meta_bits.append(describe_recurrence(event.recurrence).lower())
        meta = QLabel(" · ".join(meta_bits))
        meta.setObjectName("EventMeta")
        root.addWidget(meta)

        tags = normalize_payment_tags(event.tags)
        if tags:
            tags_row = QHBoxLayout()
            tags_row.setContentsMargins(0, 1, 0, 0)
            tags_row.setSpacing(4)
            for tag in tags[:4]:
                shown_tag = payment_tag_label(tag)
                chip = QLabel(f"#{shown_tag}")
                chip.setObjectName("TagChip")
                chip.setToolTip(f"#{shown_tag}")
                tags_row.addWidget(chip)
            if len(tags) > 4:
                more = QLabel(f"+{len(tags) - 4}")
                more.setObjectName("TagChip")
                tags_row.addWidget(more)
            tags_row.addStretch(1)
            root.addLayout(tags_row)

        if event.description:
            desc = ElidedLabel(" ".join(event.description.split()))
            desc.setObjectName("EventDesc")
            desc.setToolTip(event.description)
            root.addWidget(desc)

        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        bottom.addStretch(1)
        today_iso = date.today().isoformat()
        today_done = today_iso in event.habit_log
        if event.recurrence:
            current_due = storage.payment_due_date(event, date.today())
            # Пока есть просроченный период, кнопка должна позволять
            # оплатить его ещё раз в тот же день, а не снимать отметку.
            if current_due and current_due <= today_iso:
                today_done = False
        today_btn = QPushButton(
            tr("Оплачено сегодня") if today_done else tr("Отметить оплату")
        )
        today_btn.setObjectName("Pill" if today_done else "Primary")
        today_btn.setFixedHeight(26)
        today_btn.setCursor(Qt.PointingHandCursor)
        today_btn.clicked.connect(
            lambda checked=False, d=today_iso:
            self.toggle_requested.emit(self.event_data.id, d)
        )
        bottom.addWidget(today_btn)
        root.addLayout(bottom)

    def _open_menu(self) -> None:
        t = get_palette(self.theme)
        menu = QMenu(self)
        menu.setAttribute(Qt.WA_DeleteOnClose, True)

        edit = QAction(tr("Редактировать"), menu)
        edit.setIcon(make_icon("pencil", t["text_muted"], 14))
        edit.triggered.connect(
            lambda: self.edit_requested.emit(self.event_data.id)
        )
        menu.addAction(edit)

        menu.addSeparator()
        delete = QAction(tr("Удалить оплату"), menu)
        delete.setIcon(make_icon("trash", t["danger"], 14))
        delete.triggered.connect(
            lambda: self.delete_requested.emit(self.event_data.id)
        )
        menu.addAction(delete)

        menu.exec(self.mapToGlobal(QPoint(self.width() - 20, 24)))


class PaymentsWidget(QWidget):
    """Список оплат и быстрые отметки."""

    event_changed = Signal()
    back_requested = Signal()
    delivery_plan_edit_requested = Signal(str)
    delivery_requested = Signal()

    def __init__(
        self,
        storage,
        theme: str = "dark",
        settings=None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.storage = storage
        self.theme = theme
        self.settings = settings
        self._selected_tag: Optional[str] = None
        self._payments: list[Event] = []
        self._all_btn: Optional[QPushButton] = None
        self._group_buttons: dict[str, QPushButton] = {}
        self._setup_ui()
        self.refresh()

    def _setup_ui(self) -> None:
        t = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 8, 10, 6)
        header_layout.setSpacing(4)

        back = QToolButton()
        back.setObjectName("IconButton")
        back.setIcon(make_icon("chevron-left", t["text_muted"], 17))
        back.setFixedSize(28, 28)
        back.setCursor(Qt.PointingHandCursor)
        back.setToolTip(tr("Назад в «Планы»"))
        back.clicked.connect(self.back_requested.emit)
        header_layout.addWidget(back)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        title = QLabel(tr("Оплаты"))
        title.setObjectName("DayTitle")
        text_col.addWidget(title)
        self._summary = QLabel()
        self._summary.setObjectName("DaySubtitle")
        text_col.addWidget(self._summary)
        header_layout.addLayout(text_col, 1)

        archive = QPushButton(tr("Архив"))
        archive.setObjectName("Pill")
        archive.setFixedHeight(30)
        archive.setCursor(Qt.PointingHandCursor)
        archive.setIcon(make_icon("folder", t["text_muted"], 14))
        archive.setToolTip(tr("История завершённых оплат"))
        archive.clicked.connect(self._open_archive)
        header_layout.addWidget(archive)
        self._archive_btn = archive

        add = QPushButton(tr("Новая"))
        add.setObjectName("Primary")
        add.setFixedHeight(30)
        add.setCursor(Qt.PointingHandCursor)
        add.setIcon(make_icon("plus", t["on_accent"], 14))
        add.clicked.connect(self._new_payment)
        header_layout.addWidget(add)
        self._add_btn = add
        layout.addWidget(header)

        self._filter_host = QWidget()
        self._filter_layout = _FlowLayout(self._filter_host)
        self._filter_layout.setContentsMargins(10, 0, 10, 6)
        layout.addWidget(self._filter_host)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._container = QWidget()
        self._list_layout = QVBoxLayout(self._container)
        self._list_layout.setContentsMargins(12, 2, 12, 10)
        self._list_layout.setSpacing(6)
        scroll.setWidget(self._container)
        layout.addWidget(scroll, 1)
        self._scroll_preserver = ScrollPreserver(scroll)

    def _clear(self) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()

    def _make_filter_button(
        self, text: str, key: Optional[str]
    ) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("Pill")
        button.setCheckable(True)
        button.setChecked(self._selected_tag == key)
        button.setFixedHeight(26)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(
            lambda checked=False, value=key: self._select_tag(value)
        )
        return button

    def _rebuild_filter_buttons(self, groups) -> None:
        while self._filter_layout.count():
            item = self._filter_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._group_buttons = {}
        self._all_btn = self._make_filter_button(tr("Все"), None)
        self._filter_layout.addWidget(self._all_btn)
        for tag, _items in groups:
            key = tag.casefold()
            button = self._make_filter_button(payment_tag_label(tag), key)
            self._group_buttons[key] = button
            self._filter_layout.addWidget(button)
        self._filter_layout.invalidate()

    def _update_filter_checks(self) -> None:
        if self._all_btn is not None:
            self._all_btn.setChecked(self._selected_tag is None)
        for key, button in self._group_buttons.items():
            button.setChecked(key == self._selected_tag)

    def _select_tag(self, key: Optional[str]) -> None:
        if key == self._selected_tag:
            self._update_filter_checks()
            return
        self._selected_tag = key
        self._update_filter_checks()
        self._render_cards()

    def _render_cards(self, reset_scroll: bool = False) -> None:
        self._scroll_preserver.capture()
        try:
            self._render_cards_body()
        finally:
            self._scroll_preserver.restore(reset=reset_scroll)

    def _render_cards_body(self) -> None:
        self._clear()
        payments = [
            payment
            for payment in self._payments
            if payment_matches_tag(payment, self._selected_tag)
        ]
        if not payments:
            self._list_layout.addWidget(
                EmptyState(
                    "card",
                    tr("Оплат пока нет"),
                    tr("Создайте подписку или платёж — дату можно не указывать. "
                    "Стоимость вводится вручную и может быть пустой."),
                )
            )
            self._list_layout.addStretch(1)
            return

        for payment in payments:
            card = PaymentCard(payment, self.storage, self.theme)
            card.toggle_requested.connect(self._toggle)
            card.edit_requested.connect(self._edit)
            card.delete_requested.connect(self._delete)
            self._list_layout.addWidget(card)
        self._list_layout.addStretch(1)

    def refresh(self) -> None:
        self._payments = self.storage.payments()
        groups = payment_tag_groups(self._payments)
        valid_keys = {tag.casefold() for tag, _items in groups}
        if self._selected_tag not in valid_keys:
            self._selected_tag = None
        self._rebuild_filter_buttons(groups)
        today = date.today().isoformat()
        done_today = sum(
            1 for item in self._payments if today in item.habit_log
        )
        self._summary.setText(
            tr("Оплачено сегодня {done} из {total}").format(
                done=done_today, total=len(self._payments)
            )
            if self._payments else tr("Пока ни одной оплаты")
        )
        self._render_cards()

    def _toggle(self, event_id: str, day: str) -> None:
        self.storage.toggle_payment(event_id, day)
        self.refresh()
        self.event_changed.emit()

    def _open_archive(self) -> None:
        from .payment_archive_dialog import PaymentArchiveDialog

        dialog = PaymentArchiveDialog(
            self.storage, self.theme, self
        )
        dialog.exec()
        self.refresh()

    def _new_payment(self) -> None:
        from .event_dialog import EventDialog

        dialog = EventDialog(parent=self, payment_default=True)
        if dialog.exec() and dialog.result_event:
            self.storage.add(dialog.result_event)
            self.refresh()
            self.event_changed.emit()

    def _edit(self, event_id: str) -> None:
        event = self.storage.get(event_id)
        if not event:
            return
        if event.delivery_plan_id:
            self.delivery_plan_edit_requested.emit(event.delivery_plan_id)
            return
        from .event_dialog import EventDialog

        dialog = EventDialog(event=event, parent=self)
        if dialog.exec() and dialog.result_event:
            self.storage.update(dialog.result_event)
            self.refresh()
            self.event_changed.emit()

    def _delete(self, event_id: str) -> None:
        event = self.storage.get(event_id)
        if not event:
            return
        if event.delivery_plan_id:
            QMessageBox.information(
                self,
                tr("План доставки"),
                tr("Эта оплата создана планом доставки. Изменить или удалить "
                "её можно в разделе «Доставка»."),
            )
            self.delivery_requested.emit()
            return
        if confirm_delete(self, event.title):
            self.storage.delete(event_id)
            self.refresh()
            self.event_changed.emit()
