"""
delivery_dialog.py — редактор и просмотр плана доставки.

Редактор: название, описание, валюта, «История» и календарь на один месяц.
Три режима отметок — «Доставка», «Оплата», «Использование». Клик ставит
или убирает отметку, ПКМ очищает день целиком; для оплаты открывается
небольшой диалог суммы и описания.

Просмотр: до трёх месяцев на экране, только чтение.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .delivery import (
    KIND_DELIVERY,
    KIND_LABELS,
    KIND_PAYMENT,
    KIND_USAGE,
    DeliveryPlan,
)
from .delivery_calendar import DeliveryMonthGrid
from .icons import make_icon
from .models import normalize_cost
from .theme import get_palette
from .i18n import month_name, tr

CURRENCIES = ("BYN", "USD", "EUR", "RUB")
MONTHS_RU = (
    "", "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь",
)


def _clone(plan: DeliveryPlan) -> DeliveryPlan:
    return DeliveryPlan.from_dict(plan.to_dict())


def _month_label(year: int, month: int) -> str:
    return f"{month_name(month)} {year}"


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = (year * 12 + month - 1) + delta
    return index // 12, index % 12 + 1


class DeliveryPaymentDialog(QDialog):
    """Сумма и описание одной оплаты в плане доставки."""

    def __init__(
        self,
        currency: str = "BYN",
        cost: str = "",
        description: str = "",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("Оплата по плану доставки"))
        self.setMinimumWidth(360)
        self._currency = currency

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(8)

        title = QLabel(tr("Оплата"))
        title.setObjectName("DayTitle")
        layout.addWidget(title)

        subtitle = QLabel(
            tr("Название, дата и валюта берутся из плана доставки.")
        )
        subtitle.setObjectName("DaySubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        layout.addSpacing(4)
        amount_caption = QLabel(tr("Сумма, {currency}").format(currency=currency))
        amount_caption.setObjectName("Muted")
        layout.addWidget(amount_caption)
        self._amount = QLineEdit(cost)
        self._amount.setPlaceholderText(tr("Например, 120.50 (можно оставить пустым)"))
        layout.addWidget(self._amount)

        desc_caption = QLabel(tr("Описание"))
        desc_caption.setObjectName("Muted")
        layout.addWidget(desc_caption)
        self._description = QLineEdit(description)
        self._description.setPlaceholderText(tr("Например, оплата за неделю"))
        layout.addWidget(self._description)

        layout.addSpacing(6)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton(tr("Отмена"))
        cancel.setObjectName("Pill")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = QPushButton(tr("Сохранить"))
        save.setObjectName("Primary")
        save.clicked.connect(self._accept)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def values(self) -> tuple[str, str]:
        return (
            normalize_cost(self._amount.text()),
            self._description.text().strip(),
        )

    def _accept(self) -> None:
        cost = normalize_cost(self._amount.text())
        if cost and not re.fullmatch(r"\d+(\.\d{1,2})?", cost):
            QMessageBox.warning(self, tr("Оплата"), tr("Сумма должна быть числом."))
            return
        self.accept()


class DeliveryPlanDialog(QDialog):
    """Создание и редактирование плана доставки."""

    def __init__(
        self,
        storage,
        theme: str = "dark",
        plan: Optional[DeliveryPlan] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.storage = storage
        self.theme = theme
        self.plan = _clone(plan) if plan is not None else DeliveryPlan(title="")
        self._editing = plan is not None
        self.result_plan: Optional[DeliveryPlan] = None
        self._mode = KIND_DELIVERY

        self.setWindowTitle(
            tr("План доставки") if self._editing else tr("Новый план доставки")
        )
        height = 760
        app = QApplication.instance()
        screen = app.primaryScreen() if app is not None else None
        if screen is not None:
            height = min(760, max(540, screen.availableGeometry().height() - 60))
        self.resize(660, height)
        self._build_ui()
        self._refresh_calendar()

    # ─── UI ─────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        palette = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(9)

        header = QLabel(
            tr("План доставки") if self._editing else tr("Новый план доставки")
        )
        header.setObjectName("DayTitle")
        layout.addWidget(header)
        hint = QLabel(
            tr("Отметьте дни доставки, оплат и использования. "
            "План создаёт события в «Планах» и «Оплатах».")
        )
        hint.setObjectName("DaySubtitle")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        title_caption = QLabel(tr("Название"))
        title_caption.setObjectName("Muted")
        layout.addWidget(title_caption)
        self._title = QLineEdit(self.plan.title)
        self._title.setPlaceholderText(tr("Например, Доставка еды"))
        layout.addWidget(self._title)

        desc_caption = QLabel(tr("Описание"))
        desc_caption.setObjectName("Muted")
        layout.addWidget(desc_caption)
        self._description = QPlainTextEdit(self.plan.description)
        self._description.setPlaceholderText(
            tr("Что за доставка, адрес, состав заказа…")
        )
        self._description.setFixedHeight(64)
        layout.addWidget(self._description)

        options = QHBoxLayout()
        options.setSpacing(8)
        currency_caption = QLabel(tr("Валюта оплат"))
        currency_caption.setObjectName("Muted")
        options.addWidget(currency_caption)
        self._currency = QComboBox()
        self._currency.addItems(CURRENCIES)
        if self.plan.currency in CURRENCIES:
            self._currency.setCurrentText(self.plan.currency)
        options.addWidget(self._currency)
        options.addSpacing(8)
        self._history = QCheckBox(tr("История"))
        self._history.setChecked(self.plan.history)
        self._history.setToolTip(
            tr("Сохранять завершённые доставки и оплаты этого плана в «Архив»")
        )
        options.addWidget(self._history)
        options.addStretch(1)
        layout.addLayout(options)

        calendar_card = QFrame()
        calendar_card.setObjectName("DeliveryCalendarCard")
        card_layout = QVBoxLayout(calendar_card)
        card_layout.setContentsMargins(10, 8, 10, 10)
        card_layout.setSpacing(7)

        nav = QHBoxLayout()
        nav.setSpacing(6)
        prev_btn = QToolButton()
        prev_btn.setObjectName("IconButton")
        prev_btn.setIcon(make_icon("chevron-left", palette["text_muted"], 16))
        prev_btn.setFixedSize(26, 26)
        prev_btn.setCursor(Qt.PointingHandCursor)
        prev_btn.setToolTip(tr("Предыдущий месяц"))
        prev_btn.clicked.connect(lambda: self._shift_month(-1))
        nav.addWidget(prev_btn)

        self._month_label = QLabel()
        self._month_label.setObjectName("DeliveryMonth")
        nav.addWidget(self._month_label)
        next_btn = QToolButton()
        next_btn.setObjectName("IconButton")
        next_btn.setIcon(make_icon("chevron-right", palette["text_muted"], 16))
        next_btn.setFixedSize(26, 26)
        next_btn.setCursor(Qt.PointingHandCursor)
        next_btn.setToolTip(tr("Следующий месяц"))
        next_btn.clicked.connect(lambda: self._shift_month(1))
        nav.addWidget(next_btn)
        nav.addStretch(1)

        self._mode_buttons = {}
        for kind in (KIND_DELIVERY, KIND_PAYMENT, KIND_USAGE):
            button = QPushButton(tr(KIND_LABELS[kind]))
            button.setObjectName("Pill")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip(
                {
                    KIND_DELIVERY: tr("Клик по дню — поставить или убрать доставку"),
                    KIND_PAYMENT: tr("Клик по дню — добавить или изменить оплату"),
                    KIND_USAGE: tr("Клик по дню — залить день использования"),
                }[kind]
            )
            button.clicked.connect(
                lambda checked=False, value=kind: self._set_mode(value)
            )
            self._mode_buttons[kind] = button
            nav.addWidget(button)
        self._mode_buttons[KIND_DELIVERY].setChecked(True)
        card_layout.addLayout(nav)

        today = date.today()
        self._year, self._month = today.year, today.month
        if self.plan.days:
            first = min(self.plan.days, key=lambda day: day.date)
            try:
                anchor = date.fromisoformat(first.date)
                self._year, self._month = anchor.year, anchor.month
            except (ValueError, TypeError):
                pass

        self._grid = DeliveryMonthGrid(
            self._year, self._month, self.theme
        )
        self._grid.day_clicked.connect(self._on_day_clicked)
        self._grid.day_right_clicked.connect(self._on_day_cleared)
        card_layout.addWidget(self._grid)

        info = QHBoxLayout()
        info.setSpacing(10)
        self._counts = QLabel()
        self._counts.setObjectName("DeliveryCount")
        info.addWidget(self._counts)
        info.addStretch(1)
        legend = QLabel(
            tr('<span style="color:%s">●</span> доставка&nbsp;&nbsp;'
            '<span style="color:%s">○</span> оплата&nbsp;&nbsp;'
            '<span style="color:%s">▮</span> использование')
            % (palette["accent"], palette["warning"], palette["accent"])
        )
        legend.setObjectName("DeliveryLegend")
        legend.setTextFormat(Qt.RichText)
        info.addWidget(legend)
        card_layout.addLayout(info)
        hint2 = QLabel(
            tr("Клик — поставить или убрать, ПКМ — очистить день. "
            "Завершённые дни не меняются, пока их не очистить.")
        )
        hint2.setObjectName("Faint")
        hint2.setWordWrap(True)
        card_layout.addWidget(hint2)
        layout.addWidget(calendar_card)

        layout.addStretch(1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton(tr("Отмена"))
        cancel.setObjectName("Pill")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = QPushButton(tr("Сохранить"))
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    # ─── Календарь ───────────────────────────────────────────────────────────

    def _set_mode(self, kind: str) -> None:
        self._mode = kind
        for value, button in self._mode_buttons.items():
            button.setChecked(value == kind)

    def _shift_month(self, delta: int) -> None:
        self._year, self._month = _shift_month(
            self._year, self._month, delta
        )
        self._refresh_calendar()

    def _refresh_calendar(self) -> None:
        self._month_label.setText(_month_label(self._year, self._month))
        done = {
            (day.date, day.kind)
            for day in self.plan.days
            if day.done
        }
        self._grid.set_month(self._year, self._month)
        self._grid.set_data(self.plan.marks(), done)
        usage = self.plan.count(KIND_USAGE)
        deliveries = self.plan.count(KIND_DELIVERY)
        payments = self.plan.count(KIND_PAYMENT)
        self._counts.setText(
            tr("Количество дней использования: {usage} · доставок: {deliveries} · оплат: {payments}").format(
                usage=usage, deliveries=deliveries, payments=payments
            )
        )

    def _on_day_clicked(self, date_str: str) -> None:
        if self._mode == KIND_PAYMENT:
            day = self.plan.day(date_str, KIND_PAYMENT)
            if day is not None and day.done:
                return
            dialog = DeliveryPaymentDialog(
                currency=self._currency.currentText(),
                cost=day.cost if day else "",
                description=day.description if day else "",
                parent=self,
            )
            if not dialog.exec():
                return
            cost, description = dialog.values()
            if day is None:
                day = self.plan.put_day(date_str, KIND_PAYMENT)
            day.cost = cost
            day.description = description
            day.done = False
            self._refresh_calendar()
            return

        day = self.plan.day(date_str, self._mode)
        if day is not None and day.done:
            return
        if day is not None:
            self.plan.remove_day(date_str, self._mode)
        else:
            self.plan.put_day(date_str, self._mode)
        self._refresh_calendar()

    def _on_day_cleared(self, date_str: str) -> None:
        if self.plan.remove_day(date_str):
            self._refresh_calendar()

    # ─── Сохранение ──────────────────────────────────────────────────────────

    def _save(self) -> None:
        title = self._title.text().strip()
        if not title:
            QMessageBox.warning(
                self, tr("План доставки"), tr("Введите название плана.")
            )
            self._title.setFocus()
            return
        if not self.plan.days:
            QMessageBox.warning(
                self, tr("План доставки"),
                tr("Отметьте хотя бы один день доставки, оплаты или использования."),
            )
            return
        self.plan.title = title
        self.plan.description = self._description.toPlainText().strip()
        self.plan.currency = self._currency.currentText()
        self.plan.history = self._history.isChecked()
        self.plan.touch()
        if self._editing:
            self.storage.deliveries.update(self.storage, self.plan)
        else:
            self.storage.deliveries.add(self.storage, self.plan)
        self.result_plan = self.plan
        self.accept()


class DeliveryViewDialog(QDialog):
    """Просмотр плана: три месяца на экране, без редактирования."""

    def __init__(
        self,
        plan: DeliveryPlan,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.plan = plan
        self.theme = theme
        self.setWindowTitle(tr("План доставки — {title}").format(title=plan.title))
        self.resize(620, 820)

        dates = sorted(day.date for day in plan.days if day.date)
        if dates:
            try:
                first = date.fromisoformat(dates[0])
            except (ValueError, TypeError):
                first = date.today()
        else:
            first = date.today()
        self._start_year, self._start_month = first.year, first.month

        self._build_ui()
        self._refresh()

    def _build_ui(self) -> None:
        palette = get_palette(self.theme)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(8)

        title = QLabel(self.plan.title)
        title.setObjectName("DayTitle")
        layout.addWidget(title)
        if self.plan.description:
            description = QLabel(self.plan.description)
            description.setObjectName("DaySubtitle")
            description.setWordWrap(True)
            layout.addWidget(description)

        summary = QLabel(self.plan.summary())
        summary.setObjectName("Muted")
        layout.addWidget(summary)

        legend = QLabel(
            tr('<span style="color:%s">●</span> доставка&nbsp;&nbsp;'
            '<span style="color:%s">○</span> оплата&nbsp;&nbsp;'
            '<span style="color:%s">▮</span> использование')
            % (palette["accent"], palette["warning"], palette["accent"])
        )
        legend.setObjectName("DeliveryLegend")
        legend.setTextFormat(Qt.RichText)
        layout.addWidget(legend)

        nav = QHBoxLayout()
        nav.setSpacing(6)
        prev_btn = QToolButton()
        prev_btn.setObjectName("IconButton")
        prev_btn.setIcon(make_icon("chevron-left", palette["text_muted"], 16))
        prev_btn.setFixedSize(26, 26)
        prev_btn.setCursor(Qt.PointingHandCursor)
        prev_btn.setToolTip(tr("Предыдущие три месяца"))
        prev_btn.clicked.connect(lambda: self._shift(-3))
        nav.addWidget(prev_btn)
        self._range_label = QLabel()
        self._range_label.setObjectName("DeliveryMonth")
        nav.addWidget(self._range_label)
        next_btn = QToolButton()
        next_btn.setObjectName("IconButton")
        next_btn.setIcon(make_icon("chevron-right", palette["text_muted"], 16))
        next_btn.setFixedSize(26, 26)
        next_btn.setCursor(Qt.PointingHandCursor)
        next_btn.setToolTip(tr("Следующие три месяца"))
        next_btn.clicked.connect(lambda: self._shift(3))
        nav.addWidget(next_btn)
        nav.addStretch(1)
        layout.addLayout(nav)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._months_container = QWidget()
        self._months_layout = QVBoxLayout(self._months_container)
        self._months_layout.setContentsMargins(0, 0, 0, 0)
        self._months_layout.setSpacing(10)
        scroll.setWidget(self._months_container)
        layout.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close = QPushButton(tr("Закрыть"))
        close.setObjectName("Primary")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)

    def _shift(self, delta: int) -> None:
        self._start_year, self._start_month = _shift_month(
            self._start_year, self._start_month, delta
        )
        self._refresh()

    def _refresh(self) -> None:
        while self._months_layout.count():
            item = self._months_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        done = {
            (day.date, day.kind) for day in self.plan.days if day.done
        }
        marks = self.plan.marks()
        months = []
        year, month = self._start_year, self._start_month
        for _ in range(3):
            months.append((year, month))
            year, month = _shift_month(year, month, 1)
        self._range_label.setText(
            f"{_month_label(*months[0])} — {_month_label(*months[-1])}"
        )
        for year, month in months:
            card = QFrame()
            card.setObjectName("DeliveryCalendarCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 6, 8, 8)
            card_layout.setSpacing(4)
            caption = QLabel(_month_label(year, month))
            caption.setObjectName("DeliveryMonth")
            card_layout.addWidget(caption)
            grid = DeliveryMonthGrid(
                year, month, self.theme,
                marks=marks, done=done,
                interactive=False, compact=True,
            )
            card_layout.addWidget(grid)
            self._months_layout.addWidget(card)
        self._months_layout.addStretch(1)
