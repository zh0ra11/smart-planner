package ru.smartplanner.mobile.ui

import android.Manifest
import android.app.NotificationManager
import android.content.ContentResolver
import android.content.Context
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.annotation.StringRes
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.selects.select
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeoutOrNull
import ru.smartplanner.mobile.DebugReport
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.UiPrefs
import ru.smartplanner.mobile.data.DeliveryPlan
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.Note
import ru.smartplanner.mobile.data.PaymentRecord
import ru.smartplanner.mobile.data.SmartPlannerRepository
import ru.smartplanner.mobile.data.SpBundle
import ru.smartplanner.mobile.data.Template
import ru.smartplanner.mobile.data.StoreReadException
import ru.smartplanner.mobile.data.StoreWriteException
import ru.smartplanner.mobile.domain.CalendarView
import ru.smartplanner.mobile.domain.Iso
import ru.smartplanner.mobile.domain.TimeCalc
import ru.smartplanner.mobile.notifications.NotificationScheduler
import ru.smartplanner.mobile.sync.AutoSyncPolicy
import ru.smartplanner.mobile.sync.SyncApi
import ru.smartplanner.mobile.sync.SyncAutoUnsupportedException
import ru.smartplanner.mobile.sync.SyncClient
import ru.smartplanner.mobile.sync.SyncNetworkException
import ru.smartplanner.mobile.sync.SyncPrefs
import ru.smartplanner.mobile.sync.SyncServerException
import ru.smartplanner.mobile.sync.SyncSnapshotException
import java.security.SecureRandom
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.UUID
import kotlinx.coroutines.CancellationException

/**
 * Состояние и действия всех экранов Q2. Все обращения к диску — на
 * Dispatchers.IO; UI-поток не блокируется. Ошибки хранилища показываются
 * сообщением ([State.message]), приложение не падает.
 */
class PlannerViewModel(
    private val store: JsonStore,
    private val repository: SmartPlannerRepository,
    private val syncPrefs: SyncPrefs,
    private val appContext: Context? = null,
    private val uiPrefs: UiPrefs? = null,
) : ViewModel() {

    enum class Tab { CALENDAR, PLANS, PAYMENTS, TIME, HABITS, IMPORTANT, NOTES, DELIVERY, SETTINGS }

    sealed interface Editor {
        /** eventId == null — создание нового события (habitDefault/importantDefault — флаги по умолчанию). */
        data class EventEditor(
            val eventId: String?,
            val habitDefault: Boolean = false,
            val importantDefault: Boolean = false,
        ) : Editor
        data class NoteEditor(val noteId: String) : Editor
        /** planId == null — создание нового плана доставки. */
        data class DeliveryEditor(val planId: String?) : Editor
    }

    /** Настройки интерфейса (prefs телефона). */
    data class UiState(
        val language: String = UiPrefs.LANG_SYSTEM,
        val theme: String = UiPrefs.THEME_SYSTEM,
        val navPosition: String = UiPrefs.NAV_RIGHT,
        val calendarMode: String = CalendarView.MODE_3M,
        val hiddenTabs: Set<String> = emptySet(),
        val worldClocks: List<String> = emptyList(),
        val backBehavior: String = UiPrefs.BACK_DOUBLE,
        val defaultTab: Tab = Tab.CALENDAR,
    )

    /** Сообщения UI — ресурс + аргументы (локализация EN/RU). */
    data class Msg(@StringRes val resId: Int, val args: List<String> = emptyList())

    data class PlanRow(val displayDate: String?, val event: Event)

    /** Строка вкладки «Оплаты»: срок (по порту payment_due_date) и просрочка. */
    data class PaymentRow(val displayDate: String?, val overdue: Boolean, val event: Event)

    /** Состояние секции «Синхронизация с ПК» (экран настроек). */
    data class SyncState(
        val baseUrl: String = "",
        val paired: Boolean = false,
        val busy: Boolean = false,
        /** Идёт UDP-поиск ПК в локальной сети. */
        val discovering: Boolean = false,
        /** Найденный адрес ПК (для подстановки в поле) и его имя. */
        val discoveredUrl: String? = null,
        val discoveredName: String? = null,
        val statusMessage: Msg? = null,
        /** Краткая строка summary по файлам (без огромных списков). */
        val syncSummary: String? = null,
        val conflictsCount: Int = 0,
        val warnings: List<String> = emptyList(),
        /** Есть сохранённый payload с тем же sync_id — можно повторить. */
        val canRetry: Boolean = false,
        /** Первый sync при непустом телефоне — выбрать режим. */
        val showModeDialog: Boolean = false,
        /** Параметр «Автосинхронизация» (хранится в SyncPrefs). */
        val autoSync: Boolean = false,
    )

    data class State(
        val loaded: Boolean = false,
        val busy: Boolean = false,
        /** Текущая вкладка; меняется только через [selectTab]. */
        val tab: Tab = Tab.CALENDAR,
        /** Открытый редактор поверх вкладок; null — список. */
        val editor: Editor? = null,
        val eventQuery: String = "",
        val noteQuery: String = "",
        val noteFolder: String? = null,
        val todayEvents: List<Event> = emptyList(),
        val plans: List<PlanRow> = emptyList(),
        val payments: List<PaymentRow> = emptyList(),
        val habits: List<Event> = emptyList(),
        val important: List<Event> = emptyList(),
        /** Растёт при каждой пересборке списков — ключ remember вместо всего State. */
        val eventsRevision: Int = 0,
        val archive: List<PaymentRecord> = emptyList(),
        val templates: List<Template> = emptyList(),
        val deliveries: List<DeliveryPlan> = emptyList(),
        val notes: List<Note> = emptyList(),
        val noteFolders: List<Pair<String, Int>> = emptyList(),
        val eventTotal: Int = 0,
        val noteTotal: Int = 0,
        val loadErrors: List<String> = emptyList(),
        val message: Msg? = null,
        /** Одноразовый запрос разрешения уведомлений (Android 13+) после первого события с напоминанием. */
        val promptNotifPermission: Boolean = false,
        val sync: SyncState = SyncState(),
        val ui: UiState = UiState(),
    )

    private val initialUi: UiState = loadUiState()
    private val _state = MutableStateFlow(
        State(tab = initialUi.defaultTab, ui = initialUi),
    )
    val state: StateFlow<State> = _state.asStateFlow()

    private fun loadUiState(): UiState {
        val rawDefault = uiPrefs?.defaultTab ?: UiPrefs.DEFAULT_TAB_NAME
        val defaultTab = Tab.values().firstOrNull { it.name == rawDefault } ?: Tab.CALENDAR
        return UiState(
            language = uiPrefs?.language ?: UiPrefs.LANG_SYSTEM,
            theme = uiPrefs?.theme ?: UiPrefs.THEME_SYSTEM,
            navPosition = uiPrefs?.navPosition ?: UiPrefs.NAV_RIGHT,
            calendarMode = uiPrefs?.calendarMode ?: CalendarView.MODE_3M,
            hiddenTabs = uiPrefs?.hiddenTabs ?: emptySet(),
            worldClocks = uiPrefs?.worldClocks ?: emptyList(),
            backBehavior = uiPrefs?.backBehavior ?: UiPrefs.BACK_DOUBLE,
            defaultTab = defaultTab,
        )
    }

    /** Выбор вкладки — из UI-потока; состояние живёт в [State]. */
    fun selectTab(tab: Tab) {
        _state.update { if (it.tab == tab) it else it.copy(tab = tab) }
    }

    private var loadedOnce = false

    /** Payload прошлого неудачного sync: тот же ``sync_id`` до повторы (идемпотентность). */
    private data class PendingSync(
        val syncId: String,
        val payloadJson: String,
        /** Показывать итог в snackbar (ручная кнопка; авто-sync — тихо). */
        val notify: Boolean = true,
        /** localRev на момент снимка: если данные менялись, payload устарел. */
        val localRev: Long = 0L,
    )

    private var pendingSync: PendingSync? = null

    /** Показывать итог следующего sync в snackbar (ставит syncNow). */
    private var nextSyncNotify: Boolean = true

    // ─── Автосинхронизация: мьютексы, сигналы, long-poll ─────────────────────
    private val syncMutex = Mutex()
    private val dataMutex = Mutex()
    @Volatile
    private var localRev: Long = 0L
    private val localEditSignal = Channel<Unit>(Channel.CONFLATED)
    @Volatile
    private var activePollHandle: SyncClient.RequestHandle? = null
    private var autoJob: Job? = null
    @Volatile
    private var autoForeground: Boolean = false
    @Volatile
    private var autoBlockedAuth: Boolean = false
    private var failureStreak: Int = 0
    private var lastDiscoverAt: Long = 0L
    private var lastAutoSyncAt: Long = 0L
    private val autoSyncTimes = ArrayDeque<Long>()
    private val secureRandom = SecureRandom()

    init {
        // Сохранённая пара видна сразу, без сети.
        val autoSyncStored = syncPrefs.autoSync
        _state.update {
            it.copy(sync = it.sync.copy(autoSync = autoSyncStored))
        }
        syncPrefs.load()?.let { identity ->
            _state.update {
                it.copy(
                    sync = it.sync.copy(
                        baseUrl = identity.baseUrl,
                        paired = true,
                        autoSync = autoSyncStored,
                    ),
                )
            }
        }
        // load() ровно один раз на процесс; далее только пересборка списков.
        viewModelScope.launch(Dispatchers.IO) {
            dataMutex.withLock {
                try {
                    DebugReport.log(null, "repository.load start")
                    repository.load()
                    loadedOnce = true
                    DebugReport.log(
                        null,
                        "repository.load done: events=${repository.events.size} " +
                            "errors=${repository.loadErrors.size}",
                    )
                    rebuild()
                    rescheduleNotifications()
                    DebugReport.log(null, "rebuild done")
                } catch (t: Throwable) {
                    DebugReport.log(
                        null,
                        "init failed: ${t.javaClass.name}: ${t.message ?: ""}",
                    )
                    throw t
                }
            }
        }
    }

    private fun setSync(transform: (SyncState) -> SyncState) {
        _state.update { it.copy(sync = transform(it.sync)) }
    }

    /**
     * Пересборка всех списков из памяти репозитория. Вызывать с IO-потока;
     * сериализуется, чтобы устаревший пересчёт не перекрыл новый. Читает
     * только StateFlow-снимок и репозиторий — без Compose snapshot state.
     */
    @Synchronized
    private fun rebuild() {
        val current = _state.value
        val today = LocalDate.now()
        val todayEvents = repository.eventsForDate(today)
        val plans = buildPlans(today, current.eventQuery)
        val payments = buildPayments(today)
        val notes = buildNotes(current.noteFolder, current.noteQuery)
        _state.update {
            it.copy(
                loaded = true,
                busy = false,
                todayEvents = todayEvents,
                plans = plans,
                payments = payments,
                habits = repository.habits(),
                important = repository.important(),
                eventsRevision = it.eventsRevision + 1,
                archive = repository.archiveRecords(),
                templates = repository.templates(),
                deliveries = repository.deliveryPlans(),
                notes = notes,
                noteFolders = repository.noteFolders(),
                eventTotal = repository.events.size,
                noteTotal = repository.notesSorted().size,
                loadErrors = repository.loadErrors.toList(),
            )
        }
    }

    private fun buildPlans(today: LocalDate, eventQuery: String): List<PlanRow> {
        val query = eventQuery.trim().lowercase(Locale.ROOT)
        if (query.isNotEmpty()) {
            // Готовый поиск репозитория: будущие → прошедшие → без даты.
            return repository.searchEvents(query).map { (iso, event) -> PlanRow(iso, event) }
        }
        return repository.events
            .map { event -> PlanRow(repository.effectiveDate(event, today), event) }
            .sortedWith(
                compareBy(
                    { it.displayDate ?: "9999-12-31" },
                    { it.event.time ?: "99:99" },
                    { it.event.title },
                ),
            )
    }

    /** Список оплат вкладки «Оплаты»: срок = payment_due_date, просрочка по ISO. */
    private fun buildPayments(today: LocalDate): List<PaymentRow> {
        val todayIso = today.toString()
        return repository.payments().map { event ->
            val due = repository.paymentDueDate(event) ?: event.date
            PaymentRow(
                displayDate = due,
                overdue = due != null && due < todayIso,
                event = event,
            )
        }
    }

    private fun buildNotes(noteFolder: String?, noteQuery: String): List<Note> {
        val base = when (noteFolder) {
            null -> repository.notesSorted()
            UNTAGGED -> repository.notesForGroup(null)
            else -> repository.notesForGroup(noteFolder)
        }
        return filterNotesByQuery(base, noteQuery)
    }

    private fun runIo(message: ((Exception) -> Msg)? = null, block: () -> Unit) {
        viewModelScope.launch(Dispatchers.IO) {
            dataMutex.withLock {
                // Правка локальная: до записи помечаем dirty и будим автосинк.
                markLocalChange()
                try {
                    block()
                } catch (e: StoreWriteException) {
                    _state.update {
                        it.copy(
                            message = message?.invoke(e)
                                ?: Msg(R.string.msg_write_fail, listOf(e.message ?: "")),
                        )
                    }
                } catch (e: StoreReadException) {
                    _state.update {
                        it.copy(
                            message = message?.invoke(e)
                                ?: Msg(R.string.msg_read_fail, listOf(e.message ?: "")),
                        )
                    }
                } catch (e: Exception) {
                    _state.update { it.copy(message = Msg(R.string.msg_generic_fail, listOf(e.message ?: ""))) }
                }
                rebuild()
                // saveEvent/deleteEvent/setDone (и правки заметок — безвредно)
                // меняют события на диске: напоминания пересчитываются на том же IO-потоке.
                rescheduleNotifications()
            }
        }
    }

    /** Локальная правка: dirty, рост localRev, прерывание long-poll, сигнал автосинку. */
    private fun markLocalChange() {
        localRev++
        syncPrefs.dirty = true
        activePollHandle?.cancel()
        localEditSignal.trySend(Unit)
        // Если автоцикл остановился (400/битый снимок), правка его будит.
        maybeStartAutoJob()
    }

    // ─── События ─────────────────────────────────────────────────────────────

    /** Событие по id (для редактора); копии вхождений из списков не используем. */
    fun eventById(id: String): Event? = repository.eventById(id)

    /**
     * События на дату (раскрытие повторений) — для календаря. Только чтение
     * уже загруженной памяти репозитория, диска не трогает.
     */
    fun eventsOn(day: LocalDate): List<Event> = repository.eventsForDate(day)

    /** Дни с событиями в диапазоне (одним проходом) — для точек календаря. */
    fun eventDaysBetween(start: LocalDate, end: LocalDate): Set<LocalDate> =
        repository.eventDaysBetween(start, end)

    fun setDone(eventId: String, day: LocalDate, done: Boolean) = runIo {
        repository.setDone(eventId, day, done)
    }

    fun saveEvent(draft: EventDraft, existingId: String?) = runIo {
        if (existingId == null) {
            val event = Event(title = "")
            draft.applyTo(event)
            // Событие с телефона создаётся с timestamp'ами (нужно для merge).
            event.createdAt = Iso.now()
            event.updatedAt = Iso.now()
            repository.addEvent(event)
        } else {
            val event = repository.eventById(existingId) ?: return@runIo
            draft.applyTo(event)
            repository.updateEvent(event)
        }
        _state.update { it.copy(editor = null) }
        if (draft.notify) maybePromptNotifPermission()
    }

    /**
     * Android 13+: на чистой установке уведомления запрещены, а напоминания
     * молча пропускаются. Один раз спрашиваем при первом событии с
     * напоминанием (не блокируя сохранение); отказ больше не переспрашиваем.
     */
    private fun maybePromptNotifPermission() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return
        val ctx = appContext ?: return
        if (uiPrefs?.notifPromptShown == true) return
        if (ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) ==
            PackageManager.PERMISSION_GRANTED
        ) {
            return
        }
        if (ctx.getSystemService(NotificationManager::class.java)?.areNotificationsEnabled() == true) {
            return
        }
        uiPrefs?.notifPromptShown = true
        _state.update { it.copy(promptNotifPermission = true) }
    }

    /** Системный диалог разрешения уведомлений показан (или закрыт). */
    fun consumeNotifPrompt() {
        _state.update { it.copy(promptNotifPermission = false) }
    }

    fun deleteEvent(eventId: String) = runIo {
        repository.deleteEvent(eventId)
        _state.update { it.copy(editor = null) }
    }

    fun openEventEditor(
        eventId: String?,
        habitDefault: Boolean = false,
        importantDefault: Boolean = false,
    ) {
        _state.update {
            it.copy(
                editor = Editor.EventEditor(
                    eventId = eventId,
                    habitDefault = habitDefault,
                    importantDefault = importantDefault,
                ),
            )
        }
    }

    /** Отметка/снятие привычки на дату (порт toggle_habit). */
    fun toggleHabitDay(eventId: String, day: LocalDate) = runIo {
        repository.toggleHabitDay(eventId, day)
    }

    // ─── Оплаты (Q6c) ────────────────────────────────────────────────────────

    /** Отметка/снятие оплаты на дату; архив ведёт репозиторий (порт toggle_payment). */
    fun togglePayment(eventId: String, day: LocalDate) = runIo {
        repository.togglePayment(eventId, day)
    }

    fun deleteArchiveRecord(recordId: String) = runIo {
        repository.deletePaymentRecord(recordId)
    }

    fun clearArchive() = runIo {
        repository.clearPaymentArchive()
    }

    // ─── Шаблоны (Q6e) ───────────────────────────────────────────────────────

    /** Применить шаблон к дате: создаёт события шагов (порт TemplateStore.apply). */
    fun applyTemplate(templateId: String, day: LocalDate) = runIo {
        val count = repository.applyTemplate(templateId, day)
        _state.update {
            it.copy(message = Msg(R.string.msg_templates_applied, listOf(count.toString())))
        }
    }

    /** Текущий черновик формы — как одношаговый шаблон (порт save_event). */
    fun saveDraftAsTemplate(draft: EventDraft, name: String) = runIo {
        val event = Event(title = "")
        draft.applyTo(event)
        repository.saveEventAsTemplate(name, event)
        _state.update { it.copy(message = Msg(R.string.templates_saved)) }
    }

    fun deleteTemplate(templateId: String) = runIo {
        repository.removeTemplate(templateId)
    }

    // ─── Заметки ─────────────────────────────────────────────────────────────

    fun noteById(id: String): Note? = repository.noteById(id)

    fun createNote() = runIo {
        val note = repository.createNote("")
        _state.update { it.copy(editor = Editor.NoteEditor(note.id)) }
    }

    fun saveNote(noteId: String, body: String, tagsText: String) = runIo {
        val note = repository.noteById(noteId) ?: return@runIo
        note.body = body
        note.tags = Note.parseNoteTags(tagsText).toMutableList()
        repository.updateNote(note)
        _state.update { it.copy(editor = null) }
    }

    fun deleteNote(noteId: String) = runIo {
        repository.deleteNote(noteId)
        _state.update { it.copy(editor = null) }
    }

    fun openNoteEditor(noteId: String) {
        _state.update { it.copy(editor = Editor.NoteEditor(noteId)) }
    }

    fun closeEditor() {
        _state.update { if (it.editor == null) it else it.copy(editor = null) }
    }

    // ─── Фильтры/поиск ───────────────────────────────────────────────────────

    fun onEventQueryChanged(value: String) {
        _state.update { it.copy(eventQuery = value) }
        viewModelScope.launch(Dispatchers.IO) { rebuild() }
    }

    fun onNoteQueryChanged(value: String) {
        _state.update { it.copy(noteQuery = value) }
        viewModelScope.launch(Dispatchers.IO) { rebuild() }
    }

    fun onNoteFolderSelected(folder: String?) {
        _state.update { it.copy(noteFolder = folder) }
        viewModelScope.launch(Dispatchers.IO) { rebuild() }
    }

    // ─── Настройки интерфейса (язык, навигация, часы) ────────────────────────

    fun setLanguage(mode: String) {
        uiPrefs?.language = mode
        val saved = uiPrefs?.language ?: UiPrefs.LANG_SYSTEM
        _state.update { it.copy(ui = it.ui.copy(language = saved)) }
    }

    fun setTheme(value: String) {
        uiPrefs?.theme = value
        val saved = uiPrefs?.theme ?: UiPrefs.THEME_SYSTEM
        _state.update { it.copy(ui = it.ui.copy(theme = saved)) }
    }

    fun setNavPosition(position: String) {
        uiPrefs?.navPosition = position
        val saved = uiPrefs?.navPosition ?: UiPrefs.NAV_RIGHT
        _state.update { it.copy(ui = it.ui.copy(navPosition = saved)) }
    }

    fun setBackBehavior(value: String) {
        uiPrefs?.backBehavior = value
        val saved = uiPrefs?.backBehavior ?: UiPrefs.BACK_DOUBLE
        _state.update { it.copy(ui = it.ui.copy(backBehavior = saved)) }
    }

    /** Страница по умолчанию: старт приложения и «первое назад» (режим default_tab). */
    fun setDefaultTab(tab: Tab) {
        uiPrefs?.defaultTab = tab.name
        val hidden = _state.value.ui.hiddenTabs - tab.name
        uiPrefs?.hiddenTabs = hidden
        _state.update {
            it.copy(ui = it.ui.copy(defaultTab = tab, hiddenTabs = hidden))
        }
    }

    fun setCalendarMode(mode: String) {
        val normalized = CalendarView.normalizeMode(mode)
        uiPrefs?.calendarMode = normalized
        _state.update { it.copy(ui = it.ui.copy(calendarMode = normalized)) }
    }

    fun setTabHidden(tab: Tab, hidden: Boolean) {
        val currentUi = _state.value.ui
        val current = currentUi.hiddenTabs.toMutableSet()
        if (hidden) current.add(tab.name) else current.remove(tab.name)
        val next = current.toSet()
        uiPrefs?.hiddenTabs = next
        var nextDefault = currentUi.defaultTab
        if (hidden && nextDefault == tab) {
            nextDefault = Tab.values().firstOrNull { it.name !in next } ?: nextDefault
            if (nextDefault != currentUi.defaultTab) uiPrefs?.defaultTab = nextDefault.name
        }
        _state.update { st ->
            val nextTab = if (hidden && st.tab == tab) {
                Tab.values().firstOrNull { it.name !in next } ?: st.tab
            } else {
                st.tab
            }
            st.copy(
                tab = nextTab,
                ui = st.ui.copy(hiddenTabs = next, defaultTab = nextDefault),
            )
        }
    }

    fun addWorldClock(zoneId: String) {
        val current = _state.value.ui.worldClocks
        if (zoneId.isBlank() || zoneId in current) return
        val next = current + zoneId
        uiPrefs?.worldClocks = next
        _state.update { it.copy(ui = it.ui.copy(worldClocks = next)) }
    }

    fun removeWorldClock(zoneId: String) {
        val next = _state.value.ui.worldClocks.filter { it != zoneId }
        uiPrefs?.worldClocks = next
        _state.update { it.copy(ui = it.ui.copy(worldClocks = next)) }
    }

    /** Заменить список часов телефона списком с ПК; вернуть число принятых. */
    private fun saveWorldClocksFromPc(clocks: List<String>): Int {
        val valid = clocks
            .map { it.trim() }
            .filter { TimeCalc.isValidClockId(it) }
            .distinct()
            .take(100)
        if (valid.isEmpty()) return 0
        uiPrefs?.worldClocks = valid
        _state.update { it.copy(ui = it.ui.copy(worldClocks = valid)) }
        return valid.size
    }

    // ─── Доставка (порт delivery.py) ─────────────────────────────────────────

    fun deliveryPlanById(id: String): DeliveryPlan? = repository.deliveryPlanById(id)

    fun openDeliveryEditor(planId: String?) {
        _state.update { it.copy(editor = Editor.DeliveryEditor(planId)) }
    }

    fun saveDeliveryPlan(plan: DeliveryPlan, isNew: Boolean) = runIo {
        if (isNew) repository.addDeliveryPlan(plan) else repository.updateDeliveryPlan(plan)
        _state.update { it.copy(editor = null) }
    }

    fun deleteDeliveryPlan(planId: String) = runIo {
        repository.deleteDeliveryPlan(planId)
        _state.update { st ->
            if ((st.editor as? Editor.DeliveryEditor)?.planId == planId) {
                st.copy(editor = null)
            } else {
                st
            }
        }
    }

    // ─── Сообщения ───────────────────────────────────────────────────────────

    fun consumeMessage() {
        _state.update { it.copy(message = null) }
    }

    // ─── .sp через SAF (Write/Open без temp-файлов вне filesDir/data) ────────

    fun exportSp(resolver: ContentResolver, target: Uri) {
        _state.update { it.copy(busy = true) }
        viewModelScope.launch(Dispatchers.IO) {
            val outcome = runCatching {
                resolver.openOutputStream(target)?.use { stream ->
                    SpBundle.export(store, stream, "bundle.sp")
                } ?: error("openOutputStream вернул null")
            }
            _state.update {
                if (outcome.isSuccess) {
                    it.copy(busy = false, message = Msg(R.string.msg_export_ok))
                } else {
                    it.copy(
                        busy = false,
                        message = Msg(
                            R.string.msg_export_fail,
                            listOf(outcome.exceptionOrNull()?.message ?: "?"),
                        ),
                    )
                }
            }
        }
    }

    fun importSp(resolver: ContentResolver, source: Uri) {
        _state.update { it.copy(busy = true) }
        viewModelScope.launch(Dispatchers.IO) {
            dataMutex.withLock {
                if (!loadedOnce) {
                    repository.load()
                    loadedOnce = true
                }
                markLocalChange()
                val outcome = runCatching {
                    resolver.openInputStream(source)?.use { stream ->
                        SpBundle.import(store, stream, "bundle.sp")
                    } ?: error("openInputStream вернул null")
                }
                _state.update {
                    if (outcome.isSuccess) {
                        val result = outcome.getOrThrow()
                        it.copy(
                            busy = false,
                            message = Msg(
                                R.string.msg_import_ok,
                                listOf(result.imported.size.toString(), result.skipped.size.toString()),
                            ),
                        )
                    } else {
                        it.copy(
                            busy = false,
                            message = Msg(
                                R.string.msg_import_fail,
                                listOf(outcome.exceptionOrNull()?.message ?: "?"),
                            ),
                        )
                    }
                }
                // Импорт меняет файлы на диске — перечитываем репозиторий.
                repository.load()
                rebuild()
                rescheduleNotifications()
            }
        }
    }

    /** Имя файла экспорта: smartplanner-YYYYMMDD-HHMMSS.sp */
    fun suggestExportName(): String {
        val stamp = LocalDateTime.now()
            .format(DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss", Locale.ROOT))
        return "smartplanner-$stamp.sp"
    }

    fun draftFor(
        eventId: String?,
        habitDefault: Boolean = false,
        importantDefault: Boolean = false,
    ): EventDraft {
        val existing = eventId?.let { repository.eventById(it) }
        return if (existing != null) {
            EventDraft.fromEvent(existing)
        } else {
            EventDraft(
                // Новые привычка/важное — без даты, как в desktop EventDialog
                // (дата/повтор задаются в форме при желании).
                date = if (habitDefault || importantDefault) "" else LocalDate.now().toString(),
                habit = habitDefault,
                important = importantDefault,
            )
        }
    }

    // ─── Wi-Fi sync с ПК: v1 + автосинхронизация ────────────────────────────

    /** ping → pair → сохранить токен в SharedPreferences. Сеть — на IO. */
    fun connectSync(inputUrl: String, code: String) {
        val base = SyncClient.normalizeBaseUrl(inputUrl)
        if (base == null) {
            setSync { it.copy(statusMessage = Msg(R.string.sync_err_url)) }
            return
        }
        val trimmed = code.trim()
        if (!CODE_RE.matches(trimmed)) {
            setSync { it.copy(statusMessage = Msg(R.string.sync_err_code)) }
            return
        }
        viewModelScope.launch(Dispatchers.IO) {
            setSync {
                it.copy(busy = true, statusMessage = null, canRetry = false, baseUrl = base)
            }
            try {
                SyncClient.ping(base)
                val result = SyncClient.pair(base, trimmed, deviceName(), Iso.now())
                syncPrefs.save(base, result.token, result.deviceId)
                pendingSync = null
                autoBlockedAuth = false
                failureStreak = 0
                val auto = syncPrefs.autoSync
                setSync {
                    it.copy(
                        busy = false,
                        paired = true,
                        baseUrl = base,
                        autoSync = auto,
                        statusMessage = Msg(R.string.sync_paired),
                        warnings = result.warnings.take(MAX_LISTED),
                    )
                }
                if (auto) {
                    viewModelScope.launch(Dispatchers.IO) {
                        waitLoaded()
                        if (!syncPrefs.firstSyncDone && !phoneEmpty()) {
                            nextSyncNotify = false
                            setSync { it.copy(showModeDialog = true) }
                        } else {
                            maybeStartAutoJob()
                        }
                    }
                }
            } catch (e: SyncServerException) {
                setSync {
                    it.copy(
                        busy = false,
                        statusMessage = Msg(R.string.sync_server_error, listOf(e.message ?: "")),
                    )
                }
            } catch (e: SyncNetworkException) {
                setSync {
                    it.copy(
                        busy = false,
                        statusMessage = Msg(R.string.sync_net_error, listOf(e.message ?: "")),
                    )
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // Любая иная ошибка (например, запись SharedPreferences):
                // не оставляем busy=true навсегда.
                setSync {
                    it.copy(
                        busy = false,
                        statusMessage = Msg(R.string.msg_generic_fail, listOf(e.message ?: "")),
                    )
                }
            }
        }
    }

    /**
     * Автопоиск ПК: UDP-broadcast на 8767 (отвечает ``SyncServer`` на ПК),
     * найденный адрес сразу подставляется в поле «Адрес ПК».
     */
    fun discoverSync() {
        if (_state.value.sync.discovering || _state.value.sync.busy) return
        viewModelScope.launch(Dispatchers.IO) {
            setSync {
                it.copy(
                    discovering = true,
                    statusMessage = null,
                    discoveredUrl = null,
                    discoveredName = null,
                )
            }
            val found = runCatching { SyncClient.discover() }.getOrElse { emptyList() }
            val first = found.firstOrNull()
            if (first != null) {
                setSync {
                    it.copy(
                        discovering = false,
                        baseUrl = first.url,
                        discoveredUrl = first.url,
                        discoveredName = first.name,
                        statusMessage = Msg(
                            R.string.sync_found,
                            listOf(first.name, first.url),
                        ),
                    )
                }
            } else {
                setSync {
                    it.copy(
                        discovering = false,
                        statusMessage = Msg(R.string.sync_not_found),
                    )
                }
            }
        }
    }

    /** «Отвязать»: забыть токен/адрес, сбросить секцию (autoSync сохраняется). */
    fun disconnectSync() {
        stopAutoJob()
        autoBlockedAuth = false
        failureStreak = 0
        syncPrefs.clear()
        pendingSync = null
        val auto = syncPrefs.autoSync
        setSync { SyncState(autoSync = auto) }
    }

    /** Переключатель «Автосинхронизация» в настройках. */
    fun setAutoSync(enabled: Boolean) {
        syncPrefs.autoSync = enabled
        setSync { it.copy(autoSync = enabled) }
        if (!enabled) {
            stopAutoJob()
            setSync { it.copy(statusMessage = null) }
            return
        }
        autoBlockedAuth = false
        failureStreak = 0
        if (syncPrefs.load() == null) return
        viewModelScope.launch(Dispatchers.IO) {
            waitLoaded()
            if (!syncPrefs.firstSyncDone && !phoneEmpty()) {
                // Непустой телефон: сначала выбор «Объединить/Заменить».
                nextSyncNotify = false
                setSync { it.copy(showModeDialog = true) }
            } else if (autoForeground) {
                startAutoJob()
            }
        }
    }

    /**
     * Ручной полный sync (кнопка «Синхронизировать» в «Планах» и настройках).
     * Первый sync при непустом телефоне сначала спрашивает режим.
     */
    fun syncNow(notify: Boolean = true) {
        nextSyncNotify = notify
        val identity = syncPrefs.load()
        if (identity == null) {
            val msg = Msg(R.string.sync_not_paired)
            setSync { it.copy(statusMessage = msg) }
            if (notify) _state.update { it.copy(message = msg) }
            return
        }
        activePollHandle?.cancel()
        viewModelScope.launch(Dispatchers.IO) {
            waitLoaded()
            if (!syncPrefs.firstSyncDone && !phoneEmpty()) {
                setSync { it.copy(showModeDialog = true) }
                return@launch
            }
            val reuse = pendingSync?.takeIf { it.localRev == localRev }
            runManualSync(replace = false, notify = notify, reuse = reuse)
        }
    }

    fun chooseSyncMode(replace: Boolean) {
        val notify = nextSyncNotify
        setSync { it.copy(showModeDialog = false) }
        viewModelScope.launch(Dispatchers.IO) {
            waitLoaded()
            runManualSync(replace = replace, notify = notify, reuse = null)
        }
    }

    fun cancelSyncMode() {
        setSync {
            it.copy(
                showModeDialog = false,
                statusMessage = Msg(R.string.sync_waiting_choice),
            )
        }
    }

    /** Повтор после ошибки: тот же payload/sync_id, если правок с тех пор не было. */
    fun retrySync() {
        val pending = pendingSync ?: return
        if (_state.value.sync.busy) return
        activePollHandle?.cancel()
        viewModelScope.launch(Dispatchers.IO) {
            waitLoaded()
            runManualSync(replace = false, notify = true, reuse = pending)
        }
    }

    private suspend fun runManualSync(replace: Boolean, notify: Boolean, reuse: PendingSync?) {
        activePollHandle?.cancel()
        var attempt = 0
        while (true) {
            val outcome = performSyncInternal(
                replace = replace,
                notify = notify,
                origin = "manual",
                auto = false,
                reuse = if (attempt == 0) reuse else null,
            )
            if (outcome != SyncOutcome.RETRY) break
            attempt++
            if (attempt > 3) {
                val msg = Msg(R.string.sync_retry_later)
                setSync { it.copy(busy = false, canRetry = false, statusMessage = msg) }
                if (notify) _state.update { it.copy(message = msg) }
                break
            }
            // Даём незавершённой правке дописаться и строим новый снимок.
            delay(100)
        }
        maybeStartAutoJob()
    }

    private enum class SyncOutcome {
        SUCCESS, RETRY, AUTH, BAD_REQUEST, SNAPSHOT, ERROR, SKIPPED,
    }

    /**
     * Один sync: снимок → POST /v1/sync → применение под dataMutex.
     * ``applied_sync_id`` защищает от потери ответа (сервер выберет базу по
     * подтверждённому id); ``localRev`` — от затирания правок, сделанных во
     * время запроса (тогда ответ отбрасывается и снимок пересобирается).
     */
    private suspend fun performSyncInternal(
        replace: Boolean,
        notify: Boolean,
        origin: String,
        auto: Boolean,
        reuse: PendingSync? = null,
    ): SyncOutcome {
        val identity = syncPrefs.load()
        if (identity == null) {
            val msg = Msg(R.string.sync_not_paired)
            setSync { it.copy(busy = false, statusMessage = msg) }
            if (notify) _state.update { it.copy(message = msg) }
            return SyncOutcome.ERROR
        }
        if (auto) {
            if (!syncMutex.tryLock()) return SyncOutcome.SKIPPED
        } else {
            syncMutex.lock()
        }
        var manualPending: PendingSync? = null
        try {
            if (!auto) {
                setSync {
                    it.copy(
                        busy = true,
                        statusMessage = null,
                        canRetry = false,
                        syncSummary = null,
                        conflictsCount = 0,
                        warnings = emptyList(),
                    )
                }
            }
            val built = try {
                dataMutex.withLock {
                    val rev = localRev
                    if (reuse != null && reuse.localRev == rev) {
                        Triple(reuse.syncId, reuse.payloadJson, rev)
                    } else {
                        val snapshot = SyncApi.buildSnapshot(store)
                        val files: Map<String, com.google.gson.JsonObject?> = if (replace) {
                            SyncApi.SYNC_FILES.associateWith { null }
                        } else {
                            snapshot
                        }
                        val syncId = UUID.randomUUID().toString()
                        val payload = SyncApi.syncRequestBody(
                            syncId = syncId,
                            files = files,
                            clientTime = Iso.now(),
                            appliedSyncId = syncPrefs.appliedSyncId,
                            origin = origin,
                        )
                        Triple(syncId, JsonStore.GSON.toJson(payload), rev)
                    }
                }
            } catch (e: SyncSnapshotException) {
                val msg = Msg(R.string.sync_snapshot_error, listOf(e.fileName))
                setSync { it.copy(busy = false, statusMessage = msg) }
                if (notify) _state.update { it.copy(message = msg) }
                return SyncOutcome.SNAPSHOT
            }
            val request = PendingSync(built.first, built.second, notify, built.third)
            if (!auto) {
                manualPending = request
                pendingSync = request
            }

            val response = try {
                SyncClient.sync(identity.baseUrl, identity.token, request.payloadJson)
            } catch (e: CancellationException) {
                throw e
            } catch (e: SyncServerException) {
                val msg = Msg(R.string.sync_server_error, listOf(e.message ?: ""))
                if (auto) {
                    setSync { it.copy(statusMessage = msg) }
                } else {
                    pendingSync = request
                    setSync { it.copy(busy = false, canRetry = true, statusMessage = msg) }
                    if (notify) _state.update { it.copy(message = msg) }
                }
                return when {
                    e.status == 401 -> SyncOutcome.AUTH
                    e.status in 400..499 -> SyncOutcome.BAD_REQUEST
                    else -> SyncOutcome.ERROR
                }
            } catch (e: SyncNetworkException) {
                val msg = Msg(R.string.sync_net_error, listOf(e.message ?: ""))
                if (auto) {
                    setSync { it.copy(statusMessage = msg) }
                } else {
                    pendingSync = request
                    setSync { it.copy(busy = false, canRetry = true, statusMessage = msg) }
                    if (notify) _state.update { it.copy(message = msg) }
                }
                return SyncOutcome.ERROR
            }

            var retryAfterEdit = false
            dataMutex.withLock {
                if (localRev != built.third) {
                    // Правка во время запроса: старый ответ не применяем.
                    retryAfterEdit = true
                    return@withLock
                }
                val report = SyncApi.applyFiles(store, response.files)
                val pcClocks = response.worldClocks
                val previousClocks = syncPrefs.lastPcClocks
                // Авто не перезаписывает часы, если список ПК не менялся:
                // иначе сотрёт часы, добавленные на телефоне.
                val applyClocks = !auto ||
                    (pcClocks.isNotEmpty() && pcClocks != previousClocks)
                if (applyClocks && pcClocks.isNotEmpty()) {
                    saveWorldClocksFromPc(pcClocks)
                }
                if (report.written.isNotEmpty()) {
                    repository.load()
                    rebuild()
                    rescheduleNotifications()
                }
                syncPrefs.commitApplied(
                    appliedSyncId = response.syncId.ifEmpty { request.syncId },
                    rev = response.rev.ifEmpty { syncPrefs.lastRev },
                    successAt = System.currentTimeMillis(),
                    pcClocks = pcClocks.ifEmpty { previousClocks },
                )
                // Сигнал правки, уже вошедшей в применённый снимок, не нужен.
                localEditSignal.tryReceive()
                val okMsg = Msg(R.string.sync_ok)
                val summary = SyncApi.formatSummary(response.summary)
                val conflicts = response.conflicts
                val warnings = response.warnings.take(MAX_LISTED)
                setSync {
                    it.copy(
                        busy = false,
                        canRetry = false,
                        statusMessage = okMsg,
                        syncSummary = summary,
                        conflictsCount = conflicts,
                        warnings = warnings,
                    )
                }
                if (notify) _state.update { it.copy(message = okMsg) }
                pendingSync = null
            }
            if (retryAfterEdit) {
                if (!auto) {
                    setSync {
                        it.copy(statusMessage = Msg(R.string.sync_retry_later))
                    }
                }
                return SyncOutcome.RETRY
            }
            failureStreak = 0
            if (auto) recordAutoSync()
            return SyncOutcome.SUCCESS
        } catch (e: CancellationException) {
            if (!auto) setSync { it.copy(busy = false) }
            throw e
        } catch (e: Exception) {
            // Ошибка применения (диск) — ответ уже в кэше сервера, повтор безопасен.
            val msg = Msg(R.string.msg_write_fail, listOf(e.message ?: ""))
            if (auto) {
                setSync { it.copy(statusMessage = msg) }
            } else {
                pendingSync = manualPending
                setSync { it.copy(busy = false, canRetry = true, statusMessage = msg) }
                if (notify) _state.update { it.copy(message = msg) }
            }
            return SyncOutcome.ERROR
        } finally {
            syncMutex.unlock()
        }
    }

    // ─── Автосинхронизация: lifecycle, long-poll, backoff ────────────────────

    /** Вызывается из MainActivity.onStart (приложение на экране). */
    fun onForeground() {
        if (autoForeground) return
        autoForeground = true
        autoBlockedAuth = false
        failureStreak = 0
        if (syncPrefs.autoSync && syncPrefs.load() != null) {
            startAutoJob()
        }
    }

    /**
     * MainActivity.onStop: останавливаем цикл. Если остались неотправленные
     * правки — одна попытка без гарантии (процесс могут убить), остальное
     * уйдёт при следующем открытии.
     */
    fun onBackground() {
        if (!autoForeground) return
        autoForeground = false
        stopAutoJob()
        val identity = syncPrefs.load()
        if (identity != null && syncPrefs.autoSync && syncPrefs.dirty) {
            viewModelScope.launch(Dispatchers.IO) {
                waitLoaded()
                if (!autoSyncAllowed() || firstSyncBlocked()) return@launch
                runCatching {
                    ensurePcReachable(identity)
                    performSyncInternal(
                        replace = false,
                        notify = false,
                        origin = "auto",
                        auto = true,
                    )
                }
            }
        }
    }

    override fun onCleared() {
        activePollHandle?.cancel()
        autoJob?.cancel()
        super.onCleared()
    }

    private fun autoSyncAllowed(): Boolean =
        autoForeground && syncPrefs.autoSync && syncPrefs.load() != null && !autoBlockedAuth

    private suspend fun waitLoaded() {
        withTimeoutOrNull(10_000L) {
            while (!_state.value.loaded) delay(50)
        }
    }

    private fun firstSyncBlocked(): Boolean =
        !syncPrefs.firstSyncDone && !phoneEmpty()

    private fun stopAutoJob() {
        activePollHandle?.cancel()
        autoJob?.cancel()
        autoJob = null
    }

    private fun maybeStartAutoJob() {
        if (!autoForeground || !syncPrefs.autoSync || autoBlockedAuth) return
        if (syncPrefs.load() == null) return
        viewModelScope.launch(Dispatchers.IO) {
            waitLoaded()
            if (!autoForeground || !syncPrefs.autoSync || syncPrefs.load() == null) return@launch
            if (!syncPrefs.firstSyncDone && !phoneEmpty()) {
                setSync { it.copy(statusMessage = Msg(R.string.sync_waiting_choice)) }
                return@launch
            }
            startAutoJob()
        }
    }

    private fun startAutoJob() {
        if (!autoForeground || !syncPrefs.autoSync || autoBlockedAuth) return
        if (autoJob?.isActive == true) return
        while (localEditSignal.tryReceive().isSuccess) { /* stale drain */ }
        autoJob = viewModelScope.launch(Dispatchers.IO) {
            waitLoaded()
            var initial = true
            var needSync = false
            while (isActive && autoSyncAllowed()) {
                try {
                    val identity = ensurePcReachable(syncPrefs.load() ?: break)
                    if (initial) {
                        initial = false
                        needSync = !AutoSyncPolicy.shouldSkipOpen(
                            syncPrefs.lastSuccessAt,
                            System.currentTimeMillis(),
                            syncPrefs.dirty,
                        )
                    } else if (syncPrefs.dirty) {
                        // Правка, не ушедшая ранее (ПК был офлайн/ошибка).
                        needSync = true
                    }
                    if (needSync) {
                        needSync = false
                        if (!firstSyncBlocked()) {
                            waitForEditorClosed()
                            waitMinAutoGap()
                            if (!isActive || !autoSyncAllowed()) break
                            val outcome = performSyncInternal(
                                replace = false,
                                notify = false,
                                origin = "auto",
                                auto = true,
                            )
                            if (outcome == SyncOutcome.RETRY) {
                                debounceLocalEdits()
                                needSync = true
                                continue
                            }
                            if (outcome == SyncOutcome.AUTH) {
                                autoBlockedAuth = true
                                break
                            }
                            if (outcome == SyncOutcome.BAD_REQUEST ||
                                outcome == SyncOutcome.SNAPSHOT
                            ) {
                                break
                            }
                            if (outcome == SyncOutcome.ERROR) {
                                failureStreak++
                                if (!waitBackoff()) break
                                continue
                            }
                            if (outcome == SyncOutcome.SKIPPED) {
                                // Ручной sync занял мьютекс — не крутимся.
                                delay(1_000L)
                                continue
                            }
                        }
                    }
                    if (firstSyncBlocked()) {
                        setSync { it.copy(statusMessage = Msg(R.string.sync_waiting_choice)) }
                        break
                    }
                    if (autoSyncsLastMinute() >= AutoSyncPolicy.MAX_SYNCS_PER_MINUTE) {
                        delay(AutoSyncPolicy.RATE_PAUSE_MS)
                        continue
                    }
                    val rev = syncPrefs.lastRev
                    if (rev.isEmpty()) {
                        if (syncPrefs.lastSuccessAt == 0L) {
                            needSync = true
                            continue
                        }
                        setSync { it.copy(statusMessage = Msg(R.string.sync_auto_unavailable)) }
                        break
                    }
                    when (val poll = pollStatusOrLocalEdit(identity, rev)) {
                        is PollResult.Changed -> {
                            waitForEditorClosed()
                            waitMinAutoGap()
                            if (!isActive || !autoSyncAllowed()) break
                            val outcome = performSyncInternal(
                                replace = false,
                                notify = false,
                                origin = "auto",
                                auto = true,
                            )
                            if (outcome == SyncOutcome.RETRY) {
                                debounceLocalEdits()
                                needSync = true
                            } else if (outcome == SyncOutcome.AUTH) {
                                autoBlockedAuth = true
                                break
                            } else if (outcome == SyncOutcome.BAD_REQUEST ||
                                outcome == SyncOutcome.SNAPSHOT
                            ) {
                                break
                            } else if (outcome == SyncOutcome.ERROR) {
                                failureStreak++
                                if (!waitBackoff()) break
                            } else if (outcome == SyncOutcome.SKIPPED) {
                                delay(1_000L)
                            }
                        }
                        is PollResult.LocalEdit -> {
                            debounceLocalEdits()
                            if (!isActive || !autoSyncAllowed()) break
                            needSync = true
                        }
                        is PollResult.Cancelled -> continue
                        is PollResult.IdleTimeout -> continue
                        is PollResult.Failed -> throw poll.error
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: SyncAutoUnsupportedException) {
                    setSync { it.copy(statusMessage = Msg(R.string.sync_auto_unavailable)) }
                    break
                } catch (e: SyncServerException) {
                    if (e.status == 401) {
                        autoBlockedAuth = true
                        setSync { it.copy(statusMessage = Msg(R.string.sync_auto_auth_error)) }
                        break
                    }
                    if (e.status in 400..499) {
                        setSync {
                            it.copy(
                                statusMessage = Msg(
                                    R.string.sync_server_error,
                                    listOf(e.message ?: ""),
                                ),
                            )
                        }
                        break
                    }
                    failureStreak++
                    if (!waitBackoff()) break
                } catch (e: SyncNetworkException) {
                    failureStreak++
                    if (!waitBackoff()) break
                } catch (e: Exception) {
                    failureStreak++
                    if (!waitBackoff()) break
                }
            }
        }
    }

    private fun newNonce(): String {
        val bytes = ByteArray(16)
        secureRandom.nextBytes(bytes)
        return bytes.joinToString("") { "%02x".format(it) }
    }

    /**
     * Проверка, что по сохранённому IP отвечает именно наш ПК (proof из
     * /v1/ping). При сетевой ошибке — один автопоиск (не чаще раза в 5 мин)
     * с проверкой proof и обновлением адреса.
     */
    private fun ensurePcReachable(identity: SyncPrefs.Identity): SyncPrefs.Identity {
        val nonce = newNonce()
        try {
            val ping = SyncClient.ping(identity.baseUrl, identity.deviceId, nonce)
            verifyPing(identity, nonce, ping.proof)
            return identity
        } catch (e: SyncNetworkException) {
            val now = System.currentTimeMillis()
            if (now - lastDiscoverAt < AutoSyncPolicy.REDISCOVER_INTERVAL_MS) throw e
            lastDiscoverAt = now
            val found = runCatching { SyncClient.discover() }.getOrElse { emptyList() }
            for (candidate in found) {
                val probeNonce = newNonce()
                val ping = try {
                    SyncClient.ping(candidate.url, identity.deviceId, probeNonce)
                } catch (ex: SyncNetworkException) {
                    continue
                }
                val proof = ping.proof ?: continue
                if (SyncApi.verifyPingProof(identity.token, probeNonce, proof)) {
                    syncPrefs.updateBaseUrl(candidate.url)
                    setSync {
                        it.copy(
                            baseUrl = candidate.url,
                            discoveredUrl = candidate.url,
                            discoveredName = candidate.name,
                        )
                    }
                    return SyncPrefs.Identity(candidate.url, identity.token, identity.deviceId)
                }
            }
            throw e
        }
    }

    private fun verifyPing(identity: SyncPrefs.Identity, nonce: String, proof: String?) {
        if (proof == null || !SyncApi.verifyPingProof(identity.token, nonce, proof)) {
            throw SyncAutoUnsupportedException("PC did not prove identity")
        }
    }

    private sealed interface PollResult {
        data class Changed(val rev: String) : PollResult
        data object LocalEdit : PollResult
        data object Cancelled : PollResult
        data object IdleTimeout : PollResult
        data class Failed(val error: Throwable) : PollResult
    }

    /**
     * Long-poll /v1/status до 25 с, параллельно ждём локальную правку.
     * Правка/ручной sync/фон прерывают запрос через disconnect() — это не
     * офлайн. Новый запрос с тем же устройством вытесняет старый на сервере.
     */
    private suspend fun pollStatusOrLocalEdit(
        identity: SyncPrefs.Identity,
        rev: String,
    ): PollResult {
        val handle = SyncClient.RequestHandle()
        activePollHandle = handle
        return coroutineScope {
            val status = async(Dispatchers.IO) {
                runCatching {
                    SyncClient.status(
                        identity.baseUrl,
                        identity.token,
                        rev,
                        AutoSyncPolicy.LONG_POLL_WAIT_SECONDS,
                        handle,
                    )
                }
            }
            try {
                select<PollResult> {
                    status.onAwait { result ->
                        result.fold(
                            onSuccess = { info ->
                                if (info.changed) {
                                    PollResult.Changed(info.rev)
                                } else {
                                    PollResult.IdleTimeout
                                }
                            },
                            onFailure = { error ->
                                if (error is CancellationException) {
                                    throw error
                                }
                                if (error is SyncNetworkException && handle.cancelled) {
                                    PollResult.Cancelled
                                } else {
                                    PollResult.Failed(error)
                                }
                            },
                        )
                    }
                    localEditSignal.onReceive {
                        handle.cancel()
                        status.cancel()
                        PollResult.LocalEdit
                    }
                }
            } finally {
                if (activePollHandle === handle) activePollHandle = null
            }
        }
    }

    private suspend fun waitForEditorClosed() {
        while (autoForeground && _state.value.editor != null) {
            if (!autoSyncAllowed()) return
            delay(200)
        }
    }

    /** Не чаще одного автосинка в MIN_AUTO_GAP_MS (5 с). */
    private suspend fun waitMinAutoGap() {
        if (lastAutoSyncAt <= 0L) return
        val wait = AutoSyncPolicy.MIN_AUTO_GAP_MS -
            (System.currentTimeMillis() - lastAutoSyncAt)
        if (wait > 0) delay(wait)
    }

    /** Debounce правок: 3 с тишины, но не дольше 15 с подряд. */
    private suspend fun debounceLocalEdits() {
        var elapsed = 0L
        while (elapsed < AutoSyncPolicy.DEBOUNCE_MAX_MS) {
            val more = withTimeoutOrNull(AutoSyncPolicy.DEBOUNCE_MS) {
                localEditSignal.receive()
            }
            if (more == null) return
            elapsed += AutoSyncPolicy.DEBOUNCE_MS
        }
    }

    /** Пауза перед повтором при офлайне/5xx; прерывается локальной правкой. */
    private suspend fun waitBackoff(): Boolean {
        val jitter = secureRandom.nextDouble() * 0.4 - 0.2
        val delayMs = AutoSyncPolicy.backoffMs(failureStreak, jitter)
        setSync { it.copy(statusMessage = Msg(R.string.sync_auto_offline)) }
        val edited = withTimeoutOrNull(delayMs) { localEditSignal.receive() } != null
        if (edited) localEditSignal.trySend(Unit)
        return autoForeground && autoSyncAllowed()
    }

    private fun recordAutoSync() {
        synchronized(autoSyncTimes) {
            val now = System.currentTimeMillis()
            while (autoSyncTimes.isNotEmpty() && now - autoSyncTimes.first() > 60_000) {
                autoSyncTimes.removeFirst()
            }
            autoSyncTimes.addLast(now)
        }
        lastAutoSyncAt = System.currentTimeMillis()
    }

    private fun autoSyncsLastMinute(): Int = synchronized(autoSyncTimes) {
        val now = System.currentTimeMillis()
        while (autoSyncTimes.isNotEmpty() && now - autoSyncTimes.first() > 60_000) {
            autoSyncTimes.removeFirst()
        }
        autoSyncTimes.size
    }

    private fun phoneEmpty(): Boolean =
        repository.events.isEmpty() && repository.notesSorted().isEmpty()

    /**
     * Пересчёт напоминаний по событиям из памяти репозитория. Вызывать только
     * с рабочего потока ([Dispatchers.IO]); ошибки глушит сам планировщик
     * (журнал [DebugReport]).
     */
    private fun rescheduleNotifications() {
        appContext?.let {
            NotificationScheduler.reschedule(it, repository.events) { ev ->
                repository.paymentDueDate(ev)
            }
        }
    }

    private fun deviceName(): String =
        android.os.Build.MODEL?.takeIf { it.isNotBlank() } ?: "Android"

    companion object {
        /** Спец-значение фильтра «заметки без тегов». */
        const val UNTAGGED = "\u0000untagged"

        private val CODE_RE = Regex("^\\d{6}$")
        private const val MAX_LISTED = 3
    }
}
