package ru.smartplanner.mobile

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.data.Note
import ru.smartplanner.mobile.domain.Iso
import ru.smartplanner.mobile.domain.normalizeCost
import java.time.LocalDateTime

/** Сериализация Event/Note: неизвестные поля, отсутствие timestamps, статусы. */
class EventSerializationTest {

    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    @Test
    fun `full round trip keeps known and unknown fields`() {
        val source = json(
            """
            {
              "id": "3e6ad31e-1d0a-4b8f-85d0-b2686b35a347",
              "title": "Налоги",
              "status": "Готово",
              "date": "2026-03-15",
              "time": "10:00",
              "description": "оплатить до 15-го",
              "color": "#ff8800",
              "duration_minutes": 90,
              "location": "Онлайн",
              "tags": ["финансы", "важное"],
              "recurrence": "yearly",
              "habit": false,
              "habit_log": ["2025-03-15"],
              "payment": true,
              "cost": "105.50",
              "currency": "BYN",
              "payment_history": true,
              "important": true,
              "delivery_plan_id": "plan-1",
              "delivery_kind": "payment",
              "notify": false,
              "notify_before_minutes": 720,
              "snoozed_until": "2026-03-15T09:00:00.123456",
              "created_at": "2026-01-01T08:00:00.000001",
              "updated_at": "2026-03-01T08:00:00.000002",
              "desktop_only_field": {"nested": [1, "два", true]},
              "future_flag": 42
            }
            """.trimIndent(),
        )
        val event = Event.fromJson(source)

        assertEquals("3e6ad31e-1d0a-4b8f-85d0-b2686b35a347", event.id)
        assertEquals("Налоги", event.title)
        assertEquals("Готово", event.status)
        assertEquals("2026-03-15", event.date)
        assertEquals("10:00", event.time)
        assertEquals("#ff8800", event.color)
        assertEquals(90, event.durationMinutes)
        assertEquals(listOf("финансы", "важное"), event.tags)
        assertEquals("yearly", event.recurrence)
        assertEquals(listOf("2025-03-15"), event.habitLog)
        assertTrue(event.payment)
        assertEquals("105.50", event.cost)
        assertEquals("BYN", event.currency)
        assertTrue(event.paymentHistory)
        assertTrue(event.important)
        assertEquals("plan-1", event.deliveryPlanId)
        assertEquals("payment", event.deliveryKind)
        assertFalse(event.notify)
        assertEquals(720, event.notifyBeforeMinutes)
        assertEquals("2026-03-15T09:00:00.123456", event.snoozedUntil)
        assertEquals("2026-01-01T08:00:00.000001", event.createdAt)
        assertEquals("2026-03-01T08:00:00.000002", event.updatedAt)

        val written = event.toJson()
        // Неизвестные поля сохраняются без изменений.
        assertEquals(
            source.get("desktop_only_field"),
            written.get("desktop_only_field"),
        )
        assertEquals(source.get("future_flag"), written.get("future_flag"))
        // Все известные поля — те же значения.
        for (key in Event.KNOWN_KEYS) {
            assertEquals("поле $key", source.get(key), written.get(key))
        }
        // Второй проход round-trip идемпотентен.
        assertEquals(written, Event.fromJson(written).toJson())
    }

    @Test
    fun `missing timestamps are not fabricated`() {
        val event = Event.fromJson(json("""{"id": "x", "title": "t"}"""))
        assertNull(event.createdAt)
        assertNull(event.updatedAt)
        val written = event.toJson()
        assertFalse(written.has("created_at"))
        assertFalse(written.has("updated_at"))
    }

    @Test
    fun `defaults match desktop from_dict`() {
        val event = Event.fromJson(json("{}"))
        assertEquals("Не готово", event.status)
        assertEquals("", event.title)
        assertEquals("BYN", event.currency)
        assertTrue(event.notify)
        assertEquals(10, event.notifyBeforeMinutes)
        assertFalse(event.habit)
        assertFalse(event.payment)
        assertNull(event.date)
        assertNull(event.recurrence)
        assertNotNull(event.id)
        assertTrue(event.id.isNotEmpty())
    }

    @Test
    fun `coercion of dirty values matches _safe_int and str casts`() {
        val event = Event.fromJson(
            json(
                """
                {
                  "id": "x",
                  "duration_minutes": "-5",
                  "notify_before_minutes": "abc",
                  "tags": ["a", "  ", " b ", null, 5],
                  "habit_log": ["2026-01-01", "", null],
                  "cost": 10,
                  "location": null,
                  "currency": ""
                }
                """.trimIndent(),
            ),
        )
        assertEquals(0, event.durationMinutes)          // int("-5") → max(0, -5)
        assertEquals(10, event.notifyBeforeMinutes)     // мусор → default
        assertEquals(listOf("a", " b ", "5"), event.tags)
        assertEquals(listOf("2026-01-01"), event.habitLog)
        assertEquals("10", event.cost)
        assertEquals("", event.location)
        assertEquals("BYN", event.currency)
    }

    @Test
    fun `statuses are plain russian strings`() {
        val event = Event.fromJson(json("""{"id": "x", "title": "t"}"""))
        assertEquals("Не готово", event.status)
        assertFalse(event.doneOn("2026-01-01"))
        event.status = "Готово"
        assertTrue(event.doneOn("2026-01-01"))
    }

    @Test
    fun `recurring done state lives in habit_log not status`() {
        val event = Event.fromJson(
            json("""{"id": "x", "title": "t", "recurrence": "weekly"}"""),
        )
        assertTrue(event.marksPerDay)
        event.markDone("2026-03-04")
        assertEquals(listOf("2026-03-04"), event.habitLog)
        // doneOn смотрит в habit_log, даже если статус другой.
        event.status = "Не готово"
        assertTrue(event.doneOn("2026-03-04"))
        assertFalse(event.doneOn("2026-03-11"))
    }

    @Test
    fun `iso timestamps keep python microsecond format`() {
        val plain = LocalDateTime.of(2026, 3, 1, 8, 0, 0, 0)
        assertEquals("2026-03-01T08:00:00", Iso.of(plain))
        val micros = LocalDateTime.of(2026, 3, 1, 8, 0, 0, 123456000)
        assertEquals("2026-03-01T08:00:00.123456", Iso.of(micros))
    }

    @Test
    fun `normalize cost like python`() {
        assertEquals("9.10", normalizeCost("9,1"))
        assertEquals("9.10", normalizeCost("9.1"))
        assertEquals("9", normalizeCost("9"))
        assertEquals("9", normalizeCost("9."))
        assertEquals("", normalizeCost(null))
        assertEquals("105.50", normalizeCost(" 105,5 "))
    }
}

/** Заметки: round-trip неизвестных полей, парсинг тегов, заголовок. */
class NoteSerializationTest {

    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    @Test
    fun `round trip keeps unknown fields and skips missing timestamps`() {
        val source = json(
            """
            {
              "id": "n1",
              "body": "первая строка\nвторая",
              "tags": ["мое"],
              "order": -3,
              "pinned_by_future_version": true
            }
            """.trimIndent(),
        )
        val note = Note.fromJson(source)
        assertEquals("n1", note.id)
        assertEquals(-3, note.order)
        assertNull(note.createdAt)
        assertNull(note.updatedAt)

        val written = note.toJson()
        assertEquals(source.get("pinned_by_future_version"), written.get("pinned_by_future_version"))
        assertFalse(written.has("created_at"))
        assertFalse(written.has("updated_at"))
        assertEquals(-3, written.get("order").asInt)
        // Отрицательный order не клампится (в отличие от duration_minutes).
        assertEquals(source.get("body"), written.get("body"))
    }

    @Test
    fun `string tags are parsed like parse_note_tags`() {
        val note = Note.fromJson(
            json("""{"id": "n1", "body": "x", "tags": "# (мое, финансы, МОЕ)"}"""),
        )
        assertEquals(listOf("мое", "финансы"), note.tags)
    }

    @Test
    fun `list tags are stripped and blanks dropped`() {
        val note = Note.fromJson(
            json("""{"id": "n1", "tags": [" а ", "", null, "б"]}"""),
        )
        assertEquals(listOf("а", "б"), note.tags)
    }

    @Test
    fun `title is first non-empty collapsed line`() {
        val note = Note(body = "   привет    мир  \nвторая")
        assertEquals("привет мир", note.title)
        assertNull(Note(body = " \n ").title)
        assertEquals(listOf("МОЕ".lowercase()), Note(tags = mutableListOf("МОЕ")).folderKeys)
    }

    @Test
    fun `format tags is inverse-ish of parse`() {
        assertEquals("(мое, финансы)", Note.formatNoteTags(listOf("мое", "финансы")))
        assertEquals("", Note.formatNoteTags(listOf(" ", "")))
    }
}
