package ru.smartplanner.mobile.domain

import java.time.LocalDate

/** Месяц календаря (год + номер месяца 1..12). */
data class CalendarMonth(val year: Int, val month: Int)

/**
 * Режимы календаря и набор видимых месяцев — порт
 * ``ThreeMonthCalendar`` из desktop (1м / 3м / Год).
 */
object CalendarView {
    const val MODE_1M = "1m"
    const val MODE_3M = "3m"
    const val MODE_YEAR = "year"

    val MODES: List<String> = listOf(MODE_1M, MODE_3M, MODE_YEAR)

    fun normalizeMode(mode: String?): String =
        if (mode == MODE_1M || mode == MODE_3M || mode == MODE_YEAR) mode!! else MODE_3M

    /** Месяцы для показа: 1 — выбранный, 3 — ±1 вокруг, Год — все 12. */
    fun months(year: Int, month: Int, mode: String): List<CalendarMonth> =
        when (normalizeMode(mode)) {
            MODE_1M -> listOf(CalendarMonth(year, month))
            MODE_YEAR -> (1..12).map { CalendarMonth(year, it) }
            else -> listOf(
                shiftMonth(year, month, -1),
                CalendarMonth(year, month),
                shiftMonth(year, month, 1),
            )
        }

    /** Сдвиг месяца с переходом через границу года. */
    fun shiftMonth(year: Int, month: Int, delta: Int): CalendarMonth {
        val total = year * 12 + (month - 1) + delta
        val y = Math.floorDiv(total, 12)
        val m = Math.floorMod(total, 12) + 1
        return CalendarMonth(y, m)
    }

    /** Диапазон дат, покрывающий сетки видимых месяцев (для точек событий). */
    fun gridRange(months: List<CalendarMonth>): Pair<LocalDate, LocalDate>? {
        if (months.isEmpty()) return null
        val firstMonth = months.first()
        val lastMonth = months.last()
        val first = MonthGrid.monthGrid(firstMonth.year, firstMonth.month).first()
        val last = MonthGrid.monthGrid(lastMonth.year, lastMonth.month).last()
        return first to last
    }
}
