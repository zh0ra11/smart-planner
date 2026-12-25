package ru.smartplanner.mobile.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowRight
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Checkbox
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.data.PaymentRecord
import java.time.LocalDate

/**
 * «Оплаты»: активные платежи (срок = самый ранний незакрытый период, как
 * desktop ``payment_due_date``) с отметкой оплаты на сегодня, и секция
 * истории — записи ``payment_archive.json`` с удалением/очисткой.
 */
@Composable
fun PaymentsScreen(vm: PlannerViewModel, today: LocalDate) {
    val state = vm.state.collectAsStateValue()
    var confirmDelete by remember { mutableStateOf<PaymentRecord?>(null) }
    var confirmClear by remember { mutableStateOf(false) }
    // История оплат свёрнута по умолчанию; раскрывается нажатием на заголовок.
    var historyExpanded by rememberSaveable { mutableStateOf(false) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState()),
    ) {
        ScreenHeader(title = stringResource(R.string.tab_payments))

        if (state.payments.isEmpty()) {
            Text(
                text = stringResource(R.string.payments_empty),
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
            )
        } else {
            state.payments.forEach { row ->
                PaymentItem(
                    row = row,
                    today = today,
                    onClick = { vm.openEventEditor(row.event.id) },
                    onToggle = { vm.togglePayment(row.event.id, today) },
                )
                ListDivider()
            }
        }

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clickable { historyExpanded = !historyExpanded }
                .padding(start = 16.dp, end = 10.dp, top = 18.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = stringResource(R.string.payments_history),
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.weight(1f),
            )
            Text(
                text = state.archive.size.toString(),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(end = 6.dp),
            )
            Icon(
                imageVector = if (historyExpanded) {
                    Icons.Filled.KeyboardArrowDown
                } else {
                    Icons.Filled.KeyboardArrowRight
                },
                contentDescription = stringResource(
                    if (historyExpanded) R.string.payments_history_hide
                    else R.string.payments_history_show,
                ),
                tint = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (historyExpanded) {
            if (state.archive.isEmpty()) {
                Text(
                    text = stringResource(R.string.payments_history_empty),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp),
                )
            } else {
                state.archive.forEach { record ->
                    ArchiveItem(record = record, onDelete = { confirmDelete = record })
                    ListDivider()
                }
                OutlinedButton(
                    onClick = { confirmClear = true },
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                ) {
                    Text(stringResource(R.string.payments_clear))
                }
            }
        }
    }

    confirmDelete?.let { record ->
        AlertDialog(
            onDismissRequest = { confirmDelete = null },
            title = { Text(stringResource(R.string.payments_delete_title)) },
            text = {
                Text(
                    stringResource(
                        R.string.payments_delete_text,
                        record.title.ifBlank { record.amountLabel },
                    ),
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        vm.deleteArchiveRecord(record.id)
                        confirmDelete = null
                    },
                ) {
                    Text(stringResource(R.string.btn_delete))
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmDelete = null }) {
                    Text(stringResource(R.string.btn_cancel))
                }
            },
        )
    }

    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            title = { Text(stringResource(R.string.payments_clear_title)) },
            text = { Text(stringResource(R.string.payments_clear_text)) },
            confirmButton = {
                TextButton(
                    onClick = {
                        vm.clearArchive()
                        confirmClear = false
                    },
                ) {
                    Text(stringResource(R.string.btn_delete))
                }
            },
            dismissButton = {
                TextButton(onClick = { confirmClear = false }) {
                    Text(stringResource(R.string.btn_cancel))
                }
            },
        )
    }
}

/** Строка активной оплаты: отметка на сегодня, срок, сумма, просрочка. */
@Composable
private fun PaymentItem(
    row: PlannerViewModel.PaymentRow,
    today: LocalDate,
    onClick: () -> Unit,
    onToggle: () -> Unit,
) {
    val event = row.event
    val paidToday = event.doneOn(today.toString())
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick)
            .padding(horizontal = 8.dp, vertical = 6.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Checkbox(checked = paidToday, onCheckedChange = { onToggle() })
        Column(Modifier.weight(1f).padding(end = 12.dp)) {
            Text(
                text = event.title.ifBlank { stringResource(R.string.status_untitled) },
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurface,
            )
            val amount = event.costLabel().takeIf { it.isNotEmpty() }
            val dueText = row.displayDate?.let { formatDay(it) }
            val secondary = listOfNotNull(amount, dueText).joinToString(" · ")
            if (secondary.isNotEmpty()) {
                Text(
                    text = secondary,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (row.overdue && !paidToday) {
                Text(
                    text = stringResource(R.string.payments_overdue),
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.tertiary,
                )
            }
        }
    }
}

/** Строка истории: что, сколько, когда уплачено, за какой срок; удаление. */
@Composable
private fun ArchiveItem(record: PaymentRecord, onDelete: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 8.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(
                text = record.title.ifBlank { stringResource(R.string.status_untitled) },
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurface,
            )
            val amount = record.amountLabel.takeIf { it.isNotEmpty() }
            val paid = record.paidOn.takeIf { it.isNotEmpty() }?.let { formatDay(it) }
            val due = record.dueDate?.takeIf { it.isNotEmpty() }?.let { formatDay(it) }
            val line = listOfNotNull(
                amount,
                paid?.let { stringResource(R.string.payments_paid_on, it) },
                due?.let { stringResource(R.string.payments_due, it) },
            ).joinToString(" · ")
            if (line.isNotEmpty()) {
                Text(
                    text = line,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        IconButton(onClick = onDelete, modifier = Modifier.size(40.dp)) {
            Icon(
                imageVector = Icons.Filled.Delete,
                contentDescription = stringResource(R.string.payments_delete_title),
                tint = MaterialTheme.colorScheme.tertiary,
            )
        }
    }
}
