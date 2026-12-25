package ru.smartplanner.mobile.domain

import ru.smartplanner.mobile.data.Event
import java.time.LocalDate

/**
 * Даты раздела «Важное»: событие с флагом important — обычное событие,
 * но показывается по месяцу без учёта года. Для ежегодного события
 * (день рождения) отметка «Готово» ставится на вхождение в текущем году,
 * а не на исходный год даты.
 */
object ImportantDates {

    /** Месяц события по дате (1..12) или null, если даты нет/она битая. */
    fun month(event: Event): Int? = parseIsoDate(event.date)?.monthValue

    /**
     * Дата, на которую ставится/читается отметка «Готово» в «Важном».
     *
     * Для yearly — дата в текущем году (1998-12-24 → 2026-12-24);
     * 29.02 в невисокосный год не существует — остаётся исходная дата.
     * Для остальных повторений и разовых — дата события. Без даты — сегодня.
     */
    fun markDate(event: Event, today: LocalDate): LocalDate {
        val base = parseIsoDate(event.date) ?: return today
        if (!event.recurrence.equals("yearly", ignoreCase = true)) return base
        return runCatching { LocalDate.of(today.year, base.monthValue, base.dayOfMonth) }
            .getOrDefault(base)
    }
}
