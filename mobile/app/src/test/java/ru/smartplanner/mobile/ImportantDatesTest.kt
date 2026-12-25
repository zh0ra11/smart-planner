package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.domain.ImportantDates
import java.time.LocalDate

class ImportantDatesTest {

    private val today = LocalDate.of(2026, 12, 25)

    @Test
    fun `yearly birthday is marked in the current year`() {
        val birthday = Event(
            title = "День рождения",
            date = "1998-12-24",
            recurrence = "yearly",
            important = true,
            habitLog = mutableListOf("2026-12-24"),
        )
        val mark = ImportantDates.markDate(birthday, today)
        assertEquals(LocalDate.of(2026, 12, 24), mark)
        assertTrue(birthday.doneOn(mark.toString()))
        // Отметки в году рождения нет — раньше «Важное» смотрело именно туда.
        assertFalse(birthday.doneOn("1998-12-24"))
        assertEquals(12, ImportantDates.month(birthday))
    }

    @Test
    fun `yearly feb 29 falls back to base date in non leap year`() {
        val leap = Event(date = "2000-02-29", recurrence = "yearly")
        assertEquals(
            LocalDate.of(2028, 2, 29),
            ImportantDates.markDate(leap, LocalDate.of(2028, 2, 1)),
        )
        assertEquals(
            LocalDate.of(2000, 2, 29),
            ImportantDates.markDate(leap, LocalDate.of(2026, 2, 1)),
        )
    }

    @Test
    fun `non yearly and undated events keep their rules`() {
        val biweekly = Event(date = "2026-12-08", recurrence = "biweekly")
        assertEquals(LocalDate.of(2026, 12, 8), ImportantDates.markDate(biweekly, today))
        val plain = Event(date = "2026-12-08")
        assertEquals(LocalDate.of(2026, 12, 8), ImportantDates.markDate(plain, today))
        assertEquals(today, ImportantDates.markDate(Event(), today))
        assertEquals(today, ImportantDates.markDate(Event(date = "2026-13-40"), today))
        assertNull(ImportantDates.month(Event()))
        assertNull(ImportantDates.month(Event(date = "not-a-date")))
    }
}
