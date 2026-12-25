package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Test
import ru.smartplanner.mobile.domain.YearMonthLayout
import java.time.LocalDate

/** Раскладка карточки месяца в «Годе»: центр ячейки → свой индекс, края/заголовок. */
class YearMonthLayoutTest {

    private fun layout(
        year: Int = 2026,
        month: Int = 1,
        width: Float = 140f,
        header: Float = 20f,
        weekdays: Float = 12f,
        row: Float = 24f,
    ) = YearMonthLayout(year, month, width, header, weekdays, row)

    @Test
    fun centerOfEveryCellMapsToItsIndex() {
        val l = layout()
        for (i in 0 until 42) {
            assertEquals(i, l.hit(l.cx(i), l.cy(i)))
        }
        assertEquals(42, l.cells.size)
    }

    @Test
    fun headerOpensMonthAndWeekdayStripIsInactive() {
        val l = layout()
        assertEquals(YearMonthLayout.HEADER, l.hit(l.width / 2f, l.header / 2f))
        assertEquals(YearMonthLayout.NONE, l.hit(l.width / 2f, l.header + l.weekdays / 2f))
    }

    @Test
    fun outsideBoundsIsNone() {
        val l = layout()
        assertEquals(YearMonthLayout.NONE, l.hit(-1f, 0f))
        assertEquals(YearMonthLayout.NONE, l.hit(l.width + 1f, 0f))
        assertEquals(YearMonthLayout.NONE, l.hit(10f, -1f))
        assertEquals(YearMonthLayout.NONE, l.hit(10f, l.height + 1f))
    }

    @Test
    fun edgesClampToFirstAndLastCells() {
        val l = layout()
        assertEquals(0, l.hit(0f, l.top))
        assertEquals(41, l.hit(l.width - 0.01f, l.height - 0.01f))
    }

    @Test
    fun februaryLeapAndCommonYearsHave42Cells() {
        val leap = layout(year = 2028, month = 2)
        val common = layout(year = 2026, month = 2)
        assertEquals(42, leap.cells.size)
        assertEquals(42, common.cells.size)
        assertEquals(LocalDate.of(2028, 2, 29), leap.cells.firstOrNull { it == LocalDate.of(2028, 2, 29) })
        assertEquals(null, common.cells.firstOrNull { it == LocalDate.of(2028, 2, 29) })
        // Первая ячейка — понедельник недели с 1-м числом.
        assertEquals(java.time.DayOfWeek.MONDAY, leap.cells.first().dayOfWeek)
        assertNotNull(leap.cells)
    }
}
