package ru.smartplanner.mobile.domain

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.temporal.ChronoUnit
import java.util.Locale

/** Чистая логика вкладки «Время»: таймеры, калькулятор дат, формат. */
object TimeCalc {

    /** Сдвиг даты/времени на N минут/часов/дней/месяцев/лет вперёд или назад. */
    fun shiftDateTime(
        base: LocalDateTime,
        minutes: Long = 0,
        hours: Long = 0,
        days: Long = 0,
        months: Long = 0,
        years: Long = 0,
        future: Boolean = true,
    ): LocalDateTime {
        val sign = if (future) 1L else -1L
        return base
            .plusYears(sign * years)
            .plusMonths(sign * months)
            .plusDays(sign * days)
            .plusHours(sign * hours)
            .plusMinutes(sign * minutes)
    }

    /**
     * Разница двух дат в годах/месяцах/днях (как desktop ``calendar_diff``):
     * null, если [to] раньше [from].
     */
    fun calendarDiff(from: LocalDate, to: LocalDate): Triple<Int, Int, Int>? {
        if (to.isBefore(from)) return null
        var years = to.year - from.year
        if (from.plusMonths(years * 12L).isAfter(to)) years -= 1
        var anchor = from.plusMonths(years * 12L)
        var months = 0
        while (months < 11 && !anchor.plusMonths((months + 1).toLong()).isAfter(to)) {
            months += 1
        }
        anchor = anchor.plusMonths(months.toLong())
        val days = ChronoUnit.DAYS.between(anchor, to).toInt()
        return Triple(maxOf(0, years), months, maxOf(0, days))
    }

    /** ``05:30`` (или ``00:05.30`` с сотыми) из миллисекунд; вниз до целого. */
    fun formatClock(ms: Long, centiseconds: Boolean = false): String {
        val total = (ms.coerceAtLeast(0)) / 1000
        val hours = total / 3600
        val minutes = (total % 3600) / 60
        val seconds = total % 60
        return if (centiseconds) {
            val centis = (ms.coerceAtLeast(0) % 1000) / 10
            String.format(Locale.ROOT, "%02d:%02d:%02d.%02d", hours, minutes, seconds, centis)
        } else if (hours > 0) {
            String.format(Locale.ROOT, "%d:%02d:%02d", hours, minutes, seconds)
        } else {
            String.format(Locale.ROOT, "%02d:%02d", minutes, seconds)
        }
    }

    /** ``ЧЧ:ММ`` / ``ЧЧ:ММ:СС`` пояса. */
    fun zoneClock(now: java.time.ZonedDateTime, seconds: Boolean = true): String =
        if (seconds) {
            String.format(
                Locale.ROOT, "%02d:%02d:%02d",
                now.hour, now.minute, now.second,
            )
        } else {
            String.format(Locale.ROOT, "%02d:%02d", now.hour, now.minute)
        }

    /** ``+3`` / ``-5`` / ``UTC`` из смещения зоны в минутах. */
    fun offsetLabel(offsetSeconds: Int): String {
        val totalMinutes = offsetSeconds / 60
        if (totalMinutes == 0) return "UTC+0"
        val sign = if (totalMinutes > 0) "+" else "-"
        val abs = kotlin.math.abs(totalMinutes)
        val h = abs / 60
        val m = abs % 60
        return if (m == 0) "UTC$sign$h" else String.format(Locale.ROOT, "UTC%s%d:%02d", sign, h, m)
    }

    /** Число дней между датами (to - from). */
    fun daysBetween(from: LocalDate, to: LocalDate): Long =
        ChronoUnit.DAYS.between(from, to)

    /** «Свой» пояс desktop: fixed:<секунды>:<город> (например fixed:7200:Минск). */
    data class FixedClock(val offsetSeconds: Int, val label: String)

    fun parseFixedClock(id: String): FixedClock? {
        if (!id.startsWith("fixed:")) return null
        val parts = id.split(":", limit = 3)
        if (parts.size != 3) return null
        val offset = parts[1].toIntOrNull() ?: return null
        val label = parts[2].trim()
        if (label.isEmpty() || offset !in -12 * 3600..14 * 3600) return null
        return FixedClock(offset, label)
    }

    /** Поддерживается ли идентификатор часов: IANA-пояс или fixed-формат ПК. */
    fun isValidClockId(id: String): Boolean {
        val value = id.trim()
        if (value.isEmpty() || value.length > 200) return false
        if (parseFixedClock(value) != null) return true
        return runCatching { ZoneId.of(value) }.isSuccess
    }
}
