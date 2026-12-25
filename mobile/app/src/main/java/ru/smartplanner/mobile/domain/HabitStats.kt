package ru.smartplanner.mobile.domain

import ru.smartplanner.mobile.data.Event
import java.time.LocalDate
import java.time.temporal.ChronoUnit

/** Чистая статистика привычек — порт методов ``EventStorage`` (habit_*). */
object HabitStats {

    /** Текущая серия: сегодня (или вчера, если сегодня ещё не отмечено). */
    fun streak(habitLog: List<String>, today: LocalDate): Int {
        val done = habitLog.toHashSet()
        var cursor = if (today.toString() in done) today else today.minusDays(1)
        var count = 0
        while (cursor.toString() in done) {
            count += 1
            cursor = cursor.minusDays(1)
        }
        return count
    }

    /** Последние 7 дней, сегодня — последним (справа). */
    fun week(habitLog: List<String>, today: LocalDate): List<Pair<LocalDate, Boolean>> {
        val done = habitLog.toHashSet()
        return (6 downTo 0).map { offset ->
            val day = today.minusDays(offset.toLong())
            day to (day.toString() in done)
        }
    }

    /** Всего отметок за всё время — уникальные непустые даты. */
    fun markCount(habitLog: List<String>): Int =
        habitLog.filter { it.isNotBlank() }.toSet().size

    /** Дата начала привычки: дата события, иначе дата создания, иначе первая отметка. */
    fun started(event: Event): LocalDate? {
        parseIsoDate(event.date)?.let { return it }
        event.createdAt?.trim()?.takeIf { it.isNotEmpty() }?.let { raw ->
            parseIsoDateTime(raw)?.toLocalDate()?.let { return it }
            parseIsoDate(raw.take(10))?.let { return it }
        }
        return event.habitLog.mapNotNull { parseIsoDate(it) }.minOrNull()
    }

    /** Сколько дней привычка существует, включая сегодняшний. */
    fun totalDays(event: Event, today: LocalDate): Int {
        val start = started(event) ?: return 1
        return maxOf(1, ChronoUnit.DAYS.between(start, today).toInt() + 1)
    }

    fun doneOn(habitLog: List<String>, day: LocalDate): Boolean =
        habitLog.contains(day.toString())
}
