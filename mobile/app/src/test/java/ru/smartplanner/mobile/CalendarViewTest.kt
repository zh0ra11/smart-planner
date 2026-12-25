package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.domain.CalendarMonth
import ru.smartplanner.mobile.domain.CalendarView
import ru.smartplanner.mobile.domain.MonthGrid
import java.time.LocalDate

class CalendarViewTest {

    @Test
    fun `normalize mode falls back to 3m`() {
        assertEquals("1m", CalendarView.normalizeMode("1m"))
        assertEquals("3m", CalendarView.normalizeMode("3m"))
        assertEquals("year", CalendarView.normalizeMode("year"))
        assertEquals("3m", CalendarView.normalizeMode("month"))
        assertEquals("3m", CalendarView.normalizeMode(null))
    }

    @Test
    fun `months for modes`() {
        assertEquals(listOf(CalendarMonth(2026, 12)), CalendarView.months(2026, 12, "1m"))
        assertEquals(
            listOf(CalendarMonth(2026, 11), CalendarMonth(2026, 12), CalendarMonth(2027, 1)),
            CalendarView.months(2026, 12, "3m"),
        )
        val year = CalendarView.months(2026, 7, "year")
        assertEquals(12, year.size)
        assertEquals(CalendarMonth(2026, 1), year.first())
        assertEquals(CalendarMonth(2026, 12), year.last())
    }

    @Test
    fun `shift month crosses year boundaries both ways`() {
        assertEquals(CalendarMonth(2026, 12), CalendarView.shiftMonth(2027, 1, -1))
        assertEquals(CalendarMonth(2027, 1), CalendarView.shiftMonth(2026, 12, 1))
        assertEquals(CalendarMonth(2025, 10), CalendarView.shiftMonth(2026, 1, -3))
    }

    @Test
    fun `grid range covers all visible month grids`() {
        assertNull(CalendarView.gridRange(emptyList()))
        val one = CalendarView.gridRange(CalendarView.months(2026, 12, "1m"))!!
        assertEquals(MonthGrid.monthGrid(2026, 12).first(), one.first)
        assertEquals(MonthGrid.monthGrid(2026, 12).last(), one.second)

        val three = CalendarView.gridRange(CalendarView.months(2026, 12, "3m"))!!
        assertEquals(MonthGrid.monthGrid(2026, 11).first(), three.first)
        assertEquals(MonthGrid.monthGrid(2027, 1).last(), three.second)
        assertTrue(three.first.isBefore(LocalDate.of(2026, 12, 1)))
        assertTrue(three.second.isAfter(LocalDate.of(2026, 12, 31)))
    }
}
