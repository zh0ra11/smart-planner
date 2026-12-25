package ru.smartplanner.mobile.ui

import android.Manifest
import android.os.Build
import android.os.SystemClock
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.annotation.StringRes
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Create
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.List
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.UiPrefs
import ru.smartplanner.mobile.domain.BackAction
import ru.smartplanner.mobile.domain.BackPolicy
import ru.smartplanner.mobile.domain.NavTabs
import java.time.LocalDate

/**
 * Корень UI: навигация (снизу, сбоку или справа — настройка «Интерфейс»),
 * «Ещё» для скрытых вкладок, полноэкранные редакторы поверх вкладок.
 * Набор вкладок: Календарь · Планы · Оплаты · Время · Привычки · Важное ·
 * Заметки · Доставка · Настройки.
 */
@Composable
fun AppRoot(vm: PlannerViewModel) {
    val state = vm.state.collectAsStateValue()
    val today = LocalDate.now()
    val snackbarHost = remember { SnackbarHostState() }
    val context = LocalContext.current
    val activity = remember(context) { context.findActivity() }

    // Сообщения VM (экспорт/импорт/ошибки записи) — в снэкбар, затем гасим.
    val messageText = state.message?.let {
        stringResource(it.resId, *it.args.toTypedArray())
    }
    LaunchedEffect(messageText) {
        val text = messageText ?: return@LaunchedEffect
        snackbarHost.showSnackbar(text)
        vm.consumeMessage()
    }

    // Android 13+: один раз при первом событии с напоминанием.
    val notifPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { vm.consumeNotifPrompt() }
    LaunchedEffect(state.promptNotifPermission) {
        if (state.promptNotifPermission && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            notifPermissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    val editor = state.editor
    if (editor != null) {
        // «Назад» в редакторах (заметка, событие, новое, доставка) закрывает
        // редактор, как стрелка, а не выходит из приложения.
        BackHandler { vm.closeEditor() }
        when (editor) {
            is PlannerViewModel.Editor.EventEditor ->
                EventEditorScreen(
                    vm,
                    editor.eventId,
                    habitDefault = editor.habitDefault,
                    importantDefault = editor.importantDefault,
                )
            is PlannerViewModel.Editor.NoteEditor ->
                NoteEditorScreen(vm, editor.noteId)
            is PlannerViewModel.Editor.DeliveryEditor ->
                DeliveryEditorScreen(vm, editor.planId)
        }
        return
    }

    val navPosition = state.ui.navPosition
    val side = navPosition == UiPrefs.NAV_SIDE || navPosition == UiPrefs.NAV_RIGHT
    val right = navPosition == UiPrefs.NAV_RIGHT
    val allTabs = remember { PlannerViewModel.Tab.values().toList() }
    val allNames = remember { allTabs.map { it.name } }
    val directTabs = NavTabs.directTabs(allNames, state.ui.hiddenTabs, side)
        .map { PlannerViewModel.Tab.valueOf(it) }
    val overflowTabs = NavTabs.overflowTabs(allNames, state.ui.hiddenTabs, side)
        .map { PlannerViewModel.Tab.valueOf(it) }
    var showMore by rememberSaveable { mutableStateOf(false) }
    val hasMore = overflowTabs.isNotEmpty()

    // «Назад» на корневом экране: настройка «Кнопка «Назад»».
    // Диалог «Ещё» и прочие AlertDialog перехватывают «Назад» сами
    // (onDismissRequest), поэтому при showMore корневой обработчик выключен.
    val backHint = stringResource(R.string.back_press_again)
    var lastBackAt by remember { mutableLongStateOf(-BackPolicy.WINDOW_MS - 1) }
    BackHandler(enabled = !showMore) {
        val now = SystemClock.elapsedRealtime()
        val action = BackPolicy.decide(
            behavior = state.ui.backBehavior,
            onDefaultTab = state.tab == state.ui.defaultTab,
            sinceLastPressMs = now - lastBackAt,
        )
        when (action) {
            BackAction.EXIT -> activity?.finish()
            BackAction.OPEN_DEFAULT_AND_HINT -> {
                vm.selectTab(state.ui.defaultTab)
                lastBackAt = now
                Toast.makeText(context, backHint, Toast.LENGTH_SHORT).show()
            }
            BackAction.SHOW_HINT -> {
                lastBackAt = now
                Toast.makeText(context, backHint, Toast.LENGTH_SHORT).show()
            }
        }
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snackbarHost) },
        floatingActionButton = {
            when (state.tab) {
                PlannerViewModel.Tab.CALENDAR,
                PlannerViewModel.Tab.PLANS, PlannerViewModel.Tab.PAYMENTS ->
                    FloatingActionButton(onClick = { vm.openEventEditor(null) }) {
                        Icon(Icons.Filled.Add, contentDescription = stringResource(R.string.add_event))
                    }
                PlannerViewModel.Tab.HABITS ->
                    FloatingActionButton(
                        onClick = { vm.openEventEditor(null, habitDefault = true) },
                    ) {
                        Icon(
                            Icons.Filled.Add,
                            contentDescription = stringResource(R.string.editor_new_habit),
                        )
                    }
                PlannerViewModel.Tab.IMPORTANT ->
                    FloatingActionButton(
                        onClick = { vm.openEventEditor(null, importantDefault = true) },
                    ) {
                        Icon(
                            Icons.Filled.Add,
                            contentDescription = stringResource(R.string.important_new),
                        )
                    }
                PlannerViewModel.Tab.NOTES ->
                    FloatingActionButton(onClick = { vm.createNote() }) {
                        Icon(Icons.Filled.Add, contentDescription = stringResource(R.string.add_note))
                    }
                PlannerViewModel.Tab.DELIVERY ->
                    FloatingActionButton(onClick = { vm.openDeliveryEditor(null) }) {
                        Icon(
                            Icons.Filled.Add,
                            contentDescription = stringResource(R.string.delivery_new),
                        )
                    }
                PlannerViewModel.Tab.TIME, PlannerViewModel.Tab.SETTINGS -> Unit
            }
        },
        bottomBar = {
            if (!side) {
                NavigationBar {
                    directTabs.forEach { tab ->
                        NavigationBarItem(
                            selected = state.tab == tab,
                            onClick = { vm.selectTab(tab) },
                            icon = { Icon(tabIcon(tab), contentDescription = null) },
                            label = { Text(stringResource(tabLabel(tab))) },
                        )
                    }
                    if (hasMore) {
                        NavigationBarItem(
                            selected = state.tab in overflowTabs,
                            onClick = { showMore = true },
                            icon = { Icon(Icons.Filled.MoreVert, contentDescription = null) },
                            label = { Text(stringResource(R.string.tab_more)) },
                        )
                    }
                }
            }
        },
    ) { contentPadding ->
        Row(
            modifier = Modifier
                .fillMaxSize()
                .padding(contentPadding),
        ) {
            if (side && !right) {
                NavigationRail {
                    directTabs.forEach { tab ->
                        NavigationRailItem(
                            selected = state.tab == tab,
                            onClick = { vm.selectTab(tab) },
                            icon = { Icon(tabIcon(tab), contentDescription = null) },
                            label = { Text(stringResource(tabLabel(tab))) },
                        )
                    }
                    if (hasMore) {
                        NavigationRailItem(
                            selected = state.tab in overflowTabs,
                            onClick = { showMore = true },
                            icon = { Icon(Icons.Filled.MoreVert, contentDescription = null) },
                            label = { Text(stringResource(R.string.tab_more)) },
                        )
                    }
                }
            }
            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxSize(),
            ) {
                when (state.tab) {
                    PlannerViewModel.Tab.CALENDAR -> CalendarScreen(vm)
                    PlannerViewModel.Tab.PLANS -> PlansScreen(vm, today)
                    PlannerViewModel.Tab.PAYMENTS -> PaymentsScreen(vm, today)
                    PlannerViewModel.Tab.TIME -> TimeScreen(vm)
                    PlannerViewModel.Tab.HABITS -> HabitsScreen(vm)
                    PlannerViewModel.Tab.IMPORTANT -> ImportantScreen(vm)
                    PlannerViewModel.Tab.NOTES -> NotesScreen(vm)
                    PlannerViewModel.Tab.DELIVERY -> DeliveryScreen(vm)
                    PlannerViewModel.Tab.SETTINGS -> SettingsScreen(vm)
                }
            }
            if (right) {
                RightIconRail(
                    tabs = directTabs,
                    current = state.tab,
                    overflowTabs = overflowTabs,
                    hasMore = hasMore,
                    onSelect = { vm.selectTab(it) },
                    onMore = { showMore = true },
                )
            }
        }
    }

    if (state.sync.showModeDialog) {
        AlertDialog(
            onDismissRequest = { vm.cancelSyncMode() },
            title = { Text(stringResource(R.string.sync_mode_title)) },
            text = { Text(stringResource(R.string.sync_mode_text)) },
            confirmButton = {
                Row(
                    horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(8.dp),
                ) {
                    TextButton(onClick = { vm.chooseSyncMode(replace = false) }) {
                        Text(stringResource(R.string.sync_mode_merge))
                    }
                    TextButton(onClick = { vm.chooseSyncMode(replace = true) }) {
                        Text(stringResource(R.string.sync_mode_replace))
                    }
                }
            },
        )
    }

    if (showMore) {
        AlertDialog(
            onDismissRequest = { showMore = false },
            title = { Text(stringResource(R.string.tab_more)) },
            text = {
                Column {
                    overflowTabs.forEach { tab ->
                        TextButton(
                            onClick = {
                                vm.selectTab(tab)
                                showMore = false
                            },
                            modifier = Modifier.padding(vertical = 2.dp),
                        ) {
                            Icon(tabIcon(tab), contentDescription = null)
                            Text(
                                text = stringResource(tabLabel(tab)),
                                modifier = Modifier.padding(start = 12.dp),
                            )
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { showMore = false }) {
                    Text(stringResource(R.string.btn_close))
                }
            },
        )
    }
}

/**
 * Правая узкая панель: только маленькие значки без подписей, по центру
 * правого края — занимает минимум места (пункт «Справа»).
 */
@Composable
private fun RightIconRail(
    tabs: List<PlannerViewModel.Tab>,
    current: PlannerViewModel.Tab,
    overflowTabs: List<PlannerViewModel.Tab>,
    hasMore: Boolean,
    onSelect: (PlannerViewModel.Tab) -> Unit,
    onMore: () -> Unit,
) {
    Box(
        modifier = Modifier
            .fillMaxHeight()
            .width(44.dp)
            .background(MaterialTheme.colorScheme.surface),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            modifier = Modifier
                .verticalScroll(rememberScrollState())
                .padding(vertical = 4.dp),
            verticalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(2.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            tabs.forEach { tab ->
                RightRailIcon(
                    icon = tabIcon(tab),
                    label = stringResource(tabLabel(tab)),
                    selected = current == tab,
                    onClick = { onSelect(tab) },
                )
            }
            if (hasMore) {
                RightRailIcon(
                    icon = Icons.Filled.MoreVert,
                    label = stringResource(R.string.tab_more),
                    selected = current in overflowTabs,
                    onClick = onMore,
                )
            }
        }
    }
}

@Composable
private fun RightRailIcon(
    icon: ImageVector,
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
) {
    val scheme = MaterialTheme.colorScheme
    Box(
        modifier = Modifier
            .size(36.dp)
            .clip(CircleShape)
            .background(if (selected) scheme.primary.copy(alpha = 0.18f) else scheme.surface)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = label,
            tint = if (selected) scheme.primary else scheme.onSurfaceVariant,
            modifier = Modifier.size(20.dp),
        )
    }
}

private fun tabIcon(tab: PlannerViewModel.Tab): ImageVector = when (tab) {
    PlannerViewModel.Tab.CALENDAR -> Icons.Filled.DateRange
    PlannerViewModel.Tab.PLANS -> Icons.Filled.List
    PlannerViewModel.Tab.PAYMENTS -> SpIcons.CardDollar
    PlannerViewModel.Tab.TIME -> SpIcons.Clock
    PlannerViewModel.Tab.HABITS -> Icons.Filled.CheckCircle
    PlannerViewModel.Tab.IMPORTANT -> Icons.Filled.Star
    PlannerViewModel.Tab.NOTES -> Icons.Filled.Create
    PlannerViewModel.Tab.DELIVERY -> SpIcons.Truck
    PlannerViewModel.Tab.SETTINGS -> Icons.Filled.Settings
}

@StringRes
internal fun tabLabel(tab: PlannerViewModel.Tab): Int = when (tab) {
    PlannerViewModel.Tab.CALENDAR -> R.string.tab_calendar
    PlannerViewModel.Tab.PLANS -> R.string.tab_plans
    PlannerViewModel.Tab.PAYMENTS -> R.string.tab_payments
    PlannerViewModel.Tab.TIME -> R.string.tab_time
    PlannerViewModel.Tab.HABITS -> R.string.tab_habits
    PlannerViewModel.Tab.IMPORTANT -> R.string.tab_important
    PlannerViewModel.Tab.NOTES -> R.string.tab_notes
    PlannerViewModel.Tab.DELIVERY -> R.string.tab_delivery
    PlannerViewModel.Tab.SETTINGS -> R.string.tab_settings
}
