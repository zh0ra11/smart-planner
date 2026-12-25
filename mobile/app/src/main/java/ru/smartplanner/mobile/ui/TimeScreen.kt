package ru.smartplanner.mobile.ui

import androidx.annotation.StringRes
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.domain.TimeCalc
import ru.smartplanner.mobile.domain.parseIsoDate
import java.time.Instant
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

private data class CityZone(val label: String, val id: String)

private val WORLD_ZONE_PRESETS = listOf(
    CityZone("Minsk", "Europe/Minsk"),
    CityZone("Moscow", "Europe/Moscow"),
    CityZone("Kyiv", "Europe/Kyiv"),
    CityZone("Warsaw", "Europe/Warsaw"),
    CityZone("Berlin", "Europe/Berlin"),
    CityZone("Paris", "Europe/Paris"),
    CityZone("London", "Europe/London"),
    CityZone("Istanbul", "Europe/Istanbul"),
    CityZone("Tbilisi", "Asia/Tbilisi"),
    CityZone("Yerevan", "Asia/Yerevan"),
    CityZone("Dubai", "Asia/Dubai"),
    CityZone("Almaty", "Asia/Almaty"),
    CityZone("Tokyo", "Asia/Tokyo"),
    CityZone("Shanghai", "Asia/Shanghai"),
    CityZone("Singapore", "Asia/Singapore"),
    CityZone("New York", "America/New_York"),
    CityZone("Chicago", "America/Chicago"),
    CityZone("Los Angeles", "America/Los_Angeles"),
    CityZone("Sao Paulo", "America/Sao_Paulo"),
    CityZone("Sydney", "Australia/Sydney"),
)

/** «Время»: мировые часы, таймер, секундомер, Pomodoro, калькулятор дат. */
@Composable
fun TimeScreen(vm: PlannerViewModel) {
    val state = vm.state.collectAsStateValue()
    var section by rememberSaveable { mutableStateOf(0) }
    val titles = listOf(
        R.string.time_tab_clocks,
        R.string.time_tab_timer,
        R.string.time_tab_stopwatch,
        R.string.time_tab_pomodoro,
        R.string.time_tab_date,
    )
    Column(Modifier.fillMaxSize()) {
        ScreenHeader(title = stringResource(R.string.tab_time))
        HorizontalScrollRow(
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
        ) {
            titles.forEachIndexed { index, titleRes ->
                FilterChip(
                    selected = section == index,
                    onClick = { section = index },
                    label = { Text(stringResource(titleRes)) },
                )
            }
        }
        when (section) {
            0 -> ClocksPage(
                zones = state.ui.worldClocks,
                onAdd = vm::addWorldClock,
                onRemove = vm::removeWorldClock,
            )
            1 -> TimerPage()
            2 -> StopwatchPage()
            3 -> PomodoroPage()
            else -> DateCalcPage()
        }
    }
}

@Composable
private fun PageColumn(content: @Composable () -> Unit) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) { content() }
}

/** Строка мировых часов (IANA-пояс или fixed-формат desktop). */
private data class ClockRow(
    val id: String,
    val city: String,
    val secondary: String,
    val date: String,
    val clock: String,
)

private fun clockRow(zoneId: String, nowMs: Long): ClockRow? {
    val fixed = TimeCalc.parseFixedClock(zoneId)
    if (fixed != null) {
        val offset = ZoneOffset.ofTotalSeconds(fixed.offsetSeconds)
        val zoned = ZonedDateTime.ofInstant(Instant.ofEpochMilli(nowMs), offset)
        return ClockRow(
            id = zoneId,
            city = fixed.label,
            secondary = TimeCalc.offsetLabel(fixed.offsetSeconds),
            date = String.format(
                Locale.ROOT, "%02d.%02d.%04d",
                zoned.dayOfMonth, zoned.monthValue, zoned.year,
            ),
            clock = TimeCalc.zoneClock(zoned),
        )
    }
    val zone = runCatching { ZoneId.of(zoneId) }.getOrNull() ?: return null
    val zoned = ZonedDateTime.ofInstant(Instant.ofEpochMilli(nowMs), zone)
    val city = zoneId.substringAfterLast('/').replace('_', ' ')
    val offset = TimeCalc.offsetLabel(
        zone.rules.getOffset(Instant.ofEpochMilli(nowMs)).totalSeconds,
    )
    return ClockRow(
        id = zoneId,
        city = city,
        secondary = "$zoneId · $offset",
        date = String.format(
            Locale.ROOT, "%02d.%02d.%04d",
            zoned.dayOfMonth, zoned.monthValue, zoned.year,
        ),
        clock = TimeCalc.zoneClock(zoned),
    )
}

@Composable
private fun ClocksPage(
    zones: List<String>,
    onAdd: (String) -> Unit,
    onRemove: (String) -> Unit,
) {
    var nowMs by remember { mutableStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) {
        while (true) {
            nowMs = System.currentTimeMillis()
            delay(1000)
        }
    }
    var showAdd by rememberSaveable { mutableStateOf(false) }

    PageColumn {
        if (zones.isEmpty()) {
            Text(
                text = stringResource(R.string.time_clocks_empty),
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        zones.forEach { zoneId ->
            val row = clockRow(zoneId, nowMs)
            if (row != null) {
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(
                        containerColor = MaterialTheme.colorScheme.surface,
                    ),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(14.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(
                                text = row.city,
                                style = MaterialTheme.typography.titleMedium,
                            )
                            Text(
                                text = row.secondary,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Text(
                                text = row.date,
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        Column(horizontalAlignment = Alignment.End) {
                            Text(
                                text = row.clock,
                                style = MaterialTheme.typography.headlineSmall,
                                color = MaterialTheme.colorScheme.primary,
                            )
                            TextButton(onClick = { onRemove(zoneId) }) {
                                Text("×")
                            }
                        }
                    }
                }
            }
        }
        Button(onClick = { showAdd = true }) {
            Text(stringResource(R.string.time_add_clock))
        }
    }

    if (showAdd) {
        AlertDialog(
            onDismissRequest = { showAdd = false },
            title = { Text(stringResource(R.string.time_add_clock)) },
            text = {
                Column(
                    modifier = Modifier
                        .verticalScroll(rememberScrollState())
                        .padding(top = 4.dp),
                ) {
                    WORLD_ZONE_PRESETS.forEach { preset ->
                        TextButton(
                            onClick = {
                                onAdd(preset.id)
                                showAdd = false
                            },
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text(
                                text = "${preset.label}  ·  ${preset.id}",
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }
                    }
                    TextButton(
                        onClick = {
                            onAdd(ZoneId.systemDefault().id)
                            showAdd = false
                        },
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text = stringResource(R.string.time_add_local),
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { showAdd = false }) {
                    Text(stringResource(R.string.btn_cancel))
                }
            },
        )
    }
}

@Composable
private fun TimerPage() {
    var minutesText by rememberSaveable { mutableStateOf("5") }
    var secondsText by rememberSaveable { mutableStateOf("0") }
    var remainingMs by rememberSaveable { mutableStateOf(5 * 60 * 1000L) }
    var running by rememberSaveable { mutableStateOf(false) }
    var endAt by rememberSaveable { mutableStateOf(0L) }

    fun configuredMs(): Long {
        val m = minutesText.toLongOrNull()?.coerceIn(0, 999) ?: 0
        val s = secondsText.toLongOrNull()?.coerceIn(0, 59) ?: 0
        return (m * 60 + s) * 1000L
    }

    LaunchedEffect(running) {
        if (!running) return@LaunchedEffect
        val end = if (endAt > 0) endAt else System.currentTimeMillis() + remainingMs
        endAt = end
        while (running) {
            val left = end - System.currentTimeMillis()
            if (left <= 0) {
                remainingMs = 0
                running = false
                endAt = 0
                break
            }
            remainingMs = left
            delay(100)
        }
    }

    PageColumn {
        Text(
            text = TimeCalc.formatClock(remainingMs),
            style = MaterialTheme.typography.displayMedium,
            color = MaterialTheme.colorScheme.primary,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().padding(vertical = 18.dp),
        )
        HorizontalScrollRow(
            contentPadding = PaddingValues(0.dp),
        ) {
            listOf(5, 15, 30, 60).forEach { preset ->
                OutlinedButton(
                    onClick = {
                        if (!running) {
                            minutesText = preset.toString()
                            secondsText = "0"
                            remainingMs = preset * 60 * 1000L
                        }
                    },
                    enabled = !running,
                ) { Text(stringResource(R.string.time_minutes_short, preset)) }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            OutlinedTextField(
                value = minutesText,
                onValueChange = {
                    minutesText = it.filter(Char::isDigit).take(3)
                    if (!running) remainingMs = configuredMs()
                },
                label = { Text(stringResource(R.string.time_minutes)) },
                singleLine = true,
                enabled = !running,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
                value = secondsText,
                onValueChange = {
                    secondsText = it.filter(Char::isDigit).take(2)
                    if (!running) remainingMs = configuredMs()
                },
                label = { Text(stringResource(R.string.time_seconds)) },
                singleLine = true,
                enabled = !running,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Button(
                onClick = {
                    if (running) {
                        running = false
                        endAt = 0
                    } else {
                        val configured = configuredMs()
                        if (configured <= 0) return@Button
                        if (remainingMs <= 0 || remainingMs > configured) remainingMs = configured
                        endAt = System.currentTimeMillis() + remainingMs
                        running = true
                    }
                },
                modifier = Modifier.weight(1f),
            ) {
                Text(
                    stringResource(
                        if (running) R.string.time_pause else R.string.time_start,
                    ),
                )
            }
            OutlinedButton(
                onClick = {
                    running = false
                    endAt = 0
                    remainingMs = configuredMs()
                },
            ) { Text(stringResource(R.string.time_reset)) }
        }
    }
}

@Composable
private fun StopwatchPage() {
    var running by rememberSaveable { mutableStateOf(false) }
    var baseMs by rememberSaveable { mutableStateOf(0L) }
    var startedAt by rememberSaveable { mutableStateOf(0L) }
    var nowMs by remember { mutableStateOf(System.currentTimeMillis()) }
    var laps by remember { mutableStateOf(listOf<Long>()) }

    LaunchedEffect(running) {
        if (running && startedAt == 0L) startedAt = System.currentTimeMillis()
        while (running) {
            nowMs = System.currentTimeMillis()
            delay(50)
        }
    }
    val elapsed = baseMs + if (running && startedAt > 0) nowMs - startedAt else 0L

    PageColumn {
        Text(
            text = TimeCalc.formatClock(elapsed, centiseconds = true),
            style = MaterialTheme.typography.displayMedium,
            color = MaterialTheme.colorScheme.primary,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().padding(vertical = 18.dp),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Button(
                onClick = {
                    if (running) {
                        baseMs = elapsed
                        running = false
                        startedAt = 0L
                    } else {
                        startedAt = System.currentTimeMillis()
                        nowMs = startedAt
                        running = true
                    }
                },
                modifier = Modifier.weight(1f),
            ) {
                Text(
                    stringResource(
                        if (running) R.string.time_pause else R.string.time_start,
                    ),
                )
            }
            OutlinedButton(
                onClick = { if (elapsed > 0) laps = laps + elapsed },
                enabled = elapsed > 0,
            ) { Text(stringResource(R.string.time_lap)) }
            OutlinedButton(
                onClick = {
                    running = false
                    baseMs = 0L
                    startedAt = 0L
                    laps = emptyList()
                    nowMs = System.currentTimeMillis()
                },
            ) { Text(stringResource(R.string.time_reset)) }
        }
        if (laps.isNotEmpty()) {
            laps.asReversed().forEachIndexed { index, lapMs ->
                val number = laps.size - index
                Row(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        text = stringResource(R.string.time_lap_n, number),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Text(
                        text = TimeCalc.formatClock(lapMs, centiseconds = true),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}

@Composable
private fun PomodoroPage() {
    var workText by rememberSaveable { mutableStateOf("25") }
    var restText by rememberSaveable { mutableStateOf("5") }
    var phaseWork by rememberSaveable { mutableStateOf(true) }
    var remainingMs by rememberSaveable { mutableStateOf(25 * 60 * 1000L) }
    var running by rememberSaveable { mutableStateOf(false) }
    var endAt by rememberSaveable { mutableStateOf(0L) }
    var cycles by rememberSaveable { mutableStateOf(0) }

    fun workMs(): Long = (workText.toLongOrNull()?.coerceIn(1, 180) ?: 25) * 60_000L
    fun restMs(): Long = (restText.toLongOrNull()?.coerceIn(1, 60) ?: 5) * 60_000L

    fun advance(now: Long) {
        if (phaseWork) {
            cycles += 1
            phaseWork = false
            remainingMs = restMs()
        } else {
            phaseWork = true
            remainingMs = workMs()
        }
        if (running) endAt = now + remainingMs
    }

    LaunchedEffect(running) {
        if (!running) return@LaunchedEffect
        val end = if (endAt > 0) endAt else System.currentTimeMillis() + remainingMs
        endAt = end
        while (running) {
            val now = System.currentTimeMillis()
            val left = endAt - now
            if (left <= 0) {
                advance(now)
                if (!running) break
            } else {
                remainingMs = left
            }
            delay(100)
        }
    }

    PageColumn {
        Text(
            text = stringResource(
                if (phaseWork) R.string.time_pomodoro_work else R.string.time_pomodoro_rest,
            ),
            style = MaterialTheme.typography.titleMedium,
            color = MaterialTheme.colorScheme.secondary,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth(),
        )
        Text(
            text = TimeCalc.formatClock(remainingMs),
            style = MaterialTheme.typography.displayMedium,
            color = MaterialTheme.colorScheme.primary,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().padding(vertical = 12.dp),
        )
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            OutlinedTextField(
                value = workText,
                onValueChange = {
                    workText = it.filter(Char::isDigit).take(3)
                    if (!running && phaseWork) remainingMs = workMs()
                },
                label = { Text(stringResource(R.string.time_pomodoro_work_min)) },
                singleLine = true,
                enabled = !running,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
                value = restText,
                onValueChange = {
                    restText = it.filter(Char::isDigit).take(2)
                    if (!running && !phaseWork) remainingMs = restMs()
                },
                label = { Text(stringResource(R.string.time_pomodoro_rest_min)) },
                singleLine = true,
                enabled = !running,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = {
                    if (running) {
                        running = false
                        endAt = 0
                    } else {
                        if (remainingMs <= 0) remainingMs = if (phaseWork) workMs() else restMs()
                        endAt = System.currentTimeMillis() + remainingMs
                        running = true
                    }
                },
                modifier = Modifier.weight(1f),
            ) {
                Text(
                    stringResource(
                        if (running) R.string.time_pause else R.string.time_start,
                    ),
                )
            }
            OutlinedButton(
                onClick = { advance(System.currentTimeMillis()) },
            ) { Text(stringResource(R.string.time_pomodoro_skip)) }
            OutlinedButton(
                onClick = {
                    running = false
                    endAt = 0
                    phaseWork = true
                    cycles = 0
                    remainingMs = workMs()
                },
            ) { Text(stringResource(R.string.time_reset)) }
        }
        Text(
            text = stringResource(R.string.time_pomodoro_cycles, cycles),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.fillMaxWidth(),
        )
    }
}

@Composable
private fun DateCalcPage() {
    var minutesText by rememberSaveable { mutableStateOf("0") }
    var hoursText by rememberSaveable { mutableStateOf("0") }
    var daysText by rememberSaveable { mutableStateOf("0") }
    var monthsText by rememberSaveable { mutableStateOf("0") }
    var yearsText by rememberSaveable { mutableStateOf("0") }
    var dateText by rememberSaveable { mutableStateOf(LocalDate.now().toString()) }
    var resultText by rememberSaveable { mutableStateOf("") }
    var elapsedAttempted by rememberSaveable { mutableStateOf(false) }
    var elapsedYears by rememberSaveable { mutableStateOf(0) }
    var elapsedMonths by rememberSaveable { mutableStateOf(0) }
    var elapsedDays by rememberSaveable { mutableStateOf(0) }

    val formatter = remember { DateTimeFormatter.ofPattern("dd.MM.yyyy HH:mm", Locale.ROOT) }

    fun shift(future: Boolean) {
        val value = TimeCalc.shiftDateTime(
            base = LocalDateTime.now(),
            minutes = minutesText.toLongOrNull() ?: 0,
            hours = hoursText.toLongOrNull() ?: 0,
            days = daysText.toLongOrNull() ?: 0,
            months = monthsText.toLongOrNull() ?: 0,
            years = yearsText.toLongOrNull() ?: 0,
            future = future,
        )
        resultText = value.format(formatter)
    }

    PageColumn {
        Text(
            text = stringResource(R.string.time_date_hint),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
                value = minutesText,
                onValueChange = { minutesText = it.filter(Char::isDigit).take(6) },
                label = { Text(stringResource(R.string.time_minutes)) },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
                value = hoursText,
                onValueChange = { hoursText = it.filter(Char::isDigit).take(5) },
                label = { Text(stringResource(R.string.time_hours)) },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
                value = daysText,
                onValueChange = { daysText = it.filter(Char::isDigit).take(5) },
                label = { Text(stringResource(R.string.time_days)) },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(
                value = monthsText,
                onValueChange = { monthsText = it.filter(Char::isDigit).take(4) },
                label = { Text(stringResource(R.string.time_months)) },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
            )
            OutlinedTextField(
                value = yearsText,
                onValueChange = { yearsText = it.filter(Char::isDigit).take(4) },
                label = { Text(stringResource(R.string.time_years)) },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = {
                minutesText = "0"
                hoursText = "0"
                daysText = "0"
                monthsText = "0"
                yearsText = "0"
                dateText = LocalDate.now().toString()
                resultText = ""
                elapsedAttempted = false
                elapsedYears = 0
                elapsedMonths = 0
                elapsedDays = 0
            }) { Text(stringResource(R.string.time_reset)) }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(
                onClick = { shift(false) },
                modifier = Modifier.weight(1f),
            ) { Text(stringResource(R.string.time_date_past)) }
            Button(
                onClick = { shift(true) },
                modifier = Modifier.weight(1f),
            ) { Text(stringResource(R.string.time_date_future)) }
        }
        if (resultText.isNotEmpty()) {
            Text(
                text = stringResource(R.string.time_date_result, resultText),
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.primary,
            )
        }
        OutlinedTextField(
            value = dateText,
            onValueChange = {
                dateText = it
                elapsedAttempted = false
            },
            label = { Text(stringResource(R.string.time_date_field)) },
            placeholder = { Text("2026-01-05") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth(),
        )
        Button(
            onClick = {
                elapsedAttempted = true
                val parsed = parseIsoDate(dateText.trim()) ?: run {
                    elapsedYears = 0
                    elapsedMonths = 0
                    elapsedDays = 0
                    return@Button
                }
                val diff = TimeCalc.calendarDiff(parsed, LocalDate.now())
                elapsedYears = diff?.first ?: 0
                elapsedMonths = diff?.second ?: 0
                elapsedDays = diff?.third ?: 0
            },
            modifier = Modifier.fillMaxWidth(),
        ) { Text(stringResource(R.string.time_elapsed_button)) }
        if (elapsedAttempted) {
            val parsedDate = parseIsoDate(dateText.trim())
            val notice = when {
                parsedDate == null -> stringResource(R.string.err_date_format)
                parsedDate.isAfter(LocalDate.now()) -> stringResource(R.string.time_date_future_msg)
                else -> null
            }
            if (notice != null) {
                Text(
                    text = notice,
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.tertiary,
                )
            } else {
                val parts = ArrayList<String>()
                if (elapsedYears > 0) {
                    parts.add(stringResource(R.string.time_diff_years, elapsedYears))
                }
                if (elapsedMonths > 0) {
                    parts.add(stringResource(R.string.time_diff_months, elapsedMonths))
                }
                if (elapsedDays > 0) {
                    parts.add(stringResource(R.string.time_diff_days, elapsedDays))
                }
                val value = if (parts.isEmpty()) {
                    stringResource(R.string.time_zero_days)
                } else {
                    parts.joinToString(" ")
                }
                Text(
                    text = stringResource(R.string.time_elapsed_result, value),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurface,
                )
            }
        }
    }
}
