package ru.smartplanner.mobile.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringArrayResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.data.DeliveryDay
import ru.smartplanner.mobile.data.DeliveryKind
import ru.smartplanner.mobile.data.DeliveryPlan
import ru.smartplanner.mobile.data.PlannerConfig
import ru.smartplanner.mobile.domain.MonthGrid
import ru.smartplanner.mobile.domain.normalizeCost
import ru.smartplanner.mobile.domain.parseIsoDate
import java.time.LocalDate

/** «Доставка»: планы доставки, карточки и создание/редактирование. */
@Composable
fun DeliveryScreen(vm: PlannerViewModel) {
    val state = vm.state.collectAsStateValue()
    var deleteTarget by remember { mutableStateOf<DeliveryPlan?>(null) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
    ) {
        ScreenHeader(title = stringResource(R.string.tab_delivery))
        Button(
            onClick = { vm.openDeliveryEditor(null) },
            modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
        ) { Text(stringResource(R.string.delivery_new)) }

        if (state.deliveries.isEmpty()) {
            Text(
                text = stringResource(R.string.delivery_empty),
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 16.dp),
            )
        } else {
            state.deliveries.forEach { plan ->
                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 6.dp),
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surface,
                    ),
                ) {
                    Column(Modifier.padding(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text(
                                text = plan.title.ifBlank { stringResource(R.string.status_untitled) },
                                style = MaterialTheme.typography.titleMedium,
                                modifier = Modifier.weight(1f),
                            )
                            IconButton(onClick = { deleteTarget = plan }) {
                                Icon(
                                    Icons.Filled.Delete,
                                    contentDescription = stringResource(R.string.btn_delete),
                                    tint = MaterialTheme.colorScheme.tertiary,
                                )
                            }
                        }
                        Text(
                            text = deliveryPeriod(plan) ?: stringResource(R.string.delivery_no_dates),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                        if (plan.description.isNotBlank()) {
                            Text(
                                text = plan.description,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(top = 4.dp),
                            )
                        }
                        Text(
                            text = stringResource(
                                R.string.delivery_summary,
                                plan.count(DeliveryKind.DELIVERY),
                                plan.count(DeliveryKind.PAYMENT),
                                plan.count(DeliveryKind.USAGE),
                            ),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.padding(top = 6.dp),
                        )
                        Row(
                            modifier = Modifier.padding(top = 6.dp),
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            OutlinedButton(onClick = { vm.openDeliveryEditor(plan.id) }) {
                                Text(stringResource(R.string.delivery_edit))
                            }
                        }
                    }
                }
            }
        }
    }

    deleteTarget?.let { plan ->
        AlertDialog(
            onDismissRequest = { deleteTarget = null },
            title = { Text(stringResource(R.string.delivery_delete_title)) },
            text = { Text(stringResource(R.string.delivery_delete_text, plan.title)) },
            confirmButton = {
                TextButton(onClick = {
                    val id = plan.id
                    deleteTarget = null
                    vm.deleteDeliveryPlan(id)
                }) { Text(stringResource(R.string.btn_delete)) }
            },
            dismissButton = {
                TextButton(onClick = { deleteTarget = null }) {
                    Text(stringResource(R.string.btn_cancel))
                }
            },
        )
    }
}

private fun deliveryPeriod(plan: DeliveryPlan): String? {
    val (first, last) = plan.dateSpan()
    if (first.isNullOrEmpty()) return null
    val start = formatDay(first) ?: first
    if (last.isNullOrEmpty() || first == last) return start
    val end = formatDay(last) ?: last
    return "$start — $end"
}

/** Редактор плана доставки: поля, календарь месяца и режимы отметок. */
@Composable
fun DeliveryEditorScreen(vm: PlannerViewModel, planId: String?) {
    val state = vm.state.collectAsStateValue()
    val existing = remember(planId, state.loaded) {
        planId?.let { vm.deliveryPlanById(it) }
    }
    if (planId != null && state.loaded && existing == null) {
        LaunchedEffect(Unit) { vm.closeEditor() }
        return
    }

    val base = remember(existing?.id, state.loaded) {
        existing?.clonePlan() ?: DeliveryPlan(title = "")
    }
    val isNew = existing == null
    var title by remember(base.id) { mutableStateOf(base.title) }
    var description by remember(base.id) { mutableStateOf(base.description) }
    var currency by remember(base.id) { mutableStateOf(base.currency) }
    var history by remember(base.id) { mutableStateOf(base.history) }
    var days by remember(base.id) {
        mutableStateOf(base.days.map { base.cloneDay(it) })
    }
    var errorRes by remember { mutableStateOf<Int?>(null) }
    var showDeleteConfirm by remember { mutableStateOf(false) }
    var paymentDate by remember { mutableStateOf<String?>(null) }
    var payCost by remember { mutableStateOf("") }
    var payDescription by remember { mutableStateOf("") }
    var payError by remember { mutableStateOf(false) }

    val initialMonth = remember(base.id) {
        val earliest = base.days.mapNotNull { parseIsoDate(it.date) }.minOrNull()
        (earliest ?: LocalDate.now()).withDayOfMonth(1).toEpochDay()
    }
    var anchorEpoch by rememberSaveable(base.id) { mutableLongStateOf(initialMonth) }
    var mode by rememberSaveable(base.id) { mutableStateOf(DeliveryKind.DELIVERY) }
    val anchor = LocalDate.ofEpochDay(anchorEpoch)
    val grid = remember(anchor) { MonthGrid.monthGrid(anchor.year, anchor.monthValue) }
    val today = LocalDate.now()
    val months = stringArrayResource(R.array.months_full)
    val weekdays = stringArrayResource(R.array.weekdays_short)

    fun upsertDay(day: DeliveryDay) {
        val index = days.indexOfFirst { it.date == day.date && it.kind == day.kind }
        if (index >= 0) {
            val next = days.toMutableList()
            next[index] = day
            days = next
        } else {
            days = days + day
        }
    }

    fun onDayClick(date: LocalDate) {
        val iso = date.toString()
        errorRes = null
        if (mode == DeliveryKind.PAYMENT) {
            val existingDay = days.firstOrNull { it.date == iso && it.kind == DeliveryKind.PAYMENT }
            if (existingDay?.done == true) return
            payCost = existingDay?.cost ?: ""
            payDescription = existingDay?.description ?: ""
            payError = false
            paymentDate = iso
            return
        }
        val existingDay = days.firstOrNull { it.date == iso && it.kind == mode }
        if (existingDay?.done == true) return
        if (existingDay != null) {
            days = days.filterNot { it.date == iso && it.kind == mode }
        } else {
            days = days + DeliveryDay(date = iso, kind = mode)
        }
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
                    if (isNew) R.string.delivery_new else R.string.delivery_edit_title,
                ),
                style = MaterialTheme.typography.titleLarge,
                modifier = Modifier.weight(1f),
            )
            if (!isNew && planId != null) {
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
            OutlinedTextField(
                value = title,
                onValueChange = {
                    title = it
                    errorRes = null
                },
                label = { Text(stringResource(R.string.f_title)) },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = description,
                onValueChange = { description = it },
                label = { Text(stringResource(R.string.f_description)) },
                minLines = 2,
                modifier = Modifier.fillMaxWidth(),
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = stringResource(R.string.delivery_currency),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                TextButton(onClick = {
                    val list = PlannerConfig.CURRENCIES
                    currency = list[(list.indexOf(currency).coerceAtLeast(0) + 1) % list.size]
                }) { Text(currency) }
                Checkbox(checked = history, onCheckedChange = { history = it })
                Text(
                    text = stringResource(R.string.delivery_history),
                    style = MaterialTheme.typography.bodyMedium,
                )
            }

            Card(
                modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(
                    containerColor = MaterialTheme.colorScheme.surface,
                ),
            ) {
                Column(Modifier.padding(10.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        TextButton(onClick = { anchorEpoch = anchor.minusMonths(1).toEpochDay() }) {
                            Text("‹")
                        }
                        Text(
                            text = stringResource(
                                R.string.calendar_month_title,
                                months[anchor.monthValue - 1],
                                anchor.year,
                            ),
                            style = MaterialTheme.typography.titleMedium,
                            textAlign = TextAlign.Center,
                            modifier = Modifier.weight(1f),
                        )
                        TextButton(onClick = { anchorEpoch = anchor.plusMonths(1).toEpochDay() }) {
                            Text("›")
                        }
                    }
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        listOf(
                            DeliveryKind.DELIVERY to R.string.delivery_kind_delivery,
                            DeliveryKind.PAYMENT to R.string.delivery_kind_payment,
                            DeliveryKind.USAGE to R.string.delivery_kind_usage,
                        ).forEach { (kind, label) ->
                            FilterChip(
                                selected = mode == kind,
                                onClick = { mode = kind },
                                label = { Text(stringResource(label)) },
                            )
                        }
                    }
                    Row(Modifier.fillMaxWidth().padding(top = 4.dp)) {
                        for (name in weekdays) {
                            Text(
                                text = name,
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                textAlign = TextAlign.Center,
                                modifier = Modifier.weight(1f),
                            )
                        }
                    }
                    for (week in 0 until 6) {
                        Row(Modifier.fillMaxWidth()) {
                            for (offset in 0 until 7) {
                                val date = grid[week * 7 + offset]
                                val iso = date.toString()
                                val dayKinds = days.filter { it.date == iso }
                                DeliveryDayCell(
                                    modifier = Modifier.weight(1f),
                                    date = date,
                                    inMonth = date.monthValue == anchor.monthValue &&
                                        date.year == anchor.year,
                                    isToday = date == today,
                                    marks = dayKinds,
                                    onClick = { onDayClick(date) },
                                    onLongClick = {
                                        days = days.filterNot { it.date == iso }
                                    },
                                )
                            }
                        }
                    }
                    val usage = days.count { it.kind == DeliveryKind.USAGE }
                    val deliveries = days.count { it.kind == DeliveryKind.DELIVERY }
                    val payments = days.count { it.kind == DeliveryKind.PAYMENT }
                    Text(
                        text = stringResource(
                            R.string.delivery_counts,
                            usage, deliveries, payments,
                        ),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(top = 6.dp),
                    )
                    Text(
                        text = stringResource(R.string.delivery_hint),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(top = 2.dp),
                    )
                }
            }

            errorRes?.let { res ->
                Text(
                    text = stringResource(res),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.tertiary,
                )
            }
            Row(
                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                OutlinedButton(
                    onClick = { vm.closeEditor() },
                    modifier = Modifier.weight(1f),
                ) { Text(stringResource(R.string.btn_cancel)) }
                Button(
                    onClick = {
                        val cleanTitle = title.trim()
                        if (cleanTitle.isEmpty()) {
                            errorRes = R.string.delivery_err_title
                            return@Button
                        }
                        if (days.isEmpty()) {
                            errorRes = R.string.delivery_err_days
                            return@Button
                        }
                        val plan = base.clonePlan()
                        plan.title = cleanTitle
                        plan.description = description.trim()
                        plan.currency = currency
                        plan.history = history
                        plan.days = days.map { base.cloneDay(it) }.toMutableList()
                        plan.touch()
                        vm.saveDeliveryPlan(plan, isNew = isNew)
                    },
                    modifier = Modifier.weight(1f),
                ) { Text(stringResource(R.string.btn_save)) }
            }
        }
    }

    paymentDate?.let { iso ->
        AlertDialog(
            onDismissRequest = { paymentDate = null },
            title = { Text(stringResource(R.string.delivery_payment_title)) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        text = stringResource(R.string.delivery_payment_hint),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    OutlinedTextField(
                        value = payCost,
                        onValueChange = {
                            payCost = it
                            payError = false
                        },
                        label = { Text(stringResource(R.string.delivery_payment_amount, currency)) },
                        singleLine = true,
                        isError = payError,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = payDescription,
                        onValueChange = { payDescription = it },
                        label = { Text(stringResource(R.string.f_description)) },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    if (payError) {
                        Text(
                            text = stringResource(R.string.delivery_payment_err_amount),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.tertiary,
                        )
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    val cost = normalizeCost(payCost)
                    if (cost.isNotEmpty() && !Regex("^\\d+(\\.\\d{1,2})?$").matches(cost)) {
                        payError = true
                        return@TextButton
                    }
                    val old = days.firstOrNull { it.date == iso && it.kind == DeliveryKind.PAYMENT }
                    val day = old?.let { base.cloneDay(it) } ?: DeliveryDay(
                        date = iso,
                        kind = DeliveryKind.PAYMENT,
                    )
                    day.cost = cost
                    day.description = payDescription.trim()
                    day.done = false
                    upsertDay(day)
                    paymentDate = null
                }) { Text(stringResource(R.string.btn_save)) }
            },
            dismissButton = {
                TextButton(onClick = { paymentDate = null }) {
                    Text(stringResource(R.string.btn_cancel))
                }
            },
        )
    }

    if (showDeleteConfirm && planId != null) {
        AlertDialog(
            onDismissRequest = { showDeleteConfirm = false },
            title = { Text(stringResource(R.string.delivery_delete_title)) },
            text = { Text(stringResource(R.string.delivery_delete_text, base.title)) },
            confirmButton = {
                TextButton(onClick = {
                    showDeleteConfirm = false
                    vm.deleteDeliveryPlan(planId)
                }) { Text(stringResource(R.string.btn_delete)) }
            },
            dismissButton = {
                TextButton(onClick = { showDeleteConfirm = false }) {
                    Text(stringResource(R.string.btn_cancel))
                }
            },
        )
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun DeliveryDayCell(
    modifier: Modifier,
    date: LocalDate,
    inMonth: Boolean,
    isToday: Boolean,
    marks: List<DeliveryDay>,
    onClick: () -> Unit,
    onLongClick: () -> Unit,
) {
    val scheme = MaterialTheme.colorScheme
    val hasDone = marks.any { it.done }
    Box(
        modifier = modifier
            .padding(2.dp)
            .clip(CircleShape)
            .combinedClickable(onClick = onClick, onLongClick = onLongClick)
            .padding(vertical = 5.dp),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                text = date.dayOfMonth.toString(),
                style = MaterialTheme.typography.bodyMedium,
                color = when {
                    !inMonth -> scheme.onSurfaceVariant.copy(alpha = 0.4f)
                    isToday -> scheme.primary
                    else -> scheme.onSurface
                },
            )
            Row(
                horizontalArrangement = Arrangement.spacedBy(2.dp),
                modifier = Modifier.padding(top = 2.dp),
            ) {
                marks.forEach { day ->
                    val color = when (day.kind) {
                        DeliveryKind.PAYMENT -> scheme.tertiary
                        DeliveryKind.USAGE -> scheme.secondary
                        else -> scheme.primary
                    }
                    val alpha = if (day.done || hasDone) 0.45f else 1f
                    Box(
                        modifier = Modifier
                            .size(5.dp)
                            .clip(
                                if (day.kind == DeliveryKind.PAYMENT) CircleShape
                                else RoundedCornerShape(1.dp),
                            )
                            .background(color.copy(alpha = alpha)),
                    )
                }
            }
        }
    }
}
