package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.domain.CustomInterval
import ru.smartplanner.mobile.domain.Recurrence
import ru.smartplanner.mobile.domain.addMonths
import ru.smartplanner.mobile.domain.datesBetween
import ru.smartplanner.mobile.domain.nextDatetime
import ru.smartplanner.mobile.domain.occurrence
import ru.smartplanner.mobile.domain.occurrenceOnDate
import ru.smartplanner.mobile.domain.parseCustomRecurrence
import ru.smartplanner.mobile.domain.parseIntervalText
import java.time.LocalDate
import java.time.LocalDateTime

/**
 * Повторения — сверено с поведением ``src/recurrence.py`` и
 * ``src/storage.py`` (события фиксированных дат, ``now`` передаётся явно).
 */
class RecurrenceTest {

    private fun event(date: String, recurrence: String?, time: String? = null): Event =
        Event(title = "t", date = date, recurrence = recurrence, time = time)

    private fun d(text: String): LocalDate = LocalDate.parse(text)

    private fun dt(text: String): LocalDateTime = LocalDateTime.parse(text)

    // ─── Базовые виды ────────────────────────────────────────────────────────

    @Test
    fun `daily next occurrence is start`() {
        assertEquals(d("2026-05-10"), Recurrence.nextOccurrence(event("2026-01-01", "daily"), d("2026-05-10")))
    }

    @Test
    fun `monthly day 31 skips short months`() {
        val e = event("2026-01-31", "monthly")
        assertEquals(d("2026-01-31"), Recurrence.nextOccurrence(e, d("2026-01-15")))
        assertEquals(d("2026-03-31"), Recurrence.nextOccurrence(e, d("2026-02-01")))
        assertFalse(Recurrence.matchesDate(e, d("2026-02-28")))
        assertTrue(Recurrence.matchesDate(e, d("2026-03-31")))
    }

    @Test
    fun `yearly february 29 waits for leap year`() {
        val e = event("2024-02-29", "yearly")
        assertEquals(d("2028-02-29"), Recurrence.nextOccurrence(e, d("2025-01-01")))
        assertTrue(Recurrence.matchesDate(e, d("2028-02-29")))
        assertFalse(Recurrence.matchesDate(e, d("2027-02-28")))
    }

    @Test
    fun `weekly and biweekly align to origin weekday`() {
        // 2026-01-02 — пятница.
        assertEquals(d("2026-01-09"), Recurrence.nextOccurrence(event("2026-01-02", "weekly"), d("2026-01-05")))
        // 2026-01-05 — понедельник; с шагом 14 следующее после 12.01 — 19.01.
        assertEquals(d("2026-01-19"), Recurrence.nextOccurrence(event("2026-01-05", "biweekly"), d("2026-01-12")))
    }

    @Test
    fun `day of month keeps fixed number`() {
        val e = event("2026-01-10", "day_of_month:25")
        assertEquals(d("2026-01-25"), Recurrence.nextOccurrence(e, d("2026-01-20")))
        assertEquals(d("2026-02-25"), Recurrence.nextOccurrence(e, d("2026-01-26")))
        assertTrue(Recurrence.matchesDate(e, d("2026-07-25")))
        assertFalse(Recurrence.matchesDate(e, d("2026-07-24")))
    }

    @Test
    fun `every days steps from origin`() {
        val e = event("2026-01-01", "every_days:10")
        assertEquals(d("2026-01-31"), Recurrence.nextOccurrence(e, d("2026-01-25")))
        assertTrue(Recurrence.matchesDate(e, d("2026-01-21"))) // 20 дней после начала
        assertFalse(Recurrence.matchesDate(e, d("2026-01-22")))
    }

    @Test
    fun `every hours crosses midnight`() {
        // 23:00 + 4ч → 03:00 следующего дня.
        val e = event("2026-01-01", "every_hours:4", time = "23:00")
        assertEquals(d("2026-01-02"), Recurrence.nextOccurrence(e, d("2026-01-02")))
        assertEquals(dt("2026-01-02T03:00"), Recurrence.nextOccurrenceDateTime(e, dt("2026-01-02T00:00")))
        assertTrue(Recurrence.isTimeRecurrence(e.recurrence))
    }

    // ─── parse_interval_text ────────────────────────────────────────────────

    @Test
    fun `interval text parses russian and latin units`() {
        assertEquals(CustomInterval(hours = 1, days = 3, months = 2, years = 1), parseIntervalText("1ч3д2м1г"))
        assertEquals(CustomInterval(hours = 1, days = 3, months = 2, years = 1), parseIntervalText("1h3d2m1y"))
        assertEquals(CustomInterval(days = 2), parseIntervalText("2 дня"))
        assertEquals(CustomInterval(months = 1), parseIntervalText("1 месяц"))
        assertEquals("every_calendar:1h3d2m1y", parseIntervalText("1ч3д2м1г")?.toRecurrence())
        assertNull(parseIntervalText(""))
        assertNull(parseIntervalText("2 недели"))
        assertNull(parseIntervalText("0d"))
        assertNull(parseIntervalText(null))
    }

    @Test
    fun `only internal format parses as custom recurrence`() {
        assertNotNull(parseCustomRecurrence("every_calendar:1m"))
        assertNull(parseCustomRecurrence("1m"))
        assertNull(parseCustomRecurrence("monthly"))
    }

    // ─── every_calendar ─────────────────────────────────────────────────────

    @Test
    fun `calendar month clamps to last day`() {
        val origin = dt("2026-01-31T10:00")
        val interval = parseCustomRecurrence("every_calendar:1m")!!

        // 31.01 + 1m → 28.02 (не 31, и не 27: это не 30 дней)
        assertEquals(dt("2026-02-28T10:00"), nextDatetime(origin, interval, dt("2026-02-15T00:00")))
        assertEquals(dt("2026-02-28T10:00"), occurrenceOnDate(origin, interval, d("2026-02-28"), dt("2026-06-01T00:00")))
        assertNull(occurrenceOnDate(origin, interval, d("2026-02-27"), dt("2026-06-01T00:00")))
        // От исходной даты каждый месяц: 31.03 (не перенос назад), 30.04.
        assertEquals(d("2026-03-31"), occurrence(origin, interval, 2).toLocalDate())
        assertEquals(d("2026-04-30"), occurrence(origin, interval, 3).toLocalDate())
        assertEquals(
            listOf(d("2026-01-31"), d("2026-02-28"), d("2026-03-31"), d("2026-04-30")),
            datesBetween(origin, interval, d("2026-01-01"), d("2026-04-30")),
        )
    }

    @Test
    fun `negative months clamp like add_months`() {
        assertEquals(dt("2026-02-28T12:00"), addMonths(dt("2026-03-31T12:00"), -1))
    }

    @Test
    fun `calendar hours shift time across days`() {
        // Старт 01.01 20:00, шаг 22ч: 02.01 18:00, 03.01 16:00 — время «уплывает».
        val origin = dt("2026-01-01T20:00")
        val interval = parseCustomRecurrence("every_calendar:22h")!!
        assertEquals(dt("2026-01-02T18:00"), occurrenceOnDate(origin, interval, d("2026-01-02"), dt("2026-06-01T00:00")))
        assertEquals(dt("2026-01-03T16:00"), occurrenceOnDate(origin, interval, d("2026-01-03"), dt("2026-06-01T00:00")))
        assertEquals(dt("2026-02-10T06:00"), nextDatetime(origin, interval, dt("2026-02-10T00:00")))
        assertTrue(interval.hasTimeShift)
    }

    @Test
    fun `mixed interval months days hours from python vector`() {
        // Python: occurrence(2026-01-31T09:30, 1h3d2m1y, 1) = 2027-04-03 10:30
        val origin = dt("2026-01-31T09:30")
        val interval = parseCustomRecurrence("every_calendar:1h3d2m1y")!!
        assertEquals(dt("2027-04-03T10:30"), occurrence(origin, interval, 1))
        assertEquals(dt("2028-06-06T11:30"), occurrence(origin, interval, 2))
    }

    @Test
    fun `event occurrences between uses calendar intervals`() {
        val e = event("2026-01-31", "every_calendar:1m")
        assertEquals(
            listOf(d("2026-02-28"), d("2026-03-31"), d("2026-04-30")),
            Recurrence.occurrencesBetween(e, d("2026-02-01"), d("2026-04-30")),
        )
        val hourly = event("2026-01-01", "every_hours:6")
        assertEquals(
            listOf(d("2026-01-01"), d("2026-01-02")),
            Recurrence.occurrencesBetween(hourly, d("2026-01-01"), d("2026-01-02")),
        )
    }
}
