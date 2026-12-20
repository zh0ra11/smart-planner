"""
interval_dialog.py — ввод своего интервала: число + часы/дни.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .recurrence import CustomInterval, parse_custom_recurrence, parse_interval_text
from .theme import enable_dark_titlebar
from .i18n import tr

UNIT_LABELS = [("часов", "hours"), ("дней", "days")]


class CustomRecurrenceDialog(QDialog):
    """Повторение с календарным интервалом: ``1ч3д2м1г``."""

    def __init__(
        self,
        title: Optional[str] = None,
        value: str = "",
        parent=None,
    ):
        super().__init__(parent)
        title = title if title is not None else tr("Своё повторение")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(340)
        self._result: Optional[CustomInterval] = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(9)

        heading = QLabel(title)
        heading.setObjectName("DayTitle")
        layout.addWidget(heading)

        hint = QLabel(
            tr("Введите интервал: ч — часы, д — дни, м — месяцы, г — годы. "
            "Пустые единицы пропускаются. Месяцы и годы календарные: "
            "2м — каждые два месяца, а не 60 дней.")
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._edit = QLineEdit()
        self._edit.setPlaceholderText(tr("Например: 1ч3д2м1г или 2м"))
        self._edit.setText(value or "")
        self._edit.setClearButtonEnabled(True)
        self._edit.textChanged.connect(self._update_preview)
        self._edit.returnPressed.connect(self._try_accept)
        layout.addWidget(self._edit)

        example = QLabel(tr("1ч3д2м1г = 1 час, 3 дня, 2 месяца и 1 год"))
        example.setObjectName("Faint")
        example.setWordWrap(True)
        layout.addWidget(example)

        self._preview = QLabel()
        self._preview.setObjectName("Muted")
        self._preview.setWordWrap(True)
        layout.addWidget(self._preview)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton(tr("Отмена"))
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        ok = QPushButton(tr("Готово"))
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.clicked.connect(self._try_accept)
        footer.addWidget(cancel)
        footer.addWidget(ok)
        layout.addLayout(footer)

        self._update_preview()
        self._edit.setFocus()
        self._edit.selectAll()

    def _update_preview(self) -> None:
        interval = parse_interval_text(self._edit.text())
        if interval is None:
            self._preview.setText(
                tr("Пока не распознано. Пример: 1ч 3д 2м 1г.")
            )
            return
        self._preview.setText(tr("Будет: ") + interval.describe())

    def _try_accept(self) -> None:
        interval = parse_interval_text(self._edit.text())
        if interval is None:
            self._preview.setText(
                tr("Укажите число и единицу: ч, д, м или г. "
                "Например: 1ч3д2м1г.")
            )
            return
        self._result = interval
        super().accept()

    def interval(self) -> Optional[CustomInterval]:
        return self._result

    @classmethod
    def get_interval(
        cls,
        parent,
        title: Optional[str] = None,
        recurrence: str = "",
    ) -> Optional[CustomInterval]:
        initial = ""
        current = parse_custom_recurrence(recurrence)
        if current is not None:
            initial = recurrence.replace("every_calendar:", "")
        dialog = cls(title if title is not None else tr("Своё повторение"), initial, parent)
        if dialog.exec() == QDialog.Accepted:
            return dialog.interval()
        return None

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        enable_dark_titlebar(self)


class IntervalDialog(QDialog):
    """Небольшой диалог «сколько часов/дней»."""

    def __init__(
        self,
        title: Optional[str] = None,
        value_label: Optional[str] = None,
        value: int = 1,
        unit: str = "hours",
        parent=None,
    ):
        super().__init__(parent)
        title = title if title is not None else tr("Своё значение")
        value_label = value_label if value_label is not None else tr("Интервал")
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(300)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        heading = QLabel(title)
        heading.setObjectName("DayTitle")
        layout.addWidget(heading)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(QLabel(value_label))
        self._spin = QSpinBox()
        self._spin.setRange(1, 9999)
        self._spin.setValue(max(1, int(value)))
        row.addWidget(self._spin, 1)
        self._unit = QComboBox()
        for label, key in UNIT_LABELS:
            self._unit.addItem(tr(label), key)
        index = self._unit.findData(unit)
        if index >= 0:
            self._unit.setCurrentIndex(index)
        row.addWidget(self._unit)
        layout.addLayout(row)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton(tr("Отмена"))
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        ok = QPushButton(tr("Готово"))
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        footer.addWidget(cancel)
        footer.addWidget(ok)
        layout.addLayout(footer)

        self._spin.setFocus()
        self._spin.selectAll()

    def values(self) -> tuple[int, str]:
        return int(self._spin.value()), str(self._unit.currentData())

    @classmethod
    def get_interval(
        cls,
        parent,
        title: Optional[str] = None,
        value_label: Optional[str] = None,
        value: int = 1,
        unit: str = "hours",
    ) -> Optional[tuple[int, str]]:
        dialog = cls(
            title if title is not None else tr("Своё значение"),
            value_label if value_label is not None else tr("Интервал"),
            value, unit, parent,
        )
        if dialog.exec() == QDialog.Accepted:
            return dialog.values()
        return None

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        enable_dark_titlebar(self)
