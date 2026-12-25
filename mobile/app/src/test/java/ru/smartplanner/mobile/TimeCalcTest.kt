package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.domain.TimeCalc
import java.time.LocalDate
import java.time.LocalDateTime

class TimeCalcTest {

    @Test
    fun `shift future and past`() {
        val base = LocalDateTime.of(2026, 12, 25, 12, 0)
        assertEquals(
            LocalDateTime.of(2027, 1, 26, 13, 30),
            TimeCalc.shiftDateTime(base, minutes = 30, hours = 1, days = 1, months = 1, years = 0),
        )
        assertEquals(
            LocalDateTime.of(2025, 11, 24, 10, 30),
            TimeCalc.shiftDateTime(
                base, minutes = 30, hours = 1, days = 1, months = 1, years = 1, future = false,
            ),
        )
    }

    @Test
    fun `shift clamps end of month and leap day`() {
        assertEquals(
            LocalDateTime.of(2026, 2, 28, 0, 0),
            TimeCalc.shiftDateTime(LocalDateTime.of(2026, 1, 31, 0, 0), months = 1),
        )
        assertEquals(
            LocalDateTime.of(2025, 2, 28, 0, 0),
            TimeCalc.shiftDateTime(LocalDateTime.of(2024, 2, 29, 0, 0), years = 1),
        )
    }

    @Test
    fun `calendar diff handles end of month`() {
        assertEquals(
            Triple(0, 1, 1),
            TimeCalc.calendarDiff(LocalDate.of(2026, 1, 31), LocalDate.of(2026, 3, 1)),
        )
        assertEquals(
            Triple(0, 1, 0),
            TimeCalc.calendarDiff(LocalDate.of(2026, 12, 25), LocalDate.of(2027, 1, 25)),
        )
        assertEquals(
            Triple(1, 0, 0),
            TimeCalc.calendarDiff(LocalDate.of(2026, 12, 25), LocalDate.of(2027, 12, 25)),
        )
        assertEquals(
            Triple(0, 0, 0),
            TimeCalc.calendarDiff(LocalDate.of(2026, 12, 25), LocalDate.of(2026, 12, 25)),
        )
        assertNull(
            TimeCalc.calendarDiff(LocalDate.of(2026, 12, 26), LocalDate.of(2026, 12, 25)),
        )
    }

    @Test
    fun `format clock seconds minutes hours and centiseconds`() {
        assertEquals("00:00", TimeCalc.formatClock(0))
        assertEquals("05:09", TimeCalc.formatClock(5 * 60_000L + 9_000L))
        assertEquals("1:02:03", TimeCalc.formatClock(3_723_000L))
        assertEquals("00:00:01.25", TimeCalc.formatClock(1_250L, centiseconds = true))
        assertEquals("00:00", TimeCalc.formatClock(-500L))
    }

    @Test
    fun `offset label formats utc offsets`() {
        assertEquals("UTC+0", TimeCalc.offsetLabel(0))
        assertEquals("UTC+3", TimeCalc.offsetLabel(3 * 3600))
        assertEquals("UTC-5", TimeCalc.offsetLabel(-5 * 3600))
        assertEquals("UTC+5:30", TimeCalc.offsetLabel(5 * 3600 + 30 * 60))
    }

    @Test
    fun `fixed clock ids from desktop are parsed and validated`() {
        val fixed = TimeCalc.parseFixedClock("fixed:7200:Минск")
        assertEquals(7200, fixed?.offsetSeconds)
        assertEquals("Минск", fixed?.label)
        assertNull(TimeCalc.parseFixedClock("fixed:abc:X"))
        assertNull(TimeCalc.parseFixedClock("fixed:999999:X"))
        assertNull(TimeCalc.parseFixedClock("fixed:3600:"))
        assertNull(TimeCalc.parseFixedClock("Europe/Minsk"))
        assertTrue(TimeCalc.isValidClockId("Europe/Minsk"))
        assertTrue(TimeCalc.isValidClockId("UTC"))
        assertTrue(TimeCalc.isValidClockId("fixed:-18000:Нью-Йорк"))
        assertFalse(TimeCalc.isValidClockId(""))
        assertFalse(TimeCalc.isValidClockId("not a zone"))
        assertFalse(TimeCalc.isValidClockId("fixed:999999:X"))
    }
}
