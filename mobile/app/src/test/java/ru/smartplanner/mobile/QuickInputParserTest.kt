package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.domain.Parsed
import ru.smartplanner.mobile.domain.QuickInputParser
import java.time.LocalDate
import java.time.LocalDateTime

/**
 * Быстрый ввод RU/EN — порт ожиданий ``tests/test_parser.py`` на мобильный
 * парсер (JVM, без Android). Опорная дата: пятница 2026-12-25, «сейчас» 14:30
 * (значения сверены с desktop ``parse_input`` при тех же today/now).
 *
 * Ожидания отличаются от desktop в трёх местах (осознанно, см. KDoc
 * QuickInputParser): заголовок-«пустышка» возвращает "" вместо исходной
 * фразы; русские срезы единиц доедают окончание («курсы», не «курсы и»);
 * «в 12 ночи» → 00:00 (desktop даёт 12:00); поддержаны «через N лет».
 */
class QuickInputParserTest {

    private val today: LocalDate = LocalDate.of(2026, 12, 25) // пятница
    private val now: LocalDateTime = LocalDateTime.of(2026, 12, 25, 14, 30)

    private fun parse(text: String): Parsed = QuickInputParser.parse(text, today, now)

    // ─── Даты ────────────────────────────────────────────────────────────────

    @Test
    fun `russian relative day words`() {
        var r = parse("встреча сегодня")
        assertEquals("2026-12-25", r.date)
        assertEquals("встреча", r.title)
        r = parse("звонок завтра")
        assertEquals("2026-12-26", r.date)
        assertEquals("звонок", r.title)
        r = parse("отчёт послезавтра")
        assertEquals("2026-12-27", r.date)
        assertEquals("отчет", r.title) // вход нормализуется ё→е
    }

    @Test
    fun `russian through n units`() {
        var r = parse("встреча через 5 дней")
        assertEquals("2026-12-30", r.date)
        r = parse("курсы через 2 недели")
        assertEquals("2027-01-08", r.date)
        assertEquals("курсы", r.title) // desktop оставляет хвост «и»
        r = parse("вечер через 3 месяца")
        assertEquals("2027-03-25", r.date)
        assertEquals("вечер", r.title)
        assertNull(r.recurrence)
    }

    @Test
    fun `russian single unit and years`() {
        assertEquals("2027-01-01", parse("через неделю").date)
        assertEquals("2027-01-25", parse("через месяц").date)
        // «через N лет» есть только на мобильном (запрос ТЗ).
        assertEquals("2027-12-25", parse("отпуск через год").date)
        assertEquals("2028-12-25", parse("отпуск через 2 года").date)
    }

    @Test
    fun `explicit russian month dates`() {
        // 15 июня уже прошло в 2026 → ближайшая будущая — 2027.
        assertEquals("2027-06-15", parse("день рождения 15 июня").date)
        // Явный год остаётся как написан, даже в прошлом.
        assertEquals("2026-01-01", parse("отпуск 1 января 2026").date)
        assertEquals("2026-12-25", parse("праздник 25 декабря").date)
        assertEquals("праздник", parse("праздник 25 декабря").title)
    }

    @Test
    fun `numeric dates`() {
        assertEquals("2027-01-15", parse("оплата 15.01").date)
        assertEquals("2026-01-15", parse("дедлайн 15.01.2026").date)
        assertEquals("2026-08-20", parse("конференция 2026-08-20").date)
    }

    @Test
    fun `english dates`() {
        assertEquals("2027-01-15", parse("deadline January 15").date)
        assertEquals("2027-01-15", parse("meeting on 15 January").date)
        assertEquals("2026-12-27", parse("party the day after tomorrow").date)
        assertEquals("2026-12-28", parse("payout in 3 days").date)
        assertEquals("2027-02-25", parse("polish furniture in 2 months").date)
    }

    @Test
    fun `day of month russian sets recurrence and nearest date`() {
        var r = parse("зарплата 25 числа")
        assertEquals("day_of_month:25", r.recurrence)
        assertEquals("2026-12-25", r.date)
        assertEquals("зарплата", r.title)
        r = parse("платёж 1-го числа")
        assertEquals("day_of_month:1", r.recurrence)
        assertEquals("2027-01-01", r.date)
    }

    @Test
    fun `day of month english`() {
        var r = parse("payment the 5th of every month")
        assertEquals("day_of_month:5", r.recurrence)
        assertEquals("2027-01-05", r.date)
        r = parse("rent on the 31st of every month")
        assertEquals("day_of_month:31", r.recurrence)
        assertEquals("2026-12-31", r.date)
    }

    // ─── Дни недели ──────────────────────────────────────────────────────────

    @Test
    fun `weekday russian single occurrence`() {
        // Сегодня пятница: «в пятницу» без «следующий» — сегодня, как на desktop.
        assertEquals("2026-12-25", parse("в пятницу").date)
        assertEquals("2026-12-29", parse("в следующий вторник").date)
        val r = parse("урок в пятницу")
        assertEquals("2026-12-25", r.date)
        assertEquals("урок", r.title)
    }

    @Test
    fun `weekday english single occurrence`() {
        assertEquals("2026-12-25", parse("on friday").date)
        assertEquals("2026-12-28", parse("next monday").date)
    }

    // ─── Время ───────────────────────────────────────────────────────────────

    @Test
    fun `time hh mm`() {
        var r = parse("встреча в 14:30")
        assertEquals("14:30", r.time)
        assertEquals("встреча", r.title)
        assertNull(r.date)
        r = parse("завтра в 10:00")
        assertEquals("2026-12-26", r.date)
        assertEquals("10:00", r.time)
        // Из фразы не осталось слов — заголовок пустой, UI подставит «Событие».
        assertEquals("", r.title)
    }

    @Test
    fun `russian day parts with hours`() {
        assertEquals("07:00", parse("зарядка в 7 утра").time)
        assertEquals("19:00", parse("ужин в 7 вечера").time)
        assertEquals("14:00", parse("созвон в 2 дня").time)
        assertEquals("00:00", parse("созвон в 12 утра").time)
        // Desktop здесь даёт 12:00 — мобильный исправляет на 00:00.
        val r = parse("смена в 12 ночи")
        assertEquals("00:00", r.time)
        assertEquals("смена", r.title)
    }

    @Test
    fun `time hour word and english am pm`() {
        assertEquals("10:00", parse("встреча в 10 час").time)
        assertEquals("19:30", parse("call at 7:30 pm").time)
        assertEquals("19:00", parse("call at 7pm").time)
        assertEquals("09:00", parse("call at 9 am").time)
    }

    @Test
    fun `noon midnight and bare day parts`() {
        var r = parse("обед в полдень")
        assertEquals("12:00", r.time)
        assertEquals("обед", r.title)
        r = parse("смена в полночь")
        assertEquals("00:00", r.time)
        assertEquals("смена", r.title)
        r = parse("прогулка утром")
        assertEquals("09:00", r.time)
        r = parse("позвонить маме завтра вечером")
        assertEquals("2026-12-26", r.date)
        assertEquals("18:00", r.time)
        assertEquals("позвонить маме", r.title)
    }

    @Test
    fun `time ranges`() {
        var r = parse("созвон с 14 до 15")
        assertEquals("14:00", r.time)
        assertEquals(60, r.durationMinutes)
        r = parse("тренировка 14:00–15:15")
        assertEquals("14:00", r.time)
        assertEquals(75, r.durationMinutes)
        assertEquals("тренировка", r.title)
        r = parse("call from 9 to 10:30")
        assertEquals("09:00", r.time)
        assertEquals(90, r.durationMinutes)
    }

    @Test
    fun `durations`() {
        assertEquals(60, parse("встреча на час").durationMinutes)
        assertEquals(30, parse("собрание на 30 минут").durationMinutes)
        assertEquals(90, parse("обед на полтора часа").durationMinutes)
        assertEquals(120, parse("create for 2 hours").durationMinutes)
        assertEquals("встреча", parse("встреча на час").title)
    }

    @Test
    fun `relative clock sets date and time`() {
        var r = parse("созвон через час")
        assertEquals("2026-12-25", r.date)
        assertEquals("15:30", r.time)
        r = parse("созвон через полчаса")
        assertEquals("15:00", r.time)
        r = parse("старт через 45 минут")
        assertEquals("15:15", r.time)
        r = parse("ping in 90 minutes")
        assertEquals("2026-12-25", r.date)
        assertEquals("16:00", r.time)
    }

    @Test
    fun `relative clock crosses midnight`() {
        val r = parse("встреча через 10 часов")
        assertEquals("2026-12-26", r.date)
        assertEquals("00:30", r.time)
        assertEquals("встреча", r.title) // desktop оставляет хвост «ов»
    }

    // ─── Повторения ──────────────────────────────────────────────────────────

    @Test
    fun `recurrence russian words`() {
        var r = parse("зарядка каждый день")
        assertEquals("daily", r.recurrence)
        assertEquals("2026-12-25", r.date) // повтор без даты → сегодня
        assertEquals("зарядка", r.title)
        r = parse("отчёт еженедельно")
        assertEquals("weekly", r.recurrence)
        r = parse("тренировка каждые 2 недели")
        assertEquals("biweekly", r.recurrence)
        assertEquals("тренировка", r.title)
        r = parse("платёж каждый месяц")
        assertEquals("monthly", r.recurrence)
        r = parse("паспорт ежегодно")
        assertEquals("yearly", r.recurrence)
    }

    @Test
    fun `recurrence english words`() {
        assertEquals("daily", parse("run every day").recurrence)
        assertEquals("weekly", parse("sync every week").recurrence)
        assertEquals("biweekly", parse("review every other week").recurrence)
        assertEquals("monthly", parse("invoice every month").recurrence)
        assertEquals("yearly", parse("audit annually").recurrence)
    }

    @Test
    fun `weekly by weekday anchors date`() {
        var r = parse("собрание по вторникам")
        assertEquals("weekly", r.recurrence)
        assertEquals("2026-12-29", r.date)
        r = parse("отчёт каждую среду")
        assertEquals("weekly", r.recurrence)
        assertEquals("2026-12-30", r.date)
        r = parse("cleaning every friday")
        assertEquals("weekly", r.recurrence)
        assertEquals("2026-12-25", r.date) // ближайшая пятница — сегодня
        r = parse("try every other tuesday")
        assertEquals("biweekly", r.recurrence)
        assertEquals("2026-12-29", r.date)
        r = parse("чистка каждый второй вторник")
        assertEquals("biweekly", r.recurrence)
        assertEquals("2026-12-29", r.date)
    }

    @Test
    fun `every n days and hours`() {
        var r = parse("поливай каждые 3 дня")
        assertEquals("every_days:3", r.recurrence)
        assertEquals("2026-12-25", r.date)
        r = parse("лекарство каждые 6 часов")
        assertEquals("every_hours:6", r.recurrence)
        r = parse("drink water every 2 days")
        assertEquals("every_days:2", r.recurrence)
        r = parse("take meds every 4 hours")
        assertEquals("every_hours:4", r.recurrence)
    }

    // ─── Теги, место, заголовок ──────────────────────────────────────────────

    @Test
    fun `tags and location`() {
        val r = parse("идея #личное @склад")
        assertEquals(listOf("личное"), r.tags)
        assertEquals("склад", r.location)
        assertEquals("идея", r.title)
    }

    @Test
    fun `full mixed russian sentence`() {
        val r = parse("встреча с клиентом завтра в 10:00 #работа @офис")
        assertEquals("встреча с клиентом", r.title)
        assertEquals("2026-12-26", r.date)
        assertEquals("10:00", r.time)
        assertEquals(listOf("работа"), r.tags)
        assertEquals("офис", r.location)
        assertTrue(r.recognized)
    }

    @Test
    fun `full mixed english sentence`() {
        val r = parse("standup tomorrow at 9:30 #work @office")
        assertEquals("standup", r.title)
        assertEquals("2026-12-26", r.date)
        assertEquals("09:30", r.time)
        assertEquals(listOf("work"), r.tags)
        assertEquals("office", r.location)
    }

    @Test
    fun `mixed language tomorrow morning`() {
        val r = parse("созвон tomorrow morning")
        assertEquals("2026-12-26", r.date)
        assertEquals("09:00", r.time)
        assertEquals("созвон", r.title)
    }

    @Test
    fun `weekday with day part and yo`() {
        val r = parse("встреча в пятницу днём")
        assertEquals("2026-12-25", r.date)
        assertEquals("13:00", r.time)
        assertEquals("встреча", r.title)
    }

    @Test
    fun `title only phrase is not recognized`() {
        val r = parse("купить молоко")
        assertEquals("купить молоко", r.title)
        assertNull(r.date)
        assertNull(r.time)
        assertFalse(r.recognized)
    }

    @Test
    fun `empty input`() {
        var r = parse("")
        assertEquals("", r.title)
        assertFalse(r.recognized)
        r = parse("   ")
        assertEquals("", r.title)
        assertFalse(r.recognized)
    }

    @Test
    fun `token only phrase yields empty title but recognized`() {
        var r = parse("сегодня")
        assertEquals("2026-12-25", r.date)
        assertEquals("", r.title)
        assertTrue(r.recognized)
        r = parse("в 14:30")
        assertEquals("14:30", r.time)
        assertEquals("", r.title)
        assertTrue(r.recognized)
    }

    @Test
    fun `case insensitive`() {
        val r = parse("ВСТРЕЧА ЗАВТРА В 14:30")
        assertEquals("2026-12-26", r.date)
        assertEquals("14:30", r.time)
        assertEquals("ВСТРЕЧА", r.title) // регистр заголовка сохраняется
    }
}
