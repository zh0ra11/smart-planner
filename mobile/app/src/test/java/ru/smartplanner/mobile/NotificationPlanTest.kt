package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.domain.NotificationPlan
import java.time.LocalDateTime

/**
 * Чистый расчёт ближайшего триггера напоминания (N04): разовые, all-day,
 * повторы, прошедшие, notify=false, битые поля.
 */
class NotificationPlanTest {

    private val now: LocalDateTime = LocalDateTime.of(2026, 12, 25, 14, 30) // пятница

    private fun event(
        date: String?,
        time: String? = null,
        recurrence: String? = null,
        notify: Boolean = true,
        payment: Boolean = false,
        notifyBeforeMinutes: Int = 0,
    ): Event = Event(id = "e1", title = "Т", date = date, time = time,
        recurrence = recurrence, notify = notify, payment = payment,
        notifyBeforeMinutes = notifyBeforeMinutes)

    @Test
    fun `all-day future fires at midnight`() {
        // 2026-12-25 — пятница, значит 2027-01-05 — вторник; время не важно.
        val trigger = NotificationPlan.nextTrigger(event(date = "2027-01-05"), now)
        assertEquals(LocalDateTime.of(2027, 1, 5, 0, 0), trigger)
    }

    @Test
    fun `timed future fires at date plus time`() {
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-12-31", time = "18:30"), now,
        )
        assertEquals(LocalDateTime.of(2026, 12, 31, 18, 30), trigger)
    }

    @Test
    fun `unparsable time falls back to midnight`() {
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-12-31", time = "аб:вг"), now,
        )
        assertEquals(LocalDateTime.of(2026, 12, 31, 0, 0), trigger)
    }

    @Test
    fun `notify false never schedules`() {
        assertNull(
            NotificationPlan.nextTrigger(
                event(date = "2026-12-31", time = "18:30", notify = false), now,
            ),
        )
    }

    @Test
    fun `missing or broken date never schedules`() {
        assertNull(NotificationPlan.nextTrigger(event(date = null), now))
        assertNull(NotificationPlan.nextTrigger(event(date = "31.12.2026"), now))
    }

    @Test
    fun `past one-off triggers are skipped`() {
        assertNull(NotificationPlan.nextTrigger(event(date = "2026-12-01", time = "09:00"), now))
        // Сегодня, но время уже прошло — тоже не планируем.
        assertNull(NotificationPlan.nextTrigger(event(date = "2026-12-25", time = "09:00"), now))
        // All-day на сегодня — полночь уже прошла.
        assertNull(NotificationPlan.nextTrigger(event(date = "2026-12-25"), now))
    }

    @Test
    fun `daily after origin time moves to tomorrow`() {
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-06-01", time = "09:00", recurrence = "daily"), now,
        )
        assertEquals(LocalDateTime.of(2026, 12, 26, 9, 0), trigger)
    }

    @Test
    fun `daily before origin time fires today`() {
        val morning = LocalDateTime.of(2026, 12, 25, 8, 0)
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-06-01", time = "09:00", recurrence = "daily"), morning,
        )
        assertEquals(LocalDateTime.of(2026, 12, 25, 9, 0), trigger)
    }

    @Test
    fun `all-day daily fires tomorrow midnight`() {
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-06-01", recurrence = "daily"), now,
        )
        assertEquals(LocalDateTime.of(2026, 12, 26, 0, 0), trigger)
    }

    @Test
    fun `weekly jumps to next monday`() {
        // 2026-12-21 — понедельник; сейчас четверг 24.12, 12:00.
        val thursday = LocalDateTime.of(2026, 12, 24, 12, 0)
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-12-21", time = "10:00", recurrence = "weekly"), thursday,
        )
        assertEquals(LocalDateTime.of(2026, 12, 28, 10, 0), trigger)
    }

    @Test
    fun `monthly jumps to next january 15`() {
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-03-15", time = "12:00", recurrence = "monthly"), now,
        )
        assertEquals(LocalDateTime.of(2027, 1, 15, 12, 0), trigger)
    }

    @Test
    fun `day_of_month all-day fires january 7`() {
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-01-07", recurrence = "day_of_month:7"), now,
        )
        assertEquals(LocalDateTime.of(2027, 1, 7, 0, 0), trigger)
    }

    @Test
    fun `every_days ten fires december 31`() {
        // Отсчёт от 01.12: вхождения 1, 11, 21, 31 декабря.
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-12-01", time = "08:00", recurrence = "every_days:10"), now,
        )
        assertEquals(LocalDateTime.of(2026, 12, 31, 8, 0), trigger)
    }

    @Test
    fun `every_hours six fires today at 18 after 14 30`() {
        // Вхождения 00:00, 06:00, 12:00, 18:00; now = 14:30 → ближайшее 18:00.
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-12-25", time = "00:00", recurrence = "every_hours:6"), now,
        )
        assertEquals(LocalDateTime.of(2026, 12, 25, 18, 0), trigger)
    }

    @Test
    fun `unsupported recurrence yields no trigger`() {
        assertNull(
            NotificationPlan.nextTrigger(
                event(date = "2026-12-01", recurrence = "day_of_month:abc"), now,
            ),
        )
    }

    @Test
    fun `moment clamps out-of-range hours and minutes`() {
        // Числовое, но за границами — ограничиваем (как originDateTime в Recurrence).
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-12-31", time = "25:99"), now,
        )
        assertEquals(LocalDateTime.of(2026, 12, 31, 23, 59), trigger)
    }

    @Test
    fun `payment recurring uses open due date not closed occurrence`() {
        // 26.12 закрыто ранней оплатой, payment_due_date = 26.01.2027.
        val pay = event(
            date = "2026-12-26", recurrence = "monthly", payment = true,
        )
        val trigger = NotificationPlan.nextTrigger(
            pay, now, paymentDueDate = "2027-01-26",
        )
        assertEquals(LocalDateTime.of(2027, 1, 26, 0, 0), trigger)
        // Время события сохраняется.
        val timed = event(
            date = "2026-12-26", time = "10:30", recurrence = "monthly", payment = true,
        )
        assertEquals(
            LocalDateTime.of(2027, 1, 26, 10, 30),
            NotificationPlan.nextTrigger(timed, now, paymentDueDate = "2027-01-26"),
        )
    }

    @Test
    fun `payment recurring without due date does not schedule`() {
        val pay = event(date = "2026-12-26", recurrence = "monthly", payment = true)
        assertNull(NotificationPlan.nextTrigger(pay, now, paymentDueDate = null))
        assertNull(NotificationPlan.nextTrigger(pay, now, paymentDueDate = "битая"))
    }

    @Test
    fun `overdue payment still schedules next period`() {
        val pay = event(date = "2026-12-26", recurrence = "monthly", payment = true)
        val jan27 = LocalDateTime.of(2027, 1, 27, 12, 0)
        // 26.01 не оплачен — просрочка, но 26.02 напоминает по расписанию.
        assertEquals(
            LocalDateTime.of(2027, 2, 26, 0, 0),
            NotificationPlan.nextTrigger(pay, jan27, paymentDueDate = "2027-01-26"),
        )
    }

    @Test
    fun `payment due date does not affect regular recurring events`() {
        val regular = event(date = "2026-03-15", time = "12:00", recurrence = "monthly")
        val trigger = NotificationPlan.nextTrigger(
            regular, now, paymentDueDate = "2027-01-26",
        )
        assertEquals(LocalDateTime.of(2027, 1, 15, 12, 0), trigger)
    }

    @Test
    fun `lead time fires before event moment`() {
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2026-12-31", time = "18:30", notifyBeforeMinutes = 10), now,
        )
        assertEquals(LocalDateTime.of(2026, 12, 31, 18, 20), trigger)
    }

    @Test
    fun `lead time one day shifts all-day trigger to previous evening`() {
        val trigger = NotificationPlan.nextTrigger(
            event(date = "2027-01-05", notifyBeforeMinutes = 1440), now,
        )
        assertEquals(LocalDateTime.of(2027, 1, 4, 0, 0), trigger)
    }

    @Test
    fun `lead time skipped when trigger already passed`() {
        // Событие через 5 минут, напомнить за 10 — момент триггера в прошлом.
        assertNull(
            NotificationPlan.nextTrigger(
                event(date = "2026-12-25", time = "14:35", notifyBeforeMinutes = 10),
                now,
            ),
        )
    }

    @Test
    fun `recurring with lead moves to next occurrence when window passed`() {
        // Ежедневно в 09:00, напоминать за 10 минут; сейчас 08:55 — сегодняшнее
        // окно уже прошло, планируем завтрашние 08:50.
        val near = LocalDateTime.of(2026, 12, 25, 8, 55)
        assertEquals(
            LocalDateTime.of(2026, 12, 26, 8, 50),
            NotificationPlan.nextTrigger(
                event(
                    date = "2026-06-01", time = "09:00", recurrence = "daily",
                    notifyBeforeMinutes = 10,
                ),
                near,
            ),
        )
        // Сейчас 08:00 — сегодняшние 08:50 ещё впереди.
        val early = LocalDateTime.of(2026, 12, 25, 8, 0)
        assertEquals(
            LocalDateTime.of(2026, 12, 25, 8, 50),
            NotificationPlan.nextTrigger(
                event(
                    date = "2026-06-01", time = "09:00", recurrence = "daily",
                    notifyBeforeMinutes = 10,
                ),
                early,
            ),
        )
    }

    @Test
    fun `payment recurring with lead subtracts lead from open due date`() {
        val pay = event(
            date = "2026-12-26", time = "10:30", recurrence = "monthly",
            payment = true, notifyBeforeMinutes = 10,
        )
        assertEquals(
            LocalDateTime.of(2027, 1, 26, 10, 20),
            NotificationPlan.nextTrigger(pay, now, paymentDueDate = "2027-01-26"),
        )
        // Просроченный срок: следующее вхождение тоже с учётом lead.
        assertEquals(
            LocalDateTime.of(2027, 2, 26, 10, 20),
            NotificationPlan.nextTrigger(
                pay, LocalDateTime.of(2027, 1, 27, 12, 0),
                paymentDueDate = "2027-01-26",
            ),
        )
    }

    @Test
    fun `negative notify lead treated as zero`() {
        assertEquals(
            LocalDateTime.of(2026, 12, 31, 18, 30),
            NotificationPlan.nextTrigger(
                event(date = "2026-12-31", time = "18:30", notifyBeforeMinutes = -15),
                now,
            ),
        )
    }
}
