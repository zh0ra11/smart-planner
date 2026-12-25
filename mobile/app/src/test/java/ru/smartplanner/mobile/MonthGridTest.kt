package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.domain.MonthGrid
import java.time.DayOfWeek
import java.time.LocalDate

/**
 * Раскладка месяца (чистая логика, JVM): 42 ячейки с понедельника,
 * старт месяца с понедельника/воскресенья/среды, високосный февраль,
 * переход через год.
 */
class MonthGridTest {

    @Test
    fun `grid is always 42 consecutive cells starting monday`() {
        for (m in 1..12) {
            val grid = MonthGrid.monthGrid(2026, m)
            assertEquals(42, grid.size)
            assertEquals(DayOfWeek.MONDAY, grid[0].dayOfWeek)
            assertEquals(DayOfWeek.SUNDAY, grid[41].dayOfWeek)
            for (i in 1 until grid.size) {
                assertEquals(grid[i - 1].plusDays(1), grid[i])
            }
            assertTrue(grid.contains(LocalDate.of(2026, m, 1)))
        }
    }

    @Test
    fun `first of month is monday - june 2026`() {
        // 2026-06-01 — понедельник: сетка начинается самим месяцем.
        val grid = MonthGrid.monthGrid(2026, 6)
        assertEquals(LocalDate.of(2026, 6, 1), grid[0])
        assertEquals(LocalDate.of(2026, 7, 12), grid[41])
    }

    @Test
    fun `first of month is sunday - november 2026`() {
        // 2026-11-01 — воскресенье: оно в последнем столбце первой недели.
        val grid = MonthGrid.monthGrid(2026, 11)
        assertEquals(LocalDate.of(2026, 10, 26), grid[0])
        assertEquals(6, grid.indexOf(LocalDate.of(2026, 11, 1)))
    }

    @Test
    fun `first of month is wednesday - july 2026`() {
        // 2026-07-01 — среда: два дня июня слева.
        val grid = MonthGrid.monthGrid(2026, 7)
        assertEquals(LocalDate.of(2026, 6, 29), grid[0])
        assertEquals(2, grid.indexOf(LocalDate.of(2026, 7, 1)))
    }

    @Test
    fun `leap february 2028 includes 29th`() {
        val grid = MonthGrid.monthGrid(2028, 2)
        assertEquals(LocalDate.of(2028, 1, 31), grid[0])
        assertTrue(grid.contains(LocalDate.of(2028, 2, 29)))
        assertEquals(29, grid.indexOf(LocalDate.of(2028, 2, 29)))
        assertEquals(LocalDate.of(2028, 3, 12), grid[41])
    }

    @Test
    fun `december grid crosses into next year`() {
        val grid = MonthGrid.monthGrid(2026, 12)
        assertEquals(LocalDate.of(2026, 11, 30), grid[0])
        assertTrue(grid.contains(LocalDate.of(2026, 12, 31)))
        assertTrue(grid.contains(LocalDate.of(2027, 1, 1)))
        assertFalse(grid.contains(LocalDate.of(2026, 11, 29)))
    }

    @Test
    fun `january grid crosses from previous year`() {
        val grid = MonthGrid.monthGrid(2027, 1)
        // 2027-01-01 — пятница: слева три дня декабря.
        assertEquals(LocalDate.of(2026, 12, 28), grid[0])
        assertEquals(4, grid.indexOf(LocalDate.of(2027, 1, 1)))
    }

    @Test
    fun `neighbour days come from adjacent months only as needed`() {
        val grid = MonthGrid.monthGrid(2026, 12)
        val inMonth = grid.filter { it.monthValue == 12 && it.year == 2026 }
        assertEquals(31, inMonth.size)
        val outside = grid.filter { it !in inMonth.toSet() }
        assertEquals(11, outside.size)
        assertTrue(outside.first().isBefore(LocalDate.of(2026, 12, 1)))
        assertTrue(outside.last().isAfter(LocalDate.of(2026, 12, 31)))
    }
}
