package ru.smartplanner.mobile

import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.SmartPlannerRepository
import java.time.LocalDate

/**
 * Репозиторий: CRUD, формат файла, отметки habit_log, список на дату,
 * переносимость неизвестных полей между сессиями, повреждённый файл.
 */
class RepositoryTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun repository(): Pair<JsonStore, SmartPlannerRepository> {
        val store = JsonStore(tmp.newFolder("data-" + System.nanoTime()))
        return store to SmartPlannerRepository(store)
    }

    @Test
    fun `add save reload keeps event and unknown fields`() {
        val (store, repo) = repository()
        val event = Event.fromJson(
            JsonParser.parseString(
                """
                {
                  "id": "e1", "title": "Стрижка", "date": "2026-03-05", "time": "12:30",
                  "recurrence": "monthly", "future_extra": {"keep": true}
                }
                """.trimIndent(),
            ).asJsonObject,
        )
        repo.addEvent(event)

        val repo2 = SmartPlannerRepository(store)
        repo2.load()
        val reloaded = repo2.eventById("e1")
        assertNotNull(reloaded)
        assertEquals("monthly", reloaded!!.recurrence)
        assertEquals("Не готово", reloaded.status)
        // Неизвестное поле пережило запись на диск.
        assertEquals(
            JsonParser.parseString("""{"keep": true}"""),
            reloaded.toJson().get("future_extra"),
        )
        // Отсутствовавшие created_at/updated_at не сфабрикованы.
        assertFalse(reloaded.toJson().has("created_at"))
        assertFalse(reloaded.toJson().has("updated_at"))
        assertFalse(repo2.loadErrors.toString(), repo2.loadErrors.isNotEmpty())
    }

    @Test
    fun `migrations are preserved and written sorted`() {
        val (store, repo) = repository()
        store.writeJson(
            JsonStore.EVENTS_FILE,
            JsonParser.parseString(
                """
                {"events": [], "migrations": ["recurring-done-1", "payments-1"],
                 "app_extra": 1}
                """.trimIndent(),
            ).asJsonObject,
        )
        repo.load()
        repo.saveEvents()
        val root = store.readJsonObject(JsonStore.EVENTS_FILE)!!
        assertEquals(
            listOf("payments-1", "recurring-done-1"),
            root.getAsJsonArray("migrations").map { it.asString },
        )
        assertEquals(1, root.get("app_extra").asInt)
    }

    @Test
    fun `one-off done changes status only`() {
        val (_, repo) = repository()
        repo.addEvent(Event.fromJson(JsonParser.parseString("""{"id": "p1", "title": "Раз"}""").asJsonObject))
        val today = LocalDate.now()

        assertTrue(repo.setDone("p1", today, true))
        assertEquals("Готово", repo.eventById("p1")!!.status)
        assertEquals(emptyList<String>(), repo.eventById("p1")!!.habitLog)

        assertTrue(repo.setDone("p1", today, false))
        assertEquals("Не готово", repo.eventById("p1")!!.status)
    }

    @Test
    fun `habit and recurring done change habit_log, not status`() {
        val (_, repo) = repository()
        repo.addEvent(
            Event.fromJson(
                JsonParser.parseString(
                    """{"id": "h1", "title": "Зарядка", "habit": true, "date": "2026-01-01"}""",
                ).asJsonObject,
            ),
        )
        repo.addEvent(
            Event.fromJson(
                JsonParser.parseString(
                    """{"id": "r1", "title": "Полив", "date": "2026-01-01", "recurrence": "weekly"}""",
                ).asJsonObject,
            ),
        )

        val monday = LocalDate.parse("2026-03-02")
        val wednesday = LocalDate.parse("2026-03-04")
        repo.setDone("h1", monday, true)
        repo.setDone("h1", wednesday, true)
        repo.setDone("r1", monday, true)

        val habit = repo.eventById("h1")!!
        assertEquals(listOf("2026-03-02", "2026-03-04"), habit.habitLog)
        assertEquals("Не готово", habit.status)
        assertTrue(habit.doneOn("2026-03-04"))
        assertFalse(habit.doneOn("2026-03-05"))

        val weekly = repo.eventById("r1")!!
        assertEquals(listOf("2026-03-02"), weekly.habitLog)
        assertEquals("Не готово", weekly.status)

        repo.setDone("h1", monday, false)
        assertEquals(listOf("2026-03-04"), repo.eventById("h1")!!.habitLog)

        // toggle
        repo.toggleHabitDay("h1", LocalDate.parse("2026-03-06"))
        assertEquals(listOf("2026-03-04", "2026-03-06"), repo.eventById("h1")!!.habitLog)
        repo.toggleHabitDay("h1", LocalDate.parse("2026-03-06"))
        assertEquals(listOf("2026-03-04"), repo.eventById("h1")!!.habitLog)
    }

    @Test
    fun `events for date expands recurrence and orders by time`() {
        val (_, repo) = repository()
        repo.addEvent(Event.fromJson(JsonParser.parseString("""{"id": "a", "title": "Без времени", "date": "2026-03-05"}""").asJsonObject))
        repo.addEvent(Event.fromJson(JsonParser.parseString("""{"id": "b", "title": "Вечер", "date": "2026-03-05", "time": "19:00"}""").asJsonObject))
        repo.addEvent(Event.fromJson(JsonParser.parseString("""{"id": "c", "title": "Утро", "date": "2026-03-05", "time": "08:00"}""").asJsonObject))
        repo.addEvent(Event.fromJson(JsonParser.parseString("""{"id": "m", "title": "Месячный", "date": "2026-01-31", "recurrence": "monthly"}""").asJsonObject))

        val day = repo.eventsForDate(LocalDate.parse("2026-03-05"))
        // Сортировка как у desktop: (time or "99:99", title).
        // monthly от 31.01 бывает только в месяцах с 31-м числом.
        assertEquals(listOf("c", "b", "a"), day.map { it.id })

        // 2026-02-28 — короткого месяца у monthly:31 нет.
        assertFalse(repo.eventsForDate(LocalDate.parse("2026-02-28")).any { it.id == "m" })
        assertEquals(listOf("m"), repo.eventsForDate(LocalDate.parse("2026-03-31")).map { it.id })
    }

    @Test
    fun `events for date expands hourly occurrence to copy with time`() {
        val (_, repo) = repository()
        repo.addEvent(Event.fromJson(JsonParser.parseString("""{"id": "hr", "title": "Часовой", "date": "2026-01-01", "time": "23:00", "recurrence": "every_hours:4"}""").asJsonObject))
        // Часовой повтор: копия вхождения 02.01 в 03:00.
        val hourly = repo.eventsForDate(LocalDate.parse("2026-01-02"))
        assertEquals(1, hourly.size)
        assertEquals("03:00", hourly.first().time)
        assertEquals("2026-01-02", hourly.first().date)
        // Оригинал не мутирован.
        assertEquals("23:00", repo.eventById("hr")!!.time)
    }

    @Test
    fun `delete removes event`() {
        val (store, repo) = repository()
        repo.addEvent(Event.fromJson(JsonParser.parseString("""{"id": "x", "title": "у"}""").asJsonObject))
        assertTrue(repo.deleteEvent("x"))
        assertFalse(repo.deleteEvent("x"))
        assertFalse(SmartPlannerRepository(store).also { it.load() }.events.any { it.id == "x" })
    }

    @Test
    fun `search finds by title and description`() {
        val (_, repo) = repository()
        repo.addEvent(Event.fromJson(JsonParser.parseString("""{"id": "s1", "title": "Купить Молоко", "date": "2099-01-01"}""").asJsonObject))
        repo.addEvent(Event.fromJson(JsonParser.parseString("""{"id": "s2", "title": "Хлеб", "description": "с молоком", "date": "2000-01-01"}""").asJsonObject))
        repo.addEvent(Event.fromJson(JsonParser.parseString("""{"id": "s3", "title": "Пустое"}""").asJsonObject))

        val hits = repo.searchEvents("молоко")
        assertEquals(listOf("s1", "s2", "s3").take(2), hits.map { it.second.id }.take(2))
        assertTrue(hits.map { it.second.id }.containsAll(listOf("s1", "s2")))
        assertTrue(repo.searchEvents("").isEmpty())
    }

    @Test
    fun `notes lifecycle keeps order and round-trips`() {
        val (store, repo) = repository()
        repo.load()
        val first = repo.createNote("Первая")
        val second = repo.createNote("Вторая")
        // Новая заметка сверху: order меньше, чем у предыдущей.
        assertTrue(second.order < first.order)
        assertEquals(listOf("Вторая", "Первая"), repo.notesSorted().mapNotNull { it.title })

        second.body = "ВтораяEdited"
        repo.updateNote(second)
        assertNotNull(repo.noteById(second.id)?.updatedAt)

        val fresh = SmartPlannerRepository(store)
        fresh.load()
        assertEquals(listOf("ВтораяEdited", "Первая"), fresh.notesSorted().mapNotNull { it.title })

        assertTrue(fresh.deleteNote(first.id))
        assertFalse(fresh.deleteNote(first.id))
    }

    @Test
    fun `corrupt events file leaves memory empty and reports error`() {
        val (store, repo) = repository()
        store.writeBytes(JsonStore.EVENTS_FILE, "{".toByteArray(Charsets.UTF_8), backup = false)
        repo.load()
        assertTrue(repo.events.isEmpty())
        assertTrue(repo.loadErrors.isNotEmpty())
        // Файл не перезаписан молча.
        assertEquals("{", store.readBytes(JsonStore.EVENTS_FILE).toString(Charsets.UTF_8))
    }

    @Test
    fun `effective date respects habit marks`() {
        val (_, repo) = repository()
        val weekly = Event.fromJson(
            JsonParser.parseString(
                """{"id": "w", "title": "w", "date": "2026-01-05", "recurrence": "weekly",
                   "habit_log": ["2026-05-04"]}""",
            ).asJsonObject,
        )
        repo.addEvent(weekly)
        // Последняя отметка 04.05.2026 → следующий срок 11.05.2026.
        assertEquals(
            LocalDate.parse("2026-05-11"),
            repo.recurringDueDate(weekly, LocalDate.parse("2026-05-05")),
        )
        assertNull(repo.effectiveDate(Event(title = "no date")))
    }
}
