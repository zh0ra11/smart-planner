package ru.smartplanner.mobile.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.stringArrayResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.domain.HabitStats
import java.time.LocalDate

/**
 * «Привычки» (порт desktop habits_widget): серия, последние 7 дней с
 * отметками по дням, «Отметить сегодня», всего отметок/дней. Новая привычка
 * открывает редактор с флагом habit.
 */
@Composable
fun HabitsScreen(vm: PlannerViewModel) {
    val state = vm.state.collectAsStateValue()
    val today = LocalDate.now()
    val weekdays = stringArrayResource(R.array.weekdays_short)
    val habits = state.habits
    val doneToday = habits.count { HabitStats.doneOn(it.habitLog, today) }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader(
            title = stringResource(R.string.tab_habits),
            subtitle = if (habits.isEmpty()) {
                null
            } else {
                stringResource(R.string.habits_summary_today, doneToday, habits.size)
            },
        )
        if (habits.isEmpty()) {
            Text(
                text = stringResource(R.string.habits_empty),
                style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
            )
            Text(
                text = stringResource(R.string.habits_empty_hint),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            )
        } else {
            LazyColumn(
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(bottom = 92.dp),
            ) {
                items(habits, key = { it.id }) { habit ->
                    HabitCard(
                        habit = habit,
                        today = today,
                        weekdays = weekdays,
                        onClick = { vm.openEventEditor(habit.id) },
                        onToggleDay = { day -> vm.toggleHabitDay(habit.id, day) },
                    )
                    ListDivider()
                }
            }
        }
    }
}

@Composable
private fun HabitCard(
    habit: Event,
    today: LocalDate,
    weekdays: Array<String>,
    onClick: () -> Unit,
    onToggleDay: (LocalDate) -> Unit,
) {
    val week = HabitStats.week(habit.habitLog, today)
    val doneCount = week.count { it.second }
    val todayDone = HabitStats.doneOn(habit.habitLog, today)
    val scheme = MaterialTheme.colorScheme
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 5.dp),
        colors = CardDefaults.cardColors(containerColor = scheme.surface),
    ) {
        Column(Modifier.padding(horizontal = 14.dp, vertical = 10.dp)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable(onClick = onClick),
            ) {
                Text(
                    text = habit.title.ifBlank { stringResource(R.string.status_untitled) },
                    style = MaterialTheme.typography.titleMedium,
                    color = scheme.onSurface,
                    modifier = Modifier.weight(1f),
                )
                Text(
                    text = stringResource(R.string.habits_week_done, doneCount),
                    style = MaterialTheme.typography.labelMedium,
                    color = scheme.onSurfaceVariant,
                )
            }
            Text(
                text = stringResource(
                    R.string.habits_stats,
                    HabitStats.streak(habit.habitLog, today),
                    HabitStats.markCount(habit.habitLog),
                ),
                style = MaterialTheme.typography.bodySmall,
                color = scheme.onSurfaceVariant,
                modifier = Modifier.padding(top = 2.dp),
            )
            Text(
                text = stringResource(R.string.habits_total_days, HabitStats.totalDays(habit, today)),
                style = MaterialTheme.typography.bodySmall,
                color = scheme.onSurfaceVariant,
            )

            Row(
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                week.forEach { (day, done) ->
                    val future = day.isAfter(today)
                    val weekdayIndex = day.dayOfWeek.value - 1
                    Column(
                        modifier = Modifier.weight(1f),
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Text(
                            text = weekdays.getOrElse(weekdayIndex) { "" },
                            style = MaterialTheme.typography.labelSmall,
                            color = scheme.onSurfaceVariant,
                            textAlign = TextAlign.Center,
                        )
                        Box(
                            modifier = Modifier
                                .padding(top = 3.dp)
                                .size(28.dp)
                                .clip(CircleShape)
                                .background(
                                    when {
                                        future -> scheme.surfaceVariant.copy(alpha = 0.4f)
                                        done -> scheme.primary
                                        else -> scheme.surfaceVariant
                                    },
                                )
                                .then(
                                    if (future) Modifier else Modifier.clickable {
                                        onToggleDay(day)
                                    },
                                ),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                text = day.dayOfMonth.toString(),
                                style = MaterialTheme.typography.labelSmall,
                                color = when {
                                    future -> scheme.onSurfaceVariant.copy(alpha = 0.4f)
                                    done -> scheme.onPrimary
                                    else -> scheme.onSurface
                                },
                            )
                        }
                    }
                }
            }

            Row(
                modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                val meta = buildList {
                    habit.time?.takeIf { it.isNotBlank() }?.let { add(it) }
                    add(recurrenceLabel(habit.recurrence))
                }.joinToString(" · ")
                Text(
                    text = meta,
                    style = MaterialTheme.typography.bodySmall,
                    color = scheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                )
                if (todayDone) {
                    OutlinedButton(onClick = { onToggleDay(today) }) {
                        Text(stringResource(R.string.habits_today_done))
                    }
                } else {
                    Button(onClick = { onToggleDay(today) }) {
                        Text(stringResource(R.string.habits_mark_today))
                    }
                }
            }
        }
    }
}
