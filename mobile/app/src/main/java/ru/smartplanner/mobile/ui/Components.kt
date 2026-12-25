package ru.smartplanner.mobile.ui

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material3.Checkbox
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.data.Event
import java.time.LocalDate

/** Текущее состояние VM как обычное значение (пересчёт при emit). */
@Composable
fun StateFlow<PlannerViewModel.State>.collectAsStateValue(): PlannerViewModel.State =
    collectAsState().value

/** Шапка экрана: заголовок и необязательная строка подзаголовка. */
@Composable
fun ScreenHeader(title: String, subtitle: String? = null) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp)) {
        Text(
            text = title,
            style = MaterialTheme.typography.headlineSmall,
            color = MaterialTheme.colorScheme.onBackground,
        )
        if (!subtitle.isNullOrEmpty()) {
            Text(
                text = subtitle,
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
    }
}

/** Точка цвета события; невидима, если цвета нет или он не разбирается. */
@Composable
fun ColorDot(hex: String?) {
    val parsed = parseHexColor(hex)
    Box(
        modifier = Modifier
            .padding(start = 6.dp, end = 6.dp, top = 4.dp)
            .size(10.dp)
            .clip(androidx.compose.foundation.shape.CircleShape)
            .background(parsed ?: Color.Transparent),
    )
}

internal fun parseHexColor(value: String?): Color? {
    val raw = value?.trim().orEmpty()
    if (raw.isEmpty()) return null
    val normalized = if (raw.startsWith("#")) raw else "#$raw"
    return runCatching {
        val argb = android.graphics.Color.parseColor(normalized)
        Color(argb)
    }.getOrNull()
}

/**
 * Строка события в списке. Отметка ставится на [day]: для привычки/оплаты/
 * повтора — в habit_log, для разового — в status (правило репозитория).
 */
@Composable
fun EventRow(
    event: Event,
    day: LocalDate,
    displayDate: String? = null,
    onClick: () -> Unit,
    onToggleDone: () -> Unit,
) {
    val done = event.doneOn(day.toString())
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.Top,
    ) {
        Checkbox(checked = done, onCheckedChange = { onToggleDone() })
        Column(
            modifier = Modifier
                .weight(1f)
                .padding(vertical = 10.dp, horizontal = 2.dp)
                .clickable(onClick = onClick),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                val timeText = event.time.orEmpty()
                if (timeText.isNotEmpty()) {
                    Text(
                        text = timeText,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.primary,
                    )
                }
                if (!displayDate.isNullOrEmpty()) {
                    if (timeText.isNotEmpty()) {
                        Text("  ", style = MaterialTheme.typography.bodyMedium)
                    }
                    Text(
                        text = formatDay(displayDate) ?: displayDate,
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                val costLabel = event.costLabel()
                if (costLabel.isNotEmpty()) {
                    Text(
                        text = "  $costLabel",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.tertiary,
                    )
                }
            }
            Text(
                text = event.title.ifEmpty { stringResource(R.string.status_untitled) },
                style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onBackground,
                textDecoration = if (done) TextDecoration.LineThrough else TextDecoration.None,
            )
            val locText = event.location.takeIf { it.isNotBlank() }
            val recText = if (!event.recurrence.isNullOrEmpty()) {
                recurrenceLabel(event.recurrence)
            } else {
                null
            }
            val habitText = if (event.habit) stringResource(R.string.badge_habit) else null
            val importantText =
                if (event.important) stringResource(R.string.badge_important) else null
            val tagText = event.tags.firstOrNull()?.let { "#$it" }
            val secondary = listOfNotNull(locText, recText, habitText, importantText, tagText)
                .joinToString(" · ")
            if (secondary.isNotEmpty()) {
                Text(
                    text = secondary,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        ColorDot(event.color)
    }
}

/**
 * Горизонтальная прокручиваемая строка (чипы, вкладки, фильтры). Когда
 * содержимое шире экрана, поверх краёв показываются заметные стрелки
 * «‹»/«›»; нажатие прокручивает строку. Это подсказка всем скрытым
 * вправо пунктам (раньше «Дата» в «Времени» просто обрезалась).
 */
@Composable
fun HorizontalScrollRow(
    modifier: Modifier = Modifier,
    contentPadding: PaddingValues = PaddingValues(horizontal = 16.dp),
    horizontalArrangement: Arrangement.Horizontal = Arrangement.spacedBy(8.dp),
    content: @Composable RowScope.() -> Unit,
) {
    val scroll = rememberScrollState()
    val scope = rememberCoroutineScope()
    val step = 180
    Box(modifier = modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(scroll)
                .padding(contentPadding),
            horizontalArrangement = horizontalArrangement,
            verticalAlignment = Alignment.CenterVertically,
            content = content,
        )
        if (scroll.canScrollBackward) {
            ScrollHintArrow(
                left = true,
                modifier = Modifier
                    .align(Alignment.CenterStart)
                    .padding(start = 2.dp),
                onClick = {
                    scope.launch {
                        scroll.animateScrollTo((scroll.value - step).coerceAtLeast(0))
                    }
                },
            )
        }
        if (scroll.canScrollForward) {
            ScrollHintArrow(
                left = false,
                modifier = Modifier
                    .align(Alignment.CenterEnd)
                    .padding(end = 2.dp),
                onClick = {
                    scope.launch {
                        scroll.animateScrollTo(
                            (scroll.value + step).coerceAtMost(scroll.maxValue),
                        )
                    }
                },
            )
        }
    }
}

@Composable
private fun ScrollHintArrow(
    left: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val scheme = MaterialTheme.colorScheme
    Box(
        modifier = modifier
            .size(30.dp)
            .clip(CircleShape)
            .background(scheme.surfaceVariant)
            .border(1.dp, scheme.outline.copy(alpha = 0.35f), CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            imageVector = if (left) {
                Icons.AutoMirrored.Filled.KeyboardArrowLeft
            } else {
                Icons.AutoMirrored.Filled.KeyboardArrowRight
            },
            contentDescription = stringResource(
                if (left) R.string.scroll_left else R.string.scroll_right,
            ),
            tint = scheme.primary,
            modifier = Modifier.size(22.dp),
        )
    }
}

/** Локализованная подпись повторения; неизвестное значение показываем как есть. */
@Composable
fun recurrenceLabel(recurrence: String?): String = when {
    recurrence.isNullOrEmpty() -> stringResource(R.string.rec_none)
    recurrence == "daily" -> stringResource(R.string.rec_daily)
    recurrence == "weekly" -> stringResource(R.string.rec_weekly)
    recurrence == "biweekly" -> stringResource(R.string.rec_biweekly)
    recurrence == "monthly" -> stringResource(R.string.rec_monthly)
    recurrence == "yearly" -> stringResource(R.string.rec_yearly)
    recurrence.startsWith("day_of_month:") -> stringResource(
        R.string.rec_day_of_month, recurrence.substringAfter(":"),
    )
    else -> recurrence
}

@Composable
fun ListDivider() = HorizontalDivider(
    color = MaterialTheme.colorScheme.surfaceVariant,
    modifier = Modifier.padding(start = 56.dp),
)

/** Ближайшая Activity в цепочке ContextWrapper (recreate, finish). */
fun Context.findActivity(): Activity? {
    var current: Context = this
    while (current is ContextWrapper) {
        if (current is Activity) return current
        current = current.baseContext
    }
    return null
}
