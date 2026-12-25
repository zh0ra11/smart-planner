package ru.smartplanner.mobile.domain

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.temporal.TemporalAdjusters

/**
 * Чистая раскладка календарного месяца (без Android): 42 ячейки —
 * ровно 6 недель с понедельника, дни соседних месяцев включаются.
 */
object MonthGrid {

    /** Первый столбец сетки — понедельник (общая раскладка EN/RU). */
    val FIRST_WEEKDAY: DayOfWeek = DayOfWeek.MONDAY

    /**
     * 42 даты: от понедельника недели, в которую попадает 1-е число,
     * и ровно 6 недель вперёд.
     */
    fun monthGrid(year: Int, month: Int): List<LocalDate> {
        val first = LocalDate.of(year, month, 1)
        val start = first.with(TemporalAdjusters.previousOrSame(FIRST_WEEKDAY))
        val cells = ArrayList<LocalDate>(42)
        var day = start
        repeat(42) {
            cells.add(day)
            day = day.plusDays(1)
        }
        return cells
    }
}
