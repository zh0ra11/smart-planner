package ru.smartplanner.mobile.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringArrayResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.domain.ImportantDates
import java.time.LocalDate

/**
 * «Важное» (порт desktop important_widget): события с флагом important по
 * месяцам без учёта года (день рождения виден в своём месяце), без даты —
 * внизу под заголовком «Без даты».
 */
@Composable
fun ImportantScreen(vm: PlannerViewModel) {
    val state = vm.state.collectAsStateValue()
    val today = LocalDate.now()
    val months = stringArrayResource(R.array.months_full)
    var month by rememberSaveable { mutableStateOf(today.monthValue) }
    var showPicker by remember { mutableStateOf(false) }
    val events = state.important
    val dated = remember(events, month) {
        events.filter { ImportantDates.month(it) == month }
    }
    val undated = remember(events) {
        events.filter { ImportantDates.month(it) == null }
    }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader(title = stringResource(R.string.tab_important))
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextButton(onClick = {
                month = if (month <= 1) 12 else month - 1
            }) {
                Text("‹", style = MaterialTheme.typography.headlineSmall)
            }
            TextButton(
                onClick = { showPicker = true },
                modifier = Modifier.weight(1f),
            ) {
                Text(
                    text = months[month - 1],
                    style = MaterialTheme.typography.titleLarge,
                    textAlign = TextAlign.Center,
                )
            }
            TextButton(onClick = {
                month = if (month >= 12) 1 else month + 1
            }) {
                Text("›", style = MaterialTheme.typography.headlineSmall)
            }
        }

        if (dated.isEmpty() && undated.isEmpty()) {
            Text(
                text = stringResource(R.string.important_empty),
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
            )
            Text(
                text = stringResource(R.string.important_empty_hint),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            )
        } else {
            LazyColumn(Modifier.fillMaxSize()) {
                items(dated, key = { "i-${it.id}" }) { event ->
                    // Годовщина/день рождения отмечается в текущем году,
                    // а не в году исходной даты (как desktop important_widget).
                    val day = ImportantDates.markDate(event, today)
                    EventRow(
                        event = event,
                        day = day,
                        displayDate = event.date,
                        onClick = { vm.openEventEditor(event.id) },
                        onToggleDone = {
                            vm.setDone(event.id, day, !event.doneOn(day.toString()))
                        },
                    )
                    ListDivider()
                }
                if (undated.isNotEmpty()) {
                    item(key = "undated-header") {
                        Text(
                            text = stringResource(R.string.no_date),
                            style = MaterialTheme.typography.titleMedium,
                            modifier = Modifier.padding(
                                start = 16.dp, end = 16.dp, top = 14.dp, bottom = 4.dp,
                            ),
                        )
                    }
                    items(undated, key = { "iu-${it.id}" }) { event ->
                        EventRow(
                            event = event,
                            day = today,
                            displayDate = null,
                            onClick = { vm.openEventEditor(event.id) },
                            onToggleDone = {
                                vm.setDone(
                                    event.id,
                                    today,
                                    !event.doneOn(today.toString()),
                                )
                            },
                        )
                        ListDivider()
                    }
                }
                item(key = "important-bottom") { Spacer(Modifier.height(92.dp)) }
            }
        }
    }

    if (showPicker) {
        AlertDialog(
            onDismissRequest = { showPicker = false },
            title = { Text(stringResource(R.string.important_choose_month)) },
            text = {
                Column {
                    for (row in 0 until 4) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            for (col in 0 until 3) {
                                val value = row * 3 + col + 1
                                val selected = value == month
                                TextButton(
                                    onClick = {
                                        month = value
                                        showPicker = false
                                    },
                                    colors = ButtonDefaults.textButtonColors(
                                        containerColor = if (selected) {
                                            MaterialTheme.colorScheme.primary.copy(alpha = 0.2f)
                                        } else {
                                            Color.Transparent
                                        },
                                        contentColor = if (selected) {
                                            MaterialTheme.colorScheme.primary
                                        } else {
                                            MaterialTheme.colorScheme.onSurface
                                        },
                                    ),
                                    contentPadding = androidx.compose.foundation.layout.PaddingValues(
                                        horizontal = 4.dp,
                                        vertical = 8.dp,
                                    ),
                                    modifier = Modifier.weight(1f),
                                ) {
                                    Text(
                                        text = months[value - 1],
                                        maxLines = 1,
                                        softWrap = false,
                                        textAlign = TextAlign.Center,
                                        style = MaterialTheme.typography.bodyMedium,
                                    )
                                }
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { showPicker = false }) {
                    Text(stringResource(R.string.btn_cancel))
                }
            },
        )
    }
}
