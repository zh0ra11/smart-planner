package ru.smartplanner.mobile.domain

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit
import java.util.Locale
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max

/**
 * Календарные интервалы повторения — порт ``src/recurrence.py``.
 *
 * Внутренний формат: ``every_calendar:1h3d2m1y`` (часы, дни, месяцы, годы).
 * Месяцы/годы считаются календарно, переполнение дня переносится на
 * последний день месяца (31.01 + 1m → 28.02).
 */
const val CALENDAR_PREFIX = "every_calendar:"

data class CustomInterval(
    val hours: Int = 0,
    val days: Int = 0,
    val months: Int = 0,
    val years: Int = 0,
) {
    val isBlank: Boolean
        get() = hours == 0 && days == 0 && months == 0 && years == 0

    val totalMonths: Int get() = years * 12 + months

    /** Секунды, если интервал без месяцев/лет (0 для пустого). */
    val fixedSeconds: Long
        get() = if (totalMonths != 0) 0L
        else days.toLong() * 86400L + hours.toLong() * 3600L

    /** Меняется ли время суток от вхождения к вхождению. */
    val hasTimeShift: Boolean get() = hours > 0

    /** Обратное преобразование во внутренний формат. */
    fun toRecurrence(): String = buildString {
        append(CALENDAR_PREFIX)
        if (hours != 0) append(hours).append('h')
        if (days != 0) append(days).append('d')
        if (months != 0) append(months).append('m')
        if (years != 0) append(years).append('y')
    }
}

/** Единицы из Python ``_UNIT_WORDS`` (кириллица + латиница, строчные). */
private val UNIT_WORDS: List<Pair<String, String>> = listOf(
    "ч" to "h", "час" to "h", "часа" to "h", "часов" to "h",
    "h" to "h", "hour" to "h", "hours" to "h",
    "д" to "d", "день" to "d", "дня" to "d", "дней" to "d",
    "d" to "d", "day" to "d", "days" to "d",
    "м" to "m", "мес" to "m", "месяц" to "m", "месяца" to "m",
    "месяцев" to "m", "month" to "m", "months" to "m", "m" to "m",
    "г" to "y", "год" to "y", "года" to "y", "лет" to "y",
    "y" to "y", "year" to "y", "years" to "y",
).sortedByDescending { it.first.length }

private fun isSeparator(ch: Char): Boolean =
    ch.isWhitespace() || ch == ',' || ch == ';' || ch == '.'

/**
 * Порт ``parse_interval_text``: разбирает ``1ч3д2м1г``/``1h3d2m1y``/
 * ``1 час 3 дня``. null — пустая строка, неизвестные символы или нулевой
 * интервал; сверху ограничивает размер (годы ≤100, месяцы+годы ≤1200).
 */
fun parseIntervalText(text: String?): CustomInterval? {
    val raw = (text ?: "").trim().lowercase(Locale.ROOT)
    if (raw.isEmpty()) return null
    var h = 0
    var d = 0
    var m = 0
    var y = 0
    var matched = false
    var i = 0
    while (i < raw.length) {
        val ch = raw[i]
        if (isSeparator(ch)) {
            i += 1
            continue
        }
        if (!ch.isDigit()) return null
        var j = i
        while (j < raw.length && raw[j].isDigit()) j += 1
        val value = raw.substring(i, j).toIntOrNull() ?: return null
        if (value > 9999) return null
        var k = j
        while (k < raw.length && raw[k].isWhitespace()) k += 1
        val rest = raw.substring(k)
        val entry = UNIT_WORDS.firstOrNull { rest.startsWith(it.first) } ?: return null
        when (entry.second) {
            "h" -> h += value
            "d" -> d += value
            "m" -> m += value
            "y" -> y += value
        }
        matched = true
        i = k + entry.first.length
    }
    if (!matched) return null
    if (h == 0 && d == 0 && m == 0 && y == 0) return null
    if (h > 9999 || d > 9999 || y > 100 || y * 12 + m > 1200) return null
    return CustomInterval(hours = h, days = d, months = m, years = y)
}

/** Порт ``parse_custom_recurrence``: только внутренний формат. */
fun parseCustomRecurrence(recurrence: String?): CustomInterval? {
    if (recurrence.isNullOrEmpty() || !recurrence.startsWith(CALENDAR_PREFIX)) return null
    return parseIntervalText(recurrence.substring(CALENDAR_PREFIX.length))
}

fun isCustomRecurrence(recurrence: String?): Boolean =
    !recurrence.isNullOrEmpty() && recurrence.startsWith(CALENDAR_PREFIX)

/** Порт ``add_months``: календарные месяцы с переносом на конец месяца. */
fun addMonths(moment: LocalDateTime, months: Int): LocalDateTime {
    if (months == 0) return moment
    val total = moment.year.toLong() * 12 + (moment.monthValue - 1) + months
    val year = Math.floorDiv(total, 12L).toInt()
    val month = (Math.floorMod(total, 12L) + 1).toInt()
    val firstDay = LocalDate.of(year, month, 1)
    val day = minOf(moment.dayOfMonth, firstDay.lengthOfMonth())
    return LocalDateTime.of(year, month, day, moment.hour, moment.minute, moment.second, moment.nano)
}

/** Порт ``add_interval``: месяцы первыми (клэмпятся), потом дни и часы. */
fun addInterval(
    moment: LocalDateTime,
    interval: CustomInterval,
    multiplier: Long = 1L,
): LocalDateTime =
    addMonths(moment, (multiplier * interval.totalMonths).toInt())
        .plusDays(multiplier * interval.days)
        .plusHours(multiplier * interval.hours)

/** Порт ``occurrence``: вхождение с номером index (index < 0 → 0). */
fun occurrence(
    origin: LocalDateTime,
    interval: CustomInterval,
    index: Long,
): LocalDateTime = addInterval(origin, interval, max(0L, index))

private fun secondsBetween(origin: LocalDateTime, target: LocalDateTime): Double =
    ChronoUnit.SECONDS.between(origin, target).toDouble()

private fun fixedIndex(origin: LocalDateTime, stepSeconds: Long, target: LocalDateTime): Long =
    max(0L, ceil(secondsBetween(origin, target) / stepSeconds).toLong())

private fun averageSeconds(interval: CustomInterval): Double =
    (interval.totalMonths * 30.44 + interval.days) * 86400.0 + interval.hours * 3600.0

/** Порт ``_candidate_indices``. */
private fun candidateIndices(
    origin: LocalDateTime,
    interval: CustomInterval,
    target: LocalDateTime,
): List<Long> {
    if (interval.totalMonths == 0) {
        val step = interval.fixedSeconds
        if (step <= 0) return emptyList()
        val start = fixedIndex(origin, step, target)
        return ((max(0L, start - 1))..(start + 1)).toList()
    }
    val average = averageSeconds(interval = interval)
    if (average <= 0.0) return emptyList()
    val approx = floor(max(0.0, secondsBetween(origin, target)) / average).toLong()
    return ((max(0L, approx - 3))..(approx + 3)).toList()
}

/** Порт ``occurrence_on_date``: первое вхождение интервала в дату. */
fun occurrenceOnDate(
    origin: LocalDateTime,
    interval: CustomInterval,
    targetDate: LocalDate,
    now: LocalDateTime? = null,
): LocalDateTime? {
    if (targetDate.isBefore(origin.toLocalDate())) return null

    if (interval.totalMonths == 0) {
        val step = interval.fixedSeconds
        if (step <= 0) return null
        val dayStart = targetDate.atStartOfDay()
        if (!dayStart.plusDays(1).isAfter(origin)) return null
        val start = if (dayStart.isAfter(origin)) dayStart else origin
        var value = occurrence(origin, interval, fixedIndex(origin, step, start))
        if (value.toLocalDate() != targetDate) return null

        // Для сегодняшнего дня показываем ближайшее будущее вхождение.
        val moment = now ?: LocalDateTime.now()
        if (targetDate == moment.toLocalDate() && value.isBefore(moment)) {
            val later = occurrence(origin, interval, fixedIndex(origin, step, moment))
            if (later.toLocalDate() == targetDate) value = later
        }
        return value
    }

    for (index in candidateIndices(origin, interval, targetDate.atStartOfDay())) {
        val value = occurrence(origin, interval, index)
        if (value.toLocalDate() == targetDate) return value
    }
    return null
}

/** Порт ``next_datetime``: ближайшее вхождение начиная с ``after``. */
fun nextDatetime(
    origin: LocalDateTime,
    interval: CustomInterval,
    after: LocalDateTime,
): LocalDateTime? {
    if (!after.isAfter(origin)) return origin

    if (interval.totalMonths == 0) {
        val step = interval.fixedSeconds
        if (step <= 0) return null
        return occurrence(origin, interval, fixedIndex(origin, step, after))
    }

    val average = averageSeconds(interval = interval)
    if (average <= 0.0) return null
    var index = max(0L, floor(max(0.0, secondsBetween(origin, after)) / average).toLong())
    var guard = 0
    // Календарные месяцы и переносы могут сдвинуть оценку на пару шагов.
    while (index > 0L && !occurrence(origin, interval, index - 1).isBefore(after) && guard < 64) {
        index -= 1
        guard += 1
    }
    guard = 0
    while (occurrence(origin, interval, index).isBefore(after) && guard < 64) {
        index += 1
        guard += 1
    }
    return occurrence(origin, interval, index)
}

/** Порт ``dates_between``: даты вхождений в [start, end] без повторов. */
fun datesBetween(
    origin: LocalDateTime,
    interval: CustomInterval,
    start: LocalDate,
    end: LocalDate,
): List<LocalDate> {
    val out = ArrayList<LocalDate>()
    if (end.isBefore(start) || end.isBefore(origin.toLocalDate())) return out

    if (interval.totalMonths == 0) {
        val step = interval.fixedSeconds
        if (step <= 0) return out
        val originDate = origin.toLocalDate()
        val first = if (start.isAfter(originDate)) start else originDate
        val index = if (first == originDate) 0L
        else fixedIndex(origin, step, first.atStartOfDay())
        var i = index
        var lastDate: LocalDate? = null
        while (true) {
            val day = occurrence(origin, interval, i).toLocalDate()
            if (day.isAfter(end)) break
            if (!day.isBefore(start) && day != lastDate) {
                out.add(day)
                lastDate = day
            }
            i += 1
        }
        return out
    }

    val average = averageSeconds(interval = interval)
    if (average <= 0.0) return out
    var index = max(
        0L,
        floor(
            max(0.0, secondsBetween(origin, start.atStartOfDay())) / average,
        ).toLong() - 3,
    )
    var guard = 0
    while (guard < 100_000) {
        val day = occurrence(origin, interval, index).toLocalDate()
        if (day.isAfter(end)) break
        if (!day.isBefore(start)) out.add(day)
        index += 1
        guard += 1
    }
    return out
}
