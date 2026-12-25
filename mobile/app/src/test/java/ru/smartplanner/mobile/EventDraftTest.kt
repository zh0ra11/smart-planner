package ru.smartplanner.mobile

import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.data.Note
import ru.smartplanner.mobile.data.PlannerConfig
import ru.smartplanner.mobile.ui.EventDraft
import ru.smartplanner.mobile.ui.filterNotesByQuery
import ru.smartplanner.mobile.ui.formatDay
import ru.smartplanner.mobile.ui.normalizeTime

/** Чистая логика Q2: нормализация времени, валидация черновика, фильтры. */
class EventDraftTest {

    @Test
    fun `normalizeTime pads and rejects invalid`() {
        assertEquals("09:05", normalizeTime("9:5"))
        assertEquals("14:00", normalizeTime("14:00"))
        assertEquals("23:59", normalizeTime(" 23:59 "))
        assertNull(normalizeTime("24:00"))
        assertNull(normalizeTime("12:60"))
        assertNull(normalizeTime("abc"))
        assertNull(normalizeTime(""))
        assertNull(normalizeTime(null))
    }

    @Test
    fun `draft validation flags bad values only`() {
        val draft = EventDraft(title = "Тест", date = "2026-03-01", time = "9:30")
        assertFalse(draft.dateError())
        assertFalse(draft.timeError())
        assertFalse(draft.titleError())
        assertTrue(draft.isValid())

        assertTrue(EventDraft(title = "x", date = "2026-1-5").dateError())
        assertTrue(EventDraft(title = "x", date = "завтра").dateError())
        assertFalse(EventDraft(title = "x", date = "").dateError())   // без даты можно
        assertTrue(EventDraft(title = "x", time = "25:00").timeError())
        assertFalse(EventDraft(title = "x", time = "").timeError())   // время опционально
        assertTrue(EventDraft(title = "   ").titleError())
    }

    @Test
    fun `applyTo normalizes fields and keeps unknown json`() {
        val event = Event.fromJson(
            JsonParser.parseString(
                """
                {
                  "id": "e1", "title": "старое", "date": "2026-02-01",
                  "future_field": [1, 2], "created_at": "2026-01-01T00:00:00"
                }
                """.trimIndent(),
            ).asJsonObject,
        )
        val draft = EventDraft(
            title = "  Налоги  ",
            date = "2026-03-15",
            time = "9:5",
            description = "до 15-го",
            tagsText = "финансы, #важное",
            recurrence = "  ",
            payment = true,
            cost = "105,5",
            currency = "BYN",
        )
        draft.applyTo(event)

        assertEquals("Налоги", event.title)
        assertEquals("2026-03-15", event.date)
        assertEquals("09:05", event.time)
        assertEquals(listOf("финансы", "важное"), event.tags)
        assertNull(event.recurrence)               // пустая строка → null
        assertTrue(event.payment)
        assertEquals("105.50", event.cost)         // normalize_cost
        assertEquals(PlannerConfig.DEFAULT_CURRENCY, event.currency)

        val written = event.toJson()
        assertEquals(
            JsonParser.parseString("[1, 2]"),
            written.get("future_field"),
        )
        assertEquals("2026-01-01T00:00:00", written.get("created_at").asString)
    }

    @Test
    fun `fromEvent then applyTo round trip keeps values`() {
        val event = Event.fromJson(
            JsonParser.parseString(
                """
                {"id": "e1", "title": "t", "date": "2026-05-05", "time": "08:00",
                 "tags": ["а", "б"], "recurrence": "every_calendar:1m",
                 "payment": true, "cost": "10.50", "currency": "USD",
                 "habit": true, "important": true, "notify": false}
                """.trimIndent(),
            ).asJsonObject,
        )
        val draft = EventDraft.fromEvent(event)
        assertEquals("2026-05-05", draft.date)
        assertEquals("08:00", draft.time)
        assertEquals("а, б", draft.tagsText)
        assertEquals("every_calendar:1m", draft.recurrence)
        assertTrue(draft.payment && draft.habit && draft.important)
        assertFalse(draft.notify)

        draft.applyTo(event)
        assertEquals("every_calendar:1m", event.recurrence)
        assertEquals("USD", event.currency)
        assertEquals(listOf("а", "б"), event.tags)
    }

    @Test
    fun `notify lead time round trips and clamps negative`() {
        val event = Event.fromJson(
            JsonParser.parseString(
                """{"id": "e1", "title": "t", "notify_before_minutes": 1440}""",
            ).asJsonObject,
        )
        val draft = EventDraft.fromEvent(event)
        assertEquals(1440, draft.notifyBeforeMinutes)
        draft.notifyBeforeMinutes = 30
        draft.applyTo(event)
        assertEquals(30, event.notifyBeforeMinutes)
        assertEquals(30, event.toJson().get("notify_before_minutes").asInt)
        draft.notifyBeforeMinutes = -5
        draft.applyTo(event)
        assertEquals(0, event.notifyBeforeMinutes)
    }

    @Test
    fun `currency outside list is not written`() {
        val event = Event.fromJson(JsonParser.parseString("""{"id": "e1", "currency": "EUR"}""").asJsonObject)
        EventDraft(title = "t", currency = "UAH").applyTo(event)
        assertEquals("EUR", event.currency)
    }

    @Test
    fun `filter notes by query`() {
        val notes = listOf(
            Note(id = "1", body = "Купить драконы", tags = mutableListOf()),
            Note(id = "2", body = "звонки", tags = mutableListOf("Работа")),
            Note(id = "3", body = "", tags = mutableListOf()),
        )
        assertEquals(listOf("1"), filterNotesByQuery(notes, "дракон").map { it.id })
        assertEquals(listOf("2"), filterNotesByQuery(notes, "работа").map { it.id })
        assertEquals(3, filterNotesByQuery(notes, " ").size)
    }

    @Test
    fun `format day for display`() {
        assertEquals("01.03.2026", formatDay("2026-03-01"))
        assertEquals("abc", formatDay("abc"))
        assertNull(formatDay(null))
        assertNull(formatDay(""))
    }
}
