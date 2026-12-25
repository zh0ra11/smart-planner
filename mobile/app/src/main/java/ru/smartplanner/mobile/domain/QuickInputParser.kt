package ru.smartplanner.mobile.domain

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.YearMonth
import java.util.Locale

/**
 * Результат быстрого ввода фразы (порт ``ParseResult`` без ``extra_tokens``).
 *
 * ``title`` — оставшийся текст после вырезания распознанных фрагментов;
 * если от фразы ничего не осталось, пустая строка (desktop подставляет
 * исходный текст, мобильный UI — локализованное «Событие»/«Event»).
 */
data class Parsed(
    val title: String,
    val date: String? = null,
    val time: String? = null,
    val recurrence: String? = null,
    val durationMinutes: Int? = null,
    val tags: List<String> = emptyList(),
    val location: String? = null,
) {
    /** Распознано ли хоть что-то, кроме заголовка. */
    val recognized: Boolean
        get() = date != null || time != null || recurrence != null ||
            durationMinutes != null || tags.isNotEmpty() || location != null
}

/**
 * Парсер свободных фраз RU/EN в поля события — порт ``src/parser.py``
 * (``parse_input`` и вспомогательных функций). Чистый Kotlin/JVM
 * (java.time, Regex), детерминированный по [today]/[now]; регистр не важен,
 * «ё» нормализуется в «е».
 *
 * Отличия от desktop (сознательные):
 *  - заголовок без fallback к исходному тексту (пустая строка, UI подставит);
 *  - русские срезы единиц («через 2 недел», «каждые 2 недел», «через 10 час»,
 *    «каждую недел») доедают окончание целиком (``\\w*``) — desktop оставляет
 *    хвосты («курсы и», «вечер яца», «тренировка и»);
 *  - «в N ночи» разбирается явно (12 ночи → 00:00) — desktop даёт 12:00;
 *  - поддержаны «через N лет» / «через год» — в desktop их нет;
 *  - вместо глобального ``date.today()``/``datetime.now()`` — параметры.
 */
object QuickInputParser {

    // ─── Словари ─────────────────────────────────────────────────────────────

    private val MONTHS_RU = mapOf(
        "января" to 1, "февраля" to 2, "марта" to 3, "апреля" to 4,
        "мая" to 5, "июня" to 6, "июля" to 7, "августа" to 8,
        "сентября" to 9, "октября" to 10, "ноября" to 11, "декабря" to 12,
    )

    private val MONTHS_EN = mapOf(
        "january" to 1, "jan" to 1, "february" to 2, "feb" to 2, "march" to 3,
        "mar" to 3, "april" to 4, "apr" to 4, "may" to 5, "june" to 6,
        "jun" to 6, "july" to 7, "jul" to 7, "august" to 8, "aug" to 8,
        "september" to 9, "sep" to 9, "sept" to 9, "october" to 10, "oct" to 10,
        "november" to 11, "nov" to 11, "december" to 12, "dec" to 12,
    )

    private val WEEKDAYS = mapOf(
        "понедельник" to 0, "вторник" to 1, "среду" to 2, "среда" to 2,
        "четверг" to 3, "пятницу" to 4, "пятница" to 4,
        "субботу" to 5, "суббота" to 5, "воскресенье" to 6,
    )

    private val WEEKDAYS_PLURAL = mapOf(
        "понедельникам" to 0, "вторникам" to 1, "средам" to 2,
        "четвергам" to 3, "пятницам" to 4, "субботам" to 5, "воскресеньям" to 6,
    )

    private val WEEKDAYS_EN = mapOf(
        "monday" to 0, "mon" to 0, "tuesday" to 1, "tue" to 1, "tues" to 1,
        "wednesday" to 2, "wed" to 2, "thursday" to 3, "thu" to 3, "thur" to 3,
        "thurs" to 3, "friday" to 4, "fri" to 4, "saturday" to 5, "sat" to 5,
        "sunday" to 6, "sun" to 6,
    )

    private val DAY_PART_TIME_RU = mapOf(
        "утром" to "09:00", "днём" to "13:00", "днем" to "13:00",
        "вечером" to "18:00", "ночью" to "23:00",
    )

    private val DAY_PART_TIME_EN = mapOf(
        "morning" to "09:00", "afternoon" to "13:00",
        "evening" to "18:00", "night" to "23:00",
    )

    private val EDGE_PREPOSITIONS = setOf(
        "в", "во", "на", "к", "ко", "с", "со", "до", "после",
        "через", "у", "по", "около", "примерно",
        "by", "on", "at", "for", "in", "from",
    )

    // ─── Паттерны (аналоги re.IGNORECASE | re.UNICODE) ───────────────────────

    // Встроенные флаги Java: i — регистр, u — Unicode case, U — Unicode
    // character class (корректные \b и \w для кириллицы).
    private fun pattern(raw: String): Regex = Regex("(?iuU)$raw")

    private val monthsRuRe = MONTHS_RU.keys.joinToString("|")
    private val monthsEnRe = MONTHS_EN.keys.sortedByDescending { it.length }.joinToString("|")
    private val weekdaysEnRe = WEEKDAYS_EN.keys.sortedByDescending { it.length }.joinToString("|")

    // Дата
    private val TODAY = pattern("\\bсегодня\\b")
    private val TOMORROW = pattern("\\bзавтра\\b")
    private val DAY_AFTER = pattern("\\bпослезавтра\\b")
    private val IN_N_DAYS = pattern("через\\s+(\\d+)\\s+д(?:ень|ня|ней|н[её]й)")
    private val IN_N_WEEKS = pattern("через\\s+(\\d+)\\s+недел\\w*")
    private val IN_N_MONTHS = pattern("через\\s+(\\d+)\\s+мес\\w*")
    private val IN_N_YEARS = pattern("через\\s+(\\d+)\\s+год\\w*")
    private val IN_WEEK = pattern("\\bчерез\\s+неделю\\b")
    private val IN_MONTH = pattern("\\bчерез\\s+месяц\\b")
    private val IN_YEAR = pattern("\\bчерез\\s+год\\b")

    // Относительное время
    private val IN_HALF_HOUR = pattern("\\bчерез\\s+полчаса\\b")
    private val IN_HOUR = pattern("\\bчерез\\s+(?:час|часок)\\b")
    private val IN_N_MINUTES = pattern("\\bчерез\\s+(\\d+)\\s+минут\\w*")
    private val IN_N_HOURS = pattern("\\bчерез\\s+(\\d+)\\s+час\\w*")

    // Конкретная дата
    private val DATE_EXPLICIT = pattern(
        "(\\d{1,2})(?:\\s*[-–]?\\s*(?:го|ого|ое|е))?\\s+($monthsRuRe)(?:\\s+(\\d{4}))?",
    )
    private val DATE_ISO = pattern("\\b(\\d{4}-\\d{2}-\\d{2})\\b")
    private val DATE_SHORT = pattern("\\b(\\d{1,2})\\.(\\d{1,2})(?:\\.(\\d{4}))?\\b")

    // Дни недели
    private val WEEKDAY = pattern(
        "\\b(?:в|во|на)\\s+" +
            "(?:(?:эт(?:у|от|о)|следующ(?:ую|ий|ее)|ближайш(?:ую|ий|ее))\\s+)?" +
            "(понедельник|вторник|среду|среда|четверг|пятницу|пятница|" +
            "субботу|суббота|воскресенье)\\b",
    )
    private val EVERY_WEEKDAY = pattern(
        "\\b(?:кажд(?:ый|ую|ое)\\s+(?:второй\\s+)?|по\\s+)" +
            "(понедельник|вторник|среду|среда|четверг|пятницу|пятница|" +
            "субботу|суббота|воскресенье|понедельникам|вторникам|средам|" +
            "четвергам|пятницам|субботам|воскресеньям)\\b",
    )

    // Повторение
    private val DAY_OF_MONTH = pattern("(\\d{1,2})\\s*(?:числа|-го)")
    private val EVERY_N_WEEKS = pattern("(?:каждые|раз\\s+в)\\s+2\\s+недел\\w*")
    private val WEEKLY = pattern("(?:каждую\\s+недел\\w*|еженедельно|раз\\s+в\\s+неделю)")
    private val DAILY = pattern("(?:каждый\\s+день|ежедневно|раз\\s+в\\s+день)")
    private val MONTHLY = pattern("(?:каждый\\s+месяц|ежемесячно|раз\\s+в\\s+месяц)")
    private val YEARLY = pattern("(?:каждый\\s+год|ежегодно|раз\\s+в\\s+год)")
    private val EVERY_N_DAYS_RU = pattern("(?:каждые|каждый|раз\\s+в)\\s+(\\d+)\\s+(?:день|дня|дней)\\b")
    private val EVERY_N_HOURS_RU = pattern("(?:каждые|каждый|раз\\s+в)\\s+(\\d+)\\s+(?:час|часа|часов)\\b")

    // Теги и место
    private val TAG = pattern("#([\\w][\\w-]*)")
    private val PLACE = pattern("@([\\w][\\w-]*)")

    // Диапазоны времени
    private val RANGE_DASH = pattern("\\b(\\d{1,2}):(\\d{2})\\s*[-–—]\\s*(\\d{1,2}):(\\d{2})\\b")
    private val RANGE_WORDS = pattern(
        "\\b(?:с|со)\\s+(\\d{1,2})(?::(\\d{2}))?\\s*(?:до|—|–|-)\\s*(\\d{1,2})(?::(\\d{2}))?\\b",
    )

    // Длительность
    private val DURATION_HALF = pattern("\\b(?:на|в\\s+течение)\\s+полчаса\\b")
    private val DURATION_ONE_HALF = pattern("\\b(?:на|в\\s+течение)\\s+полтора\\s+часа\\b")
    private val DURATION_HOUR = pattern("\\b(?:на|в\\s+течение)\\s+(?:час|часок)\\b")
    private val DURATION = pattern(
        "\\b(?:на|в\\s+течение)\\s+(\\d+(?:[.,]\\d+)?)\\s*" +
            "(минут(?:а|ы|у)?|мин|час(?:а|ов)?|ч)\\b",
    )

    // Время
    private val TIME_HM = pattern(
        "\\b(?:в|во|к|на|at|around|by)?\\s*(\\d{1,2}):(\\d{2})\\b" +
            "(?:\\s*(am|pm|утра|дня|вечера|ночи))?",
    )
    private val TIME_HOURS = pattern(
        "\\b(?:в|во|к|на)\\s+(\\d{1,2})\\s*(?:час(?:а|ов)?|ч)\\b(?:\\s*(утра|дня|вечера|ночи))?",
    )
    private val TIME_AM = pattern("\\b(?:в|во|к|на)\\s+(\\d{1,2})\\s+утра\\b")
    private val TIME_PM = pattern("\\b(?:в|во|к|на)\\s+(\\d{1,2})\\s+(?:вечера|дня)\\b")
    // Desktop не имеет отдельного «в N ночи» («в 12 ночи» даёт 12:00) — здесь
    // night-форма нормализуется явно: 12 ночи → 00:00.
    private val TIME_NIGHT = pattern("\\b(?:в|во|к|на)\\s+(\\d{1,2})\\s+ночи\\b")
    private val TIME_BARE = pattern(
        "\\b(?:в|во|к|на)\\s+(\\d{1,2})(?![\\d:.])(?!\\s*(?:недел|дн|мес|час|минут|год|нед))",
    )
    private val NOON = pattern("\\b(?:в|во|к|на)\\s+(?:полдень|обед)\\b")
    private val MIDNIGHT = pattern("\\b(?:в|во|к|на)\\s+полночь\\b")
    private val DAY_PART = pattern("\\b(утром|днём|днем|вечером|ночью)\\b")

    // ─── English ─────────────────────────────────────────────────────────────

    private val DATE_EN_DM = pattern(
        "\\b(\\d{1,2})(?:st|nd|rd|th)?\\s+($monthsEnRe)(?:,?\\s+(\\d{4}))?\\b",
    )
    private val DATE_EN_MD = pattern(
        "\\b($monthsEnRe)\\s+(\\d{1,2})(?:st|nd|rd|th)?(?:,?\\s+(\\d{4}))?\\b",
    )
    private val TODAY_EN = pattern("\\btoday\\b")
    private val TOMORROW_EN = pattern("\\btomorrow\\b")
    private val DAY_AFTER_EN = pattern("\\b(?:the\\s+)?day\\s+after\\s+tomorrow\\b")
    private val IN_N_DAYS_EN = pattern("\\bin\\s+(\\d+)\\s+days?\\b")
    private val IN_N_WEEKS_EN = pattern("\\bin\\s+(\\d+)\\s+weeks?\\b")
    private val IN_N_MONTHS_EN = pattern("\\bin\\s+(\\d+)\\s+months?\\b")
    private val IN_WEEK_EN = pattern("\\b(?:in\\s+(?:a|one)\\s+week|next\\s+week)\\b")
    private val IN_MONTH_EN = pattern("\\b(?:in\\s+(?:a|one)\\s+month|next\\s+month)\\b")
    private val IN_HALF_HOUR_EN = pattern("\\bin\\s+half\\s+an\\s+hour\\b")
    private val IN_HOUR_EN = pattern("\\bin\\s+(?:an|one|a)\\s+hour\\b")
    private val IN_N_MINUTES_EN = pattern("\\bin\\s+(\\d+)\\s*(?:minutes?|mins?)\\b")
    private val IN_N_HOURS_EN = pattern("\\bin\\s+(\\d+)\\s*(?:hours?|hrs?)\\b")

    private val WEEKDAY_EN = pattern("\\b(?:(on|this|next)\\s+)?($weekdaysEnRe)\\b")
    private val EVERY_WEEKDAY_EN = pattern("\\bevery\\s+(?:(second|other)\\s+)?($weekdaysEnRe)\\b")
    private val EVERY_N_WEEKS_EN = pattern("\\bevery\\s+(?:2|two|other)\\s+weeks?\\b")
    private val WEEKLY_EN = pattern("\\b(?:every\\s+week|weekly)\\b")
    private val DAILY_EN = pattern("\\b(?:every\\s+day|daily)\\b")
    private val MONTHLY_EN = pattern("\\b(?:every\\s+month|monthly)\\b")
    private val YEARLY_EN = pattern("\\b(?:every\\s+year|yearly|annually)\\b")
    private val EVERY_N_DAYS_EN = pattern("\\bevery\\s+(\\d+)\\s+days?\\b")
    private val EVERY_N_HOURS_EN = pattern("\\bevery\\s+(\\d+)\\s+hours?\\b")
    private val EVERY_MONTH_DAY_EN = pattern(
        "\\bevery\\s+month\\s+(?:on\\s+)?(?:the\\s+)?(\\d{1,2})(?:st|nd|rd|th)?\\b",
    )
    private val DAY_OF_MONTH_EN = pattern(
        "\\b(?:on\\s+)?(?:the\\s+)?(\\d{1,2})(?:st|nd|rd|th)\\s+of\\s+(?:every|each)\\s+month\\b",
    )
    private val EVERY_MONTH_DAY2_EN = pattern(
        "\\b(?:the\\s+)?(\\d{1,2})(?:st|nd|rd|th)\\s+of\\s+(?:every|each)\\s+month\\b",
    )
    private val RANGE_WORDS_EN = pattern(
        "\\bfrom\\s+(\\d{1,2})(?::(\\d{2}))?\\s+(?:to|until|till)\\s+(\\d{1,2})(?::(\\d{2}))?\\b",
    )
    private val DURATION_HALF_EN = pattern("\\bfor\\s+half\\s+an\\s+hour\\b")
    private val DURATION_ONE_HALF_EN = pattern("\\bfor\\s+(?:an|one)\\s+hour\\s+and\\s+a\\s+half\\b")
    private val DURATION_HOUR_EN = pattern("\\bfor\\s+(?:an|one)\\s+hour\\b")
    private val DURATION_EN = pattern(
        "\\bfor\\s+(\\d+(?:[.,]\\d+)?)\\s*(minutes?|mins?|hours?|hrs?|days?)\\b",
    )
    private val TIME_HM_AMPM_EN = pattern("\\b(?:at\\s+|around\\s+|by\\s+)?(\\d{1,2}):(\\d{2})\\s*(am|pm)\\b")
    private val TIME_AMPM_EN = pattern("\\b(?:at\\s+|around\\s+|by\\s+)?(\\d{1,2})\\s*(am|pm)\\b")
    private val TIME_AT_EN = pattern(
        "\\b(?:at|around|by)\\s+(\\d{1,2})(?::(\\d{2}))?(?:\\s*(am|pm))?(?![\\d:.])" +
            "(?!\\s*(?:st|nd|rd|th|%))",
    )
    private val NOON_EN = pattern("\\bat\\s+(?:noon|midday)\\b")
    private val MIDNIGHT_EN = pattern("\\bat\\s+midnight\\b")
    private val DAY_PART_EN = pattern(
        "\\b(?:in\\s+the|this|tomorrow|today)\\s+(morning|afternoon|evening)\\b|\\bat\\s+night\\b",
    )
    private val DAY_PART_EN_BARE = pattern("\\b(morning|afternoon|evening)\\b|\\bat\\s+night\\b")

    // ─── Разбор (порт parse_input) ───────────────────────────────────────────

    fun parse(
        text: String,
        today: LocalDate = LocalDate.now(),
        now: LocalDateTime = LocalDateTime.now(),
    ): Parsed {
        var working = text.trim().replace('ё', 'е').replace('Ё', 'е')
        var date: String? = null
        var time: String? = null
        var recurrence: String? = null
        var duration: Int? = null
        var location: String? = null
        val tags = mutableListOf<String>()

        // ── Теги и место ──
        for (m in TAG.findAll(working)) {
            val tag = m.groupValues[1]
            if (tag !in tags) tags.add(tag)
        }
        working = TAG.replace(working, "")
        PLACE.find(working)?.let { location = it.groupValues[1] }
        working = PLACE.replace(working, "")

        // ── Диапазон «с 14 до 15» / «14:00–15:15» ──
        val rangeMatch = RANGE_DASH.find(working) ?: RANGE_WORDS.find(working)
            ?: RANGE_WORDS_EN.find(working)
        if (rangeMatch != null) {
            val g = rangeMatch.groupValues
            val parsed = parseRange(
                g[1].toInt(), g[2].toIntOrNull() ?: 0, g[3].toInt(), g[4].toIntOrNull() ?: 0,
            )
            if (parsed != null) {
                time = parsed.first
                duration = parsed.second
                working = working.cut(rangeMatch)
            }
        }

        // ── Длительность ──
        if (duration == null && DURATION_HALF.containsMatchIn(working)) {
            duration = 30
            working = DURATION_HALF.replaceFirst(working, "")
        }
        if (duration == null && DURATION_ONE_HALF.containsMatchIn(working)) {
            duration = 90
            working = DURATION_ONE_HALF.replaceFirst(working, "")
        }
        if (duration == null && DURATION_HOUR.containsMatchIn(working)) {
            duration = 60
            working = DURATION_HOUR.replaceFirst(working, "")
        }
        if (duration == null) {
            val m = DURATION.find(working)
            if (m != null) {
                val minutes = durationMinutes(m.groupValues[1], m.groupValues[2])
                if (minutes != null) {
                    duration = minutes
                    working = working.cut(m)
                }
            }
        }
        if (duration == null && DURATION_HALF_EN.containsMatchIn(working)) {
            duration = 30
            working = DURATION_HALF_EN.replaceFirst(working, "")
        }
        if (duration == null && DURATION_ONE_HALF_EN.containsMatchIn(working)) {
            duration = 90
            working = DURATION_ONE_HALF_EN.replaceFirst(working, "")
        }
        if (duration == null && DURATION_HOUR_EN.containsMatchIn(working)) {
            duration = 60
            working = DURATION_HOUR_EN.replaceFirst(working, "")
        }
        if (duration == null) {
            val m = DURATION_EN.find(working)
            if (m != null) {
                val minutes = durationMinutes(m.groupValues[1], m.groupValues[2])
                if (minutes != null) {
                    duration = minutes
                    working = working.cut(m)
                }
            }
        }

        // ── Время ──
        // Полные и относительные даты — раньше времени, иначе «к 15 января»
        // съедается как 15:00, а «tomorrow morning» теряет «завтра».
        working = extractDatesEarly(working, today) { date = it }

        // English am/pm с часами и «at HH:MM» — первыми.
        if (time == null) {
            val m = TIME_HM_AMPM_EN.find(working)
            if (m != null) {
                val normalized = normalizeTime(
                    m.groupValues[1].toInt(), m.groupValues[2].toInt(), m.groupValues[3].nullIfBlank(),
                )
                if (normalized != null) {
                    time = normalized
                    working = working.cut(m)
                }
            }
        }
        // Сначала точное «14:30» — оно не конфликтует с датами.
        if (time == null) {
            val m = TIME_HM.find(working)
            if (m != null) {
                val normalized = normalizeTime(
                    m.groupValues[1].toInt(), m.groupValues[2].toInt(), m.groupValues[3].nullIfBlank(),
                )
                if (normalized != null) {
                    time = normalized
                    working = working.cut(m)
                }
            }
        }
        if (time == null) {
            val m = TIME_AMPM_EN.find(working)
            if (m != null) {
                val normalized = normalizeTime(
                    m.groupValues[1].toInt(), 0, m.groupValues[2].nullIfBlank(),
                )
                if (normalized != null) {
                    time = normalized
                    working = working.cut(m)
                }
            }
        }
        if (time == null) {
            val m = TIME_AT_EN.find(working)
            if (m != null) {
                val normalized = normalizeTime(
                    m.groupValues[1].toInt(),
                    m.groupValues[2].nullIfBlank()?.toInt() ?: 0,
                    m.groupValues[3].nullIfBlank(),
                )
                if (normalized != null) {
                    time = normalized
                    working = working.cut(m)
                }
            }
        }
        if (time == null && NOON_EN.containsMatchIn(working)) {
            time = "12:00"
            working = NOON_EN.replaceFirst(working, "")
        }
        if (time == null && MIDNIGHT_EN.containsMatchIn(working)) {
            time = "00:00"
            working = MIDNIGHT_EN.replaceFirst(working, "")
        }
        if (time == null) {
            val m = DAY_PART_EN.find(working)
            if (m != null) {
                val part = (m.groupValues[1].nullIfBlank() ?: "night").lowercase(Locale.ROOT)
                time = DAY_PART_TIME_EN[part]
                working = working.cut(m)
            }
        }
        if (time == null) {
            val m = DAY_PART_EN_BARE.find(working)
            if (m != null) {
                val part = (m.groupValues[1].nullIfBlank() ?: "night").lowercase(Locale.ROOT)
                time = DAY_PART_TIME_EN[part]
                working = working.cut(m)
            }
        }
        if (time == null) {
            val m = TIME_HOURS.find(working)
            if (m != null) {
                val normalized = normalizeTime(
                    m.groupValues[1].toInt(), 0, m.groupValues[2].nullIfBlank(),
                )
                if (normalized != null) {
                    time = normalized
                    working = working.cut(m)
                }
            }
        }
        if (time == null) {
            val m = TIME_AM.find(working)
            if (m != null) {
                val normalized = normalizeTime(m.groupValues[1].toInt(), 0, "утра")
                if (normalized != null) {
                    time = normalized
                    working = working.cut(m)
                }
            }
        }
        if (time == null) {
            val m = TIME_PM.find(working)
            if (m != null) {
                val normalized = normalizeTime(m.groupValues[1].toInt(), 0, "дня")
                if (normalized != null) {
                    time = normalized
                    working = working.cut(m)
                }
            }
        }
        if (time == null) {
            val m = TIME_NIGHT.find(working)
            if (m != null) {
                val normalized = normalizeTime(m.groupValues[1].toInt(), 0, "ночи")
                if (normalized != null) {
                    time = normalized
                    working = working.cut(m)
                }
            }
        }
        if (time == null && NOON.containsMatchIn(working)) {
            time = "12:00"
            working = NOON.replaceFirst(working, "")
        }
        if (time == null && MIDNIGHT.containsMatchIn(working)) {
            time = "00:00"
            working = MIDNIGHT.replaceFirst(working, "")
        }
        if (time == null) {
            val m = DAY_PART.find(working)
            if (m != null) {
                time = DAY_PART_TIME_RU[m.groupValues[1].lowercase(Locale.ROOT)]
                working = working.cut(m)
            }
        }
        if (time == null) {
            val m = TIME_BARE.find(working)
            if (m != null) {
                val normalized = normalizeTime(m.groupValues[1].toInt(), 0, null)
                if (normalized != null) {
                    time = normalized
                    working = working.cut(m)
                }
            }
        }

        // ── Относительное время («через час», «через 30 минут») ──
        // Ставит и дату, и время по «сейчас» (порт _apply_relative_clock).
        var relativeClockDone = false
        fun applyClock(minutes: Long) {
            // runCatching: вне разумных пределов (desktop упал бы) — no-op.
            val dt = runCatching { now.plusMinutes(minutes) }.getOrNull() ?: return
            date = dt.toLocalDate().toString()
            time = String.format(Locale.ROOT, "%02d:%02d", dt.hour, dt.minute)
        }
        if (IN_HALF_HOUR.containsMatchIn(working)) {
            applyClock(30)
            working = IN_HALF_HOUR.replace(working, "")
            relativeClockDone = true
        } else {
            val m = IN_N_MINUTES.find(working)
            val mins = m?.groupValues?.get(1)?.toLongOrNull()
            if (m != null && mins != null) {
                applyClock(mins)
                working = working.cut(m)
                relativeClockDone = true
            } else {
                val mHour = IN_HOUR.find(working)
                if (mHour != null) {
                    applyClock(60)
                    working = working.cut(mHour)
                    relativeClockDone = true
                } else {
                    val mN = IN_N_HOURS.find(working)
                    val hours = mN?.groupValues?.get(1)?.toLongOrNull()
                    if (mN != null && hours != null) {
                        applyClock(hours * 60)
                        working = working.cut(mN)
                        relativeClockDone = true
                    }
                }
            }
        }
        if (!relativeClockDone) {
            if (IN_HALF_HOUR_EN.containsMatchIn(working)) {
                applyClock(30)
                working = IN_HALF_HOUR_EN.replace(working, "")
                relativeClockDone = true
            } else {
                val m = IN_N_MINUTES_EN.find(working)
                val mins = m?.groupValues?.get(1)?.toLongOrNull()
                if (m != null && mins != null) {
                    applyClock(mins)
                    working = working.cut(m)
                    relativeClockDone = true
                } else {
                    val mHour = IN_HOUR_EN.find(working)
                    if (mHour != null) {
                        applyClock(60)
                        working = working.cut(mHour)
                        relativeClockDone = true
                    } else {
                        val mN = IN_N_HOURS_EN.find(working)
                        val hours = mN?.groupValues?.get(1)?.toLongOrNull()
                        if (mN != null && hours != null) {
                            applyClock(hours * 60)
                            working = working.cut(mN)
                            relativeClockDone = true
                        }
                    }
                }
            }
        }

        // ── Повторение ──
        var weekdayRecurrence: Int? = null
        // Формы «25-го числа каждого месяца» — раньше общего monthly.
        if (recurrence == null) {
            val m = EVERY_MONTH_DAY_EN.find(working) ?: DAY_OF_MONTH_EN.find(working)
                ?: EVERY_MONTH_DAY2_EN.find(working)
            if (m != null) {
                val dayN = m.groupValues[1].toInt()
                if (dayN in 1..31) {
                    recurrence = "day_of_month:$dayN"
                    nearestDayOfMonth(dayN, today)?.let { date = it.toString() }
                    working = working.cut(m)
                }
            }
        }

        if (recurrence == null && EVERY_N_WEEKS.containsMatchIn(working)) {
            recurrence = "biweekly"
            working = EVERY_N_WEEKS.replace(working, "")
        } else if (recurrence == null && EVERY_N_WEEKS_EN.containsMatchIn(working)) {
            recurrence = "biweekly"
            working = EVERY_N_WEEKS_EN.replace(working, "")
        } else {
            val m = EVERY_WEEKDAY.find(working)
            if (m != null) {
                val token = m.groupValues[1].lowercase(Locale.ROOT)
                val wd = WEEKDAYS_PLURAL[token] ?: WEEKDAYS[token]
                if (wd != null) {
                    weekdayRecurrence = wd
                    recurrence = if (m.value.lowercase(Locale.ROOT).contains("второй")) {
                        "biweekly"
                    } else {
                        "weekly"
                    }
                    working = working.cut(m)
                }
            }
            if (recurrence == null) {
                val mEn = EVERY_WEEKDAY_EN.find(working)
                if (mEn != null) {
                    val wd = WEEKDAYS_EN[mEn.groupValues[2].lowercase(Locale.ROOT)]
                    if (wd != null) {
                        weekdayRecurrence = wd
                        recurrence = when (mEn.groupValues[1].lowercase(Locale.ROOT)) {
                            "second", "other" -> "biweekly"
                            else -> "weekly"
                        }
                        working = working.cut(mEn)
                    }
                }
            }
            if (recurrence == null && WEEKLY.containsMatchIn(working)) {
                recurrence = "weekly"
                working = WEEKLY.replace(working, "")
            } else if (recurrence == null && DAILY.containsMatchIn(working)) {
                recurrence = "daily"
                working = DAILY.replace(working, "")
            } else if (recurrence == null && MONTHLY.containsMatchIn(working)) {
                recurrence = "monthly"
                working = MONTHLY.replace(working, "")
            } else if (recurrence == null && YEARLY.containsMatchIn(working)) {
                recurrence = "yearly"
                working = YEARLY.replace(working, "")
            }
        }

        if (recurrence == null) {
            val m = EVERY_N_DAYS_RU.find(working)
            if (m != null) {
                m.groupValues[1].toIntOrNull()?.let {
                    recurrence = "every_days:${maxOf(1, it)}"
                    working = working.cut(m)
                }
            }
        }
        if (recurrence == null) {
            val m = EVERY_N_HOURS_RU.find(working)
            if (m != null) {
                m.groupValues[1].toIntOrNull()?.let {
                    recurrence = "every_hours:${maxOf(1, it)}"
                    working = working.cut(m)
                }
            }
        }
        if (recurrence == null) {
            val m = EVERY_N_DAYS_EN.find(working)
            if (m != null) {
                m.groupValues[1].toIntOrNull()?.let {
                    recurrence = "every_days:${maxOf(1, it)}"
                    working = working.cut(m)
                }
            }
        }
        if (recurrence == null) {
            val m = EVERY_N_HOURS_EN.find(working)
            if (m != null) {
                m.groupValues[1].toIntOrNull()?.let {
                    recurrence = "every_hours:${maxOf(1, it)}"
                    working = working.cut(m)
                }
            }
        }
        if (recurrence == null && WEEKLY_EN.containsMatchIn(working)) {
            recurrence = "weekly"
            working = WEEKLY_EN.replace(working, "")
        } else if (recurrence == null && DAILY_EN.containsMatchIn(working)) {
            recurrence = "daily"
            working = DAILY_EN.replace(working, "")
        } else if (recurrence == null && MONTHLY_EN.containsMatchIn(working)) {
            recurrence = "monthly"
            working = MONTHLY_EN.replace(working, "")
        } else if (recurrence == null && YEARLY_EN.containsMatchIn(working)) {
            recurrence = "yearly"
            working = YEARLY_EN.replace(working, "")
        }

        // ── Дата по числу месяца (русская форма) ──
        if (recurrence == null) {
            val m = DAY_OF_MONTH.find(working)
            if (m != null) {
                val dayN = m.groupValues[1].toInt()
                if (dayN in 1..31) {
                    recurrence = "day_of_month:$dayN"
                    nearestDayOfMonth(dayN, today)?.let { date = it.toString() }
                    working = working.cut(m)
                }
            }
        }

        // ── День недели (разовое событие) ──
        if (date == null && !relativeClockDone) {
            val m = WEEKDAY.find(working)
            if (m != null) {
                val wd = WEEKDAYS[m.groupValues[1].lowercase(Locale.ROOT)]
                if (wd != null) {
                    val forceNext = m.value.lowercase(Locale.ROOT).contains("следующ")
                    date = nextWeekday(today, wd, forceNext).toString()
                    working = working.cut(m)
                }
            }
        }
        if (date == null && !relativeClockDone) {
            val m = WEEKDAY_EN.find(working)
            if (m != null) {
                val prefix = m.groupValues[1].lowercase(Locale.ROOT)
                val wd = WEEKDAYS_EN[m.groupValues[2].lowercase(Locale.ROOT)]
                // «every Monday» уже разобрано в повторениях — не съедать снова.
                if (wd != null && !EVERY_WEEKDAY.containsMatchIn(working)) {
                    date = nextWeekday(today, wd, prefix == "next").toString()
                    working = working.cut(m)
                }
            }
        }

        // ── Дата для повторения по дню недели ──
        if ((recurrence == "weekly" || recurrence == "biweekly") && weekdayRecurrence != null) {
            date = nextWeekday(today, weekdayRecurrence!!, false).toString()
        }

        // ── Относительные даты (страховка для форм вне раннего блока) ──
        if (date == null && !relativeClockDone) {
            if (TODAY.containsMatchIn(working)) {
                date = today.toString()
                working = TODAY.replace(working, "")
            } else if (TOMORROW.containsMatchIn(working)) {
                date = plusDays(today, 1).toString()
                working = TOMORROW.replace(working, "")
            } else if (DAY_AFTER.containsMatchIn(working)) {
                date = plusDays(today, 2).toString()
                working = DAY_AFTER.replace(working, "")
            }
        }
        if (date == null && !relativeClockDone) {
            val m = IN_N_DAYS.find(working)
            if (m != null) {
                addDaysSafe(today, m.groupValues[1].toLongOrNull())?.let {
                    date = it
                    working = working.cut(m)
                }
            }
        }
        if (date == null && !relativeClockDone) {
            val m = IN_N_WEEKS.find(working)
            if (m != null) {
                addWeeksSafe(today, m.groupValues[1].toLongOrNull())?.let {
                    date = it
                    working = working.cut(m)
                }
            }
        }
        if (date == null && !relativeClockDone && IN_WEEK.containsMatchIn(working)) {
            date = plusDays(today, 7).toString()
            working = IN_WEEK.replace(working, "")
        }
        if (date == null && !relativeClockDone) {
            val m = IN_N_MONTHS.find(working)
            if (m != null) {
                addMonthsSafe(today, m.groupValues[1].toLongOrNull())?.let {
                    date = it
                    working = working.cut(m)
                }
            }
        }
        if (date == null && !relativeClockDone && IN_MONTH.containsMatchIn(working)) {
            addMonthsSafe(today, 1)?.let {
                date = it
                working = IN_MONTH.replace(working, "")
            }
        }
        if (date == null && !relativeClockDone) {
            if (TODAY_EN.containsMatchIn(working)) {
                date = today.toString()
                working = TODAY_EN.replace(working, "")
            } else if (DAY_AFTER_EN.containsMatchIn(working)) {
                date = plusDays(today, 2).toString()
                val m = DAY_AFTER_EN.find(working)
                if (m != null) working = working.cut(m)
            } else if (TOMORROW_EN.containsMatchIn(working)) {
                date = plusDays(today, 1).toString()
                working = TOMORROW_EN.replace(working, "")
            }
        }
        if (date == null && !relativeClockDone) {
            val m = IN_N_DAYS_EN.find(working)
            if (m != null) {
                addDaysSafe(today, m.groupValues[1].toLongOrNull())?.let {
                    date = it
                    working = working.cut(m)
                }
            }
        }
        if (date == null && !relativeClockDone) {
            val m = IN_N_WEEKS_EN.find(working)
            if (m != null) {
                addWeeksSafe(today, m.groupValues[1].toLongOrNull())?.let {
                    date = it
                    working = working.cut(m)
                }
            }
        }
        if (date == null && !relativeClockDone && IN_WEEK_EN.containsMatchIn(working)) {
            date = plusDays(today, 7).toString()
            working = IN_WEEK_EN.replace(working, "")
        }
        if (date == null && !relativeClockDone) {
            val m = IN_N_MONTHS_EN.find(working)
            if (m != null) {
                addMonthsSafe(today, m.groupValues[1].toLongOrNull())?.let {
                    date = it
                    working = working.cut(m)
                }
            }
        }
        if (date == null && !relativeClockDone && IN_MONTH_EN.containsMatchIn(working)) {
            addMonthsSafe(today, 1)?.let {
                date = it
                working = IN_MONTH_EN.replace(working, "")
            }
        }

        // ── Явная дата: «15 января» / "15 January" (страховка) ──
        if (date == null) {
            val m = DATE_EXPLICIT.find(working)
            if (m != null) {
                val month = MONTHS_RU[m.groupValues[2].lowercase(Locale.ROOT)]
                val year = m.groupValues[3].nullIfBlank()?.toIntOrNull()
                if (month != null) {
                    val d = explicitDate(m.groupValues[1].toInt(), month, year, today)
                    if (d != null) {
                        date = d
                        working = working.cut(m)
                    }
                }
            }
        }
        if (date == null) {
            val m = DATE_EN_DM.find(working)
            if (m != null) {
                val month = MONTHS_EN[m.groupValues[2].lowercase(Locale.ROOT)]
                val year = m.groupValues[3].nullIfBlank()?.toIntOrNull()
                if (month != null) {
                    val d = explicitDate(m.groupValues[1].toInt(), month, year, today)
                    if (d != null) {
                        date = d
                        working = working.cut(m)
                    }
                }
            }
        }
        if (date == null) {
            val m = DATE_EN_MD.find(working)
            if (m != null) {
                val month = MONTHS_EN[m.groupValues[1].lowercase(Locale.ROOT)]
                val year = m.groupValues[3].nullIfBlank()?.toIntOrNull()
                if (month != null) {
                    val d = explicitDate(m.groupValues[2].toInt(), month, year, today)
                    if (d != null) {
                        date = d
                        working = working.cut(m)
                    }
                }
            }
        }

        // ── ISO / краткая дата (страховка) ──
        if (date == null) {
            val m = DATE_ISO.find(working)
            if (m != null) {
                val d = runCatching { LocalDate.parse(m.groupValues[1]) }.getOrNull()
                if (d != null) {
                    date = d.toString()
                    working = working.cut(m)
                }
            }
        }
        if (date == null) {
            val m = DATE_SHORT.find(working)
            if (m != null) {
                val dayN = m.groupValues[1].toInt()
                val monthN = m.groupValues[2].toInt()
                val year = m.groupValues[3].nullIfBlank()?.toIntOrNull()
                if (year != null) {
                    val d = runCatching { LocalDate.of(year, monthN, dayN) }.getOrNull()
                    if (d != null) {
                        date = d.toString()
                        working = working.cut(m)
                    }
                } else {
                    futureDate(dayN, monthN, null, today)?.let {
                        date = it.toString()
                        working = working.cut(m)
                    }
                }
            }
        }

        // Повторение без даты получает ближайшее вхождение — сегодня.
        if (recurrence != null && date == null) {
            date = today.toString()
        }

        // ── Название = оставшийся текст ──
        return Parsed(
            title = cleanTitle(working),
            date = date,
            time = time,
            recurrence = recurrence,
            durationMinutes = duration,
            tags = tags.toList(),
            location = location,
        )
    }

    // ─── Ранний блок дат (порт _extract_dates_early) ─────────────────────────

    private fun extractDatesEarly(workingIn: String, today: LocalDate, setDate: (String) -> Unit): String {
        val working = workingIn
        // working здесь не меняется до первого совпадения (ранний возврат).
        fun hit(m: MatchResult, iso: String): String {
            setDate(iso)
            return workingIn.cut(m)
        }

        // 1. Даты с названием месяца (RU «15 января», «25-го января»; EN).
        val mRu = DATE_EXPLICIT.find(working)
        if (mRu != null) {
            val month = MONTHS_RU[mRu.groupValues[2].lowercase(Locale.ROOT)]
            val d = month?.let {
                futureDate(mRu.groupValues[1].toInt(), it, mRu.groupValues[3].nullIfBlank()?.toIntOrNull(), today)
            }
            if (d != null) return hit(mRu, d.toString())
        }
        val mDm = DATE_EN_DM.find(working)
        if (mDm != null) {
            val month = MONTHS_EN[mDm.groupValues[2].lowercase(Locale.ROOT)]
            val d = month?.let {
                futureDate(mDm.groupValues[1].toInt(), it, mDm.groupValues[3].nullIfBlank()?.toIntOrNull(), today)
            }
            if (d != null) return hit(mDm, d.toString())
        }
        val mMd = DATE_EN_MD.find(working)
        if (mMd != null) {
            val month = MONTHS_EN[mMd.groupValues[1].lowercase(Locale.ROOT)]
            val d = month?.let {
                futureDate(mMd.groupValues[2].toInt(), it, mMd.groupValues[3].nullIfBlank()?.toIntOrNull(), today)
            }
            if (d != null) return hit(mMd, d.toString())
        }

        // 2. ISO и краткая дата.
        val mIso = DATE_ISO.find(working)
        if (mIso != null) {
            val d = runCatching { LocalDate.parse(mIso.groupValues[1]) }.getOrNull()
            if (d != null) return hit(mIso, d.toString())
        }
        val mShort = DATE_SHORT.find(working)
        if (mShort != null) {
            val dayN = mShort.groupValues[1].toInt()
            val monthN = mShort.groupValues[2].toInt()
            val year = mShort.groupValues[3].nullIfBlank()?.toIntOrNull()
            if (year != null) {
                val d = runCatching { LocalDate.of(year, monthN, dayN) }.getOrNull()
                if (d != null) return hit(mShort, d.toString())
            } else {
                val d = futureDate(dayN, monthN, null, today)
                if (d != null) return hit(mShort, d.toString())
            }
        }

        // 3. Относительные даты: «послезавтра» раньше «завтра»,
        // English «day after tomorrow» раньше «tomorrow».
        if (DAY_AFTER.containsMatchIn(working)) {
            setDate(plusDays(today, 2).toString())
            return DAY_AFTER.replaceFirst(working, "")
        }
        val mDa = DAY_AFTER_EN.find(working)
        if (mDa != null) {
            setDate(plusDays(today, 2).toString())
            return working.cut(mDa)
        }
        if (TODAY.containsMatchIn(working)) {
            setDate(today.toString())
            return TODAY.replaceFirst(working, "")
        }
        if (TODAY_EN.containsMatchIn(working)) {
            setDate(today.toString())
            return TODAY_EN.replaceFirst(working, "")
        }
        if (TOMORROW.containsMatchIn(working)) {
            setDate(plusDays(today, 1).toString())
            return TOMORROW.replaceFirst(working, "")
        }
        if (TOMORROW_EN.containsMatchIn(working)) {
            setDate(plusDays(today, 1).toString())
            return TOMORROW_EN.replaceFirst(working, "")
        }
        val mDays = IN_N_DAYS.find(working)
        if (mDays != null) {
            val iso = addDaysSafe(today, mDays.groupValues[1].toLongOrNull())
            if (iso != null) return working.cut(mDays).also { setDate(iso) }
        }
        val mWeeks = IN_N_WEEKS.find(working)
        if (mWeeks != null) {
            val iso = addWeeksSafe(today, mWeeks.groupValues[1].toLongOrNull())
            if (iso != null) return working.cut(mWeeks).also { setDate(iso) }
        }
        val mMonths = IN_N_MONTHS.find(working)
        if (mMonths != null) {
            val iso = addMonthsSafe(today, mMonths.groupValues[1].toLongOrNull())
            if (iso != null) return working.cut(mMonths).also { setDate(iso) }
        }
        val mYears = IN_N_YEARS.find(working)
        if (mYears != null) {
            val iso = addYearsSafe(today, mYears.groupValues[1].toLongOrNull())
            if (iso != null) return working.cut(mYears).also { setDate(iso) }
        }
        if (IN_WEEK.containsMatchIn(working)) {
            setDate(plusDays(today, 7).toString())
            return IN_WEEK.replaceFirst(working, "")
        }
        val inMonthIso = addMonthsSafe(today, 1)
        if (IN_MONTH.containsMatchIn(working) && inMonthIso != null) {
            setDate(inMonthIso)
            return IN_MONTH.replaceFirst(working, "")
        }
        val inYearIso = addYearsSafe(today, 1)
        if (IN_YEAR.containsMatchIn(working) && inYearIso != null) {
            setDate(inYearIso)
            return IN_YEAR.replaceFirst(working, "")
        }
        val mDaysEn = IN_N_DAYS_EN.find(working)
        if (mDaysEn != null) {
            val iso = addDaysSafe(today, mDaysEn.groupValues[1].toLongOrNull())
            if (iso != null) return working.cut(mDaysEn).also { setDate(iso) }
        }
        val mWeeksEn = IN_N_WEEKS_EN.find(working)
        if (mWeeksEn != null) {
            val iso = addWeeksSafe(today, mWeeksEn.groupValues[1].toLongOrNull())
            if (iso != null) return working.cut(mWeeksEn).also { setDate(iso) }
        }
        val mMonthsEn = IN_N_MONTHS_EN.find(working)
        if (mMonthsEn != null) {
            val iso = addMonthsSafe(today, mMonthsEn.groupValues[1].toLongOrNull())
            if (iso != null) return working.cut(mMonthsEn).also { setDate(iso) }
        }
        if (IN_WEEK_EN.containsMatchIn(working)) {
            setDate(plusDays(today, 7).toString())
            return IN_WEEK_EN.replaceFirst(working, "")
        }
        if (IN_MONTH_EN.containsMatchIn(working) && inMonthIso != null) {
            setDate(inMonthIso)
            return IN_MONTH_EN.replaceFirst(working, "")
        }
        return working
    }

    // ─── Вспомогательное (порт функций parser.py) ────────────────────────────

    private fun String.cut(m: MatchResult): String =
        substring(0, m.range.first) + substring(m.range.last + 1)

    private fun String?.nullIfBlank(): String? = if (isNullOrEmpty()) null else this

    private fun plusDays(today: LocalDate, days: Long): LocalDate = today.plusDays(days)

    private fun nearestDayOfMonth(dayN: Int, today: LocalDate): LocalDate? {
        var year = today.year
        var month = today.monthValue
        repeat(13) {
            val last = YearMonth.of(year, month).lengthOfMonth()
            if (dayN <= last) {
                val candidate = LocalDate.of(year, month, dayN)
                if (!candidate.isBefore(today)) return candidate
            }
            month += 1
            if (month > 12) {
                month = 1
                year += 1
            }
        }
        return null
    }

    /** Python weekday(): Mon=0..Sun=6; ближайший будущий, force_next — через неделю при совпадении. */
    private fun nextWeekday(today: LocalDate, weekday: Int, forceNext: Boolean = false): LocalDate {
        var delta = (weekday - (today.dayOfWeek.value - 1)).mod(7)
        if (forceNext && delta == 0) delta = 7
        return today.plusDays(delta.toLong())
    }

    private fun normalizeTime(hour: Int, minute: Int, part: String?): String? {
        if (minute < 0 || minute > 59 || hour < 0 || hour > 23) return null
        var h = hour
        if (part != null) {
            when (part.lowercase(Locale.ROOT)) {
                "pm" -> if (h < 12) h += 12
                "am" -> if (h == 12) h = 0
                "дня", "вечера" -> if (h < 12) h += 12
                "ночи", "утра" -> if (h == 12) h = 0
            }
        }
        return String.format(Locale.ROOT, "%02d:%02d", h, minute)
    }

    /** Порт ``_future_date``: без года — ближайшая будущая (29 февраля ищет следующий високосный). */
    private fun futureDate(day: Int, month: Int, year: Int?, today: LocalDate): LocalDate? {
        if (year != null) {
            return runCatching { LocalDate.of(year, month, day) }.getOrNull()
        }
        var candidateYear = today.year
        repeat(9) {
            val candidate = runCatching { LocalDate.of(candidateYear, month, day) }.getOrNull()
            if (candidate == null) {
                candidateYear += 1
            } else if (candidate.isBefore(today)) {
                candidateYear += 1
            } else {
                return candidate
            }
        }
        return null
    }

    /** Порт позднего блока явной даты: дата в прошлом без года → следующий год. */
    private fun explicitDate(day: Int, month: Int, year: Int?, today: LocalDate): String? {
        return runCatching {
            var d = LocalDate.of(year ?: today.year, month, day)
            if (year == null && d.isBefore(today)) {
                d = d.withYear(d.year + 1)
            }
            d.toString()
        }.getOrNull()
    }

    private fun addDaysSafe(today: LocalDate, days: Long?): String? {
        if (days == null || days < 0 || days > 3_650_000) return null
        return runCatching { today.plusDays(days).toString() }.getOrNull()
    }

    private fun addWeeksSafe(today: LocalDate, weeks: Long?): String? {
        if (weeks == null || weeks > 521_428) return null
        return addDaysSafe(today, weeks * 7)
    }

    private fun addMonthsSafe(today: LocalDate, months: Long?): String? {
        if (months == null || months < 0 || months > 12_000) return null
        // LocalDate.plusMonths урезает день до конца месяца — тот же смысл,
        // что min(day, monthrange) в desktop.
        return runCatching { today.plusMonths(months).toString() }.getOrNull()
    }

    /** Отсутствует в desktop — добавлено по ТЗ: «через N лет» / «через год». */
    private fun addYearsSafe(today: LocalDate, years: Long?): String? {
        if (years == null || years < 0 || years > 1_000) return null
        return runCatching { today.plusYears(years).toString() }.getOrNull()
    }

    private fun durationMinutes(value: String, unit: String): Int? {
        val amount = value.replace(',', '.').toDoubleOrNull() ?: return null
        var a = amount
        val u = unit.lowercase(Locale.ROOT)
        when {
            u.startsWith("час") || u == "ч" || u.startsWith("h") -> a *= 60
            u.startsWith("day") || u == "д" -> a *= 24 * 60
        }
        val minutes = kotlin.math.round(a).toInt()
        if (minutes <= 0) return null
        return minOf(minutes, 24 * 60)
    }

    private fun parseRange(startH: Int, startM: Int, endH: Int, endM: Int): Pair<String, Int>? {
        if (startH !in 0..23 || endH !in 0..23) return null
        if (startM !in 0..59 || endM !in 0..59) return null
        val start = startH * 60 + startM
        var end = endH * 60 + endM
        if (end < start) end += 24 * 60
        val duration = end - start
        if (duration <= 0 || duration > 16 * 60) return null
        return String.format(Locale.ROOT, "%02d:%02d", startH, startM) to duration
    }

    /** Порт ``_clean_title`` без возврата к исходному тексту: пусто → "". */
    private fun cleanTitle(text: String): String {
        val collapsed = Regex("(?iuU)\\s{2,}").replace(text, " ")
            .trim(' ', ',', ':', ';', '.', '-')
        val words = collapsed.split(Regex("(?iuU)\\s+"))
            .filter { it.isNotEmpty() }
            .toMutableList()
        while (words.isNotEmpty() && words[0].lowercase(Locale.ROOT) in EDGE_PREPOSITIONS) {
            words.removeAt(0)
        }
        while (words.isNotEmpty() && words.last().lowercase(Locale.ROOT) in EDGE_PREPOSITIONS) {
            words.removeAt(words.size - 1)
        }
        return words.joinToString(" ").trim(' ', ',', ':', ';', '-', '.')
    }
}
