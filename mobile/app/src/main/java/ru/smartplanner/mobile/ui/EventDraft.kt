package ru.smartplanner.mobile.ui

import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.data.Note
import ru.smartplanner.mobile.data.PlannerConfig
import ru.smartplanner.mobile.domain.normalizeCost
import ru.smartplanner.mobile.domain.parseIsoDate
import java.time.LocalDate
import java.util.Locale

/**
 * Черновик формы события — чистая логика (JVM, без Compose), покрывается
 * unit-тестами. ``applyTo`` правит известные поля существующего [Event]
 * на месте: неизвестные поля (``raw``) и ``created_at`` остаются как были,
 * ``updated_at`` освежает репозиторий через ``updateEvent``.
 */
data class EventDraft(
    var title: String = "",
    var date: String = "",
    var time: String = "",
    var description: String = "",
    var tagsText: String = "",
    /** Внутренняя строка повторения (``daily`` / ``every_calendar:1m``…); пусто — без повтора. */
    var recurrence: String = "",
    var payment: Boolean = false,
    var cost: String = "",
    var currency: String = PlannerConfig.DEFAULT_CURRENCY,
    var paymentHistory: Boolean = false,
    var habit: Boolean = false,
    var important: Boolean = false,
    var notify: Boolean = true,
    /** За сколько минут до события напомнить (0 — в момент события). */
    var notifyBeforeMinutes: Int = 10,
    /** Место из быстрого ввода (``@офис``); поля формы события его не правят. */
    var location: String = "",
    /** Длительность в минутах (0 — не задана); приходит из быстрого ввода. */
    var durationMinutes: Int = 0,
) {

    fun dateError(): Boolean =
        date.trim().isNotEmpty() && parseIsoDate(date.trim()) == null

    fun timeError(): Boolean =
        time.trim().isNotEmpty() && normalizeTime(time) == null

    fun titleError(): Boolean = title.isBlank()

    fun isValid(): Boolean = !dateError() && !timeError() && !titleError()

    fun applyTo(event: Event) {
        event.title = title.trim()
        // Дату пишем нормализованной (валидация уже прошла).
        val day = date.trim().takeIf { it.isNotEmpty() }?.let { parseIsoDate(it) }
        event.date = day?.toString()
        event.time = normalizeTime(time)
        event.description = description
        event.tags = Note.parseNoteTags(tagsText).toMutableList()
        event.recurrence = recurrence.trim().takeIf { it.isNotEmpty() }
        event.payment = payment
        event.cost = normalizeCost(cost)
        if (currency in PlannerConfig.CURRENCIES) {
            event.currency = currency
        }
        event.paymentHistory = paymentHistory
        event.habit = habit
        event.important = important
        event.notify = notify
        event.notifyBeforeMinutes = notifyBeforeMinutes.coerceAtLeast(0)
        event.location = location.trim()
        event.durationMinutes = durationMinutes.coerceAtLeast(0)
    }

    companion object {
        fun fromEvent(event: Event): EventDraft = EventDraft(
            title = event.title,
            date = event.date ?: "",
            time = event.time ?: "",
            description = event.description,
            tagsText = event.tags.joinToString(", "),
            recurrence = event.recurrence ?: "",
            payment = event.payment,
            cost = event.cost,
            currency = event.currency,
            paymentHistory = event.paymentHistory,
            habit = event.habit,
            important = event.important,
            notify = event.notify,
            notifyBeforeMinutes = event.notifyBeforeMinutes,
            location = event.location,
            durationMinutes = event.durationMinutes,
        )
    }
}

/** ``9:5`` → ``09:05``; пустое/некорректное → null. Порт формата ``HH:MM``. */
fun normalizeTime(text: String?): String? {
    val raw = (text ?: "").trim()
    if (raw.isEmpty()) return null
    val match = Regex("^(\\d{1,2}):(\\d{1,2})$").find(raw) ?: return null
    val hour = match.groupValues[1].toIntOrNull() ?: return null
    val minute = match.groupValues[2].toIntOrNull() ?: return null
    if (hour > 23 || minute > 59) return null
    return String.format(Locale.ROOT, "%02d:%02d", hour, minute)
}

/** Фильтр заметок по подстроке (тело + теги), регистронезависимо. */
fun filterNotesByQuery(notes: List<Note>, query: String): List<Note> {
    val needle = query.trim().lowercase(Locale.ROOT)
    if (needle.isEmpty()) return notes
    return notes.filter { note ->
        note.body.lowercase(Locale.ROOT).contains(needle) ||
            note.tags.any { it.lowercase(Locale.ROOT).contains(needle) }
    }
}

/** ``2026-01-05`` → ``05.01.2026``; битое/пустое → исходная строка/null. */
fun formatDay(iso: String?): String? {
    if (iso.isNullOrEmpty()) return null
    val day = parseIsoDate(iso) ?: return iso
    return String.format(
        Locale.ROOT, "%02d.%02d.%04d", day.dayOfMonth, day.monthValue, day.year,
    )
}

/** Сегодняшний день как ISO — общий источник для отметок экранов. */
fun todayIso(): String = LocalDate.now().toString()
