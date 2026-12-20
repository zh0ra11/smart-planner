"""
event_dialog.py — диалог создания и редактирования события.
"""

from __future__ import annotations

import re
from typing import Optional

from PySide6.QtCore import QDate, QRegularExpression, QTime, Qt
from PySide6.QtGui import (
    QKeySequence,
    QRegularExpressionValidator,
    QShortcut,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QTimeEdit,
    QVBoxLayout,
)

from .config import NOTIFY_OPTIONS, STATUSES, STATUS_TODO
from .icons import make_icon
from .interval_dialog import CustomRecurrenceDialog, IntervalDialog
from .models import Event, normalize_cost
from .parser import describe_recurrence, parse_input
from .templates import TemplateStore
from .theme import enable_dark_titlebar, get_palette
from .i18n import tr


RECURRENCE_OPTIONS = [
    ("Без повторения", None),
    ("Ежедневно", "daily"),
    ("Еженедельно", "weekly"),
    ("Каждые 2 недели", "biweekly"),
    ("Ежемесячно", "monthly"),
    ("Ежегодно", "yearly"),
]

CUSTOM_RECURRENCE = "__custom_recurrence__"
CUSTOM_NOTIFY = -1


def _format_notify_label(minutes: int) -> str:
    """«За 2 дня», «За 3 часа», «За 45 минут» для нестандартного значения."""
    minutes = max(0, int(minutes))
    if minutes == 0:
        return tr("В момент события")
    if minutes % 1440 == 0:
        days = minutes // 1440
        return tr("За {count} {unit}").format(
            count=days, unit=_plural(days, tr('день'), tr('дня'), tr('дней'))
        )
    if minutes % 60 == 0:
        hours = minutes // 60
        return tr("За {count} {unit}").format(
            count=hours, unit=_plural(hours, tr('час'), tr('часа'), tr('часов'))
        )
    return tr("За {count} {unit}").format(
        count=minutes, unit=_plural(minutes, tr('минуту'), tr('минуты'), tr('минут'))
    )


def _plural(value: int, one: str, few: str, many: str) -> str:
    value = abs(int(value))
    if value % 10 == 1 and value % 100 != 11:
        return one
    if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        return few
    return many


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Muted")
    return label


class EventDialog(QDialog):
    """Создание или редактирование события."""

    def __init__(
        self,
        event: Optional[Event] = None,
        default_date: Optional[str] = None,
        parent=None,
        habit_default: bool = False,
        payment_default: bool = False,
        important_default: bool = False,
        default_recurrence: Optional[str] = None,
        templates: Optional[TemplateStore] = None,
    ):
        super().__init__(parent)
        self.setModal(True)
        self.setMinimumWidth(420)
        habit_mode = event is None and habit_default
        payment_mode = event is None and payment_default
        self.setWindowTitle(
            tr("Новая привычка") if habit_mode
            else (tr("Новая оплата") if payment_mode
                  else (tr("Новое событие") if event is None
                        else tr("Редактировать событие")))
        )
        self._event = event
        self._default_date = default_date
        self._habit_mode = habit_mode
        self._payment_mode = payment_mode
        self._important_default = important_default
        self._result_event: Optional[Event] = None
        self._templates = templates or TemplateStore()
        self._last_recur_data = None
        self._last_notify_data = 10

        self._build_ui()
        if event:
            self._populate(event)
        else:
            if habit_default:
                self._habit_check.setChecked(True)
            if payment_default:
                self._payment_check.setChecked(True)
            if important_default:
                self._important_check.setChecked(True)
            recurrence = default_recurrence
            if recurrence:
                index = self._recur_combo.findData(recurrence)
                if index >= 0:
                    self._recur_combo.setCurrentIndex(index)

        sc = QShortcut(QKeySequence("Ctrl+Return"), self)
        sc.activated.connect(self._accept)
        sc2 = QShortcut(QKeySequence("Ctrl+Enter"), self)
        sc2.activated.connect(self._accept)

    # ─── UI ─────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        t = get_palette()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        # Заголовок
        title = QLabel(
            tr("Новая привычка") if self._habit_mode
            else (tr("Новая оплата") if self._payment_mode
                  else (tr("Новое событие") if self._event is None
                        else tr("Редактирование")))
        )
        title.setObjectName("DayTitle")
        subtitle = QLabel(tr("Умный ввод понимает русский текст: «встреча завтра в 14:00»"))
        subtitle.setObjectName("DaySubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        # Умный ввод
        smart_row = QHBoxLayout()
        smart_row.setSpacing(6)
        self._smart_input = QLineEdit()
        self._smart_input.setPlaceholderText(tr("Например: звонок завтра в 9:00"))
        self._smart_input.returnPressed.connect(self._parse_smart)
        btn_parse = QPushButton(tr("Разобрать"))
        btn_parse.setObjectName("Pill")
        btn_parse.setIcon(make_icon("sparkle", t["accent"], 13))
        btn_parse.setCursor(Qt.PointingHandCursor)
        btn_parse.clicked.connect(self._parse_smart)
        smart_row.addWidget(self._smart_input, 1)
        smart_row.addWidget(btn_parse)
        layout.addLayout(smart_row)

        # Шаблон: заполнить поля или сохранить текущие как шаблон
        template_row = QHBoxLayout()
        template_row.setSpacing(6)
        self._template_combo = QComboBox()
        self._reload_templates()
        btn_template = QPushButton(tr("Применить"))
        btn_template.setObjectName("Pill")
        btn_template.setFixedHeight(26)
        btn_template.setCursor(Qt.PointingHandCursor)
        btn_template.clicked.connect(self._apply_template)
        btn_to_template = QPushButton(tr("В шаблон"))
        btn_to_template.setObjectName("Pill")
        btn_to_template.setFixedHeight(26)
        btn_to_template.setCursor(Qt.PointingHandCursor)
        btn_to_template.setToolTip(tr("Сохранить заполненные поля как шаблон"))
        btn_to_template.clicked.connect(self._save_as_template)
        template_row.addWidget(self._template_combo, 1)
        template_row.addWidget(btn_template)
        template_row.addWidget(btn_to_template)
        layout.addLayout(template_row)

        layout.addWidget(self._divider())

        # Форма
        form = QVBoxLayout()
        form.setSpacing(5)

        form.addWidget(_field_label(tr("Название")))
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText(tr("О чём событие?"))
        self._title_edit.textChanged.connect(lambda _text: self._error_lbl.hide())
        form.addWidget(self._title_edit)

        self._error_lbl = QLabel(tr("Введите название события"))
        self._error_lbl.setStyleSheet(f"color: {t['danger']}; font-size: 10px;")
        self._error_lbl.hide()
        form.addWidget(self._error_lbl)

        form.addSpacing(4)
        form.addWidget(_field_label(tr("Описание")))
        self._desc_edit = QTextEdit()
        self._desc_edit.setPlaceholderText(tr("Детали, ссылки, заметки…"))
        self._desc_edit.setFixedHeight(66)
        form.addWidget(self._desc_edit)

        # Дата и время
        dt_grid = QGridLayout()
        dt_grid.setHorizontalSpacing(12)
        dt_grid.setVerticalSpacing(5)

        dt_grid.addWidget(_field_label(tr("Дата")), 0, 0)
        dt_grid.addWidget(_field_label(tr("Время")), 0, 1)

        self._date_edit = QDateEdit()
        self._date_edit.setCalendarPopup(True)
        self._date_edit.setDisplayFormat("dd.MM.yyyy")
        self._date_edit.setDate(QDate.currentDate())
        self._date_check = QCheckBox(tr("Указать дату"))
        self._date_check.setChecked(self._default_date is not None)
        self._date_check.toggled.connect(self._on_date_toggled)
        self._date_edit.setEnabled(self._default_date is not None)
        if self._default_date:
            self._date_edit.setDate(QDate.fromString(self._default_date, "yyyy-MM-dd"))

        self._time_edit = QTimeEdit()
        self._time_edit.setDisplayFormat("HH:mm")
        self._time_edit.setTime(QTime(9, 0))
        self._time_edit.setEnabled(False)
        self._time_check = QCheckBox(tr("Весь день"))
        self._time_check.setChecked(True)
        self._time_check.setEnabled(self._default_date is not None)
        self._time_check.toggled.connect(self._on_time_toggled)

        dt_grid.addWidget(self._date_edit, 1, 0)
        dt_grid.addWidget(self._time_edit, 1, 1)
        dt_grid.addWidget(self._date_check, 2, 0)
        dt_grid.addWidget(self._time_check, 2, 1)
        dt_grid.setColumnStretch(0, 1)
        dt_grid.setColumnStretch(1, 1)
        form.addSpacing(4)
        form.addLayout(dt_grid)

        # Длительность и место
        detail_grid = QGridLayout()
        detail_grid.setHorizontalSpacing(12)
        detail_grid.setVerticalSpacing(5)
        detail_grid.addWidget(_field_label(tr("Длительность")), 0, 0)
        detail_grid.addWidget(_field_label(tr("Место")), 0, 1)

        self._duration_spin = QSpinBox()
        self._duration_spin.setRange(0, 24 * 60)
        self._duration_spin.setSuffix(tr(" мин"))
        self._duration_spin.setSpecialValueText(tr("Не указана"))
        self._duration_spin.setToolTip(
            tr("Сколько длится событие. Учитывается в конфликтах и таймере.")
        )
        self._location_edit = QLineEdit()
        self._location_edit.setPlaceholderText(tr("@место или адрес"))
        detail_grid.addWidget(self._duration_spin, 1, 0)
        detail_grid.addWidget(self._location_edit, 1, 1)
        detail_grid.setColumnStretch(0, 1)
        detail_grid.setColumnStretch(1, 1)
        form.addSpacing(4)
        form.addLayout(detail_grid)

        form.addWidget(_field_label(tr("Теги")))
        self._tags_edit = QLineEdit()
        self._tags_edit.setPlaceholderText(tr("проект, работа — или #проект #работа"))
        self._tags_edit.setToolTip(
            tr("Несколько тегов через запятую — событие или оплата "
               "появится в каждой группе.")
        )
        form.addWidget(self._tags_edit)

        # Повторение и статус
        rs_grid = QGridLayout()
        rs_grid.setHorizontalSpacing(12)
        rs_grid.setVerticalSpacing(5)
        rs_grid.addWidget(_field_label(tr("Повторение")), 0, 0)
        rs_grid.addWidget(_field_label(tr("Статус")), 0, 1)

        self._recur_combo = QComboBox()
        for label, value in RECURRENCE_OPTIONS:
            self._recur_combo.addItem(tr(label), value)
        self._recur_combo.addItem(tr("Своё значение…"), CUSTOM_RECURRENCE)
        self._recur_combo.activated.connect(self._on_recurrence_activated)

        self._status_combo = QComboBox()
        for status in STATUSES:
            self._status_combo.addItem(tr(status), status)

        rs_grid.addWidget(self._recur_combo, 1, 0)
        rs_grid.addWidget(self._status_combo, 1, 1)
        rs_grid.setColumnStretch(0, 1)
        rs_grid.setColumnStretch(1, 1)
        form.addSpacing(4)
        form.addLayout(rs_grid)

        # Напоминание
        form.addSpacing(4)
        form.addWidget(_field_label(tr("Напоминание")))
        notify_row = QHBoxLayout()
        notify_row.setSpacing(8)
        self._notify_check = QCheckBox(tr("Напомнить"))
        self._notify_check.setChecked(True)
        self._notify_check.toggled.connect(self._on_notify_toggled)
        self._notify_combo = QComboBox()
        for label, minutes in NOTIFY_OPTIONS:
            self._notify_combo.addItem(tr(label), minutes)
        self._notify_combo.addItem(tr("Своё значение…"), CUSTOM_NOTIFY)
        self._notify_combo.setCurrentIndex(1)
        self._notify_combo.activated.connect(self._on_notify_activated)
        notify_row.addWidget(self._notify_check)
        notify_row.addWidget(self._notify_combo, 1)
        form.addLayout(notify_row)

        self._habit_check = QCheckBox(tr("Привычка: отмечать выполнение по дням"))
        self._habit_check.setToolTip(
            tr("Привычка — это событие с отметками по дням. Без даты и повторения "
            "она видна только в «Привычках»; с датой или повторением — ещё и "
            "в «Планах».")
        )
        self._habit_check.toggled.connect(self._on_habit_toggled)
        form.addWidget(self._habit_check)
        self._habit_hint = QLabel()
        self._habit_hint.setObjectName("Faint")
        self._habit_hint.setWordWrap(True)
        form.addWidget(self._habit_hint)
        self._update_habit_hint()

        # Оплата: галочка и стоимость справа от неё
        payment_row = QHBoxLayout()
        payment_row.setSpacing(8)
        self._payment_check = QCheckBox(tr("Оплата"))
        self._payment_check.setToolTip(
            tr("Оплата — событие с отметкой «оплачено» и стоимостью. "
            "Без даты видна только в «Оплатах»; с датой — ещё в календаре "
            "и «Планах».")
        )
        self._payment_check.toggled.connect(self._on_payment_toggled)
        payment_row.addWidget(self._payment_check)

        self._cost_edit = QLineEdit()
        self._cost_edit.setPlaceholderText(tr("Стоимость"))
        self._cost_edit.setMaximumWidth(110)
        self._cost_edit.setValidator(
            QRegularExpressionValidator(
                QRegularExpression(r"[0-9]*[.,]?[0-9]{0,2}"), self
            )
        )
        payment_row.addWidget(self._cost_edit)

        self._currency_combo = QComboBox()
        self._currency_combo.setObjectName("CurrencyCombo")
        self._currency_combo.addItems(["USD", "EUR", "BYN", "RUB"])
        self._currency_combo.setCurrentText("BYN")
        self._currency_combo.setFixedWidth(84)
        payment_row.addWidget(self._currency_combo)

        self._history_check = QCheckBox(tr("История"))
        self._history_check.setToolTip(
            tr("Сохранять завершённые оплаты в архиве. Для разовой оплаты "
            "событие после отметки уйдёт в «Архив»; без галочки — удалится.")
        )
        payment_row.addWidget(self._history_check)
        payment_row.addStretch(1)
        form.addLayout(payment_row)
        self._set_cost_visible(False)

        self._important_check = QCheckBox(tr("Важное"))
        self._important_check.setToolTip(
            tr("Особая дата: день рождения, юбилей или годовщина. "
            "Событие появится в разделе «Важное» по месяцу своей даты.")
        )
        form.addWidget(self._important_check)

        layout.addLayout(form)
        layout.addStretch(1)
        layout.addWidget(self._divider())

        # Кнопки
        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addStretch(1)
        btn_cancel = QPushButton(tr("Отмена"))
        btn_cancel.setObjectName("Ghost")
        btn_cancel.setFixedHeight(34)
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton(tr("Сохранить"))
        btn_save.setObjectName("Primary")
        btn_save.setFixedHeight(34)
        btn_save.setDefault(True)
        btn_save.clicked.connect(self._accept)
        footer.addWidget(btn_cancel)
        footer.addWidget(btn_save)
        layout.addLayout(footer)

    @staticmethod
    def _divider() -> QFrame:
        t = get_palette()
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background-color: {t['border']}; border: none;")
        return line

    # ─── Логика контролов ───────────────────────────────────────────────────

    def _on_date_toggled(self, checked: bool) -> None:
        self._date_edit.setEnabled(checked)
        self._time_check.setEnabled(checked)
        if not checked:
            self._time_check.setChecked(True)
            self._time_edit.setEnabled(False)
        self._duration_spin.setEnabled(
            checked and not self._time_check.isChecked()
        )
        self._update_habit_hint()

    def _on_time_toggled(self, checked: bool) -> None:
        # checked == «Весь день» → время выключено
        self._time_edit.setEnabled(not checked and self._date_edit.isEnabled())
        self._duration_spin.setEnabled(
            not checked and self._date_edit.isEnabled()
        )

    def _on_notify_toggled(self, checked: bool) -> None:
        self._notify_combo.setEnabled(checked)

    def _on_habit_toggled(self, checked: bool) -> None:
        if checked and hasattr(self, "_payment_check"):
            if self._payment_check.isChecked():
                self._payment_check.setChecked(False)
        self._update_habit_hint()

    def _on_payment_toggled(self, checked: bool) -> None:
        self._set_cost_visible(checked)
        if checked and self._habit_check.isChecked():
            self._habit_check.setChecked(False)

    def _set_cost_visible(self, visible: bool) -> None:
        if hasattr(self, "_cost_edit"):
            self._cost_edit.setVisible(visible)
            self._currency_combo.setVisible(visible)
            self._history_check.setVisible(visible)

    def _update_habit_hint(self) -> None:
        if not hasattr(self, "_habit_hint"):
            return
        if not self._habit_check.isChecked():
            self._habit_hint.hide()
            return
        has_date = self._date_check.isChecked()
        has_recurrence = bool(self._recur_combo.currentData())
        if has_date or has_recurrence:
            self._habit_hint.setText(
                tr("Будет в «Привычках» и в «Планах»; отметка «готово» общая.")
            )
        else:
            self._habit_hint.setText(
                tr("Будет только в «Привычках» — без даты и повторения.")
            )
        self._habit_hint.show()

    def _on_recurrence_activated(self, index: int) -> None:
        if self._recur_combo.itemData(index) != CUSTOM_RECURRENCE:
            self._last_recur_data = self._recur_combo.itemData(index)
            self._update_habit_hint()
            return
        previous = self._last_recur_data
        picked = CustomRecurrenceDialog.get_interval(
            self,
            title=tr("Своё повторение"),
            recurrence=previous or "",
        )
        if not picked:
            self._select_combo_data(self._recur_combo, previous)
            return
        recurrence = picked.to_recurrence()
        self._select_combo_data(
            self._recur_combo, recurrence, describe_recurrence(recurrence)
        )
        self._last_recur_data = recurrence
        self._update_habit_hint()

    def _on_notify_activated(self, index: int) -> None:
        if self._notify_combo.itemData(index) != CUSTOM_NOTIFY:
            self._last_notify_data = self._notify_combo.itemData(index)
            return
        previous = self._last_notify_data
        picked = IntervalDialog.get_interval(
            self,
            title=tr("Своё напоминание"),
            value_label=tr("Напомнить за"),
            value=1,
            unit="hours",
        )
        if not picked:
            self._select_combo_data(self._notify_combo, previous)
            return
        value, unit = picked
        minutes = value * (60 if unit == "hours" else 1440)
        self._select_combo_data(
            self._notify_combo, minutes, _format_notify_label(minutes)
        )
        self._last_notify_data = minutes

    @staticmethod
    def _select_combo_data(combo: QComboBox, data, label: str = "") -> None:
        if data is None:
            combo.setCurrentIndex(0)
            return
        index = combo.findData(data)
        if index < 0:
            index = max(0, combo.count() - 1)
            combo.insertItem(index, label or str(data), data)
        combo.setCurrentIndex(index)

    # ─── Шаблоны ────────────────────────────────────────────────────────────

    def _reload_templates(self) -> None:
        self._template_combo.clear()
        self._template_combo.addItem(tr("Выбрать шаблон…"), None)
        try:
            templates = self._templates.all()
        except Exception:
            templates = []
        for template in templates:
            if len(template.steps) == 1:
                self._template_combo.addItem(template.name, template.id)

    def _apply_template(self) -> None:
        template_id = self._template_combo.currentData()
        if not template_id:
            return
        template = self._templates.get(template_id)
        if not template or not template.first_step:
            return
        step = template.first_step
        self._title_edit.setText(step.title)
        self._desc_edit.setPlainText(step.description)
        self._duration_spin.setValue(max(0, step.duration_minutes))
        self._location_edit.setText(step.location)
        self._tags_edit.setText(", ".join(step.tags))
        if step.time:
            self._date_check.setChecked(True)
            self._time_check.setChecked(False)
            qt = QTime.fromString(step.time, "HH:mm")
            if qt.isValid():
                self._time_edit.setTime(qt)
        else:
            self._time_check.setChecked(True)
        self._select_combo_data(
            self._recur_combo,
            step.recurrence,
            describe_recurrence(step.recurrence),
        )
        self._last_recur_data = step.recurrence
        notify_index = self._notify_combo.findData(
            step.notify_before_minutes
        )
        if notify_index >= 0:
            self._notify_combo.setCurrentIndex(notify_index)
            self._last_notify_data = step.notify_before_minutes

    def _save_as_template(self) -> None:
        event = self._collect_event()
        if not event.title:
            self._error_lbl.show()
            self._title_edit.setFocus()
            return
        name, ok = QInputDialog.getText(
            self, tr("Новый шаблон"), tr("Название шаблона:"),
            text=event.title,
        )
        if not ok or not name.strip():
            return
        try:
            template = self._templates.save_event(name, event)
        except OSError as error:
            QMessageBox.warning(
                self, tr("Шаблон"),
                tr("Не удалось сохранить: {error}").format(error=error),
            )
            return
        self._reload_templates()
        index = self._template_combo.findData(template.id)
        if index >= 0:
            self._template_combo.setCurrentIndex(index)
        QMessageBox.information(
            self, tr("Шаблон"),
            tr("Шаблон «{name}» сохранён.").format(name=template.name),
        )

    # ─── Заполнение ─────────────────────────────────────────────────────────

    def _parse_smart(self) -> None:
        text = self._smart_input.text().strip()
        if not text:
            return
        res = parse_input(text)
        if res.title:
            self._title_edit.setText(res.title)
        if res.date:
            self._date_check.setChecked(True)
            qd = QDate.fromString(res.date, "yyyy-MM-dd")
            if qd.isValid():
                self._date_edit.setDate(qd)
        if res.time:
            self._date_check.setChecked(True)
            self._time_check.setChecked(False)
            self._time_edit.setEnabled(True)
            qt = QTime.fromString(res.time, "HH:mm")
            if qt.isValid():
                self._time_edit.setTime(qt)
        if res.duration_minutes:
            self._duration_spin.setValue(res.duration_minutes)
        if res.location:
            self._location_edit.setText(res.location)
        if res.tags:
            self._tags_edit.setText(", ".join(res.tags))
        if res.recurrence:
            self._select_combo_data(
                self._recur_combo,
                res.recurrence,
                describe_recurrence(res.recurrence),
            )
            self._last_recur_data = res.recurrence
            self._update_habit_hint()

    def _populate(self, event: Event) -> None:
        self._title_edit.setText(event.title)
        self._title_edit.setCursorPosition(0)
        self._desc_edit.setPlainText(event.description)

        if event.date:
            self._date_check.setChecked(True)
            qd = QDate.fromString(event.date, "yyyy-MM-dd")
            if qd.isValid():
                self._date_edit.setDate(qd)
        else:
            self._date_check.setChecked(False)

        if event.time:
            self._time_check.setChecked(False)
            qt = QTime.fromString(event.time, "HH:mm")
            if qt.isValid():
                self._time_edit.setTime(qt)
            self._time_edit.setEnabled(True)
        else:
            self._time_check.setChecked(True)

        self._select_combo_data(
            self._recur_combo,
            event.recurrence,
            describe_recurrence(event.recurrence),
        )
        self._last_recur_data = event.recurrence

        idx = self._status_combo.findData(event.status)
        if idx >= 0:
            self._status_combo.setCurrentIndex(idx)

        self._notify_check.setChecked(event.notify)
        notify_min = getattr(event, "notify_before_minutes", 10)
        self._select_combo_data(
            self._notify_combo,
            notify_min,
            _format_notify_label(notify_min),
        )
        self._last_notify_data = notify_min
        self._notify_combo.setEnabled(event.notify)

        self._duration_spin.setValue(max(0, event.duration_minutes))
        self._location_edit.setText(event.location)
        self._tags_edit.setText(", ".join(event.tags))
        self._habit_check.setChecked(event.habit)
        self._payment_check.setChecked(event.payment)
        self._important_check.setChecked(event.important)
        self._cost_edit.setText(event.cost)
        idx = self._currency_combo.findText(event.currency or "BYN")
        self._currency_combo.setCurrentIndex(idx if idx >= 0 else 2)
        self._history_check.setChecked(event.payment_history)
        self._set_cost_visible(event.payment)
        self._update_habit_hint()

    # ─── Сохранение ─────────────────────────────────────────────────────────

    @staticmethod
    def _parse_tags(text: str) -> list:
        raw_text = (text or "").strip()
        if not raw_text:
            return []
        if re.search(r"[,;]", raw_text):
            chunks = re.split(r"[,;]+", raw_text)
        else:
            chunks = re.split(r"\s+", raw_text)
        tags = []
        seen = set()
        for raw in chunks:
            tag = " ".join(raw.strip().lstrip("#").split())
            if not tag:
                continue
            key = tag.casefold()
            if key in seen:
                continue
            seen.add(key)
            tags.append(tag)
        return tags

    def _collect_event(self) -> Event:
        # Копия, чтобы «В шаблон» и отмена не меняли живое событие.
        ev = (
            Event.from_dict(self._event.to_dict())
            if self._event is not None else Event(title="")
        )
        ev.title = self._title_edit.text().strip()
        ev.description = self._desc_edit.toPlainText().strip()
        ev.status = self._status_combo.currentData() or STATUS_TODO
        ev.notify = self._notify_check.isChecked()
        notify_value = self._notify_combo.currentData()
        if notify_value == CUSTOM_NOTIFY:
            notify_value = self._last_notify_data
        ev.notify_before_minutes = int(notify_value or 0)
        ev.duration_minutes = int(self._duration_spin.value())
        ev.location = self._location_edit.text().strip()
        ev.tags = self._parse_tags(self._tags_edit.text())
        ev.habit = self._habit_check.isChecked()
        ev.payment = self._payment_check.isChecked()
        ev.payment_history = (
            ev.payment and self._history_check.isChecked()
        )
        ev.important = self._important_check.isChecked()
        if ev.payment:
            ev.cost = normalize_cost(self._cost_edit.text())
            ev.currency = self._currency_combo.currentText()
        else:
            ev.cost = ""

        if self._date_check.isChecked() and self._date_edit.date().isValid():
            ev.date = self._date_edit.date().toString("yyyy-MM-dd")
        else:
            ev.date = None

        if ev.date and not self._time_check.isChecked():
            ev.time = self._time_edit.time().toString("HH:mm")
        else:
            ev.time = None

        recurrence = self._recur_combo.currentData()
        if recurrence == CUSTOM_RECURRENCE:
            recurrence = self._last_recur_data
        ev.recurrence = recurrence
        return ev

    def _accept(self) -> None:
        event = self._collect_event()
        if not event.title:
            self._error_lbl.show()
            self._title_edit.setFocus()
            return
        self._error_lbl.hide()
        self._result_event = event
        self.accept()

    @property
    def result_event(self) -> Optional[Event]:
        return self._result_event

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        enable_dark_titlebar(self)
