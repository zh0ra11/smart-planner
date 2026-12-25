package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.domain.HabitStats
import java.time.LocalDate

class HabitStatsTest {

    private val today = LocalDate.of(2026, 12, 25)

    @Test
    fun `streak counts consecutive days ending today or yesterday`() {
        val log = listOf("2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25")
        assertEquals(4, HabitStats.streak(log, today))
        // Сегодня ещё не отмечено — серия считается до вчера.
        assertEquals(3, HabitStats.streak(log.dropLast(1), today))
        // Пропуск обнуляет серию.
        assertEquals(0, HabitStats.streak(listOf("2026-12-20"), today))
        assertEquals(1, HabitStats.streak(listOf("2026-12-24", "2026-12-21"), today))
    }

    @Test
    fun `week is seven days ending today`() {
        val log = listOf("2026-12-19", "2026-12-21", "2026-12-25", "2026-12-30")
        val week = HabitStats.week(log, today)
        assertEquals(7, week.size)
        assertEquals(LocalDate.of(2026, 12, 19), week.first().first)
        assertEquals(today, week.last().first)
        assertTrue(week.first().second)
        assertFalse(week[1].second)
        assertTrue(week[2].second)
        assertTrue(week.last().second)
        assertFalse(week.any { it.first == LocalDate.of(2026, 12, 30) })
    }

    @Test
    fun `mark count unique non empty dates`() {
        assertEquals(2, HabitStats.markCount(listOf("2026-12-25", "2026-12-25", "", "2026-12-24")))
        assertEquals(0, HabitStats.markCount(emptyList()))
    }

    @Test
    fun `started uses event date then created at then first mark`() {
        val withDate = Event(date = "2026-12-01", createdAt = "2026-11-01T10:00:00")
        assertEquals(LocalDate.of(2026, 12, 1), HabitStats.started(withDate))
        val withCreated = Event(createdAt = "2026-11-02T10:00:00")
        assertEquals(LocalDate.of(2026, 11, 2), HabitStats.started(withCreated))
        val withMark = Event(habitLog = mutableListOf("2026-11-05", "2026-11-03"))
        assertEquals(LocalDate.of(2026, 11, 3), HabitStats.started(withMark))
        assertNull(HabitStats.started(Event()))
    }

    @Test
    fun `total days includes today and never below one`() {
        val startToday = Event(date = today.toString())
        assertEquals(1, HabitStats.totalDays(startToday, today))
        val sinceDec20 = Event(date = "2026-12-20")
        assertEquals(6, HabitStats.totalDays(sinceDec20, today))
        assertEquals(1, HabitStats.totalDays(Event(), today))
        // Будущая дата не даёт отрицательного/нулевого значения.
        assertEquals(1, HabitStats.totalDays(Event(date = "2027-01-01"), today))
    }

    @Test
    fun `doneOn checks iso date in habit log`() {
        val log = mutableListOf("2026-12-25")
        assertTrue(HabitStats.doneOn(log, today))
        assertFalse(HabitStats.doneOn(log, today.minusDays(1)))
    }
}
