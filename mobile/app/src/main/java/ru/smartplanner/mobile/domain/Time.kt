package ru.smartplanner.mobile.domain

import java.time.LocalDate
import java.time.LocalDateTime
import java.util.Locale

/**
 * Форматы дат/времени, совместимые с Python ``datetime.isoformat()``:
 * дата ``YYYY-MM-DD``, время ``HH:MM``, timestamp — локальное время без
 * зоны; микросекунды (ровно 6 цифр) пишутся только когда они ненулевые,
 * как в CPython.
 */
object Iso {

    /** ``datetime.now().isoformat()``. */
    fun now(): String = of(LocalDateTime.now())

    fun of(moment: LocalDateTime): String {
        val base = String.format(
            Locale.ROOT,
            "%04d-%02d-%02dT%02d:%02d:%02d",
            moment.year, moment.monthValue, moment.dayOfMonth,
            moment.hour, moment.minute, moment.second,
        )
        val micros = moment.nano / 1000
        return if (micros == 0) base
        else String.format(Locale.ROOT, "%s.%06d", base, micros)
    }

    fun nowIsoDate(): String = LocalDate.now().toString()
}

/** ISO-дата ``YYYY-MM-DD`` или null, если строка пустая/битая. */
fun parseIsoDate(value: String?): LocalDate? {
    if (value.isNullOrEmpty()) return null
    return runCatching { LocalDate.parse(value) }.getOrNull()
}

/** ISO-datetime (с микросекундами или без) или null. */
fun parseIsoDateTime(value: String?): LocalDateTime? {
    if (value.isNullOrEmpty()) return null
    return runCatching { LocalDateTime.parse(value) }.getOrNull()
}
