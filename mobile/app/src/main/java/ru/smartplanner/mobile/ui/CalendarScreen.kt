package ru.smartplanner.mobile.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items as gridItems
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringArrayResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.domain.CalendarView
import ru.smartplanner.mobile.domain.MonthGrid
import ru.smartplanner.mobile.domain.YearMonthLayout
import java.time.LocalDate

/**
 * «Календарь»: режимы 1м / 3м / Год как на ПК, выбор месяца и года,
 * свайп горизонтально для листания, точки событий одним проходом по базе
 * ([PlannerViewModel.eventDaysBetween]) и агенда выбранного дня.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun CalendarScreen(vm: PlannerViewModel) {
    val state = vm.state.collectAsStateValue()
    val today = LocalDate.now()
    val months = stringArrayResource(R.array.months_full)
    val weekdays = stringArrayResource(R.array.weekdays_short)
    val monthList = remember(months) { months.toList() }
    val weekdayList = remember(weekdays) { weekdays.toList() }
    val yearInk = rememberYearInk(monthList, weekdayList)

    val mode = CalendarView.normalizeMode(state.ui.calendarMode)
    var lastNonYearMode by rememberSaveable {
        mutableStateOf(if (mode == CalendarView.MODE_YEAR) CalendarView.MODE_3M else mode)
    }
    var anchorEpoch by rememberSaveable {
        mutableLongStateOf(today.withDayOfMonth(1).toEpochDay())
    }
    var selectedEpoch by rememberSaveable { mutableLongStateOf(today.toEpochDay()) }
    var showPicker by rememberSaveable { mutableStateOf(false) }
    val anchor = LocalDate.ofEpochDay(anchorEpoch)
    val selected = LocalDate.ofEpochDay(selectedEpoch)

    val visibleMonths = remember(mode, anchorEpoch) {
        CalendarView.months(anchor.year, anchor.monthValue, mode)
    }
    // Точки событий: один проход по базе на диапазон, ключ — eventsRevision,
    // а не весь State (дорогое глубокое сравнение и лишние пересчёты).
    val busyDays = remember(mode, anchorEpoch, state.eventsRevision, state.loaded) {
        if (mode == CalendarView.MODE_YEAR) {
            emptySet()
        } else {
            val range = CalendarView.gridRange(
                CalendarView.months(anchor.year, anchor.monthValue, mode),
            )
            if (range == null) emptySet() else vm.eventDaysBetween(range.first, range.second)
        }
    }
    val dayEvents = remember(selectedEpoch, state.eventsRevision, state.loaded) {
        vm.eventsOn(selected)
    }

    fun shiftAnchor(delta: Int) {
        if (mode == CalendarView.MODE_YEAR) {
            anchorEpoch = LocalDate.of(anchor.year + delta, anchor.monthValue, 1).toEpochDay()
            return
        }
        val next = anchor.plusMonths(delta.toLong()).withDayOfMonth(1)
        anchorEpoch = next.toEpochDay()
        val visible = CalendarView.months(next.year, next.monthValue, mode)
            .map { it.year to it.month }.toSet()
        if ((selected.year to selected.monthValue) !in visible) {
            selectedEpoch = if (next.year == today.year && next.monthValue == today.monthValue) {
                today.toEpochDay()
            } else {
                next.toEpochDay()
            }
        }
    }

    fun goToday() {
        anchorEpoch = today.withDayOfMonth(1).toEpochDay()
        selectedEpoch = today.toEpochDay()
    }

    fun switchMode(newMode: String) {
        val normalized = CalendarView.normalizeMode(newMode)
        if (normalized == mode) return
        if (mode != CalendarView.MODE_YEAR) lastNonYearMode = mode
        if (normalized != CalendarView.MODE_YEAR) lastNonYearMode = normalized
        vm.setCalendarMode(normalized)
    }

    fun pickMonth(year: Int, month: Int) {
        val target = LocalDate.of(year, month, 1)
        anchorEpoch = target.toEpochDay()
        selectedEpoch = if (target.year == today.year && target.monthValue == today.monthValue) {
            today.toEpochDay()
        } else {
            target.toEpochDay()
        }
        if (mode == CalendarView.MODE_YEAR) {
            vm.setCalendarMode(lastNonYearMode)
        }
    }

    fun jumpToDate(date: LocalDate) {
        anchorEpoch = date.withDayOfMonth(1).toEpochDay()
        selectedEpoch = date.toEpochDay()
        if (mode == CalendarView.MODE_YEAR) {
            vm.setCalendarMode(lastNonYearMode)
        }
    }

    fun onDayClick(date: LocalDate) {
        selectedEpoch = date.toEpochDay()
        if (mode == CalendarView.MODE_1M &&
            (date.year != anchor.year || date.monthValue != anchor.monthValue)
        ) {
            anchorEpoch = date.withDayOfMonth(1).toEpochDay()
        }
    }

    val swipeThreshold = with(LocalDensity.current) { 72.dp.toPx() }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader(title = stringResource(R.string.tab_calendar))

        // Навигация: ‹ месяц/год › и выбор месяца/года по нажатию на заголовок.
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextButton(onClick = { shiftAnchor(-1) }) {
                Text("‹", style = MaterialTheme.typography.headlineSmall)
            }
            TextButton(
                onClick = { showPicker = true },
                modifier = Modifier.weight(1f),
            ) {
                Text(
                    text = if (mode == CalendarView.MODE_YEAR) {
                        anchor.year.toString()
                    } else {
                        stringResource(
                            R.string.calendar_month_title,
                            months[anchor.monthValue - 1],
                            anchor.year,
                        )
                    },
                    style = MaterialTheme.typography.titleLarge,
                    maxLines = 1,
                    textAlign = TextAlign.Center,
                )
            }
            TextButton(onClick = { shiftAnchor(1) }) {
                Text("›", style = MaterialTheme.typography.headlineSmall)
            }
            TextButton(onClick = { goToday() }) {
                Text(stringResource(R.string.calendar_goto_today))
            }
        }

        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 12.dp, vertical = 2.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            listOf(
                CalendarView.MODE_1M to R.string.calendar_mode_1m,
                CalendarView.MODE_3M to R.string.calendar_mode_3m,
                CalendarView.MODE_YEAR to R.string.calendar_mode_year,
            ).forEach { (code, labelRes) ->
                FilterChip(
                    selected = mode == code,
                    onClick = { switchMode(code) },
                    label = { Text(stringResource(labelRes)) },
                )
            }
        }

        if (mode != CalendarView.MODE_YEAR) {
            Row(
                Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 8.dp, vertical = 2.dp),
            ) {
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
        }

        Box(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                // Свайп влево — следующий месяц/год, вправо — предыдущий.
                .pointerInput(mode, anchorEpoch, selectedEpoch) {
                    var total = 0f
                    detectHorizontalDragGestures(
                        onDragStart = { total = 0f },
                        onHorizontalDrag = { change, amount ->
                            change.consume()
                            total += amount
                        },
                        onDragEnd = {
                            val drag = total
                            total = 0f
                            if (drag <= -swipeThreshold) shiftAnchor(1)
                            else if (drag >= swipeThreshold) shiftAnchor(-1)
                        },
                        onDragCancel = { total = 0f },
                    )
                },
        ) {
            if (mode == CalendarView.MODE_YEAR) {
                LazyVerticalGrid(
                    columns = GridCells.Fixed(2),
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(
                        start = 8.dp, end = 8.dp, top = 6.dp, bottom = 92.dp,
                    ),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    gridItems(visibleMonths, key = { "${it.year}-${it.month}" }) { month ->
                        // Один Canvas-узел вместо 42 clickable-ячеек с Text:
                        // 504 ячеек года больше не пересоздают композицию.
                        YearMonthCanvas(
                            year = month.year,
                            month = month.month,
                            monthName = months[month.month - 1],
                            ink = yearInk,
                            todayEpoch = today.toEpochDay(),
                            selectedEpoch = selected.toEpochDay(),
                            onClickDay = { date -> jumpToDate(date) },
                            onClickHeader = {
                                jumpToDate(LocalDate.of(month.year, month.month, 1))
                            },
                        )
                    }
                }
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxSize(),
                    contentPadding = PaddingValues(bottom = 92.dp),
                ) {
                    items(visibleMonths, key = { "${it.year}-${it.month}" }) { month ->
                        val grid = remember(month.year, month.month) {
                            MonthGrid.monthGrid(month.year, month.month)
                        }
                        MonthSection(
                            year = month.year,
                            month = month.month,
                            monthName = months[month.month - 1],
                            showTitle = mode == CalendarView.MODE_3M,
                            grid = grid,
                            today = today,
                            selected = selected,
                            busyDays = busyDays,
                            onClickDay = ::onDayClick,
                            onClickTitle = {
                                anchorEpoch = LocalDate.of(month.year, month.month, 1).toEpochDay()
                            },
                        )
                    }
                    item(key = "day-header") {
                        Text(
                            text = formatDay(selected.toString()) ?: selected.toString(),
                            style = MaterialTheme.typography.titleMedium,
                            modifier = Modifier.padding(
                                start = 16.dp, end = 16.dp, top = 14.dp, bottom = 4.dp,
                            ),
                        )
                    }
                    if (dayEvents.isEmpty()) {
                        item(key = "day-empty") {
                            Text(
                                text = stringResource(R.string.calendar_empty),
                                style = MaterialTheme.typography.bodyLarge,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                modifier = Modifier.padding(horizontal = 16.dp, vertical = 12.dp),
                            )
                        }
                    } else {
                        items(dayEvents, key = { "ev-${it.id}-$selectedEpoch" }) { event ->
                            EventRow(
                                event = event,
                                day = selected,
                                onClick = { vm.openEventEditor(event.id) },
                                onToggleDone = {
                                    vm.setDone(event.id, selected, !event.doneOn(selected.toString()))
                                },
                            )
                            ListDivider()
                        }
                    }
                    item(key = "bottom-space") { Spacer(Modifier.height(12.dp)) }
                }
            }
        }
    }

    if (showPicker) {
        MonthYearPickerDialog(
            initialYear = anchor.year,
            initialMonth = anchor.monthValue,
            onPick = { year, month ->
                showPicker = false
                pickMonth(year, month)
            },
            onDismiss = { showPicker = false },
        )
    }
}

/** Один месяц в режимах 1м/3м: необязательный заголовок и сетка 6×7. */
@Composable
private fun MonthSection(
    year: Int,
    month: Int,
    monthName: String,
    showTitle: Boolean,
    grid: List<LocalDate>,
    today: LocalDate,
    selected: LocalDate,
    busyDays: Set<LocalDate>,
    onClickDay: (LocalDate) -> Unit,
    onClickTitle: () -> Unit,
) {
    val current = today.year == year && today.monthValue == month
    Column(Modifier.fillMaxWidth()) {
        if (showTitle) {
            Text(
                text = stringResource(R.string.calendar_month_title, monthName, year),
                style = MaterialTheme.typography.titleMedium,
                color = if (current) {
                    MaterialTheme.colorScheme.primary
                } else {
                    MaterialTheme.colorScheme.onSurface
                },
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable(onClick = onClickTitle)
                    .padding(horizontal = 16.dp, vertical = 4.dp),
            )
        }
        for (week in 0 until 6) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 6.dp)) {
                for (offset in 0 until 7) {
                    val date = grid[week * 7 + offset]
                    val inMonth = date.year == year && date.monthValue == month
                    DayCell(
                        modifier = Modifier.weight(1f),
                        date = date,
                        inMonth = inMonth,
                        isToday = date == today,
                        isSelected = inMonth && date == selected,
                        hasEvents = busyDays.contains(date),
                        onClick = { onClickDay(date) },
                    )
                }
            }
        }
        if (!showTitle) Spacer(Modifier.height(4.dp))
    }
}

/**
 * Заранее измеренный текст для «Года»: 31 число, 7 дней недели, 12 месяцев.
 * Один набор на экран (remember), поэтому прокрутка года ничего не измеряет
 * и не создаёт composable-узлов на ячейки.
 */
@Immutable
private class YearInk(
    val days: List<TextLayoutResult>,
    val weekdays: List<TextLayoutResult>,
    val months: List<TextLayoutResult>,
)

@Composable
private fun rememberYearInk(months: List<String>, weekdays: List<String>): YearInk {
    val measurer = rememberTextMeasurer()
    val typography = MaterialTheme.typography
    val dayStyle = remember(typography) {
        typography.labelSmall.copy(fontSize = 10.sp, color = Color.Unspecified)
    }
    val weekdayStyle = remember(typography) {
        typography.labelSmall.copy(fontSize = 8.sp, color = Color.Unspecified)
    }
    val monthStyle = remember(typography) {
        typography.labelLarge.copy(color = Color.Unspecified)
    }
    return remember(measurer, dayStyle, weekdayStyle, monthStyle, months, weekdays) {
        val days = (1..31).map {
            measurer.measure(AnnotatedString(it.toString()), dayStyle)
        }
        val week = weekdays.map { measurer.measure(AnnotatedString(it), weekdayStyle) }
        val month = months.map { measurer.measure(AnnotatedString(it), monthStyle) }
        YearInk(days, week, month)
    }
}

/**
 * Карточка месяца в режиме «Год»: один узел (drawWithCache + один
 * pointerInput с hit-test по [YearMonthLayout]). Клик по заголовку открывает
 * месяц, по дню — переходит к дате; ripple и отдельные семантические ячейки
 * сознательно убраны ради скорости прокрутки (месяц озвучивается целиком).
 */
@Composable
private fun YearMonthCanvas(
    year: Int,
    month: Int,
    monthName: String,
    ink: YearInk,
    todayEpoch: Long,
    selectedEpoch: Long,
    onClickDay: (LocalDate) -> Unit,
    onClickHeader: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val scheme = MaterialTheme.colorScheme
    val density = LocalDensity.current
    val header = ink.months[0].size.height + with(density) { 6.dp.toPx() }
    val weekdayBand = ink.weekdays[0].size.height + with(density) { 2.dp.toPx() }
    val row = ink.days[0].size.height + with(density) { 6.dp.toPx() }
    val totalHeight = header + weekdayBand + 6f * row
    val today = remember(todayEpoch) { LocalDate.ofEpochDay(todayEpoch) }
    val current = today.year == year && today.monthValue == month
    val onDay by rememberUpdatedState(onClickDay)
    val onHeader by rememberUpdatedState(onClickHeader)

    Spacer(
        modifier = modifier
            .fillMaxWidth()
            .height(with(density) { totalHeight.toDp() })
            .clip(RoundedCornerShape(10.dp))
            .background(scheme.surface)
            .semantics {
                contentDescription = "$monthName $year"
                onClick {
                    onHeader()
                    true
                }
            }
            .pointerInput(year, month, header, weekdayBand, row) {
                detectTapGestures { point ->
                    val g = YearMonthLayout(
                        year, month, size.width.toFloat(), header, weekdayBand, row,
                    )
                    when (val index = g.hit(point.x, point.y)) {
                        YearMonthLayout.NONE -> Unit
                        YearMonthLayout.HEADER -> onHeader()
                        else -> onDay(g.cells[index])
                    }
                }
            }
            .drawWithCache {
                val g = YearMonthLayout(year, month, size.width, header, weekdayBand, row)
                val headerColor = if (current) scheme.primary else scheme.onSurface
                onDrawBehind {
                    fun put(
                        layout: TextLayoutResult,
                        x: Float,
                        y: Float,
                        color: Color,
                    ) {
                        drawText(
                            layout,
                            color = color,
                            topLeft = Offset(
                                x - layout.size.width / 2f,
                                y - layout.size.height / 2f,
                            ),
                        )
                    }
                    drawText(
                        ink.months[month - 1],
                        color = headerColor,
                        topLeft = Offset(4.dp.toPx(), 3.dp.toPx()),
                    )
                    ink.weekdays.forEachIndexed { i, layout ->
                        put(layout, g.cx(i), header + weekdayBand / 2f, scheme.onSurfaceVariant)
                    }
                    g.cells.forEachIndexed { i, date ->
                        val own = date.year == year && date.monthValue == month
                        val epoch = date.toEpochDay()
                        val selected = own && epoch == selectedEpoch
                        val center = Offset(g.cx(i), g.cy(i))
                        if (selected) {
                            drawCircle(
                                scheme.primary,
                                minOf(g.cellW, row) / 2f - 1.dp.toPx(),
                                center,
                            )
                        }
                        val color = when {
                            selected -> scheme.onPrimary
                            !own -> scheme.onSurfaceVariant.copy(alpha = 0.35f)
                            epoch == todayEpoch -> scheme.primary
                            else -> scheme.onSurface
                        }
                        put(
                            ink.days[date.dayOfMonth - 1],
                            center.x,
                            center.y,
                            color,
                        )
                    }
                }
            },
    )
}

/** Одна ячейка месяца: число, заливка выбора, акцент сегодня, точка событий. */
@Composable
private fun DayCell(
    modifier: Modifier,
    date: LocalDate,
    inMonth: Boolean,
    isToday: Boolean,
    isSelected: Boolean,
    hasEvents: Boolean,
    onClick: () -> Unit,
) {
    val scheme = MaterialTheme.colorScheme
    val numberColor = when {
        isSelected -> scheme.onPrimary
        !inMonth -> scheme.onSurfaceVariant.copy(alpha = 0.4f)
        isToday -> scheme.primary
        else -> scheme.onSurface
    }
    Box(
        modifier = modifier
            .padding(2.dp)
            .clip(CircleShape)
            .background(if (isSelected) scheme.primary else Color.Transparent)
            .clickable(onClick = onClick)
            .padding(vertical = 6.dp),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                text = date.dayOfMonth.toString(),
                style = MaterialTheme.typography.bodyMedium,
                color = numberColor,
            )
            Box(
                modifier = Modifier
                    .padding(top = 2.dp)
                    .size(4.dp)
                    .clip(CircleShape)
                    .background(
                        when {
                            !hasEvents -> Color.Transparent
                            isSelected -> scheme.onPrimary
                            else -> scheme.primary
                        },
                    ),
            )
        }
    }
}

/** Пикер месяца и года: шаг года ±1/±10 и сетка 12 месяцев. */
@Composable
private fun MonthYearPickerDialog(
    initialYear: Int,
    initialMonth: Int,
    onPick: (Int, Int) -> Unit,
    onDismiss: () -> Unit,
) {
    val months = stringArrayResource(R.array.months_full)
    var year by remember { mutableStateOf(initialYear) }
    var month by remember { mutableStateOf(initialMonth) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.calendar_pick_title)) },
        text = {
            Column {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    TextButton(onClick = { year -= 10 }) { Text("«") }
                    TextButton(onClick = { year -= 1 }) { Text("‹") }
                    Text(
                        text = year.toString(),
                        style = MaterialTheme.typography.titleLarge,
                        textAlign = TextAlign.Center,
                        modifier = Modifier.weight(1f),
                    )
                    TextButton(onClick = { year += 1 }) { Text("›") }
                    TextButton(onClick = { year += 10 }) { Text("»") }
                }
                for (row in 0 until 4) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        for (col in 0 until 3) {
                            val value = row * 3 + col + 1
                            val selected = value == month
                            TextButton(
                                onClick = { month = value },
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
            TextButton(onClick = { onPick(year, month) }) {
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
