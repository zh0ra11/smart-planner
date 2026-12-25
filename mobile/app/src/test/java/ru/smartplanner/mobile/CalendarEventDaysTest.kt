package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.SmartPlannerRepository
import java.time.LocalDate

/**
 * eventDaysBetween — быстрый одномоментный расчёт точек календаря;
 * результат обязан совпадать с обходом eventsForDate по каждому дню.
 */
class CalendarEventDaysTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun repo(events: List<Event>): SmartPlannerRepository {
        val store = JsonStore(tmp.newFolder("cal-" + System.nanoTime()))
        val repo = SmartPlannerRepository(store)
        repo.load()
        for (event in events) repo.addEvent(event)
        return repo
    }

    @Test
    fun `event days match brute force for one and three month ranges`() {
        val events = listOf(
            Event(id = "yearly", title = "ДР", date = "1985-02-16", recurrence = "yearly"),
            Event(id = "monthly31", title = "Аренда", date = "2026-01-31", recurrence = "monthly"),
            Event(id = "monthly", title = "Подписка", date = "2026-12-26", recurrence = "monthly"),
            Event(id = "daily", title = "Спорт", date = "2026-12-01", recurrence = "daily"),
            Event(
                id = "biweekly", title = "Растения", date = "2026-12-08",
                recurrence = "biweekly",
            ),
            Event(id = "weekly", title = "Неделя", date = "2026-12-21", recurrence = "weekly"),
            Event(id = "once", title = "Разовое", date = "2026-12-28"),
            Event(id = "outside", title = "Далёкое", date = "2027-07-01"),
            Event(id = "nodate", title = "Без даты", date = null),
            Event(id = "bad", title = "Битое", date = "2026-02-30", recurrence = "daily"),
            Event(
                id = "calendar", title = "Календарный", date = "2026-12-10",
                recurrence = "every_calendar:2m",
            ),
            Event(
                id = "hours", title = "Часы", date = "2026-12-25", time = "00:00",
                recurrence = "every_hours:6",
            ),
        )
        val repo = repo(events)
        val ranges = listOf(
            LocalDate.of(2026, 12, 1)..LocalDate.of(2026, 12, 31),
            LocalDate.of(2026, 11, 25)..LocalDate.of(2027, 1, 31),
            LocalDate.of(2028, 2, 1)..LocalDate.of(2028, 2, 29),
        )
        for (range in ranges) {
            val fast = repo.eventDaysBetween(range.start, range.endInclusive)
            val slow = generateSequence(range.start) { day ->
                if (day < range.endInclusive) day.plusDays(1) else null
            }.filter { day -> repo.eventsForDate(day).isNotEmpty() }.toSet()
            assertEquals("range ${range.start}..${range.endInclusive}", slow, fast)
        }
    }

    @Test
    fun `empty and reversed ranges are empty`() {
        val repo = repo(listOf(Event(id = "e1", title = "Т", date = "2026-12-25")))
        assertEquals(emptySet<LocalDate>(), repo.eventDaysBetween(LocalDate.of(2026, 12, 1), LocalDate.of(2026, 11, 30)))
        val days = repo.eventDaysBetween(LocalDate.of(2026, 12, 25), LocalDate.of(2026, 12, 25))
        assertEquals(setOf(LocalDate.of(2026, 12, 25)), days)
    }

    @Test
    fun `habits and important sorted like desktop`() {
        val repo = repo(
            listOf(
                Event(id = "h2", title = "Яблоко", habit = true),
                Event(id = "h1", title = "бег", habit = true),
                Event(id = "i3", title = "Без даты", important = true),
                Event(id = "i2", title = "Позже", important = true, date = "2026-05-01", time = "12:00"),
                Event(id = "i1", title = "Раньше", important = true, date = "2026-05-01", time = "09:00"),
                Event(id = "i0", title = "ДР", important = true, date = "1985-02-16"),
            ),
        )
        assertEquals(listOf("h1", "h2"), repo.habits().map { it.id })
        assertEquals(listOf("i0", "i1", "i2", "i3"), repo.important().map { it.id })
    }
}
