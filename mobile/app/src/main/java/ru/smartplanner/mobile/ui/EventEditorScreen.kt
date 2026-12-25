package ru.smartplanner.mobile.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.data.Note
import ru.smartplanner.mobile.domain.QuickInputParser
import java.time.LocalDate
import java.util.Locale

/**
 * Создание/редактирование события. Форма правит только известные поля —
 * неизвестные поля события репозиторий сохраняет (Event.raw).
 */
@Composable
fun EventEditorScreen(
    vm: PlannerViewModel,
    eventId: String?,
    habitDefault: Boolean = false,
    importantDefault: Boolean = false,
) {
    val state = vm.state.collectAsStateValue()
    val existing = remember(eventId, state.loaded) { eventId?.let { vm.eventById(it) } }
    // Существовавшее, но пропавшее событие (например, после импорта) — закрываем.
    if (eventId != null && state.loaded && existing == null) {
        LaunchedEffectClose(vm)
        return
    }

    var draft by remember(existing, eventId, habitDefault, importantDefault) {
        mutableStateOf(vm.draftFor(eventId, habitDefault, importantDefault))
    }
    var showRecurrencePicker by remember { mutableStateOf(false) }
    var showNotifyPicker by remember { mutableStateOf(false) }
    var showDeleteConfirm by remember { mutableStateOf(false) }
    var showTemplateSave by remember { mutableStateOf(false) }
    // Быстрый ввод — только для нового события, чтобы не затирать случайно
    // заполненную форму существующего.
    var quickText by remember { mutableStateOf("") }
    var quickFailed by remember { mutableStateOf(false) }
    val quickFallbackTitle = stringResource(R.string.quick_input_fallback)
    val today = LocalDate.now()
    val isDoneToday = existing?.doneOn(today.toString()) ?: false

    fun applyQuickInput() {
        val parsed = QuickInputParser.parse(quickText, today)
        if (!parsed.recognized) {
            quickFailed = true
            return
        }
        quickFailed = false
        val mergedTags = (
            Note.parseNoteTags(draft.tagsText) + parsed.tags
            ).distinctBy { it.lowercase(Locale.ROOT) }
        draft = draft.copy(
            title = parsed.title.ifBlank { draft.title.ifBlank { quickFallbackTitle } },
            date = parsed.date ?: draft.date,
            time = parsed.time ?: draft.time,
            recurrence = parsed.recurrence ?: draft.recurrence,
            tagsText = mergedTags.joinToString(", ").ifBlank { draft.tagsText },
            location = parsed.location ?: draft.location,
            durationMinutes = parsed.durationMinutes ?: draft.durationMinutes,
        )
    }

    Column(Modifier.fillMaxSize()) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 6.dp),
        ) {
            IconButton(onClick = { vm.closeEditor() }) {
                Icon(Icons.Filled.ArrowBack, contentDescription = stringResource(R.string.btn_back))
            }
            Text(
                text = stringResource(
                    when {
                        existing != null -> R.string.editor_edit_event
                        habitDefault -> R.string.editor_new_habit
                        importantDefault -> R.string.important_new
                        else -> R.string.editor_new_event
                    },
                ),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.weight(1f),
            )
            if (existing != null) {
                IconButton(onClick = { showDeleteConfirm = true }) {
                    Icon(
                        Icons.Filled.Delete,
                        contentDescription = stringResource(R.string.btn_delete),
                        tint = MaterialTheme.colorScheme.tertiary,
                    )
                }
            }
        }

        Column(
            modifier = Modifier
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (eventId == null) {
                OutlinedTextField(
                    value = quickText,
                    onValueChange = {
                        quickText = it
                        quickFailed = false
                    },
                    label = { Text(stringResource(R.string.quick_input_title)) },
                    placeholder = { Text(stringResource(R.string.quick_input_hint)) },
                    singleLine = true,
                    isError = quickFailed,
                    supportingText = {
                        if (quickFailed) Text(stringResource(R.string.quick_input_failed))
                    },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                    keyboardActions = KeyboardActions(onDone = { applyQuickInput() }),
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(
                    horizontalArrangement = Arrangement.End,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    TextButton(onClick = { applyQuickInput() }) {
                        Text(stringResource(R.string.quick_input_parse))
                    }
                }
            }
            OutlinedTextField(
                value = draft.title,
                onValueChange = { draft = draft.copy(title = it) },
                label = { Text(stringResource(R.string.f_title)) },
                singleLine = true,
                isError = draft.titleError(),
                supportingText = {
                    if (draft.titleError()) Text(stringResource(R.string.err_title_empty))
                },
                modifier = Modifier.fillMaxWidth(),
            )
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(
                    value = draft.date,
                    onValueChange = { draft = draft.copy(date = it) },
                    label = { Text(stringResource(R.string.f_date)) },
                    placeholder = { Text("2026-03-01") },
                    singleLine = true,
                    isError = draft.dateError(),
                    supportingText = {
                        if (draft.dateError()) Text(stringResource(R.string.err_date_format))
                    },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Text),
                    modifier = Modifier.weight(1f),
                )
                OutlinedTextField(
                    value = draft.time,
                    onValueChange = { draft = draft.copy(time = it) },
                    label = { Text(stringResource(R.string.f_time)) },
                    placeholder = { Text("14:00") },
                    singleLine = true,
                    isError = draft.timeError(),
                    supportingText = {
                        if (draft.timeError()) Text(stringResource(R.string.err_time_format))
                    },
                    modifier = Modifier.weight(1f),
                )
            }
            OutlinedTextField(
                value = draft.description,
                onValueChange = { draft = draft.copy(description = it) },
                label = { Text(stringResource(R.string.f_description)) },
                minLines = 2,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = draft.tagsText,
                onValueChange = { draft = draft.copy(tagsText = it) },
                label = { Text(stringResource(R.string.f_tags)) },
                placeholder = { Text(stringResource(R.string.f_tags_hint)) },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )

            // Повторение: строка-кнопка с текущим значением + диалог выбора.
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable { showRecurrencePicker = true }
                    .padding(vertical = 10.dp),
            ) {
                Text(
                    text = stringResource(R.string.f_recurrence),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                )
                Text(
                    text = recurrenceLabel(draft.recurrence.ifBlank { null }),
                    style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.primary,
                )
            }

            SwitchRow(
                label = stringResource(R.string.f_habit),
                checked = draft.habit,
                onChange = { draft = draft.copy(habit = it) },
            )
            SwitchRow(
                label = stringResource(R.string.f_payment),
                checked = draft.payment,
                onChange = { draft = draft.copy(payment = it) },
            )
            if (draft.payment) {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedTextField(
                        value = draft.cost,
                        onValueChange = { draft = draft.copy(cost = it) },
                        label = { Text(stringResource(R.string.f_cost)) },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        modifier = Modifier.weight(1f),
                    )
                    TextButton(onClick = {
                        val list = ru.smartplanner.mobile.data.PlannerConfig.CURRENCIES
                        val index = list.indexOf(draft.currency)
                        draft = draft.copy(
                            currency = list[(index + 1).mod(list.size)],
                        )
                    }) {
                        Text(draft.currency, style = MaterialTheme.typography.titleMedium)
                    }
                }
                SwitchRow(
                    label = stringResource(R.string.f_payment_history),
                    checked = draft.paymentHistory,
                    onChange = { draft = draft.copy(paymentHistory = it) },
                )
            }
            SwitchRow(
                label = stringResource(R.string.f_important),
                checked = draft.important,
                onChange = { draft = draft.copy(important = it) },
            )
            SwitchRow(
                label = stringResource(R.string.f_notify),
                checked = draft.notify,
                onChange = { draft = draft.copy(notify = it) },
            )
            if (draft.notify) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { showNotifyPicker = true }
                        .padding(vertical = 10.dp),
                ) {
                    Text(
                        text = stringResource(R.string.f_notify_when),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.weight(1f),
                    )
                    Text(
                        text = formatNotifyLabel(draft.notifyBeforeMinutes),
                        style = MaterialTheme.typography.bodyLarge,
                        color = MaterialTheme.colorScheme.primary,
                    )
                }
            }

            if (existing != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Checkbox(
                        checked = isDoneToday,
                        onCheckedChange = { vm.setDone(existing.id, today, it) },
                    )
                    Text(stringResource(R.string.f_done_today))
                }
            }
        }

        // Шаблон берётся из текущей формы — доступна при непустом названии.
        TextButton(
            onClick = { showTemplateSave = true },
            enabled = draft.title.isNotBlank(),
            modifier = Modifier
                .fillMaxWidth()
                .padding(top = 4.dp),
        ) {
            Text(stringResource(R.string.templates_as))
        }

        Button(
            onClick = { vm.saveEvent(draft, eventId) },
            enabled = draft.isValid(),
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
        ) {
            Text(stringResource(R.string.btn_save))
        }
    }

    if (showTemplateSave) {
        var templateName by remember { mutableStateOf(draft.title.trim()) }
        AlertDialog(
            onDismissRequest = { showTemplateSave = false },
            title = { Text(stringResource(R.string.templates_as_title)) },
            text = {
                OutlinedTextField(
                    value = templateName,
                    onValueChange = { templateName = it },
                    label = { Text(stringResource(R.string.f_title)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    showTemplateSave = false
                    vm.saveDraftAsTemplate(draft, templateName)
                }) {
                    Text(stringResource(R.string.btn_save))
                }
            },
            dismissButton = {
                TextButton(onClick = { showTemplateSave = false }) {
                    Text(stringResource(R.string.btn_cancel))
                }
            },
        )
    }

    if (showRecurrencePicker) {
        RecurrencePickerDialog(
            initial = draft.recurrence,
            onApply = {
                draft = draft.copy(recurrence = it)
                showRecurrencePicker = false
            },
            onDismiss = { showRecurrencePicker = false },
        )
    }

    if (showNotifyPicker) {
        NotifyPickerDialog(
            initial = draft.notifyBeforeMinutes,
            onApply = {
                draft = draft.copy(notifyBeforeMinutes = it)
                showNotifyPicker = false
            },
            onDismiss = { showNotifyPicker = false },
        )
    }

    if (showDeleteConfirm && existing != null) {
        AlertDialog(
            onDismissRequest = { showDeleteConfirm = false },
            title = { Text(stringResource(R.string.confirm_delete_title)) },
            text = { Text(stringResource(R.string.confirm_delete_text)) },
            confirmButton = {
                TextButton(onClick = {
                    showDeleteConfirm = false
                    vm.deleteEvent(existing.id)
                }) {
                    Text(stringResource(R.string.btn_delete))
                }
            },
            dismissButton = {
                TextButton(onClick = { showDeleteConfirm = false }) {
                    Text(stringResource(R.string.btn_cancel))
                }
            },
        )
    }
}

@Composable
private fun SwitchRow(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.fillMaxWidth(),
    ) {
        androidx.compose.material3.Switch(checked = checked, onCheckedChange = onChange)
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
            modifier = Modifier.padding(start = 12.dp),
        )
    }
}

/** Выбор повторения: пресеты + свободная строка (every_calendar/every_days). */
@Composable
private fun RecurrencePickerDialog(
    initial: String,
    onApply: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    var value by remember { mutableStateOf(initial) }
    val domDay = LocalDate.now().dayOfMonth
    val presets = listOf(
        "" to stringResource(R.string.rec_none),
        "daily" to stringResource(R.string.rec_daily),
        "weekly" to stringResource(R.string.rec_weekly),
        "biweekly" to stringResource(R.string.rec_biweekly),
        "monthly" to stringResource(R.string.rec_monthly),
        "yearly" to stringResource(R.string.rec_yearly),
        "day_of_month:$domDay" to stringResource(R.string.rec_day_of_month, domDay.toString()),
    )
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.rec_title)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                presets.forEach { (raw, label) ->
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { value = raw },
                    ) {
                        RadioButton(
                            selected = value == raw,
                            onClick = { value = raw },
                        )
                        Text(label, modifier = Modifier.padding(start = 8.dp))
                    }
                }
                OutlinedTextField(
                    value = value,
                    onValueChange = { value = it },
                    label = { Text(stringResource(R.string.rec_custom_hint)) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                )
            }
        },
        confirmButton = {
            TextButton(onClick = { onApply(value.trim()) }) {
                Text(stringResource(R.string.btn_ok))
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text(stringResource(R.string.btn_cancel))
            }
        },
    )
}

/** Подпись времени напоминания: в момент, за N минут/часов/дней. */
@Composable
internal fun formatNotifyLabel(minutes: Int): String {
    val value = minutes.coerceAtLeast(0)
    return when {
        value == 0 -> stringResource(R.string.notify_at_event)
        value % 1440 == 0 -> stringResource(R.string.notify_before_day, value / 1440)
        value % 60 == 0 -> stringResource(R.string.notify_before_hour, value / 60)
        else -> stringResource(R.string.notify_before_min, value)
    }
}

/** Выбор, когда напомнить: пресеты как на ПК + своё значение в минутах. */
@Composable
private fun NotifyPickerDialog(
    initial: Int,
    onApply: (Int) -> Unit,
    onDismiss: () -> Unit,
) {
    val presets = remember { listOf(0, 10, 30, 60, 720, 1440, 4320, 10080) }
    var selected by remember { mutableStateOf(if (initial in presets) initial else -1) }
    var customText by remember {
        mutableStateOf(if (initial in presets) "" else initial.coerceAtLeast(0).toString())
    }
    var customError by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.notify_title)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                presets.forEach { minutes ->
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable {
                                selected = minutes
                                customError = false
                            },
                    ) {
                        RadioButton(
                            selected = selected == minutes,
                            onClick = {
                                selected = minutes
                                customError = false
                            },
                        )
                        Text(
                            text = formatNotifyLabel(minutes),
                            modifier = Modifier.padding(start = 8.dp),
                        )
                    }
                }
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable {
                            selected = -1
                            customError = false
                        },
                ) {
                    RadioButton(
                        selected = selected == -1,
                        onClick = {
                            selected = -1
                            customError = false
                        },
                    )
                    Text(
                        text = stringResource(R.string.notify_custom),
                        modifier = Modifier.padding(start = 8.dp),
                    )
                }
                if (selected == -1) {
                    OutlinedTextField(
                        value = customText,
                        onValueChange = {
                            customText = it.filter(Char::isDigit).take(6)
                            customError = false
                        },
                        label = { Text(stringResource(R.string.notify_custom_minutes)) },
                        singleLine = true,
                        isError = customError,
                        supportingText = {
                            if (customError) {
                                Text(stringResource(R.string.notify_custom_error))
                            }
                        },
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(top = 6.dp),
                    )
                }
            }
        },
        confirmButton = {
            TextButton(onClick = {
                if (selected == -1) {
                    val parsed = customText.toIntOrNull()
                    if (parsed == null || parsed < 0) {
                        customError = true
                        return@TextButton
                    }
                    onApply(parsed)
                } else {
                    onApply(selected)
                }
            }) {
                Text(stringResource(R.string.btn_ok))
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text(stringResource(R.string.btn_cancel))
            }
        },
    )
}

/** Закрытие редактора, если целевая запись пропала (внешний импорт). */
@Composable
private fun LaunchedEffectClose(vm: PlannerViewModel) {
    androidx.compose.runtime.LaunchedEffect(Unit) { vm.closeEditor() }
}
