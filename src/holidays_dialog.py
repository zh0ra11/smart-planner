"""holidays_dialog.py — holiday manager: countries, dates and web calendars."""

from __future__ import annotations

from datetime import date
from typing import Optional

from PySide6.QtCore import QDate, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .holiday_store import (
    BUILTIN_COUNTRIES,
    WORLD_COUNTRIES,
    Holiday,
    HolidayStore,
)
from .i18n import tr
from .theme import enable_dark_titlebar


def _source_display(store: HolidayStore, holiday: Holiday) -> str:
    if holiday.source == "custom":
        return tr("Свой праздник")
    return store.source_label(holiday)


class HolidayEditDialog(QDialog):
    """Separate window for adding/editing one holiday occurrence."""

    def __init__(
        self,
        holiday: Optional[Holiday] = None,
        parent: Optional[QWidget] = None,
        initial_date: str = "",
    ):
        super().__init__(parent)
        self._holiday = holiday
        self._date = ""
        self._name = ""
        self.setModal(True)
        self.setMinimumWidth(380)
        self.setWindowTitle(
            tr("Редактировать праздник") if holiday is not None else tr("Новый праздник")
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)
        self._date_edit = QDateEdit()
        self._date_edit.setCalendarPopup(True)
        self._date_edit.setDisplayFormat("yyyy-MM-dd")
        raw = holiday.date if holiday is not None else (initial_date or date.today().isoformat())
        try:
            d = date.fromisoformat(raw)
            self._date_edit.setDate(QDate(d.year, d.month, d.day))
        except (ValueError, TypeError):
            d = date.today()
            self._date_edit.setDate(QDate(d.year, d.month, d.day))
        form.addRow(tr("Дата"), self._date_edit)

        self._name_edit = QLineEdit()
        if holiday is not None:
            self._name_edit.setText(holiday.display_name())
        self._name_edit.setPlaceholderText(tr("Например: День города"))
        form.addRow(tr("Название"), self._name_edit)
        layout.addLayout(form)

        buttons = QDialogButtonBox()
        cancel = buttons.addButton(tr("Отмена"), QDialogButtonBox.RejectRole)
        ok = buttons.addButton(tr("Сохранить"), QDialogButtonBox.AcceptRole)
        ok.setDefault(True)
        cancel.clicked.connect(self.reject)
        ok.clicked.connect(self._accept)
        layout.addWidget(buttons)

    def _accept(self) -> None:
        qdate = self._date_edit.date()
        self._date = qdate.toString("yyyy-MM-dd")
        name = " ".join(self._name_edit.text().split()).strip()
        if not name:
            QMessageBox.warning(self, tr("Праздник"), tr("Введите название праздника."))
            self._name_edit.setFocus()
            return
        self._name = name
        self.accept()

    def values(self) -> tuple[str, str]:
        return self._date, self._name


class HolidaysDialog(QDialog):
    """Manage country packs, individual holiday dates and custom calendars."""

    def __init__(
        self,
        store: HolidayStore,
        theme: str = "dark",
        parent: Optional[QWidget] = None,
        on_changed=None,
    ):
        super().__init__(parent)
        self.store = store
        self.theme = theme
        self._on_changed = on_changed
        self._loading = False
        self.setModal(True)
        self.resize(860, 640)
        self.setMinimumSize(700, 520)
        self.setWindowTitle(tr("Праздники: страны, свои даты и веб-календари"))
        self._build_ui()
        self.refresh_all()

    # ── UI construction ────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        title = QLabel(tr("Управление праздниками"))
        title.setObjectName("DayTitle")
        layout.addWidget(title)

        hint = QLabel(
            tr("Включите праздники нужных стран, добавьте свои даты или подключите веб-календарь ICS/JSON. "
               "Праздники отмечаются в календаре и показываются в панели дня.")
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_countries_tab(), tr("Страны"))
        self._tabs.addTab(self._build_holidays_tab(), tr("Праздники"))
        self._tabs.addTab(self._build_calendars_tab(), tr("Веб-календари"))
        layout.addWidget(self._tabs, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self._summary = QLabel()
        self._summary.setObjectName("Muted")
        footer.addWidget(self._summary, 1)
        self._update_all_btn = QPushButton(tr("Обновить всё"))
        self._update_all_btn.setObjectName("Pill")
        self._update_all_btn.clicked.connect(self.update_all)
        footer.addWidget(self._update_all_btn)
        close_btn = QPushButton(tr("Закрыть"))
        close_btn.setObjectName("Primary")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        layout.addLayout(footer)

        self._status = QLabel()
        self._status.setObjectName("Muted")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

    def _build_countries_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(QLabel(tr("Страна:")))
        self._country_combo = QComboBox()
        self._country_combo.setEditable(True)
        self._country_combo.setInsertPolicy(QComboBox.NoInsert)
        self._country_combo.setMinimumWidth(260)
        # Put the offline packs and common countries first, then the rest A-Z.
        codes = sorted(
            WORLD_COUNTRIES,
            key=lambda code: (
                0 if code in BUILTIN_COUNTRIES else 1,
                WORLD_COUNTRIES.get(code, code).casefold(),
            ),
        )
        for code in codes:
            self._country_combo.addItem(f"{WORLD_COUNTRIES[code]} ({code})", code)
        self._country_combo.setCurrentIndex(-1)
        if self._country_combo.lineEdit() is not None:
            self._country_combo.lineEdit().setPlaceholderText(
                tr("Например: Germany (DE) или код DE")
            )
        row.addWidget(self._country_combo, 1)
        add_btn = QPushButton(tr("Добавить страну"))
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self._add_country_clicked)
        row.addWidget(add_btn)
        layout.addLayout(row)

        self._countries_table = self._make_table(
            [tr("Страна"), tr("Включена"), tr("Праздников"), tr("Обновлено")]
        )
        self._countries_table.itemChanged.connect(self._country_item_changed)
        self._countries_table.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self._countries_table, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self._update_country_btn = QPushButton(tr("Обновить выбранную"))
        self._update_country_btn.clicked.connect(self._update_selected_country)
        buttons.addWidget(self._update_country_btn)
        self._remove_country_btn = QPushButton(tr("Удалить страну"))
        self._remove_country_btn.setObjectName("Ghost")
        self._remove_country_btn.clicked.connect(self._remove_selected_country)
        buttons.addWidget(self._remove_country_btn)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return page

    def _build_holidays_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        filters = QHBoxLayout()
        filters.setSpacing(6)
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText(tr("Поиск по праздникам…"))
        self._search_edit.textChanged.connect(self._refresh_holidays)
        filters.addWidget(self._search_edit, 1)
        self._source_filter = QComboBox()
        self._source_filter.currentIndexChanged.connect(self._refresh_holidays)
        filters.addWidget(self._source_filter)
        self._state_filter = QComboBox()
        self._state_filter.addItem(tr("Все"), "all")
        self._state_filter.addItem(tr("Включённые"), "on")
        self._state_filter.addItem(tr("Выключенные"), "off")
        self._state_filter.currentIndexChanged.connect(self._refresh_holidays)
        filters.addWidget(self._state_filter)
        layout.addLayout(filters)

        self._holidays_table = self._make_table(
            [tr("Включён"), tr("Дата"), tr("Название праздника"), tr("Источник")]
        )
        self._holidays_table.itemChanged.connect(self._holiday_item_changed)
        self._holidays_table.itemSelectionChanged.connect(self._update_buttons)
        self._holidays_table.itemDoubleClicked.connect(
            lambda _item: self._edit_selected_holiday()
        )
        layout.addWidget(self._holidays_table, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        add_btn = QPushButton(tr("Добавить праздник"))
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self._add_holiday)
        buttons.addWidget(add_btn)
        self._edit_holiday_btn = QPushButton(tr("Изменить праздник"))
        self._edit_holiday_btn.clicked.connect(self._edit_selected_holiday)
        buttons.addWidget(self._edit_holiday_btn)
        self._delete_holiday_btn = QPushButton(tr("Удалить праздник"))
        self._delete_holiday_btn.setObjectName("Ghost")
        self._delete_holiday_btn.clicked.connect(self._delete_selected_holiday)
        buttons.addWidget(self._delete_holiday_btn)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return page

    def _build_calendars_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        form = QFormLayout()
        form.setSpacing(6)
        self._calendar_name_edit = QLineEdit()
        self._calendar_name_edit.setPlaceholderText(tr("Название (необязательно)"))
        form.addRow(tr("Название календаря"), self._calendar_name_edit)
        url_row = QHBoxLayout()
        url_row.setSpacing(6)
        self._calendar_url_edit = QLineEdit()
        self._calendar_url_edit.setPlaceholderText(
            tr("Например: https://example.com/holidays.ics")
        )
        self._calendar_url_edit.returnPressed.connect(self._add_calendar_clicked)
        url_row.addWidget(self._calendar_url_edit, 1)
        add_btn = QPushButton(tr("Добавить календарь"))
        add_btn.setObjectName("Primary")
        add_btn.clicked.connect(self._add_calendar_clicked)
        url_row.addWidget(add_btn)
        form.addRow(tr("Адрес календаря (ICS или JSON)"), url_row)
        layout.addLayout(form)

        support = QLabel(tr("Поддерживаются ICS (iCalendar) и JSON. Файл загружается по ссылке."))
        support.setObjectName("Muted")
        layout.addWidget(support)

        self._calendars_table = self._make_table(
            [tr("Название календаря"), tr("Включён"), tr("Адрес"), tr("Праздников"), tr("Обновлено")]
        )
        self._calendars_table.itemChanged.connect(self._calendar_item_changed)
        self._calendars_table.itemSelectionChanged.connect(self._update_buttons)
        layout.addWidget(self._calendars_table, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self._update_calendar_btn = QPushButton(tr("Обновить"))
        self._update_calendar_btn.clicked.connect(self._update_selected_calendar)
        buttons.addWidget(self._update_calendar_btn)
        self._open_calendar_btn = QPushButton(tr("Открыть URL"))
        self._open_calendar_btn.clicked.connect(self._open_selected_calendar_url)
        buttons.addWidget(self._open_calendar_btn)
        self._remove_calendar_btn = QPushButton(tr("Удалить календарь"))
        self._remove_calendar_btn.setObjectName("Ghost")
        self._remove_calendar_btn.clicked.connect(self._remove_selected_calendar)
        buttons.addWidget(self._remove_calendar_btn)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return page

    @staticmethod
    def _make_table(headers: list[str]) -> QTableWidget:
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setSelectionMode(QAbstractItemView.SingleSelection)
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setStretchLastSection(True)
        return table

    # ── refresh ────────────────────────────────────────────────────────────

    def refresh_all(self) -> None:
        self._refresh_countries()
        self._refresh_source_filter()
        self._refresh_holidays()
        self._refresh_calendars()
        self._refresh_summary()
        self._update_buttons()

    def _refresh_summary(self) -> None:
        countries = self.store.countries()
        enabled = sum(1 for meta in countries.values() if meta.get("enabled"))
        urls = self.store.url_sources()
        custom = sum(
            1 for h in self.store.all_holidays(include_inactive=True)
            if h.source == "custom"
        )
        self._summary.setText(
            tr("Стран: {countries} (включено {enabled}) · веб-календарей: {urls} · своих: {custom} · активных праздников: {active}").format(
                countries=len(countries),
                enabled=enabled,
                urls=len(urls),
                custom=custom,
                active=self.store.active_count(),
            )
        )

    def _refresh_countries(self) -> None:
        selected = self._selected_country_code()
        self._loading = True
        try:
            countries = self.store.countries()
            codes = sorted(
                countries,
                key=lambda code: (
                    0 if code in BUILTIN_COUNTRIES else 1,
                    (countries[code].get("name") or code).casefold(),
                ),
            )
            table = self._countries_table
            table.setRowCount(len(codes))
            for row, code in enumerate(codes):
                meta = countries[code]
                name_item = QTableWidgetItem(
                    f"{meta.get('name') or WORLD_COUNTRIES.get(code, code)} ({code})"
                )
                name_item.setData(Qt.UserRole, code)
                table.setItem(row, 0, name_item)
                enabled_item = QTableWidgetItem()
                enabled_item.setFlags(
                    Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
                )
                enabled_item.setCheckState(
                    Qt.Checked if meta.get("enabled") else Qt.Unchecked
                )
                table.setItem(row, 1, enabled_item)
                active = self.store.count_source(code, active_only=True)
                total = self.store.count_source(code)
                count_item = QTableWidgetItem(f"{active} / {total}")
                count_item.setData(Qt.UserRole, total)
                table.setItem(row, 2, count_item)
                updated = meta.get("updated") or "—"
                if meta.get("last_error"):
                    updated += f" · {tr('Ошибка')}: {meta['last_error']}"
                table.setItem(row, 3, QTableWidgetItem(updated))
            table.resizeColumnsToContents()
            if selected:
                self._select_row_by_data(table, selected)
        finally:
            self._loading = False

    def _refresh_source_filter(self) -> None:
        current = self._source_filter.currentData()
        self._loading = True
        try:
            self._source_filter.clear()
            self._source_filter.addItem(tr("Все источники"), "")
            for code, meta in sorted(
                self.store.countries().items(),
                key=lambda item: (item[1].get("name") or item[0]).casefold(),
            ):
                self._source_filter.addItem(
                    f"{meta.get('name') or WORLD_COUNTRIES.get(code, code)} ({code})",
                    code,
                )
            self._source_filter.addItem(tr("Свой праздник"), "custom")
            for source in self.store.url_sources():
                self._source_filter.addItem(
                    source.get("name") or source.get("url") or source["id"],
                    source["id"],
                )
            idx = self._source_filter.findData(current)
            self._source_filter.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self._loading = False

    def _refresh_holidays(self) -> None:
        if self._loading:
            return
        query = self._search_edit.text().strip().casefold()
        source_id = self._source_filter.currentData() or ""
        state = self._state_filter.currentData() or "all"
        selected = self._selected_holiday_id()
        self._loading = True
        try:
            rows: list[Holiday] = []
            for holiday in self.store.all_holidays(include_inactive=True):
                if source_id and holiday.source_id != source_id:
                    continue
                active = holiday.enabled and self.store._source_enabled(holiday)
                if state == "on" and not active:
                    continue
                if state == "off" and active:
                    continue
                if query and query not in holiday.display_name().casefold():
                    continue
                rows.append(holiday)
            # Enabled and nearest dates first for a useful overview.
            rows.sort(key=lambda h: (not self.store._is_active(h), h.date, h.display_name().casefold()))
            table = self._holidays_table
            table.setRowCount(len(rows))
            for row, holiday in enumerate(rows):
                enabled_item = QTableWidgetItem()
                enabled_item.setFlags(
                    Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
                )
                enabled_item.setCheckState(
                    Qt.Checked if holiday.enabled else Qt.Unchecked
                )
                enabled_item.setData(Qt.UserRole, holiday.id)
                table.setItem(row, 0, enabled_item)
                date_item = QTableWidgetItem(holiday.date)
                date_item.setData(Qt.UserRole, holiday.id)
                table.setItem(row, 1, date_item)
                table.setItem(row, 2, QTableWidgetItem(holiday.display_name()))
                source_item = QTableWidgetItem(_source_display(self.store, holiday))
                source_item.setData(Qt.UserRole, holiday.id)
                table.setItem(row, 3, source_item)
            table.resizeColumnsToContents()
            table.horizontalHeader().setStretchLastSection(True)
            if selected:
                self._select_row_by_data(table, selected)
        finally:
            self._loading = False
        self._update_buttons()

    def _refresh_calendars(self) -> None:
        sources = self.store.url_sources()
        selected = self._selected_calendar_id()
        self._loading = True
        try:
            table = self._calendars_table
            table.setRowCount(len(sources))
            for row, source in enumerate(sources):
                name_item = QTableWidgetItem(source.get("name") or source["url"])
                name_item.setData(Qt.UserRole, source["id"])
                table.setItem(row, 0, name_item)
                enabled_item = QTableWidgetItem()
                enabled_item.setFlags(
                    Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable
                )
                enabled_item.setCheckState(
                    Qt.Checked if source.get("enabled", True) else Qt.Unchecked
                )
                table.setItem(row, 1, enabled_item)
                table.setItem(row, 2, QTableWidgetItem(source.get("url") or ""))
                count = self.store.count_source(source["id"], active_only=True)
                total = self.store.count_source(source["id"])
                table.setItem(row, 3, QTableWidgetItem(f"{count} / {total}"))
                updated = source.get("updated") or "—"
                if source.get("last_error"):
                    updated += f" · {tr('Ошибка')}: {source['last_error']}"
                table.setItem(row, 4, QTableWidgetItem(updated))
            table.resizeColumnsToContents()
            table.horizontalHeader().setStretchLastSection(True)
            if selected:
                self._select_row_by_data(table, selected)
        finally:
            self._loading = False

    def _select_row_by_data(self, table: QTableWidget, value: str) -> None:
        for row in range(table.rowCount()):
            item = table.item(row, 0)
            if item is not None and item.data(Qt.UserRole) == value:
                table.selectRow(row)
                return

    # ── selection helpers ──────────────────────────────────────────────────

    def _selected_country_code(self) -> str:
        table = getattr(self, "_countries_table", None)
        if table is None:
            return ""
        row = table.currentRow()
        if row < 0:
            return ""
        item = table.item(row, 0)
        return str(item.data(Qt.UserRole) or "") if item is not None else ""

    def _selected_holiday_id(self) -> str:
        table = getattr(self, "_holidays_table", None)
        if table is None:
            return ""
        row = table.currentRow()
        if row < 0:
            return ""
        item = table.item(row, 0)
        return str(item.data(Qt.UserRole) or "") if item is not None else ""

    def _selected_calendar_id(self) -> str:
        table = getattr(self, "_calendars_table", None)
        if table is None:
            return ""
        row = table.currentRow()
        if row < 0:
            return ""
        item = table.item(row, 0)
        return str(item.data(Qt.UserRole) or "") if item is not None else ""

    def _update_buttons(self) -> None:
        if not hasattr(self, "_remove_country_btn"):
            return
        has_country = bool(self._selected_country_code())
        self._update_country_btn.setEnabled(has_country)
        self._remove_country_btn.setEnabled(has_country)
        has_holiday = bool(self._selected_holiday_id())
        self._edit_holiday_btn.setEnabled(has_holiday)
        self._delete_holiday_btn.setEnabled(has_holiday)
        has_calendar = bool(self._selected_calendar_id())
        self._update_calendar_btn.setEnabled(has_calendar)
        self._open_calendar_btn.setEnabled(has_calendar)
        self._remove_calendar_btn.setEnabled(has_calendar)

    # ── status / change notification ───────────────────────────────────────

    def _set_status(self, message: str, error: bool = False) -> None:
        self._status.setText(message)
        self._status.setStyleSheet("color: #F87171;" if error else "")

    def _notify_changed(self) -> None:
        self.refresh_all()
        if self._on_changed is not None:
            try:
                self._on_changed()
            except Exception:
                pass

    # ── countries actions ──────────────────────────────────────────────────

    def _country_code_from_combo(self) -> str:
        text = self._country_combo.currentText().strip()
        data = self._country_combo.currentData()
        if data and text == self._country_combo.itemText(self._country_combo.currentIndex()):
            return str(data).upper()
        # Accept a bare two-letter code or "Name (XX)" typed manually.
        upper = text.upper()
        if len(upper) == 2 and upper in WORLD_COUNTRIES:
            return upper
        if "(" in text and text.endswith(")"):
            code = text[text.rfind("(") + 1:-1].strip().upper()
            if code in WORLD_COUNTRIES:
                return code
        for code, name in WORLD_COUNTRIES.items():
            if name.casefold() == text.casefold():
                return code
        return ""

    def _add_country_clicked(self) -> None:
        code = self._country_code_from_combo()
        if not code:
            self._set_status(tr("Выберите страну из списка или введите код из двух букв."), True)
            return
        self.add_country(code)

    def add_country(self, code: str) -> bool:
        code = str(code or "").strip().upper()
        if code not in WORLD_COUNTRIES:
            self._set_status(tr("Неизвестный код страны: {code}").format(code=code), True)
            return False
        self._set_status(tr("Загрузка праздников…"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            self.store.enable_country(code)
        except Exception as exc:
            self._set_status(
                tr("Не удалось добавить страну: {error}").format(error=exc), True
            )
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self._set_status(tr("Страна добавлена"))
        self._notify_changed()
        return True

    def _country_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading or item is None or item.column() != 1:
            return
        code_item = self._countries_table.item(item.row(), 0)
        if code_item is None:
            return
        code = str(code_item.data(Qt.UserRole) or "")
        enabled = item.checkState() == Qt.Checked
        if code in BUILTIN_COUNTRIES or code in self.store.countries():
            if enabled:
                self.store.enable_country(code)
            else:
                self.store.disable_country(code)
            self._set_status(
                tr("Праздники страны включены") if enabled else tr("Праздники страны выключены")
            )
            self._notify_changed()

    def _update_selected_country(self) -> None:
        code = self._selected_country_code()
        if not code:
            self._set_status(tr("Выберите страну в списке."), True)
            return
        self.update_country(code)

    def update_country(self, code: str) -> bool:
        self._set_status(tr("Обновление праздников…"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            self.store.update_country(code)
        except Exception as exc:
            self._set_status(
                tr("Не удалось обновить праздники: {error}").format(error=exc), True
            )
            self.refresh_all()
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self._set_status(tr("Праздники обновлены"))
        self._notify_changed()
        return True

    def _remove_selected_country(self) -> None:
        code = self._selected_country_code()
        if not code:
            self._set_status(tr("Выберите страну в списке."), True)
            return
        meta = self.store.countries().get(code, {})
        name = meta.get("name") or WORLD_COUNTRY_NAME(code)
        answer = QMessageBox.question(
            self,
            tr("Удалить страну"),
            tr("Удалить «{name}» и все её праздники из списка? Это действие нельзя отменить.").format(
                name=name
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.store.remove_country(code)
        self._set_status(tr("Страна удалена"))
        self._notify_changed()

    # ── holiday actions ────────────────────────────────────────────────────

    def _holiday_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading or item is None or item.column() != 0:
            return
        holiday_id = item.data(Qt.UserRole)
        if not holiday_id:
            return
        enabled = item.checkState() == Qt.Checked
        if self.store.set_holiday_enabled(str(holiday_id), enabled):
            self._set_status(
                tr("Праздник включён") if enabled else tr("Праздник выключен")
            )
            self._notify_changed()

    def _add_holiday(self) -> None:
        initial_date = ""
        if self.store.all_holidays(include_inactive=True):
            initial_date = date.today().isoformat()
        dialog = HolidayEditDialog(parent=self, initial_date=initial_date)
        dialog.setWindowTitle(tr("Новый праздник"))
        if dialog.exec() != QDialog.Accepted:
            return
        date_str, name = dialog.values()
        try:
            self.store.add_custom(date_str, name)
        except Exception as exc:
            self._set_status(tr("Не удалось добавить праздник: {error}").format(error=exc), True)
            return
        self._set_status(tr("Праздник добавлен"))
        self._source_filter.setCurrentIndex(self._source_filter.findData("custom"))
        self._notify_changed()

    def _edit_selected_holiday(self) -> None:
        holiday_id = self._selected_holiday_id()
        if not holiday_id:
            self._set_status(tr("Выберите праздник в списке."), True)
            return
        holiday = self.store.get_holiday(holiday_id)
        if holiday is None:
            return
        dialog = HolidayEditDialog(holiday, parent=self)
        if dialog.exec() != QDialog.Accepted:
            return
        date_str, name = dialog.values()
        try:
            self.store.update_holiday(holiday_id, date_str=date_str, name=name)
        except Exception as exc:
            self._set_status(tr("Не удалось изменить праздник: {error}").format(error=exc), True)
            return
        self._set_status(tr("Праздник обновлён"))
        self._notify_changed()

    def _delete_selected_holiday(self) -> None:
        holiday_id = self._selected_holiday_id()
        if not holiday_id:
            self._set_status(tr("Выберите праздник в списке."), True)
            return
        holiday = self.store.get_holiday(holiday_id)
        if holiday is None:
            return
        name = holiday.display_name()
        if holiday.source == "custom":
            question = tr("Удалить праздник «{name}»?").format(name=name)
        else:
            question = tr(
                "Удалить праздник «{name}» из календаря? При следующем обновлении источника он не вернётся."
            ).format(name=name)
        answer = QMessageBox.question(
            self,
            tr("Удалить праздник"),
            question,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.store.delete_holiday(holiday_id)
        self._set_status(tr("Праздник удалён"))
        self._notify_changed()

    # ── calendar actions ───────────────────────────────────────────────────

    def _add_calendar_clicked(self) -> None:
        url = self._calendar_url_edit.text().strip()
        if not url:
            self._set_status(tr("Введите адрес календаря."), True)
            self._calendar_url_edit.setFocus()
            return
        if not (url.startswith("http://") or url.startswith("https://")):
            self._set_status(tr("URL должен начинаться с http:// или https://."), True)
            return
        self._set_status(tr("Загрузка праздников…"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            self.store.add_url_source(url, self._calendar_name_edit.text())
        except Exception as exc:
            self._set_status(
                tr("Не удалось добавить календарь: {error}").format(error=exc), True
            )
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._calendar_url_edit.clear()
        self._calendar_name_edit.clear()
        self._set_status(tr("Календарь добавлен"))
        self._notify_changed()

    def _calendar_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading or item is None or item.column() != 1:
            return
        name_item = self._calendars_table.item(item.row(), 0)
        if name_item is None:
            return
        source_id = str(name_item.data(Qt.UserRole) or "")
        enabled = item.checkState() == Qt.Checked
        if source_id:
            self.store.set_url_enabled(source_id, enabled)
            self._set_status(
                tr("Календарь включён") if enabled else tr("Календарь выключен")
            )
            self._notify_changed()

    def _update_selected_calendar(self) -> None:
        source_id = self._selected_calendar_id()
        if not source_id:
            self._set_status(tr("Выберите веб-календарь в списке."), True)
            return
        self._set_status(tr("Обновление праздников…"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            self.store.update_url_source(source_id)
        except Exception as exc:
            self._set_status(
                tr("Не удалось обновить календарь: {error}").format(error=exc), True
            )
            self.refresh_all()
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._set_status(tr("Календарь обновлён"))
        self._notify_changed()

    def _remove_selected_calendar(self) -> None:
        source_id = self._selected_calendar_id()
        if not source_id:
            self._set_status(tr("Выберите веб-календарь в списке."), True)
            return
        source = self.store.get_url_source(source_id) or {}
        name = source.get("name") or source.get("url") or source_id
        answer = QMessageBox.question(
            self,
            tr("Удалить календарь"),
            tr("Удалить веб-календарь «{name}» и все его праздники?").format(name=name),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self.store.remove_url_source(source_id)
        self._set_status(tr("Календарь удалён"))
        self._notify_changed()

    def _open_selected_calendar_url(self) -> None:
        source_id = self._selected_calendar_id()
        source = self.store.get_url_source(source_id) if source_id else None
        if source and source.get("url"):
            QDesktopServices.openUrl(QUrl(source["url"]))

    # ── bulk refresh ───────────────────────────────────────────────────────

    def update_all(self) -> None:
        self._set_status(tr("Обновление праздников…"))
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            _updated, errors = self.store.update_all()
        finally:
            QApplication.restoreOverrideCursor()
        if errors:
            self._set_status(
                tr("Ошибки обновления:") + "\n" + "\n".join(errors), True
            )
        else:
            self._set_status(tr("Праздники обновлены"))
        self._notify_changed()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        enable_dark_titlebar(self)


def WORLD_COUNTRY_NAME(code: str) -> str:
    return WORLD_COUNTRIES.get(str(code or "").upper(), str(code or ""))

