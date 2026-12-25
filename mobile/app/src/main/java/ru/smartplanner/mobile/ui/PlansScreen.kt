package ru.smartplanner.mobile.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import ru.smartplanner.mobile.R
import java.time.LocalDate

/** «Планы»: все события с датой ближайшего вхождения и поиск. */
@Composable
fun PlansScreen(vm: PlannerViewModel, today: LocalDate) {
    val state = vm.state.collectAsStateValue()
    val query = state.eventQuery
    // Выполненные скрыты по умолчанию, пока пользователь не попросит показать.
    var showCompleted by rememberSaveable { mutableStateOf(false) }
    val rows = if (showCompleted) {
        state.plans
    } else {
        state.plans.filter { row ->
            val day = parseIsoDateOr(row.displayDate, today)
            !row.event.doneOn(day.toString())
        }
    }
    Column(Modifier.fillMaxSize()) {
        ScreenHeader(title = stringResource(R.string.tab_plans))
        OutlinedTextField(
            value = query,
            onValueChange = vm::onEventQueryChanged,
            singleLine = true,
            leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
            placeholder = { Text(stringResource(R.string.search_hint)) },
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp)
                .padding(bottom = 4.dp),
        )
        HorizontalScrollRow(
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 2.dp),
        ) {
            FilterChip(
                selected = showCompleted,
                onClick = { showCompleted = !showCompleted },
                label = {
                    Text(
                        stringResource(
                            if (showCompleted) R.string.plans_hide_completed
                            else R.string.plans_show_completed,
                        ),
                    )
                },
            )
            // Полная синхронизация с ПК (файлы + мировые часы), а не
            // только часы — одна кнопка без похода в настройки.
            OutlinedButton(
                onClick = { vm.syncNow() },
                enabled = !state.sync.busy,
                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 6.dp),
            ) {
                Icon(
                    Icons.Filled.Refresh,
                    contentDescription = null,
                    modifier = Modifier.size(16.dp),
                )
                Text(
                    text = stringResource(
                        if (state.sync.busy) R.string.time_sync_pc_busy
                        else R.string.plans_sync_full,
                    ),
                    modifier = Modifier.padding(start = 4.dp),
                )
            }
        }
        if (rows.isEmpty()) {
            Text(
                text = stringResource(
                    when {
                        state.plans.isEmpty() && query.isNotBlank() -> R.string.empty_search
                        state.plans.isEmpty() -> R.string.empty_plans
                        query.isNotBlank() -> R.string.empty_search
                        else -> R.string.plans_all_completed_hidden
                    },
                ),
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
            )
        } else {
            LazyColumn(Modifier.fillMaxSize()) {
                items(rows, key = { it.event.id + (it.displayDate ?: "") }) { row ->
                    val day = parseIsoDateOr(row.displayDate, today)
                    EventRow(
                        event = row.event,
                        day = day,
                        displayDate = row.displayDate,
                        onClick = { vm.openEventEditor(row.event.id) },
                        onToggleDone = {
                            vm.setDone(row.event.id, day, !row.event.doneOn(day.toString()))
                        },
                    )
                    ListDivider()
                }
            }
        }
    }
}

/** Показывать дату в строке только если она отличается от сегодняшней. */
private fun parseIsoDateOr(iso: String?, fallback: LocalDate): LocalDate =
    ru.smartplanner.mobile.domain.parseIsoDate(iso) ?: fallback
