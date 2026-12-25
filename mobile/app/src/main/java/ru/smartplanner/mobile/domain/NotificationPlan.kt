package ru.smartplanner.mobile.domain

import ru.smartplanner.mobile.data.Event
import java.time.LocalDate
import java.time.LocalDateTime

/**
 * Ближайший момент уведомления для события — чистая логика без Android
 * (JVM-тесты). Правила (N04 + выбор времени напоминания):
 *
 *  * планируем только ``notify == true``;
 *  * нет даты — не планируем;
 *  * момент события: дата+время, без ``time`` (all-day) — 00:00 даты;
 *  * напоминание срабатывает за ``notify_before_minutes`` минут до момента
 *    события (0 — в момент события, как на ПК);
 *  * прошедшие триггеры пропускаем (null);
 *  * повторяющееся — первое вхождение, чей триггер строго после ``now``
 *    ([Recurrence.nextOccurrenceDateTime]).
 */
object NotificationPlan {

    private const val MAX_ITERATIONS = 10_000

    fun nextTrigger(
        event: Event,
        now: LocalDateTime,
        paymentDueDate: String? = null,
    ): LocalDateTime? {
        if (!event.notify) return null
        val lead = event.notifyBeforeMinutes.coerceAtLeast(0).toLong()

        // Повторяющаяся оплата: только по ближайшему незакрытому сроку
        // (payment_due_date), а не по закрытому ранней оплатой вхождению.
        if (event.payment && event.isRecurring) {
            val due = parseIsoDate(paymentDueDate) ?: return null
            val atDue = momentOf(due, event.time)
            val trigger = atDue.minusMinutes(lead)
            if (trigger.isAfter(now)) return trigger
            // Срок просрочен, закрыт или окно напоминания уже прошло:
            // сам он не напоминает, но следующие периоды идут по расписанию.
            return nextRecurringTrigger(event, atDue.plusSeconds(1), now, lead)
        }

        val day = parseIsoDate(event.date) ?: return null
        if (event.isRecurring) {
            return nextRecurringTrigger(event, now, now, lead)
        }
        val at = momentOf(day, event.time)
        val trigger = at.minusMinutes(lead)
        return if (trigger.isAfter(now)) trigger else null
    }

    /** Первое вхождение повтора, триггер которого (вхождение − lead) > now. */
    private fun nextRecurringTrigger(
        event: Event,
        cursorStart: LocalDateTime,
        now: LocalDateTime,
        lead: Long,
    ): LocalDateTime? {
        var cursor = cursorStart
        repeat(MAX_ITERATIONS) {
            val occurrence = Recurrence.nextOccurrenceDateTime(event, cursor) ?: return null
            val trigger = occurrence.minusMinutes(lead)
            if (trigger.isAfter(now)) return trigger
            val next = if (occurrence.isAfter(cursor)) {
                occurrence.plusMinutes(1)
            } else {
                cursor.plusMinutes(1)
            }
            if (!next.isAfter(cursor)) return null
            cursor = next
        }
        return null
    }

    /**
     * Дата + ``HH:MM``; без времени или с нечисловым — полночь (all-day, N04);
     * числовые, но за границами — ограничение в 00:00–23:59
     * (как ``originDateTime`` в Recurrence).
     */
    fun momentOf(day: LocalDate, time: String?): LocalDateTime {
        if (time.isNullOrEmpty()) return day.atStartOfDay()
        val parts = time.split(":")
        val hour = parts.getOrNull(0)?.trim()?.toIntOrNull() ?: return day.atStartOfDay()
        val minute = parts.getOrNull(1)?.trim()?.toIntOrNull() ?: 0
        return day.atTime(hour.coerceIn(0, 23), minute.coerceIn(0, 59))
    }
}
