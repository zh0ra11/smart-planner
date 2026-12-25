package ru.smartplanner.mobile.ui

import android.app.AlarmManager
import android.app.NotificationManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import ru.smartplanner.mobile.DebugReport
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.UiPrefs
import ru.smartplanner.mobile.data.Template
import ru.smartplanner.mobile.domain.parseIsoDate
import ru.smartplanner.mobile.notifications.NotificationScheduler
import ru.smartplanner.mobile.notifications.OemSettings
import java.time.LocalDate

/**
 * «Настройки»: счётчики, ошибки загрузки, экспорт/импорт ``.sp`` через SAF.
 * Все записи в файлы данных идут только через [JsonStore] (filesDir/data);
 * во внешний файл — только по явномy действию и только через Uri из SAF.
 */
@Composable
fun SettingsScreen(vm: PlannerViewModel) {
    val state = vm.state.collectAsStateValue()
    val context = LocalContext.current

    val exportLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.CreateDocument("application/zip"),
    ) { uri ->
        if (uri != null) vm.exportSp(context.contentResolver, uri)
    }
    val importLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument(),
    ) { uri ->
        if (uri != null) vm.importSp(context.contentResolver, uri)
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
    ) {
        ScreenHeader(title = stringResource(R.string.tab_settings))

        // ─── Интерфейс: язык, навигация, скрытые в «Ещё» вкладки ───────────
        val activity = remember(context) { context.findActivity() }
        Card(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
            colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surface,
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.settings_interface),
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = stringResource(R.string.settings_language),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 10.dp, bottom = 4.dp),
                )
                HorizontalScrollRow {
                    listOf(
                        UiPrefs.LANG_SYSTEM to R.string.settings_lang_system,
                        UiPrefs.LANG_RU to R.string.settings_lang_ru,
                        UiPrefs.LANG_EN to R.string.settings_lang_en,
                    ).forEach { (code, label) ->
                        FilterChip(
                            selected = state.ui.language == code,
                            onClick = {
                                if (state.ui.language != code) {
                                    vm.setLanguage(code)
                                    activity?.recreate()
                                }
                            },
                            label = { Text(stringResource(label)) },
                        )
                    }
                }
                Text(
                    text = stringResource(R.string.settings_theme),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 10.dp, bottom = 4.dp),
                )
                HorizontalScrollRow {
                    listOf(
                        UiPrefs.THEME_DARK to R.string.settings_theme_dark,
                        UiPrefs.THEME_AMOLED to R.string.settings_theme_amoled,
                        UiPrefs.THEME_LIGHT to R.string.settings_theme_light,
                        UiPrefs.THEME_SYSTEM to R.string.settings_theme_system,
                    ).forEach { (code, label) ->
                        FilterChip(
                            selected = state.ui.theme == code,
                            onClick = { vm.setTheme(code) },
                            label = { Text(stringResource(label)) },
                        )
                    }
                }
                Text(
                    text = stringResource(R.string.settings_nav_position),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 10.dp, bottom = 4.dp),
                )
                HorizontalScrollRow {
                    FilterChip(
                        selected = state.ui.navPosition == UiPrefs.NAV_BOTTOM,
                        onClick = { vm.setNavPosition(UiPrefs.NAV_BOTTOM) },
                        label = { Text(stringResource(R.string.settings_nav_bottom)) },
                    )
                    FilterChip(
                        selected = state.ui.navPosition == UiPrefs.NAV_SIDE,
                        onClick = { vm.setNavPosition(UiPrefs.NAV_SIDE) },
                        label = { Text(stringResource(R.string.settings_nav_side)) },
                    )
                    FilterChip(
                        selected = state.ui.navPosition == UiPrefs.NAV_RIGHT,
                        onClick = { vm.setNavPosition(UiPrefs.NAV_RIGHT) },
                        label = { Text(stringResource(R.string.settings_nav_right)) },
                    )
                }
                Text(
                    text = stringResource(R.string.settings_tabs),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 10.dp, bottom = 2.dp),
                )
                PlannerViewModel.Tab.values().forEach { tab ->
                    val shown = tab.name !in state.ui.hiddenTabs
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Checkbox(
                            checked = shown,
                            onCheckedChange = { checked -> vm.setTabHidden(tab, !checked) },
                        )
                        Text(
                            text = stringResource(tabLabel(tab)),
                            style = MaterialTheme.typography.bodyMedium,
                        )
                    }
                }
                Text(
                    text = stringResource(R.string.settings_tabs_hint),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Text(
                    text = stringResource(R.string.settings_back),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 12.dp, bottom = 2.dp),
                )
                listOf(
                    UiPrefs.BACK_EXIT to R.string.settings_back_exit,
                    UiPrefs.BACK_DEFAULT_TAB to R.string.settings_back_default_tab,
                    UiPrefs.BACK_DOUBLE to R.string.settings_back_double,
                ).forEach { (code, label) ->
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { vm.setBackBehavior(code) },
                    ) {
                        RadioButton(
                            selected = state.ui.backBehavior == code,
                            onClick = { vm.setBackBehavior(code) },
                        )
                        Text(
                            text = stringResource(label),
                            style = MaterialTheme.typography.bodyMedium,
                            modifier = Modifier
                                .weight(1f)
                                .padding(start = 4.dp),
                        )
                    }
                }
                Text(
                    text = stringResource(R.string.settings_default_tab),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 8.dp, bottom = 4.dp),
                )
                HorizontalScrollRow {
                    PlannerViewModel.Tab.values().forEach { tab ->
                        FilterChip(
                            selected = state.ui.defaultTab == tab,
                            onClick = { vm.setDefaultTab(tab) },
                            label = { Text(stringResource(tabLabel(tab))) },
                        )
                    }
                }
            }
        }

        Card(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
            colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surface,
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.settings_storage),
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = stringResource(R.string.events_count, state.eventTotal),
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.padding(top = 6.dp),
                )
                Text(
                    text = stringResource(R.string.notes_count, state.noteTotal),
                    style = MaterialTheme.typography.bodyMedium,
                )
                if (state.loadErrors.isNotEmpty()) {
                    Text(
                        text = stringResource(R.string.load_error, state.loadErrors.joinToString("; ")),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.tertiary,
                        modifier = Modifier.padding(top = 8.dp),
                    )
                }
            }
        }

        Card(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
            colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surface,
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.settings_sp_title),
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = stringResource(R.string.settings_sp_hint),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 4.dp, bottom = 10.dp),
                )
                Row(horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(12.dp)) {
                    Button(
                        onClick = { exportLauncher.launch(vm.suggestExportName()) },
                        enabled = !state.busy,
                    ) {
                        Text(stringResource(R.string.settings_export))
                    }
                    OutlinedButton(
                        onClick = {
                            importLauncher.launch(
                                arrayOf("application/zip", "application/octet-stream", "*/*"),
                            )
                        },
                        enabled = !state.busy,
                    ) {
                        Text(stringResource(R.string.settings_import))
                    }
                }
                if (state.busy) {
                    LinearProgressIndicator(
                        modifier = Modifier.fillMaxWidth().padding(top = 12.dp),
                    )
                }
                state.message?.let { msg ->
                    Text(
                        text = stringResource(msg.resId, *msg.args.toTypedArray()),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.padding(top = 10.dp),
                    )
                }
            }
        }

        // ─── Шаблоны (Q6e) ───────────────────────────────────────────────────
        var templatesDate by rememberSaveable { mutableStateOf(LocalDate.now().toString()) }
        var templateToDelete by remember { mutableStateOf<Template?>(null) }
        val templatesDateError = parseIsoDate(templatesDate.trim()) == null
        Card(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
            colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surface,
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.templates_title),
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = stringResource(R.string.templates_hint),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 4.dp, bottom = 10.dp),
                )
                OutlinedTextField(
                    value = templatesDate,
                    onValueChange = { templatesDate = it },
                    label = { Text(stringResource(R.string.f_date)) },
                    placeholder = { Text("2026-03-01") },
                    singleLine = true,
                    isError = templatesDateError,
                    supportingText = {
                        if (templatesDateError) Text(stringResource(R.string.err_date_format))
                    },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text),
                    modifier = Modifier.fillMaxWidth(),
                )
                if (state.templates.isEmpty()) {
                    Text(
                        text = stringResource(R.string.templates_empty),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(top = 8.dp),
                    )
                } else {
                    state.templates.forEach { template ->
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.fillMaxWidth().padding(top = 10.dp),
                        ) {
                            Column(Modifier.weight(1f)) {
                                Text(
                                    text = template.name,
                                    style = MaterialTheme.typography.bodyLarge,
                                )
                                Text(
                                    text = templatePreview(template),
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            Button(
                                onClick = {
                                    val day = parseIsoDate(templatesDate.trim()) ?: return@Button
                                    vm.applyTemplate(template.id, day)
                                },
                                enabled = !templatesDateError && !state.busy,
                            ) {
                                Text(stringResource(R.string.templates_apply))
                            }
                            IconButton(onClick = { templateToDelete = template }) {
                                Icon(
                                    Icons.Filled.Delete,
                                    contentDescription = stringResource(R.string.templates_delete_title),
                                    tint = MaterialTheme.colorScheme.tertiary,
                                )
                            }
                        }
                    }
                }
            }
        }

        templateToDelete?.let { template ->
            AlertDialog(
                onDismissRequest = { templateToDelete = null },
                title = { Text(stringResource(R.string.templates_delete_title)) },
                text = { Text(stringResource(R.string.templates_delete_text, template.name)) },
                confirmButton = {
                    TextButton(onClick = {
                        templateToDelete = null
                        vm.deleteTemplate(template.id)
                    }) {
                        Text(stringResource(R.string.btn_delete))
                    }
                },
                dismissButton = {
                    TextButton(onClick = { templateToDelete = null }) {
                        Text(stringResource(R.string.btn_cancel))
                    }
                },
            )
        }

        // ─── Синхронизация с ПК по локальному Wi-Fi ─────────────────────────
        val sync = state.sync
        Card(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
            colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surface,
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.sync_title),
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = stringResource(R.string.sync_hint),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 4.dp, bottom = 10.dp),
                )
                if (sync.paired) {
                    Text(
                        text = stringResource(R.string.sync_connected, sync.baseUrl),
                        style = MaterialTheme.typography.bodyMedium,
                        modifier = Modifier.padding(bottom = 8.dp),
                    )
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier.fillMaxWidth().padding(bottom = 4.dp),
                    ) {
                        Checkbox(
                            checked = sync.autoSync,
                            onCheckedChange = { vm.setAutoSync(it) },
                            enabled = !sync.busy,
                        )
                        Column(modifier = Modifier.padding(start = 4.dp)) {
                            Text(
                                text = stringResource(R.string.sync_auto_title),
                                style = MaterialTheme.typography.bodyMedium,
                            )
                            Text(
                                text = stringResource(R.string.sync_auto_hint),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Button(onClick = { vm.syncNow() }, enabled = !sync.busy) {
                            Text(stringResource(R.string.sync_now))
                        }
                        OutlinedButton(
                            onClick = { vm.disconnectSync() },
                            enabled = !sync.busy,
                        ) {
                            Text(stringResource(R.string.sync_unpair))
                        }
                    }
                } else {
                    var url by rememberSaveable(sync.baseUrl) { mutableStateOf(sync.baseUrl) }
                    var code by rememberSaveable { mutableStateOf("") }
                    OutlinedTextField(
                        value = url,
                        onValueChange = { url = it },
                        label = { Text(stringResource(R.string.sync_address)) },
                        placeholder = { Text(stringResource(R.string.sync_address_hint)) },
                        singleLine = true,
                        enabled = !sync.busy,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = code,
                        onValueChange = { if (it.length <= 6) code = it },
                        label = { Text(stringResource(R.string.sync_code)) },
                        singleLine = true,
                        enabled = !sync.busy,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                    )
                    Row(
                        modifier = Modifier.padding(top = 10.dp),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        OutlinedButton(
                            onClick = { vm.discoverSync() },
                            enabled = !sync.busy && !sync.discovering,
                        ) {
                            Text(
                                stringResource(
                                    if (sync.discovering) R.string.sync_searching
                                    else R.string.sync_find,
                                ),
                            )
                        }
                        Button(
                            onClick = { vm.connectSync(url, code) },
                            enabled = !sync.busy && !sync.discovering,
                        ) {
                            Text(stringResource(R.string.sync_connect))
                        }
                    }
                }
                if (sync.busy || sync.discovering) {
                    LinearProgressIndicator(
                        modifier = Modifier.fillMaxWidth().padding(top = 12.dp),
                    )
                }
                if (sync.canRetry) {
                    Button(
                        onClick = { vm.retrySync() },
                        enabled = !sync.busy,
                        modifier = Modifier.padding(top = 8.dp),
                    ) {
                        Text(stringResource(R.string.sync_retry))
                    }
                }
                sync.statusMessage?.let { msg ->
                    Text(
                        text = stringResource(msg.resId, *msg.args.toTypedArray()),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.tertiary,
                        modifier = Modifier.padding(top = 8.dp),
                    )
                }
                sync.syncSummary?.let {
                    Text(
                        text = stringResource(R.string.sync_summary, it),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.padding(top = 6.dp),
                    )
                }
                if (sync.conflictsCount > 0) {
                    Text(
                        text = stringResource(R.string.sync_conflicts, sync.conflictsCount),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.tertiary,
                        modifier = Modifier.padding(top = 4.dp),
                    )
                }
                if (sync.warnings.isNotEmpty()) {
                    Text(
                        text = stringResource(
                            R.string.sync_warnings,
                            sync.warnings.joinToString(" "),
                        ),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(top = 4.dp),
                    )
                }
            }
        }


        // ─── Уведомления (Q6b) ───────────────────────────────────────────────
        var notifTick by remember { mutableStateOf(0) }
        val lifecycleOwner = LocalLifecycleOwner.current
        DisposableEffect(lifecycleOwner) {
            // Статус разрешений перечитывается при возврате из системных настроек.
            val observer = LifecycleEventObserver { _, event ->
                if (event == Lifecycle.Event.ON_RESUME) notifTick++
            }
            lifecycleOwner.lifecycle.addObserver(observer)
            onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
        }
        val notificationManager = context.getSystemService(NotificationManager::class.java)
        val alarmManager = context.getSystemService(AlarmManager::class.java)
        val notifEnabled = remember(notifTick) {
            notificationManager?.areNotificationsEnabled() == true
        }
        val exactAllowed = remember(notifTick) {
            Build.VERSION.SDK_INT < Build.VERSION_CODES.S ||
                alarmManager?.canScheduleExactAlarms() == true
        }
        val askNotifications = rememberLauncherForActivityResult(
            ActivityResultContracts.RequestPermission(),
        ) { notifTick++ }

        Card(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
            colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surface,
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.notif_title),
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = stringResource(
                        if (notifEnabled) R.string.notif_status_on else R.string.notif_status_off,
                    ),
                    style = MaterialTheme.typography.bodySmall,
                    color = if (notifEnabled) {
                        MaterialTheme.colorScheme.primary
                    } else {
                        MaterialTheme.colorScheme.tertiary
                    },
                    modifier = Modifier.padding(top = 6.dp),
                )
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    Text(
                        text = stringResource(
                            if (exactAllowed) R.string.notif_exact_on else R.string.notif_exact_off,
                        ),
                        style = MaterialTheme.typography.bodySmall,
                        color = if (exactAllowed) {
                            MaterialTheme.colorScheme.primary
                        } else {
                            MaterialTheme.colorScheme.tertiary
                        },
                        modifier = Modifier.padding(top = 2.dp),
                    )
                }
                Row(
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    modifier = Modifier.padding(top = 10.dp),
                ) {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU && !notifEnabled) {
                        Button(
                            onClick = {
                                askNotifications.launch(android.Manifest.permission.POST_NOTIFICATIONS)
                            },
                        ) {
                            Text(stringResource(R.string.notif_allow))
                        }
                    }
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && !exactAllowed) {
                        Button(
                            onClick = {
                                OemSettings.openExactAlarms(context)
                                notifTick++
                            },
                        ) {
                            Text(stringResource(R.string.notif_allow_exact))
                        }
                    }
                    OutlinedButton(
                        onClick = {
                            NotificationScheduler.showTest(context)
                            notifTick++
                        },
                    ) {
                        Text(stringResource(R.string.notif_test))
                    }
                }
                // Надёжность на разных OEM: автозапуск, батарея, инструкция.
                // Без автозапуска Xiaomi/Huawei/Vivo/Oppo не будят приложение
                // после перезагрузки и режут будильники в Doze.
                val oem = remember { OemSettings.currentOem() }
                Text(
                    text = stringResource(R.string.reliability_title),
                    style = MaterialTheme.typography.titleSmall,
                    modifier = Modifier.padding(top = 14.dp),
                )
                Row(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.padding(top = 8.dp),
                ) {
                    OutlinedButton(
                        onClick = {
                            OemSettings.openAutostart(context)
                            notifTick++
                        },
                    ) {
                        Text(stringResource(R.string.reliability_autostart))
                    }
                    OutlinedButton(
                        onClick = {
                            OemSettings.openBatteryOptimization(context)
                            notifTick++
                        },
                    ) {
                        Text(stringResource(R.string.reliability_battery))
                    }
                }
                Row(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.padding(top = 4.dp),
                ) {
                    OutlinedButton(
                        onClick = {
                            OemSettings.openNotificationSettings(context)
                            notifTick++
                        },
                    ) {
                        Text(stringResource(R.string.reliability_notif_settings))
                    }
                }
                Text(
                    text = stringResource(OemSettings.guidanceKey(oem)),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 10.dp),
                )
            }
        }

        // ─── Диагностика: отчёт в «Загрузки» ────────────────────────────────
        var debugPath by remember { mutableStateOf<String?>(null) }
        var debugFailed by remember { mutableStateOf(false) }
        Card(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
            colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surface,
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.debug_title),
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = stringResource(R.string.debug_hint),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 4.dp, bottom = 10.dp),
                )
                Button(
                    onClick = {
                        val path = DebugReport.saveCurrentReport(context)
                        debugPath = path
                        debugFailed = path == null
                    },
                ) {
                    Text(stringResource(R.string.debug_save))
                }
                debugPath?.let { path ->
                    Text(
                        text = stringResource(R.string.debug_saved, path),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.padding(top = 8.dp),
                    )
                }
                if (debugFailed) {
                    Text(
                        text = stringResource(R.string.debug_save_fail),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.tertiary,
                        modifier = Modifier.padding(top = 8.dp),
                    )
                }
            }
        }

        Card(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
            colors = CardDefaults.cardColors(
                containerColor = MaterialTheme.colorScheme.surface,
            ),
        ) {
            Column(Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.settings_about),
                    style = MaterialTheme.typography.titleMedium,
                )
                Text(
                    text = stringResource(R.string.settings_about_text),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(top = 4.dp),
                )
            }
        }
    }
}

/** Короткое описание шаблона по первому шагу (порт ``preview_template``). */
@Composable
private fun templatePreview(template: Template): String {
    val step = template.firstStep
        ?: return stringResource(R.string.templates_no_steps)
    val pieces = ArrayList<String>()
    pieces.add(step.title.ifBlank { stringResource(R.string.templates_untitled) })
    step.time?.let { pieces.add(it) }
    if (step.durationMinutes > 0) {
        pieces.add(stringResource(R.string.templates_duration, step.durationMinutes))
    }
    if (template.steps.size > 1) {
        pieces.add(stringResource(R.string.templates_steps, template.steps.size))
    }
    return pieces.joinToString(" · ")
}
