package ru.smartplanner.mobile.domain

import ru.smartplanner.mobile.data.Event
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

/**
 * Вхождения повторяющегося события — порт статики ``EventStorage`` из
 * ``src/storage.py`` (next_occurrence, _matches_recurrence,
 * _occurrences_between, _hourly_occurrence_on) поверх ``CustomInterval``.
 *
 * Поддерживаемые значения ``recurrence``: ``daily``, ``weekly``,
 * ``biweekly``, ``monthly``, ``yearly``, ``day_of_month:N``,
 * ``every_days:N``, ``every_hours:N``, ``every_calendar:...``.
 */
object Recurrence {

    /** ``_event_origin_dt``: первый момент события; null без даты/с битой датой. */
    fun originDateTime(event: Event): LocalDateTime? {
        val day = parseIsoDate(event.date) ?: return null
        val time = event.time
        if (time.isNullOrEmpty()) return day.atStartOfDay()
        val parts = time.split(':')
        val hour = parts.getOrNull(0)?.toIntOrNull() ?: return day.atStartOfDay()
        val minute = parts.getOrNull(1)?.toIntOrNull() ?: 0
        return runCatching { day.atTime(hour.coerceIn(0, 23), minute.coerceIn(0, 59)) }
            .getOrNull()
    }

    /** Положительный шаг из ``prefix:N``; 0 — формат не тот. */
    private fun recurrenceStep(recurrence: String?, prefix: String): Int {
        if (recurrence.isNullOrEmpty() || !recurrence.startsWith("$prefix:")) return 0
        val value = recurrence.substringAfter(':').trim().toIntOrNull() ?: return 0
        return if (value > 0) value else 0
    }

    /**
     * Ближайшее вхождение события начиная с [fromDate] (включительно) —
     * порт ``EventStorage.next_occurrence``.
     */
    fun nextOccurrence(event: Event, fromDate: LocalDate = LocalDate.now()): LocalDate? {
        val origin = parseIsoDate(event.date) ?: return null
        var start = fromDate
        if (start.isBefore(origin)) return origin

        val rec = event.recurrence ?: return origin

        if (rec == "yearly") return nextYearly(origin, start)
        if (rec == "daily") return start

        if (rec == "weekly") {
            val delta = Math.floorMod(origin.dayOfWeek.value - start.dayOfWeek.value, 7)
            return start.plusDays(delta.toLong())
        }

        if (rec == "biweekly") {
            val diff = ChronoUnit.DAYS.between(origin, start)
            val rem = Math.floorMod(diff, 14L)
            return start.plusDays(if (rem == 0L) 0L else 14L - rem)
        }

        if (rec.startsWith("every_days:")) {
            val step = recurrenceStep(rec, "every_days")
            if (step <= 0) return null
            val diff = ChronoUnit.DAYS.between(origin, start)
            val rem = Math.floorMod(diff, step.toLong())
            return start.plusDays(if (rem == 0L) 0L else step.toLong() - rem)
        }

        if (rec.startsWith("every_hours:")) {
            val next = nextOccurrenceDateTime(event, start.atStartOfDay())
            return next?.toLocalDate()
        }

        parseCustomRecurrence(rec)?.let { interval ->
            val originDt = originDateTime(event) ?: return null
            val next = nextDatetime(originDt, interval, start.atStartOfDay())
            return next?.toLocalDate()
        }

        var dayNum: Int? = null
        if (rec == "monthly") {
            dayNum = origin.dayOfMonth
        } else if (rec.startsWith("day_of_month:")) {
            dayNum = rec.substringAfter(':').toIntOrNull() ?: return null
        }

        if (dayNum != null) {
            var year = start.year
            var month = start.monthValue
            repeat(24) {
                val last = LocalDate.of(year, month, 1).lengthOfMonth()
                if (dayNum <= last) {
                    val candidate = LocalDate.of(year, month, dayNum)
                    if (!candidate.isBefore(start)) return candidate
                }
                month += 1
                if (month > 12) {
                    month = 1
                    year += 1
                }
            }
            return null
        }
        return null
    }

    /** Порт ``_next_yearly_occurrence``: запас 9 лет для 29 февраля. */
    private fun nextYearly(origin: LocalDate, from: LocalDate): LocalDate? {
        for (attempt in 0..8) {
            val year = from.year + attempt
            val candidate = runCatching {
                LocalDate.of(year, origin.monthValue, origin.dayOfMonth)
            }.getOrNull() ?: continue
            if (!candidate.isBefore(from)) return candidate
        }
        return null
    }

    /**
     * Ближайшее вхождение как datetime — порт
     * ``EventStorage.next_occurrence_datetime``.
     */
    fun nextOccurrenceDateTime(event: Event, from: LocalDateTime): LocalDateTime? {
        val origin = originDateTime(event) ?: return null
        val rec = event.recurrence
        if (rec.isNullOrEmpty()) return origin

        if (rec.startsWith("every_hours:")) {
            val step = recurrenceStep(rec, "every_hours")
            if (step <= 0) return null
            if (!from.isAfter(origin)) return origin
            val stepSeconds = step * 3600L
            val elapsed = ChronoUnit.SECONDS.between(origin, from)
            var jumps = Math.floorDiv(elapsed, stepSeconds)
            var value = origin.plusSeconds(jumps * stepSeconds)
            if (value.isBefore(from)) {
                jumps += 1
                value = origin.plusSeconds(jumps * stepSeconds)
            }
            return value
        }

        parseCustomRecurrence(rec)?.let { interval ->
            return nextDatetime(origin, interval, from)
        }

        val occurrenceDate = nextOccurrence(event, from.toLocalDate()) ?: return null
        var candidate = LocalDateTime.of(occurrenceDate, origin.toLocalTime())
        if (candidate.isBefore(from)) {
            val advanced = nextOccurrence(event, occurrenceDate.plusDays(1)) ?: return null
            candidate = LocalDateTime.of(advanced, origin.toLocalTime())
        }
        return candidate
    }

    /** Порт ``_hourly_occurrence_on``: вхождение часового повтора в дату. */
    private fun hourlyOccurrenceOn(event: Event, target: LocalDate): LocalDateTime? {
        val origin = originDateTime(event) ?: return null
        val step = recurrenceStep(event.recurrence, "every_hours")
        if (step <= 0) return null
        val dayStart = target.atStartOfDay()
        if (!dayStart.plusDays(1).isAfter(origin)) return null

        val stepSeconds = step * 3600L
        val anchor = if (dayStart.isAfter(origin)) dayStart else origin
        val elapsed = maxOf(0L, ChronoUnit.SECONDS.between(origin, anchor))
        var jumps = Math.floorDiv(elapsed + stepSeconds - 1, stepSeconds)
        var value = origin.plusSeconds(jumps * stepSeconds)
        if (value.toLocalDate() != target) return null

        val now = LocalDateTime.now()
        if (target == now.toLocalDate() && value.isBefore(now)) {
            val nowElapsed = ChronoUnit.SECONDS.between(origin, now)
            jumps = Math.floorDiv(nowElapsed + stepSeconds - 1, stepSeconds)
            val later = origin.plusSeconds(jumps * stepSeconds)
            if (later.toLocalDate() == target) value = later
        }
        return value
    }

    /** Порт ``is_time_recurrence``. */
    fun isTimeRecurrence(recurrence: String?): Boolean {
        if (recurrence.isNullOrEmpty()) return false
        if (recurrence.startsWith("every_hours:")) return true
        val interval = parseCustomRecurrence(recurrence)
        return interval != null && interval.hasTimeShift
    }

    /**
     * Вхождение события с временем в дату (для ``every_hours`` и
     * ``every_calendar`` с часами); null — не временное повторение.
     */
    fun occurrenceDateTimeOn(event: Event, target: LocalDate): LocalDateTime? {
        val rec = event.recurrence ?: return null
        if (rec.startsWith("every_hours:")) return hourlyOccurrenceOn(event, target)
        val interval = parseCustomRecurrence(rec) ?: return null
        if (!interval.hasTimeShift) return null
        val origin = originDateTime(event) ?: return null
        return occurrenceOnDate(origin, interval, target)
    }

    /** Порт ``EventStorage._matches_recurrence``. */
    fun matchesDate(event: Event, target: LocalDate): Boolean {
        val origin = parseIsoDate(event.date) ?: return false
        if (target.isBefore(origin)) return false

        val rec = event.recurrence ?: return false
        if (rec == "daily") return true
        if (rec == "weekly") return ChronoUnit.DAYS.between(origin, target) % 7 == 0L
        if (rec == "biweekly") return ChronoUnit.DAYS.between(origin, target) % 14 == 0L
        if (rec.startsWith("every_days:")) {
            val step = recurrenceStep(rec, "every_days")
            return step > 0 && ChronoUnit.DAYS.between(origin, target) % step == 0L
        }
        if (rec.startsWith("every_hours:")) return hourlyOccurrenceOn(event, target) != null
        parseCustomRecurrence(rec)?.let { interval ->
            val originDt = originDateTime(event) ?: return false
            return occurrenceOnDate(originDt, interval, target) != null
        }
        if (rec == "monthly") return target.dayOfMonth == origin.dayOfMonth
        if (rec == "yearly") return target.month == origin.month && target.dayOfMonth == origin.dayOfMonth
        if (rec.startsWith("day_of_month:")) {
            val dayNum = rec.substringAfter(':').toIntOrNull() ?: return false
            return target.dayOfMonth == dayNum
        }
        return false
    }

    /** Порт ``EventStorage._occurrences_between``: даты повторов в [start, end]. */
    fun occurrencesBetween(event: Event, start: LocalDate, end: LocalDate): List<LocalDate> {
        val out = ArrayList<LocalDate>()
        val origin = parseIsoDate(event.date) ?: return out
        val rec = event.recurrence ?: return out
        if (end.isBefore(origin)) return out

        val first = if (start.isAfter(origin)) start else origin

        if (rec == "daily") {
            var day = first
            while (!day.isAfter(end)) {
                out.add(day)
                day = day.plusDays(1)
            }
            return out
        }

        if (rec.startsWith("every_days:")) {
            val step = recurrenceStep(rec, "every_days")
            if (step <= 0) return out
            val rem = Math.floorMod(ChronoUnit.DAYS.between(origin, first), step.toLong())
            var day = if (rem == 0L) first else first.plusDays(step.toLong() - rem)
            while (!day.isAfter(end)) {
                out.add(day)
                day = day.plusDays(step.toLong())
            }
            return out
        }

        if (rec.startsWith("every_hours:")) {
            val originDt = originDateTime(event) ?: return out
            val step = recurrenceStep(rec, "every_hours")
            if (step <= 0) return out
            val stepSeconds = step * 3600L
            val startDt =
                if (first.atStartOfDay().isAfter(originDt)) first.atStartOfDay() else originDt
            val elapsed = maxOf(0L, ChronoUnit.SECONDS.between(originDt, startDt))
            var jumps = Math.floorDiv(elapsed + stepSeconds - 1, stepSeconds)
            var value = originDt.plusSeconds(jumps * stepSeconds)
            var lastDate: LocalDate? = null
            while (!value.toLocalDate().isAfter(end)) {
                val day = value.toLocalDate()
                if (!day.isBefore(start) && day != lastDate) {
                    out.add(day)
                    lastDate = day
                }
                value = value.plusSeconds(stepSeconds)
            }
            return out
        }

        parseCustomRecurrence(rec)?.let { interval ->
            val originDt = originDateTime(event) ?: return out
            return datesBetween(originDt, interval, start, end)
        }

        if (rec == "weekly" || rec == "biweekly") {
            val step = if (rec == "weekly") 7L else 14L
            val rem = Math.floorMod(ChronoUnit.DAYS.between(origin, first), step)
            var day = if (rem == 0L) first else first.plusDays(step - rem)
            while (!day.isAfter(end)) {
                out.add(day)
                day = day.plusDays(step)
            }
            return out
        }

        var dayNum: Int? = null
        if (rec == "monthly") {
            dayNum = origin.dayOfMonth
        } else if (rec.startsWith("day_of_month:")) {
            dayNum = rec.substringAfter(':').toIntOrNull() ?: return out
        }
        if (dayNum != null) {
            var year = first.year
            var month = first.monthValue
            while (year < end.year || (year == end.year && month <= end.monthValue)) {
                val last = LocalDate.of(year, month, 1).lengthOfMonth()
                if (dayNum <= last) {
                    val candidate = LocalDate.of(year, month, dayNum)
                    if (!candidate.isBefore(first) && !candidate.isAfter(end)) out.add(candidate)
                }
                month += 1
                if (month > 12) {
                    month = 1
                    year += 1
                }
            }
            return out
        }

        if (rec == "yearly") {
            for (year in first.year..end.year) {
                val candidate = runCatching {
                    LocalDate.of(year, origin.monthValue, origin.dayOfMonth)
                }.getOrNull() ?: continue
                if (!candidate.isBefore(first) && !candidate.isAfter(end)) out.add(candidate)
            }
        }
        return out
    }
}
