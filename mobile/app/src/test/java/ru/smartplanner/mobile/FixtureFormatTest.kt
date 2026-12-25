package ru.smartplanner.mobile

import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import ru.smartplanner.mobile.data.EventFile
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.Note
import ru.smartplanner.mobile.data.SmartPlannerRepository
import ru.smartplanner.mobile.data.StoreReadException
import ru.smartplanner.mobile.data.StoreWriteException
import java.io.File

/**
 * Эталонные фикстуры, сгенерированные живым настольным Python
 * (`src/models.py`, `src/notes.py`, `src/payment_archive.py`,
 * `src/delivery.py`). Проверяют, что mobile понимает формат 1:1:
 * все поля, отсутствие выдуманных timestamp'ов, неизвестные поля и файлы.
 */
class FixtureFormatTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun fixture(name: String): String =
        javaClass.getResourceAsStream("/fixtures/$name")
            ?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }
            ?: error("нет фикстуры $name")

    @Test
    fun `desktop events fixture round-trips byte-for-byte by structure`() {
        val root = JsonParser.parseString(fixture("events.json")).asJsonObject
        val file = EventFile.fromJson(root)
        assertEquals(8, file.events.size)
        assertEquals(setOf("payments-1", "recurring-done-1"), file.migrations)

        val originals = root.getAsJsonArray("events").map { it.asJsonObject }
        for ((index, original) in originals.withIndex()) {
            assertEquals("событие $index", original, file.events[index].toJson())
        }

        val out = file.toJson()
        assertEquals(
            JsonParser.parseString("""{"enabled": true}"""),
            out.get("future_top"),
        )
        assertEquals(
            listOf("payments-1", "recurring-done-1"),
            out.getAsJsonArray("migrations").map { it.asString },
        )
        // У последнего события не было created_at/updated_at — не фабрикуем.
        val raw = file.events.last().toJson()
        assertFalse(raw.has("created_at"))
        assertFalse(raw.has("updated_at"))
        assertEquals(
            JsonParser.parseString("""{"nested": [1, 2]}"""),
            raw.get("future_field"),
        )
    }

    @Test
    fun `desktop notes fixture round-trips and keeps missing timestamps absent`() {
        val root = JsonParser.parseString(fixture("notes.json")).asJsonObject
        val originals = root.getAsJsonArray("notes").map { it.asJsonObject }
        val notes = originals.map { Note.fromJson(it) }
        assertEquals(3, notes.size)
        for ((index, original) in originals.withIndex()) {
            assertEquals("заметка $index", original, notes[index].toJson())
        }
        val raw = notes.last().toJson()
        assertFalse(raw.has("created_at"))
        assertFalse(raw.has("updated_at"))
        assertEquals("keep", raw.get("future_note_field").asString)
        assertEquals("Список покупок", notes[0].title)
    }

    @Test
    fun `payment archive and deliveries fixtures are understood and preserved`() {
        val archive = JsonParser.parseString(fixture("payment_archive.json")).asJsonObject
        val records = archive.getAsJsonArray("records")
        assertEquals(2, records.size())
        val rent = records[0].asJsonObject
        assertEquals("pay-1", rent.get("id").asString)
        assertEquals("2026-12-01", rent.get("paid_on").asString)
        assertEquals("2026-12-01", rent.get("due_date").asString)
        assertEquals("payment", rent.get("kind").asString)
        assertEquals("BYN", rent.get("currency").asString)
        assertEquals(
            "Аренда",
            rent.getAsJsonObject("event_data").get("title").asString,
        )

        val deliveries = JsonParser.parseString(fixture("deliveries.json")).asJsonObject
        val plans = deliveries.getAsJsonArray("plans")
        assertEquals(1, plans.size())
        val plan = plans[0].asJsonObject
        assertEquals("plan-1", plan.get("id").asString)
        assertEquals(2, plan.getAsJsonArray("days").size())
        assertEquals("delivery", plan.getAsJsonArray("days")[0].asJsonObject.get("kind").asString)
        assertEquals(42, deliveries.get("future_delivery_key").asInt)
    }

    @Test
    fun `repository loads all fixture files from disk`() {
        val dir = tmp.newFolder("data-fixtures")
        for (name in listOf(
            "events.json", "notes.json", "payment_archive.json", "deliveries.json",
        )) {
            File(dir, name).writeText(fixture(name), Charsets.UTF_8)
        }
        val repo = SmartPlannerRepository(JsonStore(dir))
        repo.load()
        assertTrue(repo.loadErrors.toString(), repo.loadErrors.isEmpty())
        assertEquals(8, repo.events.size)
        assertEquals(3, repo.notesSorted().size)

        // Файлы, которые mobile пока не редактирует, остались байт-в-байт.
        val store = JsonStore(dir)
        assertEquals(
            fixture("payment_archive.json").toByteArray(Charsets.UTF_8).toList(),
            store.readBytes("payment_archive.json").toList(),
        )
        assertEquals(
            fixture("deliveries.json").toByteArray(Charsets.UTF_8).toList(),
            store.readBytes("deliveries.json").toList(),
        )
    }
}

/**
 * Устойчивость загрузки и сроки оплат (паритет с desktop).
 */
class RepositoryResilienceTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun repo(dir: File): SmartPlannerRepository {
        val r = SmartPlannerRepository(JsonStore(dir))
        r.load()
        return r
    }

    @Test
    fun `corrupt events file blocks saving and is not overwritten`() {
        val broken = "{ обрезано"
        val dir = tmp.newFolder("data-corrupt")
        val eventsFile = File(dir, "events.json")
        eventsFile.writeText(broken, Charsets.UTF_8)
        val r = repo(dir)
        assertTrue(r.loadErrors.isNotEmpty())
        assertTrue(r.events.isEmpty())
        val error = runCatching {
            r.addEvent(ru.smartplanner.mobile.data.Event(title = "Новое"))
        }.exceptionOrNull()
        assertTrue(error is StoreWriteException || error is StoreReadException)
        assertEquals(broken, eventsFile.readText(Charsets.UTF_8))
        // Битый файл сохранён рядом как *.corrupt-* (JsonStore).
        assertTrue(dir.listFiles()?.any { it.name.contains(".corrupt-") } == true)
    }

    @Test
    fun `payment due date stays overdue until paid and skips closed periods`() {
        val dir = tmp.newFolder("data-payment")
        val event = ru.smartplanner.mobile.data.Event(
            id = "rent",
            title = "Аренда",
            payment = true,
            paymentHistory = true,
            date = "2026-01-01",
            recurrence = "monthly",
        )
        val events = ru.smartplanner.mobile.data.EventFile(
            mutableListOf(event), mutableSetOf(), com.google.gson.JsonObject()
        )
        JsonStore(dir).writeJson(
            JsonStore.EVENTS_FILE, events.toJson(), backup = false
        )
        val archive = com.google.gson.JsonParser.parseString(
            """
            {"records": [
              {"id": "p1", "source_event_id": "rent", "due_date": "2026-01-01",
               "paid_on": "2026-01-01", "kind": "payment"},
              {"id": "p2", "source_event_id": "rent", "due_date": "2026-02-01",
               "paid_on": "2026-02-02", "kind": "payment"}
            ]}
            """.trimIndent()
        )
        JsonStore(dir).writeJson("payment_archive.json", archive, backup = false)

        val r = repo(dir)
        assertTrue(r.loadErrors.isEmpty())
        val loaded = r.eventById("rent")!!
        // Январь и февраль закрыты архивом, март ещё открыт.
        assertEquals("2026-03-01", r.paymentDueDate(loaded))
        // Отметка habit_log закрывает следующий незакрытый период (март).
        loaded.habitLog.add("2026-03-05")
        assertEquals("2026-04-01", r.paymentDueDate(loaded))
    }

    @Test
    fun `payment without archive keeps overdue period`() {
        val dir = tmp.newFolder("data-overdue")
        val event = ru.smartplanner.mobile.data.Event(
            id = "rent2",
            title = "Аренда",
            payment = true,
            date = "2026-01-01",
            recurrence = "monthly",
        )
        val events = ru.smartplanner.mobile.data.EventFile(
            mutableListOf(event), mutableSetOf(), com.google.gson.JsonObject()
        )
        JsonStore(dir).writeJson(
            JsonStore.EVENTS_FILE, events.toJson(), backup = false
        )
        val r = repo(dir)
        assertEquals("2026-01-01", r.paymentDueDate(r.eventById("rent2")!!))
    }
}
