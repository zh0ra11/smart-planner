"""
delivery_widget.py — раздел «Доставка»: список планов и действия.

План создаётся только здесь, кнопкой «Создать план доставки». Карточка
показывает период, состав и кнопки «Просмотр» / «Изменить» / удаление.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .delivery import DeliveryPlan
from .delivery_dialog import DeliveryPlanDialog, DeliveryViewDialog
from .icons import make_icon
from .theme import get_palette
from .widgets import ElidedLabel, EmptyState, ScrollPreserver
from .i18n import tr


def _period(plan: DeliveryPlan) -> str:
    first, last = plan.date_span()
    if not first:
        return tr("Даты не выбраны")
    try:
        start = date.fromisoformat(first)
        end = date.fromisoformat(last)
    except (ValueError, TypeError):
        return f"{first} — {last}"
    if first == last:
        return f"{start.day:02d}.{start.month:02d}.{start.year}"
    return (
        f"{start.day:02d}.{start.month:02d}.{start.year} — "
        f"{end.day:02d}.{end.month:02d}.{end.year}"
    )


class DeliveryCard(QFrame):
    """Карточка одного плана доставки."""

    view_requested = Signal(str)
    edit_requested = Signal(str)
    delete_requested = Signal(str)

    def __init__(
        self,
        plan: DeliveryPlan,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.plan = plan
        self.theme = theme
        self.setObjectName("DeliveryCard")

        palette = get_palette(theme)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 9, 8, 9)
        root.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(8)
        title = ElidedLabel(plan.title)
        title.setObjectName("EventTitle")
        title.setToolTip(plan.title)
        top.addWidget(title, 1)

        delete = QToolButton()
        delete.setObjectName("IconButton")
        delete.setIcon(make_icon("trash", palette["danger"], 15))
        delete.setFixedSize(22, 22)
        delete.setCursor(Qt.PointingHandCursor)
        delete.setToolTip(tr("Удалить план доставки"))
        delete.clicked.connect(
            lambda: self.delete_requested.emit(self.plan.id)
        )
        top.addWidget(delete)
        root.addLayout(top)

        meta = QLabel(_period(plan))
        meta.setObjectName("EventMeta")
        root.addWidget(meta)

        if plan.description:
            description = ElidedLabel(" ".join(plan.description.split()))
            description.setObjectName("EventDesc")
            description.setToolTip(plan.description)
            root.addWidget(description)

        summary = QLabel(plan.summary())
        summary.setObjectName("DeliveryCount")
        root.addWidget(summary)

        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        bottom.addStretch(1)
        view = QPushButton(tr("Просмотр"))
        view.setObjectName("Pill")
        view.setFixedHeight(26)
        view.setCursor(Qt.PointingHandCursor)
        view.clicked.connect(
            lambda: self.view_requested.emit(self.plan.id)
        )
        bottom.addWidget(view)
        edit = QPushButton(tr("Изменить"))
        edit.setObjectName("Pill")
        edit.setFixedHeight(26)
        edit.setCursor(Qt.PointingHandCursor)
        edit.clicked.connect(
            lambda: self.edit_requested.emit(self.plan.id)
        )
        bottom.addWidget(edit)
        root.addLayout(bottom)


class DeliveryWidget(QWidget):
    """Список планов доставки."""

    event_changed = Signal()
    back_requested = Signal()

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
        self._setup_ui()
        self.refresh()

    def _setup_ui(self) -> None:
        palette = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget()
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(8, 8, 10, 6)
        header_layout.setSpacing(4)

        back = QToolButton()
        back.setObjectName("IconButton")
        back.setIcon(make_icon("chevron-left", palette["text_muted"], 17))
        back.setFixedSize(28, 28)
        back.setCursor(Qt.PointingHandCursor)
        back.setToolTip(tr("Назад в «Планы»"))
        back.clicked.connect(self.back_requested.emit)
        header_layout.addWidget(back)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        title = QLabel(tr("Доставка"))
        title.setObjectName("DayTitle")
        text_col.addWidget(title)
        self._summary = QLabel()
        self._summary.setObjectName("DaySubtitle")
        text_col.addWidget(self._summary)
        header_layout.addLayout(text_col, 1)

        add = QPushButton(tr("Создать план доставки"))
        add.setObjectName("Primary")
        add.setFixedHeight(30)
        add.setCursor(Qt.PointingHandCursor)
        add.setIcon(make_icon("plus", palette["on_accent"], 14))
        add.clicked.connect(self._new_plan)
        header_layout.addWidget(add)
        layout.addWidget(header)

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

    def refresh(self, reset_scroll: bool = False) -> None:
        self._scroll_preserver.capture()
        try:
            self._render_list()
        finally:
            self._scroll_preserver.restore(reset=reset_scroll)

    def _render_list(self) -> None:
        self._clear()
        plans = self.storage.deliveries.plans()
        self._summary.setText(
            tr("Планов: {count}").format(count=len(plans)) if plans else tr("Пока ни одного плана")
        )
        if not plans:
            self._list_layout.addWidget(
                EmptyState(
                    "folder",
                    tr("Планов доставки пока нет"),
                    tr("Создайте план: отметьте дни доставки, оплат и "
                    "использования — события появятся в «Планах» и «Оплатах»."),
                )
            )
            self._list_layout.addStretch(1)
            return
        for plan in plans:
            card = DeliveryCard(plan, self.theme)
            card.view_requested.connect(self._view_plan)
            card.edit_requested.connect(self._edit_plan)
            card.delete_requested.connect(self._delete_plan)
            self._list_layout.addWidget(card)
        self._list_layout.addStretch(1)

    # ─── Действия ────────────────────────────────────────────────────────────

    def _new_plan(self) -> None:
        dialog = DeliveryPlanDialog(self.storage, self.theme, parent=self)
        if dialog.exec() and dialog.result_plan is not None:
            self.refresh()
            self.event_changed.emit()

    def _view_plan(self, plan_id: str) -> None:
        plan = self.storage.deliveries.get(plan_id)
        if plan is None:
            return
        DeliveryViewDialog(plan, self.theme, self).exec()

    def _edit_plan(self, plan_id: str) -> None:
        plan = self.storage.deliveries.get(plan_id)
        if plan is None:
            return
        dialog = DeliveryPlanDialog(
            self.storage, self.theme, plan=plan, parent=self
        )
        if dialog.exec() and dialog.result_plan is not None:
            self.refresh()
            self.event_changed.emit()

    def _delete_plan(self, plan_id: str) -> None:
        plan = self.storage.deliveries.get(plan_id)
        if plan is None:
            return
        box = QMessageBox(self)
        box.setWindowTitle(tr("Удалить план доставки"))
        box.setIcon(QMessageBox.Warning)
        box.setText(tr("Удалить план «{title}»?").format(title=plan.title))
        box.setInformativeText(
            tr("Связанные события доставки и оплат будут удалены. "
            "Записи в «Архиве» останутся. Это действие нельзя отменить.")
        )
        delete_btn = box.addButton(tr("Удалить"), QMessageBox.DestructiveRole)
        delete_btn.setStyleSheet(
            "QPushButton { color: #F2708A; border: 1px solid #F2708A;"
            " background: transparent; border-radius: 8px; padding: 7px 12px; }"
            "QPushButton:hover { background: #F2708A; color: #ffffff; }"
        )
        cancel_btn = box.addButton(tr("Отмена"), QMessageBox.RejectRole)
        box.setDefaultButton(cancel_btn)
        box.exec()
        if box.clickedButton() is not delete_btn:
            return
        self.storage.deliveries.delete(self.storage, plan_id)
        self.refresh()
        self.event_changed.emit()
