"""
main_window.py — главное окно: компактная боковая панель.

Шапка с логотипом, сегментированные разделы, календарь с агендой,
меню действий и строка быстрого добавления.
"""

from __future__ import annotations

import os
import sys
from datetime import date, datetime
from typing import Set

from PySide6.QtCore import (
    QAbstractNativeEventFilter,
    QEvent,
    QPoint,
    QRect,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QDesktopServices,
    QIcon,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .calendar_widget import ThreeMonthCalendar
from .config import (
    APP_AUTHOR,
    APP_NAME,
    APP_VERSION,
    DETACHED_DEFAULT_WIDTH,
    DETACHED_MIN_HEIGHT,
    DETACHED_MIN_WIDTH,
    SIDEBAR_MAX_WIDTH,
    SIDEBAR_MIN_HEIGHT,
    SIDEBAR_MIN_WIDTH,
    SIDEBAR_WIDTH_RATIO,
    SOUND_REPEAT_DEFAULT,
    SOUND_REPEAT_OPTIONS,
    UI_SCALE_OPTIONS,
    get_data_dir,
    get_icon_path,
)
from .api_server import ApiServer
from .conflicts import confirm_conflicts
from .events_widget import DayEventsWidget
from .habits_widget import HabitsWidget
from .icons import make_icon, make_pixmap
from .delivery_widget import DeliveryWidget
from .detached_window import DetachedPlaceholder, DetachedViewWindow
from .important_widget import ImportantWidget
from .notifications import NotificationManager, NotificationPopup, TimerPopup
from .notes_widget import NotesWidget
from .ntp import DEFAULT_NTP_SERVER, NtpCheckThread, drift_text
from .payments_widget import PaymentsWidget
from .planner_widget import PlannerWidget
from .plugins import PluginManager
from .scaling import normalized_scale
from .sound import (
    DEFAULT_SOUND,
    SOUND_NAMES,
    get_sound_player,
)
from .storage import EventStorage, Settings
from .templates import TemplateStore, preview_template
from .theme import (
    apply_theme,
    configure_theme,
    enable_dark_titlebar,
    get_palette,
)
from .widgets import IconButton, SegmentedControl, Toast, TooltipGate

SECTION_CALENDAR = 0
SECTION_PLANNER = 1
SECTION_NOTES = 2
SECTION_TIME = 3
STACK_HABITS = 4
STACK_PAYMENTS = 5
STACK_IMPORTANT = 6
STACK_DELIVERY = 7

ABOUT_TEXT = (
    "Планировщик, календарь, оплаты, доставка, привычки, заметки и время.<br><br>"
    "Календарь 1м/3м/год и праздники любых стран, повторяющиеся события<br>"
    "и напоминания, оплаты с архивом, доставка, привычки, важные даты,<br>"
    "заметки с папками-тегами, мировые часы, таймер, секундомер, Pomodoro,<br>"
    "расчёт даты, NTP и отдельные окна разделов.<br><br>"
    "Данные хранятся локально в папке <code>data/</code><br>"
    "рядом с программой.<br><br>"
    "Справка по API и плагинам — меню → «FAQ, API и плагины…»."
)
from .winwindow import apply_taskbar_icon
from .i18n import (
    LANGUAGE_LABELS,
    LANGUAGE_SETTING_DEFAULT,
    current_language,
    format_weekday_date,
    resolve_language,
    set_language,
    tr,
)


def _sound_repeat_word(count: int) -> str:
    if current_language() == "ru":
        return tr("раз") if count in (1, 5) else tr("раза")
    return tr("раз") if int(count) == 1 else tr("раза")


class _WindowsSessionEventFilter(QAbstractNativeEventFilter):
    """Ловит завершение сессии Windows до закрытия отдельных окон.

    При выключении/перезагрузке Windows рассылает WM_QUERYENDSESSION и
    WM_ENDSESSION; без перехвата Qt может успеть закрыть часть дочерних
    Qt.Tool-окон, и они пропадут из сохранённой сессии.
    """

    WM_QUERYENDSESSION = 0x0011
    WM_ENDSESSION = 0x0016

    def __init__(self, window):
        super().__init__()
        self._window = window

    def nativeEventFilter(self, eventType, message):  # noqa: N802 (Qt API)
        try:
            if bytes(eventType) in (
                b"windows_generic_MSG",
                b"windows_dispatcher_MSG",
            ):
                import ctypes
                from ctypes import wintypes

                msg = ctypes.cast(
                    int(message), ctypes.POINTER(wintypes.MSG)
                ).contents
                if msg.message == self.WM_QUERYENDSESSION:
                    self._window._begin_session_shutdown()
                elif msg.message == self.WM_ENDSESSION:
                    if int(msg.wParam):
                        self._window._confirm_session_shutdown()
                    else:
                        self._window._cancel_session_shutdown()
        except Exception:  # noqa: BLE001 - фильтр не должен ронять цикл
            pass
        return False, 0


class MainWindow(QMainWindow):

    def __init__(self, storage: EventStorage, settings: Settings,
                 smoke_test: bool = False):
        super().__init__()
        self.storage = storage
        self.settings = settings
        self._theme = "dark"
        self._country = str(settings.get("country", "BY") or "BY").upper()
        language_setting = str(
            settings.get("language", LANGUAGE_SETTING_DEFAULT)
            or LANGUAGE_SETTING_DEFAULT
        )
        self._language_setting = (
            language_setting
            if language_setting in ("en", "ru", "system")
            else LANGUAGE_SETTING_DEFAULT
        )
        self._smoke_test = smoke_test
        self._last_day = date.today()
        self._ntp_thread = None
        self._ntp_warned_today = False
        self._ntp_manual = False
        self._always_on_top = bool(settings.get("always_on_top", True))
        self._show_taskbar_icon = bool(
            settings.get("show_taskbar_icon", True)
        )
        self._detached_snap = bool(settings.get("detached_snap", True))
        self._detached_autostretch = bool(
            settings.get("detached_autostretch", False)
        )
        self._detached_restore = bool(settings.get("detached_restore", False))
        self._restoring_detached_session = False
        self._session_guard = False
        self._native_session_filter = None
        self._detached_windows: dict[str, DetachedViewWindow] = {}
        self._detached_placeholders: dict[str, DetachedPlaceholder] = {}
        self._quitting = False
        self._view_widgets: dict[str, QWidget] = {}
        self._view_indices: dict[str, int] = {}
        self._template_store = TemplateStore()
        from .holiday_store import HolidayStore

        storage_file = getattr(storage, "_file", "")
        holiday_file = (
            os.path.join(os.path.dirname(os.path.abspath(storage_file)), "holidays.json")
            if storage_file else None
        )
        try:
            self._holiday_store = HolidayStore(
                holiday_file, default_country=self._country
            )
        except Exception:  # noqa: BLE001 - never block the main window
            self._holiday_store = HolidayStore(default_country="BY")
        self._calendar_fit_step = 0
        self._tooltip_gate = TooltipGate(self)
        self._tooltip_gate.enabled = bool(
            settings.get("tooltips_enabled", True)
        )

        self.setObjectName("MainWindow")
        self.setWindowTitle(APP_NAME)
        flags = Qt.Window
        if self._always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setMinimumWidth(SIDEBAR_MIN_WIDTH)

        self._setup_icon()
        self._setup_geometry()
        self._build_ui()
        self._build_menu()
        self._setup_shortcuts()
        self._apply_tooltip_gate()

        if not smoke_test:
            self._setup_tray()
        self._apply_taskbar_visibility()
        self._setup_notifications()
        self._setup_integrations()

        self._refresh_event_dates()

        self._geo_timer = QTimer(self)
        self._geo_timer.setSingleShot(True)
        self._geo_timer.timeout.connect(self._save_geometry)
        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.timeout.connect(self._save_layout)
        self._detached_save_timer = QTimer(self)
        self._detached_save_timer.setSingleShot(True)
        self._detached_save_timer.timeout.connect(self._save_detached_session)
        self._screen_change_timer = QTimer(self)
        self._screen_change_timer.setSingleShot(True)
        self._screen_change_timer.timeout.connect(self._handle_screens_changed)
        self._restore_session_timer = QTimer(self)
        self._restore_session_timer.setSingleShot(True)
        self._restore_session_timer.timeout.connect(self._restore_detached_session)
        self._session_guard_timer = QTimer(self)
        self._session_guard_timer.setSingleShot(True)
        self._session_guard_timer.timeout.connect(self._clear_session_guard)
        self._connect_screen_signals()
        self._install_session_shutdown_hooks()
        if self._detached_restore:
            self._restore_session_timer.start(0)

        self._day_timer = QTimer(self)
        self._day_timer.setInterval(60_000)
        self._day_timer.timeout.connect(self._check_day_change)
        self._day_timer.start()

        if not smoke_test:
            self._restore_ntp_status()
            if (
                self.settings.get("ntp_enabled", True)
                and self.settings.get("ntp_daily", True)
            ):
                QTimer.singleShot(2500, self._check_ntp_if_needed)

    # ─── Инициализация ──────────────────────────────────────────────────────

    def _setup_icon(self) -> None:
        icon_path = get_icon_path("app_icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

    def _setup_geometry(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            self.resize(SIDEBAR_MIN_WIDTH, SIDEBAR_MIN_HEIGHT)
            return

        screen_rect = screen.availableGeometry()
        width = max(
            SIDEBAR_MIN_WIDTH,
            min(SIDEBAR_MAX_WIDTH, int(screen_rect.width() * SIDEBAR_WIDTH_RATIO)),
        )
        height = screen_rect.height()

        saved = self.settings.get("window_geometry")
        if saved and isinstance(saved, dict):
            try:
                w = max(SIDEBAR_MIN_WIDTH, min(SIDEBAR_MAX_WIDTH, int(saved["w"])))
                h = max(SIDEBAR_MIN_HEIGHT, min(screen_rect.height(), int(saved["h"])))
                x = max(screen_rect.left(), min(screen_rect.right() - w, int(saved["x"])))
                y = max(screen_rect.top(), min(screen_rect.bottom() - h, int(saved["y"])))
                self.setGeometry(x, y, w, h)
                return
            except Exception:
                pass

        x = screen_rect.right() - width
        y = screen_rect.top()
        self.setGeometry(x, y, width, height)

    def _save_geometry(self) -> None:
        g = self.geometry()
        self.settings.set("window_geometry", {
            "x": g.x(), "y": g.y(), "w": g.width(), "h": g.height()
        })

    def _save_layout(self) -> None:
        mode = getattr(self._calendar, "mode", "3m")
        self.settings.set("calendar_mode", mode)
        if self._calendar.year_mode:
            return
        sizes = self._splitter.sizes()
        if len(sizes) != 2:
            return
        self.settings.set("calendar_split", [int(sizes[0]), int(sizes[1])])
        if bool(self.settings.get("calendar_split_manual", False)):
            self._store_mode_split(mode, sizes)

    def _store_mode_split(self, mode: str, sizes=None) -> None:
        """Запомнить высоту полосы отдельно для 1м и 3м."""
        if mode not in ("1m", "3m"):
            return
        values = list(sizes if sizes is not None else self._splitter.sizes())
        if len(values) != 2:
            return
        by_mode = self.settings.get("calendar_split_by_mode", {})
        if not isinstance(by_mode, dict):
            by_mode = {}
        by_mode = dict(by_mode)
        by_mode[mode] = [int(values[0]), int(values[1])]
        self.settings.set("calendar_split_by_mode", by_mode)

    def _migrate_calendar_split(self) -> None:
        """Перенести старую единую высоту в запись текущего режима."""
        by_mode = self.settings.get("calendar_split_by_mode", {})
        if isinstance(by_mode, dict) and by_mode:
            return
        if not bool(self.settings.get("calendar_split_manual", False)):
            return
        legacy = self._coerce_split(self.settings.get("calendar_split"))
        if legacy is not None:
            self._store_mode_split(self._calendar.mode, legacy)

    @staticmethod
    def _coerce_split(value):
        if isinstance(value, list) and len(value) == 2:
            try:
                left, right = int(value[0]), int(value[1])
            except (TypeError, ValueError):
                return None
            if left > 0 and right > 0:
                return [left, right]
        return None

    def _saved_split_for_mode(self, mode: str):
        by_mode = self.settings.get("calendar_split_by_mode", {})
        if isinstance(by_mode, dict) and by_mode:
            return self._coerce_split(by_mode.get(mode))
        # Миграция: старая версия хранила одну высоту без разбивки по режимам.
        if bool(self.settings.get("calendar_split_manual", False)):
            return self._coerce_split(self.settings.get("calendar_split"))
        return None

    def _on_splitter_moved(self, *_args) -> None:
        if self._calendar.year_mode:
            return
        self._calendar_fit_step = 0
        self.settings.set("calendar_split_manual", True)
        self._store_mode_split(self._calendar.mode)
        self._layout_timer.start(400)

    def _apply_default_calendar_layout(self) -> None:
        if self._calendar.year_mode:
            return
        total = sum(self._splitter.sizes()) or self._splitter.height()
        if total <= 0:
            return
        natural = self._calendar.natural_height()
        day_min = 70
        cal_min = max(150, self._calendar_scroll.minimumHeight())
        calendar = max(cal_min, min(natural, max(cal_min, total - day_min)))
        self._splitter.setSizes([calendar, max(day_min, total - calendar)])

    def _restore_calendar_layout(self) -> None:
        if self._calendar.year_mode:
            return
        if bool(self.settings.get("calendar_split_manual", False)):
            saved = self._saved_split_for_mode(self._calendar.mode)
            if saved is not None:
                self._splitter.setSizes(saved)
                return
        self._apply_default_calendar_layout()

    def _resize_calendar_by(self, delta: int) -> None:
        if self._calendar.year_mode:
            return
        if bool(self.settings.get("calendar_resize_locked", False)):
            return
        sizes = self._splitter.sizes()
        if len(sizes) != 2:
            return
        total = sum(sizes)
        if total <= 0:
            return
        day_min = 70
        cal_min = max(150, self._calendar_scroll.minimumHeight())
        calendar = max(cal_min, min(total - day_min, sizes[0] + int(delta)))
        self._splitter.setSizes([calendar, max(day_min, total - calendar)])
        self._calendar_fit_step = 0
        self.settings.set("calendar_split_manual", True)
        self._store_mode_split(self._calendar.mode)
        self._layout_timer.start(400)

    def _cycle_calendar_fit(self) -> None:
        """Кнопка «А»: подогнать полосу по границам месяцев."""
        if self._calendar.year_mode:
            return
        if self._calendar.mode == "1m":
            self._calendar_fit_step = 1
        else:
            self._calendar_fit_step = self._calendar_fit_step % 3 + 1
        self._fit_calendar_to_months(self._calendar_fit_step)

    def _fit_calendar_to_months(self, count: int) -> None:
        if self._calendar.year_mode:
            return
        total = sum(self._splitter.sizes()) or self._splitter.height()
        if total <= 0:
            return
        day_min = 70
        cal_min = max(150, self._calendar_scroll.minimumHeight())
        target = self._calendar.month_fit_height(count)
        target = max(cal_min, min(total - day_min, target))
        if target <= 0:
            return
        self._splitter.setSizes([target, max(day_min, total - target)])
        sizes = self._splitter.sizes()
        self.settings.set("calendar_split_manual", True)
        self.settings.set("calendar_split", [int(sizes[0]), int(sizes[1])])
        self._store_mode_split(self._calendar.mode, sizes)
        self._layout_timer.start(400)
        QTimer.singleShot(
            0, lambda: self._calendar_scroll.verticalScrollBar().setValue(0)
        )

    def _on_calendar_lock_toggled(self, locked: bool) -> None:
        self._apply_calendar_lock(locked)
        self.settings.set("calendar_resize_locked", bool(locked))

    def _apply_calendar_lock(self, locked: bool) -> None:
        self._day_events.set_resize_locked(locked)
        if self._calendar.year_mode:
            self._splitter.setHandleWidth(0)
        else:
            self._splitter.setHandleWidth(0 if locked else 8)

    # ─── UI ─────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("Root")
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())
        root.addWidget(self._build_section_switch())

        self._stack = QStackedWidget()
        self._stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._calendar_tab = self._build_calendar_tab()
        self._stack.addWidget(self._calendar_tab)
        self._planner_widget = PlannerWidget(
            storage=self.storage,
            theme=self._theme,
            country=self._country,
            settings=self.settings,
        )
        self._planner_widget.event_changed.connect(self._on_event_changed)
        self._planner_widget.habits_requested.connect(self._show_habits)
        self._planner_widget.payments_requested.connect(self._show_payments)
        self._planner_widget.important_requested.connect(self._show_important)
        self._planner_widget.delivery_requested.connect(self._show_delivery)
        self._planner_widget.delivery_plan_edit_requested.connect(
            self._edit_delivery_plan
        )
        self._planner_widget.detach_requested.connect(
            self._on_detach_requested
        )
        self._stack.addWidget(self._planner_widget)

        self._notes_widget = NotesWidget(theme=self._theme)
        self._stack.addWidget(self._notes_widget)

        from .time_widget import TimeWidget

        self._time_widget = TimeWidget(settings=self.settings, theme=self._theme)
        self._time_widget.timer_finished.connect(self._on_timer_finished)
        self._time_widget.focus_mode_changed.connect(self._on_focus_mode)
        self._time_widget.detach_requested.connect(self._on_detach_requested)
        self._stack.addWidget(self._time_widget)

        self._habits_widget = HabitsWidget(
            storage=self.storage,
            theme=self._theme,
            settings=self.settings,
        )
        self._habits_widget.event_changed.connect(self._on_event_changed)
        self._habits_widget.back_requested.connect(self._back_to_planner)
        self._stack.addWidget(self._habits_widget)

        self._payments_widget = PaymentsWidget(
            storage=self.storage,
            theme=self._theme,
            settings=self.settings,
        )
        self._payments_widget.event_changed.connect(self._on_event_changed)
        self._payments_widget.back_requested.connect(self._back_to_planner)
        self._payments_widget.delivery_plan_edit_requested.connect(
            self._edit_delivery_plan
        )
        self._payments_widget.delivery_requested.connect(self._show_delivery)
        self._stack.addWidget(self._payments_widget)

        self._important_widget = ImportantWidget(
            storage=self.storage,
            theme=self._theme,
            settings=self.settings,
        )
        self._important_widget.event_changed.connect(self._on_event_changed)
        self._important_widget.back_requested.connect(self._back_to_planner)
        self._stack.addWidget(self._important_widget)

        self._delivery_widget = DeliveryWidget(
            storage=self.storage,
            theme=self._theme,
            settings=self.settings,
        )
        self._delivery_widget.event_changed.connect(self._on_event_changed)
        self._delivery_widget.back_requested.connect(self._back_to_planner)
        self._stack.addWidget(self._delivery_widget)

        self._day_events.timer_requested.connect(self._start_event_timer)
        self._day_events.date_focus_requested.connect(self._focus_date)
        self._day_events.delivery_edit_requested.connect(
            self._edit_delivery_plan
        )
        self._day_events.delivery_requested.connect(self._show_delivery)
        self._planner_widget.timer_requested.connect(self._start_event_timer)
        self._planner_widget.date_focus_requested.connect(self._focus_date)

        self._view_widgets = {
            "calendar": self._calendar_tab,
            "planner": self._planner_widget,
            "notes": self._notes_widget,
            "time": self._time_widget,
            "habits": self._habits_widget,
            "payments": self._payments_widget,
            "important": self._important_widget,
            "delivery": self._delivery_widget,
        }
        self._view_indices = {
            "calendar": SECTION_CALENDAR,
            "planner": SECTION_PLANNER,
            "notes": SECTION_NOTES,
            "time": SECTION_TIME,
            "habits": STACK_HABITS,
            "payments": STACK_PAYMENTS,
            "important": STACK_IMPORTANT,
            "delivery": STACK_DELIVERY,
        }

        root.addWidget(self._stack, 1)

        self._toast_widget = Toast(central)
        self._toast_widget.set_bottom_offset(80)

    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("Header")
        header.setFixedHeight(62)

        layout = QHBoxLayout(header)
        layout.setContentsMargins(14, 9, 9, 9)
        layout.setSpacing(10)

        logo = QLabel()
        logo.setObjectName("HeaderLogo")
        logo.setFixedSize(34, 34)
        icon_path = get_icon_path("app_icon.png")
        if os.path.exists(icon_path):
            logo.setPixmap(QIcon(icon_path).pixmap(34, 34))
        else:
            logo.setPixmap(make_pixmap("calendar", "#4FD1C5", 26, 2.0))
        layout.addWidget(logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        title = QLabel(APP_NAME)
        title.setObjectName("HeaderTitle")
        self._subtitle = QLabel()
        self._subtitle.setObjectName("HeaderSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(self._subtitle)
        layout.addLayout(title_col, 1)
        self._update_subtitle()

        self._sync_btn = IconButton(
            "sync",
            tr("Синхронизация с Android: выключена"),
            30, 17,
            checkable=True,
        )
        self._sync_btn.clicked.connect(self._on_sync_header_clicked)
        layout.addWidget(self._sync_btn)

        self._pin_btn = IconButton(
            "pin", "", 30, 17,
            checkable=True,
        )
        self._pin_btn.setChecked(self._always_on_top)
        self._update_pin_tooltip()
        self._pin_btn.clicked.connect(self._toggle_pin)
        layout.addWidget(self._pin_btn)

        self._menu_btn = IconButton("menu", tr("Меню"), 30, 18)
        self._menu_btn.clicked.connect(self._show_app_menu)
        layout.addWidget(self._menu_btn)

        return header

    def _build_section_switch(self) -> QWidget:
        wrap = QWidget()
        layout = QHBoxLayout(wrap)
        layout.setContentsMargins(14, 10, 14, 8)
        layout.setSpacing(0)
        self._section = SegmentedControl(
            [tr("Календарь"), tr("Планы"), tr("Блокнот"), tr("Время")]
        )
        self._section.setFixedHeight(38)
        self._section.currentChanged.connect(self._stack_set_index)
        self._section.middleClicked.connect(self._on_section_middle_clicked)
        layout.addWidget(self._section)
        return wrap

    def _build_calendar_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._splitter = QSplitter(Qt.Vertical)
        self._splitter.setObjectName("MainSplitter")
        self._splitter.setHandleWidth(8)
        self._splitter.setChildrenCollapsible(False)

        self._calendar = ThreeMonthCalendar(
            theme=self._theme,
            country=self._country,
            holiday_store=self._holiday_store,
        )
        self._calendar.date_selected.connect(self._on_date_selected)
        self._calendar.range_changed.connect(self._on_calendar_range_changed)
        self._calendar.month_changed.connect(self._on_month_changed)
        self._calendar.year_mode_changed.connect(self._on_calendar_year_mode)
        self._calendar.mode_changed.connect(self._on_calendar_mode_changed)

        self._calendar_scroll = QScrollArea()
        self._calendar_scroll.setObjectName("CalScroll")
        self._calendar_scroll.setWidgetResizable(True)
        self._calendar_scroll.setFrameShape(QFrame.NoFrame)
        self._calendar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._calendar_scroll.setWidget(self._calendar)
        self._calendar_scroll.setMinimumHeight(180)
        self._splitter.addWidget(self._calendar_scroll)

        self._day_events = DayEventsWidget(
            storage=self.storage,
            theme=self._theme,
            country=self._country,
            settings=self.settings,
            holiday_store=self._holiday_store,
        )
        self._day_events.event_added.connect(self._on_event_changed)
        self._day_events.event_changed.connect(self._on_event_changed)
        self._day_events.date_focus.connect(self._focus_date)
        self._day_events.resize_requested.connect(self._resize_calendar_by)
        self._day_events.lock_toggled.connect(self._on_calendar_lock_toggled)
        self._day_events.fit_requested.connect(self._cycle_calendar_fit)
        self._day_events.setMinimumHeight(70)
        self._splitter.addWidget(self._day_events)

        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)
        mode = str(self.settings.get("calendar_mode", "3m"))
        if mode in ThreeMonthCalendar.MODES:
            self._calendar.set_mode(mode)
        self._migrate_calendar_split()
        saved = self._saved_split_for_mode(self._calendar.mode)
        self._splitter.setSizes(saved or [515, 180])
        self._splitter.splitterMoved.connect(self._on_splitter_moved)
        locked = bool(self.settings.get("calendar_resize_locked", False))
        self._apply_calendar_lock(locked)
        QTimer.singleShot(0, self._restore_calendar_layout)

        layout.addWidget(self._splitter, 1)
        return tab

    # ─── Отдельные окна разделов ────────────────────────────────────────────

    _VIEW_TITLES = {
        "calendar": "Календарь",
        "planner": "Планы",
        "notes": "Блокнот",
        "time": "Время",
        "habits": "Привычки",
        "payments": "Оплаты",
        "important": "Важное",
        "delivery": "Доставка",
    }
    _TOP_VIEWS = ("calendar", "planner", "notes", "time")
    _CHILD_VIEWS = ("habits", "payments", "important", "delivery")

    def _view_title(self, view_id: str) -> str:
        return tr(self._VIEW_TITLES.get(view_id, view_id))

    def _is_detached(self, view_id: str) -> bool:
        return view_id in getattr(self, "_detached_windows", {})

    def _on_section_middle_clicked(self, index: int) -> None:
        if 0 <= index < len(self._TOP_VIEWS):
            self._detach_view(self._TOP_VIEWS[index])

    def _on_detach_requested(self, target: str) -> None:
        view_id, _, mode = str(target or "").partition(":")
        if view_id == "planner":
            self._detach_view("planner")
            if mode:
                self._apply_planner_mode(mode)
        elif view_id == "time":
            self._detach_view("time")
            if mode:
                self._apply_time_mode(mode)
        elif view_id in self._view_widgets:
            self._detach_view(view_id)

    def _apply_planner_mode(self, mode: str) -> None:
        planner = self._planner_widget
        if mode == "upcoming":
            if planner._search_btn.isChecked():
                planner._search_btn.setChecked(False)
            planner._show_upcoming()
        elif mode == "past":
            if planner._search_btn.isChecked():
                planner._search_btn.setChecked(False)
            planner._past_btn.setChecked(True)
            if not planner._past_mode:
                planner._on_past_toggled(True)
        elif mode == "search":
            if not planner._search_btn.isChecked():
                planner._search_btn.setChecked(True)
            else:
                planner._search_wrap.show()
            planner._search_input.setFocus()

    def _apply_time_mode(self, mode: str) -> None:
        modes = {"clocks": 0, "timer": 1, "stopwatch": 2, "pomodoro": 3}
        if mode in modes:
            self._time_widget._select_tab(modes[mode])

    def _available_screen_geometry(self) -> QRect:
        screen = QApplication.screenAt(self.frameGeometry().center())
        if screen is None:
            screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return QRect(0, 0, 1920, 1080)
        return screen.availableGeometry()

    def _saved_detached_geometry(self, view_id: str):
        raw = self.settings.get("detached_geometry", {})
        if not isinstance(raw, dict):
            return None
        item = raw.get(view_id)
        if not isinstance(item, dict):
            return None
        try:
            return (
                int(item["x"]),
                int(item["y"]),
                int(item["w"]),
                int(item["h"]),
            )
        except (KeyError, TypeError, ValueError):
            return None

    def _saved_detached_side(self, view_id: str):
        raw = self.settings.get("detached_geometry", {})
        if not isinstance(raw, dict):
            return None
        item = raw.get(view_id)
        if isinstance(item, dict):
            side = item.get("side")
            if side in ("left", "right", "free"):
                return side
        return None

    @staticmethod
    def _detached_geometry_entry(window) -> dict | None:
        rect = window.geometry()
        if rect.width() <= 0 or rect.height() <= 0:
            return None
        entry = {
            "x": int(rect.x()),
            "y": int(rect.y()),
            "w": int(rect.width()),
            "h": int(rect.height()),
        }
        if window.snap_side in ("left", "right", "free"):
            entry["side"] = window.snap_side
        return entry

    @staticmethod
    def _frame_margins(window) -> tuple[int, int, int, int]:
        frame = window.frameGeometry()
        client = window.geometry()
        return (
            max(0, client.left() - frame.left()),
            max(0, client.top() - frame.top()),
            max(0, frame.right() - client.right()),
            max(0, frame.bottom() - client.bottom()),
        )

    def _save_detached_geometry(self, view_id: str, window=None) -> None:
        window = window or self._detached_windows.get(view_id)
        if window is None:
            return
        entry = self._detached_geometry_entry(window)
        if entry is None:
            return
        raw = self.settings.get("detached_geometry", {})
        geometries = dict(raw) if isinstance(raw, dict) else {}
        geometries[view_id] = entry
        self.settings.set("detached_geometry", geometries)

    def _save_detached_session(self) -> None:
        """Сохранить список открытых окон и их геометрию для след. запуска."""
        if not getattr(self, "_detached_restore", False):
            return
        if getattr(self, "_restoring_detached_session", False):
            return
        raw = self.settings.get("detached_geometry", {})
        geometries = dict(raw) if isinstance(raw, dict) else {}
        changed = False
        for view_id, window in list(self._detached_windows.items()):
            entry = self._detached_geometry_entry(window)
            if entry is None:
                continue
            if geometries.get(view_id) != entry:
                geometries[view_id] = entry
                changed = True
        if changed:
            self.settings.set("detached_geometry", geometries)
        open_ids = list(self._detached_windows.keys())
        if self.settings.get("detached_open", None) != open_ids:
            self.settings.set("detached_open", open_ids)

    def _schedule_detached_session_save(self) -> None:
        if (
            not getattr(self, "_detached_restore", False)
            or getattr(self, "_restoring_detached_session", False)
            or getattr(self, "_quitting", False)
            or getattr(self, "_session_guard", False)
        ):
            return
        timer = getattr(self, "_detached_save_timer", None)
        if timer is not None:
            timer.start(400)

    def _clamp_detached_window_to_screen(self, window, available) -> None:
        margin_left, margin_top, margin_right, margin_bottom = (
            self._frame_margins(window)
        )
        max_client_w = max(
            DETACHED_MIN_WIDTH,
            available.width() - margin_left - margin_right,
        )
        max_client_h = max(
            DETACHED_MIN_HEIGHT,
            available.height() - margin_top - margin_bottom,
        )
        width = min(max(window.width(), DETACHED_MIN_WIDTH), max_client_w)
        height = min(max(window.height(), DETACHED_MIN_HEIGHT), max_client_h)
        rect = window.geometry()
        x, y = rect.x(), rect.y()
        frame_rect = QRect(
            x - margin_left,
            y - margin_top,
            width + margin_left + margin_right,
            height + margin_top + margin_bottom,
        )
        visible = available.intersected(frame_rect)
        if (
            visible.width() >= min(width, 120)
            and visible.height() >= min(height, 80)
        ):
            if width != window.width() or height != window.height():
                window.resize(width, height)
            return
        x_min = available.left() + margin_left
        x_max = max(
            x_min,
            available.left() + available.width() - margin_right - width,
        )
        y_min = available.top() + margin_top
        y_max = max(
            y_min,
            available.top() + available.height() - margin_bottom - height,
        )
        x = max(x_min, min(x, x_max))
        y = max(y_min, min(y, y_max))
        window.setGeometry(QRect(x, y, width, height))

    def _restore_detached_session(self) -> None:
        if self._quitting or not self._detached_restore:
            return
        raw = self.settings.get("detached_open", [])
        if not isinstance(raw, list):
            raw = []
        self._restoring_detached_session = True
        try:
            for view_id in raw:
                if (
                    isinstance(view_id, str)
                    and view_id in self._view_widgets
                    and view_id not in self._detached_windows
                ):
                    self._detach_view(view_id, activate=False)
        finally:
            self._restoring_detached_session = False
        if self._detached_snap:
            self._layout_snapped_windows()
        self._save_detached_session()

    def _install_session_shutdown_hooks(self) -> None:
        app = QApplication.instance()
        if app is None:
            return
        for name in ("commitDataRequest", "saveStateRequest"):
            signal = getattr(app, name, None)
            if signal is None:
                continue
            try:
                signal.connect(self._on_session_save_request)
            except (RuntimeError, TypeError):
                pass
        if sys.platform == "win32":
            try:
                self._native_session_filter = _WindowsSessionEventFilter(self)
                app.installNativeEventFilter(self._native_session_filter)
            except Exception:  # noqa: BLE001
                self._native_session_filter = None

    def _disconnect_session_shutdown_hooks(self) -> None:
        app = QApplication.instance()
        if app is not None:
            for name in ("commitDataRequest", "saveStateRequest"):
                signal = getattr(app, name, None)
                if signal is None:
                    continue
                try:
                    signal.disconnect(self._on_session_save_request)
                except (RuntimeError, TypeError):
                    pass
            if getattr(self, "_native_session_filter", None) is not None:
                try:
                    app.removeNativeEventFilter(
                        self._native_session_filter
                    )
                except (RuntimeError, TypeError):
                    pass
        self._native_session_filter = None

    def _on_session_save_request(self, *_args) -> None:
        self._begin_session_shutdown()

    def _begin_session_shutdown(self) -> None:
        """Началось завершение сессии ОС: зафиксировать все окна."""
        if getattr(self, "_quitting", False) or getattr(
            self, "_session_guard", False
        ):
            return
        self._save_detached_session()
        self._session_guard = True
        timer = getattr(self, "_session_guard_timer", None)
        if timer is not None:
            timer.start(30_000)

    def _confirm_session_shutdown(self) -> None:
        if getattr(self, "_quitting", False):
            return
        if not getattr(self, "_session_guard", False):
            self._begin_session_shutdown()
        self._quitting = True
        timer = getattr(self, "_session_guard_timer", None)
        if timer is not None:
            timer.stop()
        self._save_detached_session()

    def _cancel_session_shutdown(self) -> None:
        timer = getattr(self, "_session_guard_timer", None)
        if timer is not None:
            timer.stop()
        if not getattr(self, "_quitting", False):
            self._session_guard = False

    def _clear_session_guard(self) -> None:
        if not getattr(self, "_quitting", False):
            self._session_guard = False

    def _connect_screen_signals(self) -> None:
        app = QApplication.instance()
        if app is None:
            return
        for name in ("screenRemoved", "screenAdded", "primaryScreenChanged"):
            signal = getattr(app, name, None)
            if signal is None:
                continue
            try:
                signal.connect(self._on_screens_changed)
            except (RuntimeError, TypeError):
                pass

    def _disconnect_screen_signals(self) -> None:
        app = QApplication.instance()
        if app is None:
            return
        for name in ("screenRemoved", "screenAdded", "primaryScreenChanged"):
            signal = getattr(app, name, None)
            if signal is None:
                continue
            try:
                signal.disconnect(self._on_screens_changed)
            except (RuntimeError, TypeError):
                pass

    def _on_screens_changed(self, *_args) -> None:
        if getattr(self, "_quitting", False):
            return
        timer = getattr(self, "_screen_change_timer", None)
        if timer is not None:
            timer.start(0)

    def _handle_screens_changed(self) -> None:
        if self._quitting:
            return
        available = self._available_screen_geometry()
        if self._detached_snap:
            self._layout_snapped_windows()
        else:
            for window in list(self._detached_windows.values()):
                self._clamp_detached_window_to_screen(window, available)
        self._schedule_detached_session_save()

    def _place_new_detached_window(
        self, window: DetachedViewWindow, view_id: str
    ) -> None:
        available = self._available_screen_geometry()
        main_frame = self.frameGeometry()
        saved = self._saved_detached_geometry(view_id)
        default_width = DETACHED_DEFAULT_WIDTH
        width = (
            saved[2] if saved and saved[2] >= DETACHED_MIN_WIDTH
            else default_width
        )
        if self._detached_snap:
            width = min(
                max(width, DETACHED_MIN_WIDTH),
                max(DETACHED_MIN_WIDTH, available.width()),
            )
            window.snap_side = self._saved_detached_side(view_id)
            max_h = max(DETACHED_MIN_HEIGHT, main_frame.height())
            window.resize(width, max_h)
            return

        # Окно уже показано, поэтому известны поля рамки ОС. Считаем
        # координаты клиентской области, чтобы рамка целиком влезала в экран.
        margin_left, margin_top, margin_right, margin_bottom = (
            self._frame_margins(window)
        )
        max_client_w = max(
            DETACHED_MIN_WIDTH,
            available.width() - margin_left - margin_right,
        )
        max_client_h = max(
            DETACHED_MIN_HEIGHT,
            available.height() - margin_top - margin_bottom,
        )
        width = min(max(width, DETACHED_MIN_WIDTH), max_client_w)

        if saved is not None:
            x, y, saved_w, saved_h = saved
            saved_w = min(max(saved_w, DETACHED_MIN_WIDTH), max_client_w)
            saved_h = min(max(saved_h, DETACHED_MIN_HEIGHT), max_client_h)
            rect = QRect(x, y, saved_w, saved_h)
            frame_rect = QRect(
                x - margin_left,
                y - margin_top,
                saved_w + margin_left + margin_right,
                saved_h + margin_top + margin_bottom,
            )
            visible = available.intersected(frame_rect)
            if (
                visible.width() >= min(saved_w, 120)
                and visible.height() >= min(saved_h, 80)
            ):
                window.setGeometry(rect)
                return
            # Экран/монитор сменился — возвращаем окно внутрь доступной области.
            x_min = available.left() + margin_left
            x_max = max(
                x_min,
                available.left()
                + available.width()
                - margin_right
                - saved_w,
            )
            y_min = available.top() + margin_top
            y_max = max(
                y_min,
                available.top()
                + available.height()
                - margin_bottom
                - saved_h,
            )
            x = max(x_min, min(x, x_max))
            y = max(y_min, min(y, y_max))
            window.setGeometry(QRect(x, y, saved_w, saved_h))
            return

        height = min(
            max_client_h,
            max(
                DETACHED_MIN_HEIGHT,
                main_frame.height() - margin_top - margin_bottom,
            ),
        )
        frame_w = width + margin_left + margin_right
        frame_h = height + margin_top + margin_bottom
        avail_left = available.left()
        avail_top = available.top()
        avail_right = avail_left + available.width()
        avail_bottom = avail_top + available.height()
        cascade = (len(self._detached_windows) - 1) * 28
        x = main_frame.left() - frame_w - 16 - cascade
        if x < avail_left:
            x = max(avail_left, main_frame.right() + 1 + 16)
        x = max(avail_left, min(x, avail_right - frame_w))
        y = max(avail_top, min(main_frame.top() + cascade, avail_bottom - frame_h))
        window.resize(width, height)
        window.move(x, y)

    def _layout_snapped_windows(self) -> None:
        if not getattr(self, "_detached_snap", False):
            return
        windows = list(getattr(self, "_detached_windows", {}).values())
        if not windows:
            return
        available = self._available_screen_geometry()
        main_frame = self.frameGeometry()
        avail_left = available.left()
        avail_top = available.top()
        avail_right = avail_left + available.width()
        avail_bottom = avail_top + available.height()
        left_space = max(0, main_frame.left() - avail_left)
        right_space = max(0, avail_right - (main_frame.right() + 1))
        autostretch = bool(getattr(self, "_detached_autostretch", False))

        planned = []
        for window in windows:
            frame_extra_w = max(
                0, window.frameGeometry().width() - window.width()
            )
            frame_extra_h = max(
                0, window.frameGeometry().height() - window.height()
            )
            max_width = max(
                DETACHED_MIN_WIDTH,
                available.width() - frame_extra_w,
            )
            width = max(
                DETACHED_MIN_WIDTH,
                min(max_width, window.width()),
            )
            planned.append((window, width, frame_extra_w, frame_extra_h))

        left_used = 0
        right_used = 0
        snapped = []
        floating = []
        for window, width, frame_extra_w, frame_extra_h in planned:
            min_frame_w = DETACHED_MIN_WIDTH + frame_extra_w
            preferred = (
                window.snap_side
                if window.snap_side in ("left", "right")
                else None
            )
            left_rem = left_space - left_used
            right_rem = right_space - right_used
            side = None
            if preferred == "left":
                if left_rem >= min_frame_w:
                    side = "left"
                elif right_rem >= min_frame_w:
                    side = "right"
            elif preferred == "right":
                if right_rem >= min_frame_w:
                    side = "right"
                elif left_rem >= min_frame_w:
                    side = "left"
            elif left_rem >= min_frame_w and right_rem >= min_frame_w:
                side = "left" if left_rem >= right_rem else "right"
            elif left_rem >= min_frame_w:
                side = "left"
            elif right_rem >= min_frame_w:
                side = "right"

            if side is None:
                was_free = window.snap_side == "free"
                window.snap_side = "free"
                floating.append(
                    (window, width, frame_extra_w, frame_extra_h, not was_free)
                )
                continue

            window.snap_side = side
            if autostretch:
                # При авторастягивании резервируем только минимум; итоговая
                # ширина делится поровну после распределения по сторонам.
                snapped_width = DETACHED_MIN_WIDTH
                used = min_frame_w
            else:
                remaining = left_rem if side == "left" else right_rem
                snapped_width = max(
                    DETACHED_MIN_WIDTH,
                    min(width, remaining - frame_extra_w),
                )
                used = snapped_width + frame_extra_w
            if side == "left":
                left_used += used
            else:
                right_used += used
            snapped.append(
                [window, side, snapped_width, frame_extra_w, frame_extra_h]
            )

        if autostretch and snapped:
            # Делим свободную ширину каждой стороны между её окнами:
            # каждому — минимум + равная доля остатка. Сумма рамок точно
            # равна расстоянию от края экрана до главного окна.
            for side, side_space in (
                ("left", left_space),
                ("right", right_space),
            ):
                side_items = [item for item in snapped if item[1] == side]
                if not side_items:
                    continue
                min_total = sum(
                    DETACHED_MIN_WIDTH + item[3] for item in side_items
                )
                bonus = max(0, side_space - min_total)
                count = len(side_items)
                for index, item in enumerate(side_items):
                    share = bonus // count
                    if index < bonus % count:
                        share += 1
                    item[2] = DETACHED_MIN_WIDTH + share

        cursor_left = main_frame.left()
        cursor_right = main_frame.right() + 1
        for window, side, width, _frame_extra_w, frame_extra_h in snapped:
            target_client_h = max(
                DETACHED_MIN_HEIGHT, main_frame.height() - frame_extra_h
            )
            if (
                window.width() != width
                or window.height() != target_client_h
            ):
                window.resize(width, target_client_h)
            frame_w = max(width, window.frameGeometry().width())
            frame_h = max(target_client_h, window.frameGeometry().height())
            if side == "left":
                x = cursor_left - frame_w
                x = max(avail_left, x)
                cursor_left = x
            else:
                x = cursor_right
                x = min(x, avail_left + max(0, available.width() - frame_w))
                cursor_right = x + frame_w
            y = max(
                avail_top,
                min(main_frame.top(), max(avail_top, avail_bottom - frame_h)),
            )
            if window.pos().x() != x or window.pos().y() != y:
                window.move(x, y)

        # Если у граней нет места даже на минимальную ширину (например,
        # главное окно развёрнуто), не прячем окна друг под другом: кладём
        # их каскадом внутри экрана, не растягивая на всю высоту.
        max_float_h = max(DETACHED_MIN_HEIGHT, available.height() - 64)
        for index, (
            window,
            width,
            frame_extra_w,
            frame_extra_h,
            place,
        ) in enumerate(floating):
            if not place:
                continue
            target_w = max(
                DETACHED_MIN_WIDTH,
                min(
                    width,
                    max(DETACHED_MIN_WIDTH, available.width() - frame_extra_w),
                ),
            )
            target_h = max(
                DETACHED_MIN_HEIGHT,
                min(max_float_h, main_frame.height() - frame_extra_h),
            )
            if window.width() != target_w or window.height() != target_h:
                window.resize(target_w, target_h)
            frame_w = max(target_w, window.frameGeometry().width())
            frame_h = max(target_h, window.frameGeometry().height())
            x = avail_left + 32 + index * 28
            y = avail_top + 32 + index * 28
            x = max(avail_left, min(x, avail_right - frame_w))
            y = max(avail_top, min(y, avail_bottom - frame_h))
            if window.pos().x() != x or window.pos().y() != y:
                window.move(x, y)
            # Каскадные окна могут перекрываться прилипшими — поднимаем их,
            # чтобы они не оказались спрятаны за рядом.
            window.raise_()

    def _detach_view(self, view_id: str, activate: bool = True):
        if view_id not in self._view_widgets:
            return None
        existing = self._detached_windows.get(view_id)
        if existing is not None:
            self._focus_detached(view_id)
            return existing

        widget = self._view_widgets[view_id]
        index = self._stack.indexOf(widget)
        if index < 0:
            index = self._view_indices.get(view_id, self._stack.count())
        was_current = self._stack.currentWidget() is widget
        self._stack.removeWidget(widget)

        placeholder = DetachedPlaceholder(
            self._VIEW_TITLES.get(view_id, view_id)
        )
        placeholder.return_requested.connect(
            lambda vid=view_id: self._reattach_view(vid)
        )
        self._stack.insertWidget(index, placeholder)
        self._detached_placeholders[view_id] = placeholder

        window = DetachedViewWindow(
            view_id=view_id,
            title=self._view_title(view_id),
            content=widget,
            settings=self.settings,
            always_on_top=self._always_on_top,
            parent=self,
        )
        window.closed.connect(self._on_detached_window_closed)
        window.geometry_changed.connect(self._schedule_detached_session_save)
        self._detached_windows[view_id] = window

        window.show()
        self._place_new_detached_window(window, view_id)
        if self._detached_snap:
            self._layout_snapped_windows()
        if activate:
            window.raise_()
            window.activateWindow()

        if was_current:
            self._fallback_after_detach(view_id)
        if not self._restoring_detached_session:
            self._save_detached_session()
        return window

    def _fallback_after_detach(self, view_id: str) -> None:
        if view_id in self._CHILD_VIEWS and not self._is_detached("planner"):
            self._switch_section(SECTION_PLANNER)
            return
        for index, candidate in enumerate(self._TOP_VIEWS):
            if not self._is_detached(candidate):
                self._switch_section(index)
                return
        for candidate in self._CHILD_VIEWS:
            if not self._is_detached(candidate):
                self._show_subview(candidate)
                return

    def _focus_detached(self, view_id: str) -> bool:
        window = self._detached_windows.get(view_id)
        if window is None:
            return False
        if window.isMinimized():
            window.showNormal()
        else:
            window.show()
        window.raise_()
        window.activateWindow()
        return True

    def _sender_is_detached(self) -> bool:
        sender = self.sender()
        if sender is None:
            return False
        try:
            window = sender.window()
        except (AttributeError, RuntimeError):
            return False
        return any(
            window is detached
            for detached in getattr(self, "_detached_windows", {}).values()
        )

    def _dialog_parent(self):
        """Окно-владелец для диалога, вызванного из отдельного окна."""
        sender = self.sender()
        if sender is not None:
            try:
                window = sender.window()
            except (AttributeError, RuntimeError):
                window = None
            if window is not None:
                for detached in self._detached_windows.values():
                    if window is detached:
                        return detached
        return self

    def _reattach_view(self, view_id: str, from_window: bool = False) -> None:
        window = self._detached_windows.pop(view_id, None)
        if window is None:
            return
        placeholder = self._detached_placeholders.pop(view_id, None)
        self._save_detached_geometry(view_id, window)
        widget = window.take_content()
        if widget is None:
            widget = self._view_widgets[view_id]

        previous_widget = self._stack.currentWidget()
        was_current = placeholder is not None and previous_widget is placeholder
        index = None
        if placeholder is not None:
            if placeholder.parentWidget() is self._stack:
                found = self._stack.indexOf(placeholder)
                if found >= 0:
                    self._stack.removeWidget(placeholder)
                    index = found
            placeholder.deleteLater()
        if index is None:
            index = self._view_indices.get(view_id, self._stack.count())
        index = max(0, min(index, self._stack.count()))
        self._stack.insertWidget(index, widget)
        if was_current:
            self._stack.setCurrentWidget(widget)
        elif (
            previous_widget is not None
            and self._stack.indexOf(previous_widget) >= 0
        ):
            self._stack.setCurrentWidget(previous_widget)

        # QStackedLayout не перепрятывает только что вставленную страницу,
        # если текущая не менялась. Явно оставляем видимой ровно одну
        # страницу, иначе при закрытии отдельного окна старый виджет
        # рисуется поверх текущего в своём «оконном» размере.
        current_page = self._stack.currentWidget()
        for index in range(self._stack.count()):
            page = self._stack.widget(index)
            if page is current_page:
                page.show()
            else:
                page.hide()

        if from_window:
            window.deleteLater()
        else:
            window.prepare_close()
            window.close()
            window.deleteLater()

        self._refresh_views()
        if view_id == "calendar":
            self._refresh_event_dates()
        if self._detached_snap:
            self._layout_snapped_windows()
        self._save_detached_session()

    def _on_detached_window_closed(self, view_id: str) -> None:
        if self._quitting or getattr(self, "_session_guard", False):
            return
        self._reattach_view(view_id, from_window=True)

    def _close_all_detached(self, save_geometry: bool = True) -> None:
        for timer_name in (
            "_detached_save_timer",
            "_restore_session_timer",
            "_screen_change_timer",
            "_session_guard_timer",
        ):
            timer = getattr(self, timer_name, None)
            if timer is not None:
                timer.stop()
        windows = list(self._detached_windows.items())
        if save_geometry:
            if self._detached_restore:
                self._save_detached_session()
            else:
                for view_id, window in windows:
                    self._save_detached_geometry(view_id, window)
        for _view_id, window in windows:
            window.prepare_close()
            window.hide()
            window.deleteLater()
        self._detached_windows.clear()
        for placeholder in list(self._detached_placeholders.values()):
            placeholder.deleteLater()
        self._detached_placeholders.clear()

    def _set_detached_snap(self, enabled: bool) -> None:
        enabled = bool(enabled)
        changed = enabled != self._detached_snap
        self._detached_snap = enabled
        if changed:
            self.settings.set("detached_snap", enabled)
        if hasattr(self, "_act_detached_free"):
            self._act_detached_free.setChecked(not enabled)
            self._act_detached_snap.setChecked(enabled)
        if enabled and self._detached_windows:
            main_center = self.frameGeometry().center().x()
            for window in self._detached_windows.values():
                if window.snap_side not in ("left", "right"):
                    window.snap_side = (
                        "left"
                        if window.frameGeometry().center().x() < main_center
                        else "right"
                    )
            self._layout_snapped_windows()

    def _set_detached_autostretch(self, enabled: bool) -> None:
        enabled = bool(enabled)
        changed = enabled != self._detached_autostretch
        self._detached_autostretch = enabled
        if changed:
            self.settings.set("detached_autostretch", enabled)
        if hasattr(self, "_act_detached_autostretch"):
            self._act_detached_autostretch.setChecked(enabled)
        if not enabled:
            return
        if not self._detached_snap:
            self._set_detached_snap(True)
        elif self._detached_windows:
            self._layout_snapped_windows()

    def _set_detached_restore(self, enabled: bool) -> None:
        enabled = bool(enabled)
        changed = enabled != self._detached_restore
        self._detached_restore = enabled
        if changed:
            self.settings.set("detached_restore", enabled)
        if hasattr(self, "_act_detached_restore"):
            self._act_detached_restore.setChecked(enabled)
        if enabled:
            self._save_detached_session()
        else:
            timer = getattr(self, "_detached_save_timer", None)
            if timer is not None:
                timer.stop()

    def _show_subview(self, view_id: str) -> None:
        self._section.setCurrentIndex(SECTION_PLANNER)
        widget = self._view_widgets[view_id]
        self._stack.setCurrentWidget(widget)
        if hasattr(widget, "refresh"):
            widget.refresh()

    def _back_to_planner(self) -> None:
        sender = self.sender()
        detached_id = None
        if sender is not None:
            try:
                sender_window = sender.window()
            except (AttributeError, RuntimeError):
                sender_window = None
            for vid, window in self._detached_windows.items():
                if sender_window is window:
                    detached_id = vid
                    break
        if detached_id in self._CHILD_VIEWS:
            self._reattach_view(detached_id)
        if self._is_detached("planner"):
            self._focus_detached("planner")
        else:
            self._section.setCurrentIndex(SECTION_PLANNER)
            self._stack.setCurrentWidget(self._planner_widget)

    # ─── Меню ───────────────────────────────────────────────────────────────

    def _build_menu(self) -> None:
        t = get_palette(self._theme)
        self._app_menu = QMenu(self)

        act_new = QAction(make_icon("plus", t["text_muted"], 15), tr("Новое событие"), self)
        act_new.setShortcut(QKeySequence("Ctrl+N"))
        act_new.triggered.connect(self._new_event)
        self._app_menu.addAction(act_new)
        self.addAction(act_new)

        self._app_menu.addSeparator()

        act_import_ics = QAction(
            make_icon("import", t["text_muted"], 15), tr("Импорт календаря (.ics)…"), self
        )
        act_import_ics.triggered.connect(self._import_ics)
        self._app_menu.addAction(act_import_ics)
        self.addAction(act_import_ics)

        act_import = QAction(
            make_icon("import", t["text_muted"], 15), tr("Импорт данных (.json)…"), self
        )
        act_import.triggered.connect(self._import)
        self._app_menu.addAction(act_import)
        self.addAction(act_import)

        act_export = QAction(
            make_icon("export", t["text_muted"], 15), tr("Экспорт данных…"), self
        )
        act_export.triggered.connect(self._export)
        self._app_menu.addAction(act_export)
        self.addAction(act_export)

        act_import_sp = QAction(
            make_icon("import", t["text_muted"], 15), tr("Импорт с телефона (.sp)…"), self
        )
        act_import_sp.triggered.connect(self._import_sp)
        self._app_menu.addAction(act_import_sp)
        self.addAction(act_import_sp)

        act_export_sp = QAction(
            make_icon("export", t["text_muted"], 15), tr("Экспорт для Android (.sp)…"), self
        )
        act_export_sp.triggered.connect(self._export_sp)
        self._app_menu.addAction(act_export_sp)
        self.addAction(act_export_sp)

        self._app_menu.addSeparator()

        self._templates_menu = self._app_menu.addMenu(tr("Шаблоны"))
        self._templates_menu.setIcon(make_icon("sparkle", t["text_muted"], 15))
        self._templates_menu.aboutToShow.connect(self._rebuild_templates_menu)

        act_plan_day = QAction(
            make_icon("calendar", t["accent"], 15),
            tr("Разложить день по часам"),
            self,
        )
        act_plan_day.triggered.connect(self._plan_day)
        self._app_menu.addAction(act_plan_day)
        self.addAction(act_plan_day)

        self._app_menu.addSeparator()

        self._holidays_menu = self._app_menu.addMenu(tr("Праздники"))
        self._holidays_menu.setIcon(make_icon("calendar", t["text_muted"], 15))
        act_manage_holidays = QAction(
            tr("Управление праздниками…"), self
        )
        act_manage_holidays.triggered.connect(self._open_holidays_dialog)
        self._holidays_menu.addAction(act_manage_holidays)
        act_update_holidays = QAction(tr("Обновить праздники"), self)
        act_update_holidays.triggered.connect(self._update_holidays_quick)
        self._holidays_menu.addAction(act_update_holidays)

        sun_menu = self._app_menu.addMenu(tr("Солнце"))
        sun_menu.setIcon(make_icon("sun", t["weekend"], 15))
        self._act_sun = QAction(tr("Показывать восход и закат"), self, checkable=True)
        self._act_sun.setChecked(self.settings.get("sun_enabled", True))
        self._act_sun.triggered.connect(self._toggle_sun)
        sun_menu.addAction(self._act_sun)
        act_sun_setup = QAction(tr("Настроить город и пояс…"), self)
        act_sun_setup.triggered.connect(self._edit_sun)
        sun_menu.addAction(act_sun_setup)

        self._act_autostart = None
        if sys.platform == "win32":
            from .autostart import is_enabled as _autostart_enabled

            self._act_autostart = QAction(
                tr("Автозагрузка при входе"), self, checkable=True
            )
            self._act_autostart.setChecked(_autostart_enabled())
            self._act_autostart.setToolTip(
                tr("Задача в Планировщике Windows; путь к .exe проверяется "
                "при включении")
            )
            self._act_autostart.triggered.connect(self._toggle_autostart)
            self._app_menu.addAction(self._act_autostart)

        notif_menu = self._app_menu.addMenu(tr("Уведомления"))
        notif_menu.setIcon(make_icon("bell", t["text_muted"], 15))
        self._act_notif = QAction(tr("Уведомления включены"), self, checkable=True)
        self._act_notif.setChecked(self.settings.get("notification_enabled", True))
        self._act_notif.triggered.connect(self._toggle_notifications)
        notif_menu.addAction(self._act_notif)

        self._act_sound = QAction(tr("Звук уведомлений"), self, checkable=True)
        self._act_sound.setChecked(self.settings.get("sound_enabled", True))
        self._act_sound.triggered.connect(self._toggle_sound)
        notif_menu.addAction(self._act_sound)

        self._act_sound_choice = QAction(self)
        self._update_sound_action()
        self._act_sound_choice.triggered.connect(self._open_sound_picker)
        notif_menu.addAction(self._act_sound_choice)

        repeat_menu = notif_menu.addMenu(tr("Повтор сигнала"))
        self._sound_repeat_group = QActionGroup(self)
        self._sound_repeat_group.setExclusive(True)
        self._sound_repeat_actions = {}
        try:
            repeat_value = int(self.settings.get(
                "sound_repeat_count", SOUND_REPEAT_DEFAULT
            ))
        except (TypeError, ValueError):
            repeat_value = SOUND_REPEAT_DEFAULT
        if repeat_value not in SOUND_REPEAT_OPTIONS:
            repeat_value = SOUND_REPEAT_DEFAULT
        for count in SOUND_REPEAT_OPTIONS:
            word = _sound_repeat_word(count)
            action = QAction(
                f"{count} {word}",
                self,
                checkable=True,
            )
            action.setChecked(count == repeat_value)
            action.triggered.connect(
                lambda checked=False, value=count: self._set_sound_repeat(value)
            )
            self._sound_repeat_group.addAction(action)
            self._sound_repeat_actions[count] = action
            repeat_menu.addAction(action)

        self._act_repeat_sound = QAction(
            tr("Повторять звук, пока карточка открыта"), self, checkable=True
        )
        self._act_repeat_sound.setChecked(
            self.settings.get("notification_repeat_sound", True)
        )
        self._act_repeat_sound.triggered.connect(self._toggle_repeat_sound)
        notif_menu.addAction(self._act_repeat_sound)

        act_test_sound = QAction(tr("Проверить звук"), self)
        act_test_sound.triggered.connect(self._test_sound)
        notif_menu.addAction(act_test_sound)

        notif_menu.addSeparator()
        self._act_conflict = QAction(
            tr("Проверять конфликты времени"), self, checkable=True
        )
        self._act_conflict.setChecked(
            self.settings.get("conflict_check_enabled", True)
        )
        self._act_conflict.triggered.connect(self._toggle_conflicts)
        notif_menu.addAction(self._act_conflict)

        self._act_buffer = QAction(self)
        self._update_buffer_action()
        self._act_buffer.triggered.connect(self._edit_buffer)
        notif_menu.addAction(self._act_buffer)

        notif_menu.addSeparator()
        act_test = QAction(tr("Тест уведомления"), self)
        act_test.setShortcut(QKeySequence("Ctrl+T"))
        act_test.triggered.connect(self._test_notification)
        notif_menu.addAction(act_test)
        self.addAction(act_test)

        ntp_menu = self._app_menu.addMenu(tr("Точное время (NTP)"))
        ntp_menu.setIcon(make_icon("clock", t["text_muted"], 15))
        self._act_ntp_enabled = QAction(
            tr("Проверять точное время"), self, checkable=True
        )
        self._act_ntp_enabled.setChecked(
            bool(self.settings.get("ntp_enabled", True))
        )
        self._act_ntp_enabled.triggered.connect(self._toggle_ntp)
        ntp_menu.addAction(self._act_ntp_enabled)

        self._act_ntp_daily = QAction(
            tr("Раз в день"), self, checkable=True
        )
        self._act_ntp_daily.setChecked(
            bool(self.settings.get("ntp_daily", True))
        )
        self._act_ntp_daily.triggered.connect(self._toggle_ntp_daily)
        self._act_ntp_daily.setEnabled(self._act_ntp_enabled.isChecked())
        ntp_menu.addAction(self._act_ntp_daily)

        act_ntp_now = QAction(tr("Проверить сейчас"), self)
        act_ntp_now.triggered.connect(lambda: self._check_ntp(manual=True))
        ntp_menu.addAction(act_ntp_now)

        self._act_ntp_server = QAction(self)
        self._update_ntp_server_action()
        self._act_ntp_server.triggered.connect(self._edit_ntp_server)
        ntp_menu.addAction(self._act_ntp_server)

        self._app_menu.addSeparator()

        # Локальный API и плагины
        api_menu = self._app_menu.addMenu(tr("Локальный API"))
        api_menu.setIcon(make_icon("globe", t["text_muted"], 15))
        self._act_api = QAction(
            tr("Включить API на 127.0.0.1"), self, checkable=True
        )
        self._act_api.setChecked(self.settings.get("api_enabled", False))
        self._act_api.triggered.connect(self._toggle_api)
        api_menu.addAction(self._act_api)
        self._act_api_info = QAction(tr("Адрес и токен…"), self)
        self._act_api_info.triggered.connect(self._show_api_info)
        api_menu.addAction(self._act_api_info)

        act_sync = QAction(tr("Синхронизация с Android…"), self)
        act_sync.setIcon(make_icon("globe", t["text_muted"], 15))
        act_sync.triggered.connect(self._open_sync_dialog)
        self._app_menu.addAction(act_sync)

        self._plugins_menu = self._app_menu.addMenu(tr("Плагины"))
        self._plugins_menu.setIcon(make_icon("sparkle", t["text_muted"], 15))
        self._act_plugins = QAction(
            tr("Разрешить локальные плагины"), self, checkable=True
        )
        self._act_plugins.setChecked(
            self.settings.get("plugins_enabled", False)
        )
        self._act_plugins.triggered.connect(self._toggle_plugins)
        self._plugins_menu.addAction(self._act_plugins)
        act_plugin_folder = QAction(tr("Открыть папку плагинов"), self)
        act_plugin_folder.triggered.connect(self._open_plugins_folder)
        self._plugins_menu.addAction(act_plugin_folder)
        act_plugin_reload = QAction(tr("Перезагрузить плагины"), self)
        act_plugin_reload.triggered.connect(self._reload_plugins)
        self._plugins_menu.addAction(act_plugin_reload)
        self._plugins_menu.addSeparator()
        self._plugin_actions_menu = self._plugins_menu.addMenu(tr("Действия"))
        self._plugin_actions_menu.aboutToShow.connect(
            self._rebuild_plugin_actions
        )

        self._app_menu.addSeparator()

        window_menu = self._app_menu.addMenu(tr("Окно"))
        window_menu.setIcon(make_icon("pin", t["text_muted"], 15))
        self._act_taskbar = QAction(
            tr("Показывать иконку на панели задач"), self, checkable=True
        )
        self._act_taskbar.setChecked(self._show_taskbar_icon)
        self._act_taskbar.setToolTip(
            tr("Выключите, чтобы окно оставалось виджетом без кнопки в панели задач")
        )
        self._act_taskbar.triggered.connect(self._toggle_taskbar)
        window_menu.addAction(self._act_taskbar)

        self._scale_menu = window_menu.addMenu(tr("Масштаб интерфейса"))
        scale_group = QActionGroup(self)
        scale_group.setExclusive(True)
        current_scale = normalized_scale(self.settings.get("ui_scale", 100))
        self._scale_actions = {}
        for percent in UI_SCALE_OPTIONS:
            action = QAction(f"{percent}%", self, checkable=True)
            action.setChecked(percent == current_scale)
            action.triggered.connect(
                lambda checked=False, value=percent:
                self._set_ui_scale(value)
            )
            scale_group.addAction(action)
            self._scale_menu.addAction(action)
            self._scale_actions[percent] = action
        self._scale_menu.addSeparator()
        scale_hint = QAction(tr("Применяется после перезапуска"), self)
        scale_hint.setEnabled(False)
        self._scale_menu.addAction(scale_hint)

        window_menu.addSeparator()
        self._act_tooltips = QAction(
            tr("Показывать подсказки при наведении"), self, checkable=True
        )
        self._act_tooltips.setChecked(
            bool(self.settings.get("tooltips_enabled", True))
        )
        self._act_tooltips.setToolTip(
            tr("Всплывающий текст над заметками, событиями и кнопками")
        )
        self._act_tooltips.triggered.connect(self._toggle_tooltips)
        window_menu.addAction(self._act_tooltips)

        window_menu.addSeparator()
        detached_menu = window_menu.addMenu(tr("Отдельные окна"))
        detached_menu.setIcon(make_icon("calendar", t["text_muted"], 15))
        self._detached_mode_group = QActionGroup(self)
        self._detached_mode_group.setExclusive(True)
        self._act_detached_free = QAction(
            tr("Свободно"), self, checkable=True
        )
        self._act_detached_free.setChecked(not self._detached_snap)
        self._act_detached_free.setToolTip(
            tr("Окна открываются отдельно и остаются там, где их поставили")
        )
        self._act_detached_free.triggered.connect(
            lambda checked=False: self._set_detached_snap(False)
        )
        self._detached_mode_group.addAction(self._act_detached_free)
        detached_menu.addAction(self._act_detached_free)

        self._act_detached_snap = QAction(
            tr("Прилипать к главному окну"), self, checkable=True
        )
        self._act_detached_snap.setChecked(self._detached_snap)
        self._act_detached_snap.setToolTip(
            tr("Окна прилипают к грани главного окна и меняют высоту вместе с ним")
        )
        self._act_detached_snap.triggered.connect(
            lambda checked=False: self._set_detached_snap(True)
        )
        self._detached_mode_group.addAction(self._act_detached_snap)
        detached_menu.addAction(self._act_detached_snap)
        detached_menu.addSeparator()
        self._act_detached_autostretch = QAction(
            tr("Авторастягивание окон"), self, checkable=True
        )
        self._act_detached_autostretch.setChecked(self._detached_autostretch)
        self._act_detached_autostretch.setToolTip(
            tr(
                "Растягивает открытые окна по свободной ширине экрана "
                "(режим прилипания)"
            )
        )
        self._act_detached_autostretch.triggered.connect(
            lambda checked=False: self._set_detached_autostretch(bool(checked))
        )
        detached_menu.addAction(self._act_detached_autostretch)

        self._act_detached_restore = QAction(
            tr("Сохранять открытые окна"), self, checkable=True
        )
        self._act_detached_restore.setChecked(self._detached_restore)
        self._act_detached_restore.setToolTip(
            tr(
                "При следующем запуске открыть те же окна с их "
                "положением и размером"
            )
        )
        self._act_detached_restore.triggered.connect(
            lambda checked=False: self._set_detached_restore(bool(checked))
        )
        detached_menu.addAction(self._act_detached_restore)
        detached_menu.addSeparator()
        hint = QAction(tr("Колёсико мыши на кнопке раздела"), self)
        hint.setEnabled(False)
        detached_menu.addAction(hint)

        self._app_menu.addSeparator()

        language_menu = self._app_menu.addMenu(tr("Язык"))
        language_menu.setIcon(make_icon("globe", t["text_muted"], 15))
        self._language_group = QActionGroup(self)
        self._language_group.setExclusive(True)
        self._language_actions = {}
        active_language = self._language_setting
        for value in ("en", "ru", "system"):
            if value == "system":
                label = tr("Системный язык")
            else:
                label = LANGUAGE_LABELS[value]
            action = QAction(label, self, checkable=True)
            action.setChecked(value == active_language)
            action.triggered.connect(
                lambda checked=False, v=value: self._set_language_setting(v)
            )
            self._language_group.addAction(action)
            language_menu.addAction(action)
            self._language_actions[value] = action

        self._app_menu.addSeparator()

        act_theme = QAction(
            make_icon("sparkle", t["accent"], 15), tr("Оттенки и точки…"), self
        )
        act_theme.triggered.connect(self._open_theme_dialog)
        self._app_menu.addAction(act_theme)

        act_faq = QAction(
            make_icon("info", t["text_muted"], 15),
            tr("FAQ, API и плагины…"),
            self,
        )
        act_faq.triggered.connect(self._open_faq)
        self._app_menu.addAction(act_faq)

        act_donate = QAction(
            make_icon("sparkle", t["accent"], 15),
            tr("Поддержать проект…"),
            self,
        )
        act_donate.triggered.connect(self._open_donate)
        self._app_menu.addAction(act_donate)

        act_about = QAction(
            make_icon("info", t["text_muted"], 15), tr("О программе"), self
        )
        act_about.triggered.connect(self._show_about)
        self._app_menu.addAction(act_about)

        act_quit = QAction(
            make_icon("power", t["text_muted"], 15), tr("Выход"), self
        )
        act_quit.setShortcut(QKeySequence("Ctrl+Q"))
        act_quit.triggered.connect(self._quit)
        self._app_menu.addAction(act_quit)
        self.addAction(act_quit)

    def _setup_shortcuts(self) -> None:
        sc1 = QShortcut(QKeySequence("Ctrl+1"), self)
        sc1.activated.connect(lambda: self._switch_section(SECTION_CALENDAR))
        sc2 = QShortcut(QKeySequence("Ctrl+2"), self)
        sc2.activated.connect(lambda: self._switch_section(SECTION_PLANNER))
        sc3 = QShortcut(QKeySequence("Ctrl+3"), self)
        sc3.activated.connect(lambda: self._switch_section(SECTION_NOTES))
        sc4 = QShortcut(QKeySequence("Ctrl+4"), self)
        sc4.activated.connect(lambda: self._switch_section(SECTION_TIME))
        sc_habits = QShortcut(QKeySequence("Ctrl+5"), self)
        sc_habits.activated.connect(self._show_habits)
        sc_payments = QShortcut(QKeySequence("Ctrl+6"), self)
        sc_payments.activated.connect(self._show_payments)
        sc_important = QShortcut(QKeySequence("Ctrl+7"), self)
        sc_important.activated.connect(self._show_important)
        sc_delivery = QShortcut(QKeySequence("Ctrl+8"), self)
        sc_delivery.activated.connect(self._show_delivery)
        sc_find = QShortcut(QKeySequence("Ctrl+F"), self)
        sc_find.activated.connect(self._focus_quick_add)
        sc_search = QShortcut(QKeySequence("Ctrl+Shift+F"), self)
        sc_search.activated.connect(self._focus_search)

    def _show_app_menu(self) -> None:
        pos = self._menu_btn.mapToGlobal(QPoint(0, self._menu_btn.height() + 4))
        self._app_menu.exec(pos)

    # ─── Трей ───────────────────────────────────────────────────────────────

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = None
            self._act_taskbar.setEnabled(False)
            self._act_taskbar.setChecked(True)
            return

        icon_path = get_icon_path("app_icon.png")
        if not os.path.exists(icon_path):
            self._tray = None
            self._act_taskbar.setEnabled(False)
            self._act_taskbar.setChecked(True)
            return

        self._tray = QSystemTrayIcon(QIcon(icon_path), self)
        tray_menu = QMenu()

        act_show = QAction(tr("Показать"), self)
        act_show.triggered.connect(self.show_and_raise)
        tray_menu.addAction(act_show)

        act_new = QAction(tr("Новое событие"), self)
        act_new.triggered.connect(self._new_event)
        tray_menu.addAction(act_new)

        act_test = QAction(tr("Тест уведомления"), self)
        act_test.triggered.connect(self._test_notification)
        tray_menu.addAction(act_test)

        tray_menu.addSeparator()

        tray_menu.addAction(self._act_taskbar)
        act_hide = QAction(tr("Свернуть в трей"), self)
        act_hide.triggered.connect(self.hide)
        tray_menu.addAction(act_hide)

        tray_menu.addSeparator()

        act_quit = QAction(tr("Выход"), self)
        act_quit.triggered.connect(self._quit)
        tray_menu.addAction(act_quit)

        self._tray.setContextMenu(tray_menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.setToolTip(APP_NAME)
        app = QApplication.instance()
        if app is not None:
            # Закрытие отдельного окна при скрытом главном (или его самого)
            # не должно завершать приложение, пока живёт иконка трея.
            app.setQuitOnLastWindowClosed(False)
        self._tray.show()

    def _setup_notifications(self) -> None:
        if self._smoke_test:
            self._notif_manager = None
            return
        if self.settings.get("notification_enabled", True):
            self._notif_manager = NotificationManager(
                storage=self.storage,
                theme=self._theme,
                parent=self,
                settings=self.settings,
            )
            self._notif_manager.changed.connect(self._refresh_views)
        else:
            self._notif_manager = None

    def _setup_integrations(self) -> None:
        self._sync_dialog = None
        self._sync_server = None
        self._api_server = ApiServer(
            self.storage, self.settings, parent=self
        )
        self._api_server.changed.connect(self._on_event_changed)
        if self.settings.get("api_enabled", False) and not self._smoke_test:
            ok, _message = self._api_server.start()
            if not ok:
                self.settings.set("api_enabled", False)
                self._act_api.setChecked(False)
        self._update_sync_button()
        if not self._smoke_test and self.settings.get("sync_auto_start", False):
            QTimer.singleShot(0, self._auto_start_sync)

        self._plugin_manager = PluginManager(
            self.storage, self.settings, self, parent=self
        )
        if self.settings.get("plugins_enabled", False):
            self._plugin_manager.load()

    # ─── Действия ────────────────────────────────────────────────────────────

    def _switch_section(self, index: int) -> None:
        self._section.setCurrentIndex(index, emit=True)

    def _stack_set_index(self, index: int) -> None:
        if 0 <= index < len(self._TOP_VIEWS):
            view_id = self._TOP_VIEWS[index]
            if self._is_detached(view_id):
                anchor = self._stack.currentIndex()
                if not (0 <= anchor < len(self._TOP_VIEWS)):
                    anchor = SECTION_PLANNER
                self._focus_detached(view_id)
                self._section.setCurrentIndex(anchor, emit=False)
                return
        self._stack.setCurrentIndex(index)

    def _show_habits(self) -> None:
        if self._is_detached("habits"):
            self._focus_detached("habits")
            return
        if self._sender_is_detached():
            self._detach_view("habits")
            return
        self._show_subview("habits")

    def _show_payments(self) -> None:
        if self._is_detached("payments"):
            self._focus_detached("payments")
            return
        if self._sender_is_detached():
            self._detach_view("payments")
            return
        self._show_subview("payments")

    def _show_important(self) -> None:
        if self._is_detached("important"):
            self._focus_detached("important")
            return
        if self._sender_is_detached():
            self._detach_view("important")
            return
        self._show_subview("important")

    def _show_delivery(self) -> None:
        if self._is_detached("delivery"):
            self._focus_detached("delivery")
            return
        if self._sender_is_detached():
            self._detach_view("delivery")
            return
        self._show_subview("delivery")

    def _edit_delivery_plan(self, plan_id: str) -> None:
        plan = self.storage.deliveries.get(plan_id)
        if plan is None:
            return
        from .delivery_dialog import DeliveryPlanDialog

        parent = self._dialog_parent()
        if parent is self:
            self._show_delivery()
        dialog = DeliveryPlanDialog(
            self.storage, self._theme, plan=plan, parent=parent
        )
        if dialog.exec() and dialog.result_plan is not None:
            self._delivery_widget.refresh()
            self._on_event_changed()

    def _apply_tooltip_gate(self) -> None:
        app = QApplication.instance()
        if app is None:
            return
        app.removeEventFilter(self._tooltip_gate)
        if not self._tooltip_gate.enabled:
            app.installEventFilter(self._tooltip_gate)

    def _toggle_tooltips(self, checked: bool) -> None:
        self._tooltip_gate.enabled = bool(checked)
        self.settings.set("tooltips_enabled", bool(checked))
        self._apply_tooltip_gate()

    def _focus_quick_add(self) -> None:
        if self._stack.currentIndex() == SECTION_CALENDAR:
            self._day_events._quick_input.setFocus()
        elif self._stack.currentIndex() == SECTION_PLANNER:
            self._planner_widget._quick_input.setFocus()

    def _focus_search(self) -> None:
        self._switch_section(SECTION_PLANNER)
        if not self._planner_widget._search_btn.isChecked():
            self._planner_widget._search_btn.setChecked(True)
        self._planner_widget._search_input.setFocus()
        self._planner_widget._search_input.selectAll()

    def _new_event(self) -> None:
        from .event_dialog import EventDialog

        default = self._calendar.selected_date or date.today().isoformat()
        dlg = EventDialog(default_date=default, parent=self)
        if dlg.exec() and dlg.result_event:
            ev = dlg.result_event
            allowed, _note = confirm_conflicts(
                self, self.storage, ev, self.settings
            )
            if not allowed:
                return
            self.storage.add(ev)
            self._on_event_changed()
            if ev.date:
                self._focus_date(ev.date)
            self._toast(tr("Событие добавлено"))

    def _on_date_selected(self, date_str: str) -> None:
        self._day_events.load_date(date_str)

    def _focus_date(self, date_str: str) -> None:
        self._switch_section(SECTION_CALENDAR)
        self._calendar.focus_date(date_str)

    def _on_month_changed(self, year: int, month: int) -> None:
        self._refresh_event_dates()

    def _on_calendar_year_mode(self, year_mode: bool) -> None:
        if year_mode:
            self._day_events.hide()
            self._splitter.setHandleWidth(0)
            self._calendar_scroll.verticalScrollBar().setValue(0)
        else:
            self._day_events.show()
            locked = bool(self.settings.get("calendar_resize_locked", False))
            self._splitter.setHandleWidth(0 if locked else 8)

    def _on_calendar_mode_changed(self, mode: str) -> None:
        self.settings.set("calendar_mode", mode)
        self._calendar_fit_step = 0
        if mode == "year":
            return
        # У 1м и 3м своя запомненная высота; при первом переключении
        # подгоняем полосу точно по нижней границе месяцев.
        QTimer.singleShot(0, self._restore_calendar_layout)

    def _on_calendar_range_changed(self, start: str, end: str) -> None:
        dates = self.storage.event_dates_between(start, end)
        self._calendar.update_event_dates(dates)

    def _refresh_views(self) -> None:
        """Обновить все разделы после изменения данных без тоста."""
        self._refresh_event_dates()
        self._day_events.refresh()
        self._planner_widget.refresh()
        self._habits_widget.refresh()
        self._payments_widget.refresh()
        self._important_widget.refresh()
        self._delivery_widget.refresh()

    def _on_event_changed(self) -> None:
        self._refresh_views()
        self._toast(tr("Сохранено"))

    def _refresh_event_dates(self) -> None:
        try:
            start, end = self._calendar.visible_range()
            dates: Set[str] = self.storage.event_dates_between(start, end)
            self._calendar.update_event_dates(dates)
        except Exception:
            self._calendar.update_event_dates(set())

    def _on_timer_finished(self, message: str) -> None:
        popup = TimerPopup(
            message=message,
            on_extend=self._time_widget.extend_current,
            theme=self._theme,
            sound_player=get_sound_player(self.settings),
            parent=None,
        )
        popup.show()
        self._toast(message)
        if getattr(self, "_tray", None):
            try:
                self._tray.showMessage(
                    APP_NAME, message, QSystemTrayIcon.Information, 4000
                )
            except Exception:
                pass

    def _start_event_timer(self, event_id: str) -> None:
        event = self.storage.get(event_id)
        if not event:
            return
        self._switch_section(SECTION_TIME)
        self._time_widget.start_timer_for_event(event)
        self._toast(tr("Таймер: {title}").format(title=event.title))

    def _on_focus_mode(self, active: bool) -> None:
        if getattr(self, "_notif_manager", None):
            self._notif_manager.paused = bool(active)
        self._toast(
            tr("Не беспокоить: включено") if active else tr("Не беспокоить: выключено")
        )

    def _plan_day(self) -> None:
        self._switch_section(SECTION_PLANNER)
        self._planner_widget._plan_day()

    def _update_pin_tooltip(self) -> None:
        self._pin_btn.setToolTip(
            tr("Поверх всех окон: включено") if self._always_on_top
            else tr("Поверх всех окон: выключено")
        )

    def _toggle_pin(self, checked: bool) -> None:
        self._always_on_top = bool(checked)
        self.settings.set("always_on_top", self._always_on_top)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self._always_on_top)
        for window in list(self._detached_windows.values()):
            window.set_always_on_top(self._always_on_top)
        self._update_pin_tooltip()
        self.show()
        if self._always_on_top:
            self.raise_()
        self._apply_taskbar_visibility()

    # ─── Панель задач и масштаб ─────────────────────────────────────────────

    def _toggle_taskbar(self, checked: bool) -> None:
        self._show_taskbar_icon = bool(checked)
        self.settings.set("show_taskbar_icon", self._show_taskbar_icon)
        self._act_taskbar.setChecked(self._show_taskbar_icon)
        self._apply_taskbar_visibility()
        self._toast(
            tr("Иконка на панели задач включена") if checked
            else tr("Окно без иконки на панели задач")
        )

    def _apply_taskbar_visibility(self) -> None:
        if self._smoke_test:
            return
        # Без трея выключенная иконка сделала бы свёрнутое окно недоступным.
        show = self._show_taskbar_icon or getattr(self, "_tray", None) is None
        apply_taskbar_icon(int(self.winId()), show)

    def _set_ui_scale(self, percent: int) -> None:
        value = normalized_scale(percent)
        current = normalized_scale(self.settings.get("ui_scale", 100))
        for option, action in self._scale_actions.items():
            action.setChecked(option == value)
        if value == current:
            return
        self.settings.set("ui_scale", value)

        box = QMessageBox(self)
        box.setWindowTitle(tr("Масштаб интерфейса"))
        box.setIcon(QMessageBox.Information)
        box.setText(tr("Масштаб {value}% применится после перезапуска.").format(value=value))
        box.setInformativeText(
            tr("Перезапустить приложение сейчас? Данные не потеряются.")
        )
        restart = box.addButton(tr("Перезапустить"), QMessageBox.AcceptRole)
        box.addButton(tr("Позже"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is restart:
            self._restart_app()

    def _restart_app(self) -> None:
        from PySide6.QtCore import QProcess, QProcessEnvironment

        from .restart_env import clean_restart_environment

        if getattr(sys, "frozen", False):
            program = sys.executable
            arguments = []
            workdir = os.path.dirname(sys.executable)
        else:
            program = sys.executable
            arguments = [os.path.abspath(sys.argv[0])]
            workdir = os.path.dirname(os.path.abspath(sys.argv[0]))

        process = QProcess()
        process.setProgram(program)
        process.setArguments(arguments)
        process.setWorkingDirectory(workdir)
        # PyInstaller onefile: не наследовать _PYI_*/_MEI* родителя, иначе
        # новый процесс переиспользует удаляемую временную папку.
        child_env = QProcessEnvironment()
        for key, value in clean_restart_environment().items():
            child_env.insert(key, value)
        process.setProcessEnvironment(child_env)
        if not process.startDetached():
            QMessageBox.warning(
                self, tr("Масштаб интерфейса"),
                tr("Не удалось перезапустить приложение. "
                "Закройте и откройте его вручную."),
            )
            return
        self._quit()

    def _set_country(self, country: str) -> None:
        """Compatibility helper: enable an offline country pack."""
        code = str(country or "BY").upper()
        self._country = code
        self.settings.set("country", code)
        try:
            self._holiday_store.enable_country(code)
        except Exception:
            pass
        self._refresh_holidays()

    def _refresh_holidays(self) -> None:
        if hasattr(self, "_calendar"):
            self._calendar.refresh_holidays()
        if hasattr(self, "_day_events"):
            self._day_events.refresh()

    def _open_holidays_dialog(self) -> None:
        from .holidays_dialog import HolidaysDialog

        dialog = HolidaysDialog(
            self._holiday_store,
            theme=self._theme,
            parent=self,
            on_changed=self._refresh_holidays,
        )
        dialog.exec()
        self._refresh_holidays()

    def _update_holidays_quick(self) -> None:
        updated, errors = self._holiday_store.update_all()
        self._refresh_holidays()
        if errors:
            QMessageBox.warning(
                self,
                tr("Праздники"),
                tr("Ошибки обновления:") + "\n" + "\n".join(errors),
            )
        else:
            self._toast(tr("Праздники обновлены"))

    def _set_language_setting(self, value: str, restart: bool = True) -> None:
        setting = str(value or LANGUAGE_SETTING_DEFAULT)
        if setting not in ("en", "ru", "system"):
            setting = LANGUAGE_SETTING_DEFAULT
        self._language_setting = setting
        self.settings.set("language", setting)
        set_language(resolve_language(setting))
        for option, action in getattr(self, "_language_actions", {}).items():
            action.setChecked(option == setting)
        if restart:
            self._restart_app()

    def _toggle_sun(self, enabled: bool) -> None:
        self.settings.set("sun_enabled", bool(enabled))
        self._day_events.refresh()

    def _edit_sun(self) -> None:
        from .sun_dialog import SunSettingsDialog

        dlg = SunSettingsDialog(self.settings, parent=self)
        if dlg.exec():
            self._act_sun.setChecked(self.settings.get("sun_enabled", True))
            self._day_events.refresh()

    def _toggle_autostart(self, checked: bool) -> None:
        from . import autostart

        ok, message = autostart.enable() if checked else autostart.disable()
        if ok:
            self._toast(message)
        else:
            self._act_autostart.setChecked(not checked)
            QMessageBox.warning(self, tr("Автозагрузка"), message)

    # ─── Звук, конфликты, шаблоны ───────────────────────────────────────────

    def _toggle_sound(self, checked: bool) -> None:
        self.settings.set("sound_enabled", bool(checked))
        self._act_sound.setChecked(bool(checked))
        self._toast(tr("Звук включён") if checked else tr("Звук выключен"))

    def _toggle_repeat_sound(self, checked: bool) -> None:
        self.settings.set("notification_repeat_sound", bool(checked))
        self._act_repeat_sound.setChecked(bool(checked))

    def _set_sound_repeat(self, count: int) -> None:
        if count not in SOUND_REPEAT_OPTIONS:
            return
        self.settings.set("sound_repeat_count", int(count))
        action = getattr(self, "_sound_repeat_actions", {}).get(count)
        if action is not None:
            action.setChecked(True)
        word = _sound_repeat_word(count)
        self._toast(
            tr("Сигнал повторяется {count} {word}").format(count=count, word=word)
        )

    def _test_sound(self) -> None:
        player = get_sound_player(self.settings)
        if player.play(force=True):
            self._toast(tr("Звук проигран"))
        else:
            self._toast(tr("Звук недоступен"))

    def _update_sound_action(self) -> None:
        sound_id = str(self.settings.get("sound_choice", DEFAULT_SOUND))
        name = SOUND_NAMES.get(sound_id, SOUND_NAMES[DEFAULT_SOUND])
        self._act_sound_choice.setText(
            tr("Звук уведомления: {name}…").format(name=tr(name))
        )

    def _open_sound_picker(self) -> None:
        from .sound_dialog import SoundPickerDialog

        dialog = SoundPickerDialog(self.settings, parent=self)
        dialog.exec()
        self._update_sound_action()

    def _select_sound(self, sound_id: str) -> None:
        if sound_id not in SOUND_NAMES:
            return
        self.settings.set("sound_choice", sound_id)
        if hasattr(self, "_act_sound_choice"):
            self._update_sound_action()
        player = get_sound_player(self.settings)
        player.play(sound_id, force=True)
        self._toast(tr("Звук: {name}").format(name=tr(SOUND_NAMES[sound_id])))

    def _toggle_conflicts(self, checked: bool) -> None:
        self.settings.set("conflict_check_enabled", bool(checked))
        self._toast(
            tr("Проверка конфликтов включена") if checked
            else tr("Проверка конфликтов выключена")
        )

    def _update_buffer_action(self) -> None:
        try:
            minutes = int(self.settings.get("conflict_buffer_minutes", 15))
        except (TypeError, ValueError):
            minutes = 15
        self._act_buffer.setText(
            tr("Буфер между встречами: {minutes} мин").format(minutes=minutes)
        )

    def _edit_buffer(self) -> None:
        choices = ["0", "5", "10", "15", "30", "60"]
        current = str(self.settings.get("conflict_buffer_minutes", 15))
        value, ok = QInputDialog.getItem(
            self, tr("Буфер между встречами"),
            tr("Минимум минут между встречами:"), choices,
            choices.index(current) if current in choices else 3,
            False,
        )
        if not ok:
            return
        self.settings.set("conflict_buffer_minutes", int(value))
        self._update_buffer_action()
        self._toast(tr("Буфер: {minutes} мин").format(minutes=value))

    def _rebuild_templates_menu(self) -> None:
        menu = self._templates_menu
        menu.clear()
        templates = self._template_store.all()
        if not templates:
            empty = QAction(tr("Нет шаблонов"), self)
            empty.setEnabled(False)
            menu.addAction(empty)
        for template in templates:
            submenu = menu.addMenu(template.name)
            submenu.setToolTip(preview_template(template))
            selected = self._calendar.selected_date or date.today().isoformat()
            act_selected = QAction(tr("Применить к {date}").format(date=selected), self)
            act_selected.triggered.connect(
                lambda checked=False, tid=template.id, d=selected:
                self._apply_template(tid, d)
            )
            submenu.addAction(act_selected)
            act_today = QAction(tr("Применить к сегодня"), self)
            act_today.triggered.connect(
                lambda checked=False, tid=template.id:
                self._apply_template(tid, date.today().isoformat())
            )
            submenu.addAction(act_today)
            submenu.addSeparator()
            act_delete = QAction(tr("Удалить шаблон"), self)
            act_delete.triggered.connect(
                lambda checked=False, tid=template.id:
                self._delete_template(tid)
            )
            submenu.addAction(act_delete)
        menu.addSeparator()
        act_save = QAction(tr("Сохранить выбранный день как шаблон…"), self)
        act_save.triggered.connect(self._save_day_template)
        menu.addAction(act_save)

    def _apply_template(self, template_id: str, target_date: str) -> None:
        template = self._template_store.get(template_id)
        if not template:
            return
        count = TemplateStore.apply(template, self.storage, target_date)
        self._on_event_changed()
        self._focus_date(target_date)
        self._toast(tr("Шаблон «{name}»: событий {count}").format(name=template.name, count=count))

    def _save_day_template(self) -> None:
        selected = self._calendar.selected_date or date.today().isoformat()
        events = self.storage.for_date(selected)
        if not events:
            QMessageBox.information(
                self, tr("Шаблон"),
                tr("В выбранном дне нет событий — сохранять нечего."),
            )
            return
        name, ok = QInputDialog.getText(
            self, tr("Шаблон дня"), tr("Название шаблона:"),
            text=tr("Мой ритуал"),
        )
        if not ok or not name.strip():
            return
        try:
            template = self._template_store.save_day(name, events)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, tr("Шаблон"), str(error))
            return
        self._toast(tr("Шаблон «{name}» сохранён").format(name=template.name))

    def _delete_template(self, template_id: str) -> None:
        template = self._template_store.get(template_id)
        if not template:
            return
        box = QMessageBox(self)
        box.setWindowTitle(tr("Удалить шаблон"))
        box.setIcon(QMessageBox.Warning)
        box.setText(tr("Удалить шаблон «{name}»?").format(name=template.name))
        delete_btn = box.addButton(tr("Удалить"), QMessageBox.DestructiveRole)
        box.addButton(tr("Отмена"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is delete_btn:
            self._template_store.remove(template_id)
            self._toast(tr("Шаблон удалён"))

    # ─── Локальный API и плагины ────────────────────────────────────────────

    def _toggle_api(self, checked: bool) -> None:
        if checked:
            ok, message = self._api_server.start()
            if not ok:
                self._act_api.setChecked(False)
                QMessageBox.warning(self, tr("Локальный API"), message)
                return
            self.settings.set("api_enabled", True)
            self._toast(message)
            self._show_api_info()
        else:
            self._api_server.stop()
            self.settings.set("api_enabled", False)
            self._toast(tr("Локальный API выключен"))

    def _show_api_info(self) -> None:
        if not self._api_server.running:
            QMessageBox.information(
                self, tr("Локальный API"),
                tr("API выключен. Включите его в меню «Локальный API»."),
            )
            return
        token = self._api_server.token
        QApplication.clipboard().setText(token)
        box = QMessageBox(self)
        box.setWindowTitle(tr("Локальный API"))
        box.setText(tr("API слушает только 127.0.0.1"))
        box.setInformativeText(
            tr(
                "Адрес: {url}\nТокен: {token}\n\n"
                "Токен скопирован в буфер обмена.\n"
                "Пример: curl -H \"Authorization: Bearer <токен>\" {example}"
            ).format(
                url=self._api_server.url,
                token=token,
                example=f"{self._api_server.url}/events?date={date.today().isoformat()}",
            )
        )
        box.exec()

    # ─── Синхронизация с Android ─────────────────────────────────────────────

    def _ensure_sync_server(self):
        """Общий SyncServer окна: живёт вне диалога и при «Работать в фоне»."""
        server = getattr(self, "_sync_server", None)
        if server is None:
            from .sync_server import SyncServer

            server = SyncServer(
                data_dir=get_data_dir(),
                storage=self.storage,
                settings=self.settings,
                parent=self,
            )
            # changed приходит из HTTP-потока сервера; Qt доставляет его в
            # GUI-поток очередью, поэтому перезагрузка данных безопасна.
            server.changed.connect(self._on_sync_changed)
            server.state_changed.connect(self._update_sync_button)
            if hasattr(server, "set_pairing_open"):
                # Код пары — только при открытом окне синхронизации.
                server.set_pairing_open(False)
            self._sync_server = server
            self._update_sync_button()
        return server

    def _update_sync_button(self) -> None:
        button = getattr(self, "_sync_btn", None)
        if button is None:
            return
        server = getattr(self, "_sync_server", None)
        running = bool(server is not None and server.running)
        button.blockSignals(True)
        button.setChecked(running)
        button.blockSignals(False)
        refresh_icon = getattr(button, "_refresh_icon", None)
        if callable(refresh_icon):
            refresh_icon()
        button.setToolTip(
            tr("Синхронизация с Android: включена — открыть окно")
            if running
            else tr("Синхронизация с Android: выключена — запустить")
        )

    def _on_sync_header_clicked(self, _checked: bool = False) -> None:
        server = self._ensure_sync_server()
        if server.running:
            # Повторный клик открывает окно (код, адрес, остановка), а не
            # молча выключает сервер под работающим телефоном.
            self._open_sync_dialog()
            self._update_sync_button()
            return
        ok, message = server.start()
        if ok:
            self._toast(tr("Синхронизация запущена"))
        else:
            self._toast(message)
        self._update_sync_button()

    def _auto_start_sync(self) -> None:
        if self._smoke_test or not self.settings.get("sync_auto_start", False):
            return
        server = self._ensure_sync_server()
        if server.running:
            return
        ok, message = server.start()
        if not ok:
            self._toast(message)
        self._update_sync_button()

    def _open_sync_dialog(self) -> None:
        from .sync_dialog import SyncDialog

        dialog = getattr(self, "_sync_dialog", None)
        if dialog is not None:
            dialog.raise_()
            dialog.activateWindow()
            return
        server = self._ensure_sync_server()
        dialog = SyncDialog(
            theme=self._theme,
            parent=self,
            data_dir=get_data_dir(),
            storage=self.storage,
            server=server,
            settings=self.settings,
        )
        dialog.finished.connect(self._on_sync_dialog_finished)
        self._sync_dialog = dialog
        dialog.show()
        self._update_sync_button()

    def _on_sync_dialog_finished(self, _result: int = 0) -> None:
        self._sync_dialog = None
        self._update_sync_button()

    def _on_sync_changed(self) -> None:
        """После merge с телефоном перечитать данные и обновить виды."""
        self._reload_after_external_change(reload_data=True)
        server = getattr(self, "_sync_server", None)
        # Автосинк не показывает тост на каждое изменение — только ручной.
        if getattr(server, "last_sync_origin", "manual") != "auto":
            self._toast(tr("Синхронизировано с телефоном"))

    def _reload_after_external_change(self, reload_data: bool = True) -> None:
        """Сбросить отложенный ввод заметок и перечитать данные с диска.

        ``reload_data=False`` — события/архив/доставка уже перечитаны
        вызывающим (импорт ``.sp``), остаётся перечитать заметки и виды.
        Ошибка перезагрузки не должна ронять GUI.
        """
        try:
            flush = getattr(self._notes_widget, "_flush", None)
            if callable(flush):
                flush()
        except Exception:
            pass
        if reload_data:
            try:
                self.storage.load()
                self.storage.payment_archive.load()
                self.storage.deliveries.load()
            except Exception:
                pass
        try:
            self._notes_widget.store.load()
            self._notes_widget._reload_list()
        except Exception:
            pass
        try:
            self._refresh_views()
            self._refresh_event_dates()
        except Exception:
            pass

    def _toggle_plugins(self, checked: bool) -> None:
        self.settings.set("plugins_enabled", bool(checked))
        if checked:
            self._plugin_manager.load()
            self._report_plugin_errors()
        else:
            self._plugin_manager.actions = []
            self._plugin_manager.loaded = []
        self._rebuild_plugin_actions()
        self._toast(
            tr("Плагинов загружено: {count}").format(count=len(self._plugin_manager.loaded))
            if checked else tr("Плагины выключены")
        )

    def _reload_plugins(self) -> None:
        if not self._plugin_manager.enabled:
            self._toast(tr("Сначала разрешите плагины"))
            return
        self._plugin_manager.load()
        self._report_plugin_errors()
        self._rebuild_plugin_actions()
        self._toast(
            tr("Плагинов загружено: {count}").format(count=len(self._plugin_manager.loaded))
        )

    def _report_plugin_errors(self) -> None:
        if self._plugin_manager.errors:
            QMessageBox.warning(
                self, tr("Плагины"),
                tr("Не удалось загрузить:\n")
                + "\n".join(self._plugin_manager.errors[:8]),
            )

    def _open_plugins_folder(self) -> None:
        path = self._plugin_manager.directory
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _rebuild_plugin_actions(self) -> None:
        menu = self._plugin_actions_menu
        menu.clear()
        if not self._plugin_manager.enabled:
            action = QAction(tr("Плагины выключены"), self)
            action.setEnabled(False)
            menu.addAction(action)
            return
        if not self._plugin_manager.actions:
            action = QAction(tr("Нет действий"), self)
            action.setEnabled(False)
            menu.addAction(action)
            return
        for plugin_action in self._plugin_manager.actions:
            action = QAction(
                f"{plugin_action.label} · {plugin_action.plugin}", self
            )
            action.triggered.connect(
                lambda checked=False, callback=plugin_action.callback:
                self._run_plugin(callback)
            )
            menu.addAction(action)

    def _run_plugin(self, callback) -> None:
        try:
            callback()
        except Exception as error:  # noqa: BLE001
            QMessageBox.warning(
                self, tr("Плагин"), tr("Ошибка выполнения: {error}").format(error=error)
            )

    def _toggle_notifications(self, enabled: bool) -> None:
        self.settings.set("notification_enabled", enabled)
        if enabled and self._notif_manager is None:
            self._notif_manager = NotificationManager(
                storage=self.storage,
                theme=self._theme,
                parent=self,
                settings=self.settings,
            )
            self._notif_manager.changed.connect(self._refresh_views)
        elif not enabled and self._notif_manager:
            self._notif_manager.stop()
            self._notif_manager = None
        self._act_notif.setChecked(enabled)

    def _test_notification(self) -> None:
        from .models import Event

        test_event = Event(
            title=tr("Тест уведомления"),
            description=tr("Это тестовое напоминание. Всё работает."),
            date=date.today().isoformat(),
            time=datetime.now().strftime("%H:%M"),
            notify=True,
        )
        popup = NotificationPopup(
            event=test_event,
            on_snooze=lambda eid, m: None,
            on_dismiss=lambda eid: None,
            theme=self._theme,
            parent=None,
            sound_player=get_sound_player(self.settings),
            repeat_sound=bool(
                self.settings.get("notification_repeat_sound", True)
            ),
        )
        popup.show()
        self._toast(tr("Тестовое уведомление показано"))

    def _export(self) -> None:
        from .io_manager import export_events

        if export_events(self.storage, self):
            self._toast(tr("Экспорт завершён"))

    def _import(self) -> None:
        from .io_manager import import_events

        if import_events(self.storage, self):
            self._on_event_changed()

    def _import_ics(self) -> None:
        from .io_manager import import_ics

        if import_ics(self.storage, self):
            self._on_event_changed()

    def _export_sp(self) -> None:
        from .io_manager import export_sp_bundle

        if export_sp_bundle(self.storage, self, data_dir=get_data_dir()):
            self._toast(tr("Экспорт завершён"))

    def _import_sp(self) -> None:
        from .io_manager import import_sp_bundle

        if import_sp_bundle(
            self.storage,
            self,
            data_dir=get_data_dir(),
            on_imported=self._on_sp_imported,
        ):
            self._toast(tr("Импорт завершён"))

    def _on_sp_imported(self) -> None:
        """После импорта .sp: заметки и виды (данные уже перечитаны)."""
        self._reload_after_external_change(reload_data=False)

    def _stop_background_services(self) -> None:
        self._disconnect_screen_signals()
        self._disconnect_session_shutdown_hooks()
        timer = getattr(self, "_session_guard_timer", None)
        if timer is not None:
            timer.stop()
        self._stop_ntp_thread()
        if getattr(self, "_notif_manager", None):
            self._notif_manager.stop()
        if getattr(self, "_api_server", None):
            self._api_server.stop()
        server = getattr(self, "_sync_server", None)
        if server is not None:
            try:
                server.stop()
            except Exception:
                pass
        dialog = getattr(self, "_sync_dialog", None)
        if dialog is not None:
            try:
                dialog._tick_timer.stop()
            except Exception:
                pass
            if server is None:
                try:
                    dialog.server.stop()
                except Exception:
                    pass
        storage = getattr(self, "storage", None)
        if storage is not None and hasattr(storage, "close"):
            storage.close()

    def _quit(self) -> None:
        self._quitting = True
        self._close_all_detached(save_geometry=True)
        self._save_geometry()
        self._save_layout()
        self._stop_background_services()
        QApplication.quit()

    # ─── Оформление и справка ────────────────────────────────────────────────

    def _open_theme_dialog(self) -> None:
        from .theme_dialog import ThemeDialog

        dialog = ThemeDialog(
            self.settings, on_apply=self._apply_theme_values, parent=self
        )
        dialog.exec()

    def _apply_theme_values(self, values: dict) -> None:
        configure_theme(
            preset=values.get("preset", "graphite"),
            accent=values.get("accent", ""),
            dot_color=values.get("dot_color", ""),
            dots=bool(values.get("dots", True)),
        )
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, "dark")
        enable_dark_titlebar(self)
        for button in self.findChildren(IconButton):
            button.refresh_theme()
        for window in self._detached_windows.values():
            window.refresh_theme()
        self._calendar.refresh_theme()
        self._notes_widget.refresh_theme()
        self._refresh_views()
        self._time_widget.update()
        self.update()
        self._toast(tr("Оттенок применён"))

    def _open_faq(self) -> None:
        from .faq import FaqDialog

        FaqDialog(parent=self).exec()

    def _open_donate(self) -> None:
        from .donate_dialog import DonateDialog

        DonateDialog(theme=self._theme, parent=self).exec()

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            tr("О программе"),
            f"<b>{APP_NAME}</b> v{APP_VERSION}<br>"
            f"by <i>{APP_AUTHOR}</i><br><br>"
            + tr(ABOUT_TEXT),
        )

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.DoubleClick:
            self.show_and_raise()

    def show_and_raise(self) -> None:
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    # ─── Служебное ──────────────────────────────────────────────────────────

    def _update_ntp_server_action(self) -> None:
        server = str(self.settings.get("ntp_server", DEFAULT_NTP_SERVER))
        self._act_ntp_server.setText(tr("Сервер: {server}…").format(server=server))

    def _toggle_ntp(self, checked: bool) -> None:
        self.settings.set("ntp_enabled", bool(checked))
        self._act_ntp_daily.setEnabled(bool(checked))
        if checked:
            self._check_ntp_if_needed()
        else:
            self._time_widget.set_ntp_status(
                tr("Проверка точного времени выключена"), "muted"
            )

    def _toggle_ntp_daily(self, checked: bool) -> None:
        self.settings.set("ntp_daily", bool(checked))

    def _edit_ntp_server(self) -> None:
        current = str(self.settings.get("ntp_server", DEFAULT_NTP_SERVER))
        server, ok = QInputDialog.getText(
            self,
            tr("NTP-сервер"),
            tr("Имя или адрес NTP-сервера:"),
            text=current,
        )
        server = (server or "").strip()
        if not ok or not server:
            return
        self.settings.set("ntp_server", server)
        self._update_ntp_server_action()
        self._toast(tr("NTP-сервер: {server}").format(server=server))

    def _restore_ntp_status(self) -> None:
        if not self.settings.get("ntp_enabled", True):
            self._time_widget.set_ntp_status(
                tr("Проверка точного времени выключена"), "muted"
            )
            return
        offset = self.settings.get("ntp_last_offset")
        checked = self.settings.get("ntp_last_check", "")
        if isinstance(offset, (int, float)) and checked == date.today().isoformat():
            text, level = drift_text(float(offset))
            self._time_widget.set_ntp_status(text, level)
            return
        server = str(self.settings.get("ntp_server", DEFAULT_NTP_SERVER))
        mode = tr("раз в день") if self.settings.get("ntp_daily", True) else tr("вручную")
        self._time_widget.set_ntp_status(
            tr("Точное время: проверка {mode} · {server}").format(mode=mode, server=server),
            "muted",
        )

    def _check_ntp_if_needed(self) -> None:
        if not self.settings.get("ntp_enabled", True):
            return
        if not self.settings.get("ntp_daily", True):
            return
        if self.settings.get("ntp_last_check", "") == date.today().isoformat():
            return
        self._check_ntp(manual=False)

    def _check_ntp(self, manual: bool = False) -> None:
        if self._ntp_thread is not None:
            if manual:
                self._toast(tr("Проверка точного времени уже идёт"))
            return
        self._ntp_manual = bool(manual)
        server = str(self.settings.get("ntp_server", DEFAULT_NTP_SERVER))
        self._time_widget.set_ntp_status(
            tr("Проверяем точное время…\nNTP: {server}").format(server=server),
            "muted",
        )
        thread = NtpCheckThread(server, parent=self)
        thread.checked.connect(self._on_ntp_result)
        thread.failed.connect(self._on_ntp_failed)
        thread.finished.connect(thread.deleteLater)
        self._ntp_thread = thread
        thread.start()

    def _finish_ntp_thread(self) -> None:
        self._ntp_thread = None

    def _stop_ntp_thread(self) -> None:
        thread = self._ntp_thread
        if thread is not None and thread.isRunning():
            thread.wait(4000)
        self._ntp_thread = None

    def _on_ntp_result(self, result) -> None:
        self._finish_ntp_thread()
        self.settings.set("ntp_last_check", date.today().isoformat())
        self.settings.set("ntp_last_offset", float(result.offset))
        text, level = drift_text(result.offset)
        self._time_widget.set_ntp_status(text, level)
        if level == "warn":
            if not self._ntp_warned_today:
                self._ntp_warned_today = True
                self._toast(text.replace("\n", " "))
        else:
            if self._ntp_manual:
                self._toast(tr("Время точное"))
        self._ntp_manual = False

    def _on_ntp_failed(self, message: str) -> None:
        self._finish_ntp_thread()
        # Неудача не считается дневной проверкой: при следующем запуске
        # (или ручной проверке) приложение попробует снова.
        server = str(self.settings.get("ntp_server", DEFAULT_NTP_SERVER))
        self._time_widget.set_ntp_status(
            tr("Не удалось проверить время\nNTP: {server}").format(server=server),
            "muted",
        )
        if message:
            self._time_widget.setToolTip(message)
        if self._ntp_manual:
            self._toast(tr("Не удалось проверить точное время"))
        self._ntp_manual = False

    def _update_subtitle(self) -> None:
        today = date.today()
        self._subtitle.setText(format_weekday_date(today))

    def _toast(self, text: str) -> None:
        if hasattr(self, "_toast_widget"):
            self._toast_widget.show_message(text)

    def _check_day_change(self) -> None:
        today = date.today()
        if today != self._last_day:
            self._last_day = today
            self._update_subtitle()
            # Перерисовываем подсветку «сегодня», не сбрасывая выбранный месяц.
            self._calendar.update()
            self._refresh_views()
            self._ntp_warned_today = False
            self._check_ntp_if_needed()

    def _auto_compact(self) -> None:
        if hasattr(self, "_calendar"):
            self._calendar.set_compact(self.height() < 860)

    # ─── События окна ───────────────────────────────────────────────────────

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        enable_dark_titlebar(self)
        self._apply_taskbar_visibility()
        self._auto_compact()
        if not self._quitting and self._detached_windows:
            for window in list(self._detached_windows.values()):
                if not window.isVisible():
                    window.show()
            if self._detached_snap:
                self._layout_snapped_windows()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if not self._quitting:
            for window in list(self._detached_windows.values()):
                window.hide()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if (
            event.type() == QEvent.WindowStateChange
            and self.isMinimized()
            and not self._show_taskbar_icon
            and getattr(self, "_tray", None) is not None
        ):
            QTimer.singleShot(0, self.hide)

    def closeEvent(self, event) -> None:
        if getattr(self, "_session_guard", False) or getattr(
            self, "_quitting", False
        ):
            event.accept()
            return
        if getattr(self, "_tray", None) and not self._smoke_test:
            event.ignore()
            self.hide()
            try:
                self._tray.showMessage(
                    APP_NAME,
                    tr("Приложение свёрнуто в трей"),
                    QSystemTrayIcon.Information,
                    1500,
                )
            except Exception:
                pass
        else:
            self._quitting = True
            self._close_all_detached(save_geometry=True)
            self._save_geometry()
            self._save_layout()
            self._stop_background_services()
            event.accept()

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        if hasattr(self, "_geo_timer"):
            self._geo_timer.start(500)
        if self._detached_snap and self._detached_windows:
            self._layout_snapped_windows()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "_geo_timer"):
            self._geo_timer.start(500)
        self._auto_compact()
        if (
            hasattr(self, "_calendar")
            and not self._calendar.year_mode
            and not bool(self.settings.get("calendar_split_manual", False))
        ):
            QTimer.singleShot(0, self._apply_default_calendar_layout)
        if hasattr(self, "_toast_widget"):
            self._toast_widget.reposition()
        if self._detached_snap and self._detached_windows:
            self._layout_snapped_windows()
