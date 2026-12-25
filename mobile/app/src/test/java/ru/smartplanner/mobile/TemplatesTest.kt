package ru.smartplanner.mobile

import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.PlannerConfig
import ru.smartplanner.mobile.data.SmartPlannerRepository
import ru.smartplanner.mobile.data.StoreWriteException
import ru.smartplanner.mobile.data.Template
import ru.smartplanner.mobile.data.TemplateStep
import java.time.LocalDate

/**
 * Шаблоны (Q6e) — порт ожиданий ``tests/test_templates.py`` на мобильный
 * репозиторий (JVM, без HTTP/Android): JSON 1:1 ``src/templates.py``,
 * ``_safe_tags``, fallback'ы битых чисел, ``put/save_event/apply/remove``,
 * fail closed на битом ``templates.json``.
 */
class TemplatesTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun repository(): Pair<JsonStore, SmartPlannerRepository> {
        val store = JsonStore(tmp.newFolder("tpl-" + System.nanoTime()))
        val repo = SmartPlannerRepository(store)
        repo.load()
        return store to repo
    }

    // ─── Модель / JSON ───────────────────────────────────────────────────────

    @Test
    fun `step json keeps order and unknown fields`() {
        val step = TemplateStep.fromJson(
            JsonParser.parseString(
                """{"title": "Зарядка", "time": null, "duration_minutes": "45",
                   "recurrence": "", "location": "зал", "tags": "утро, #спорт",
                   "description": "", "notify_before_minutes": -5,
                   "ext": {"a": 1}}""",
            ).asJsonObject,
        )
        assertEquals("Зарядка", step.title)
        assertNull(step.time)
        assertEquals(45, step.durationMinutes) // строка-число проходит, как int()
        assertNull(step.recurrence) // falsy → None
        assertEquals(listOf("утро", "спорт"), step.tags)
        assertEquals(0, step.notifyBeforeMinutes) // отрицательное → 0

        val out = step.toJson()
        assertEquals(
            listOf(
                "title", "time", "duration_minutes", "recurrence", "location",
                "tags", "description", "notify_before_minutes", "ext",
            ),
            out.keySet().toList(),
        )
        assertTrue(out.get("time").isJsonNull)
        assertTrue(out.get("recurrence").isJsonNull)
        assertEquals(1, out.getAsJsonObject("ext").get("a").asInt)
    }

    @Test
    fun `broken numbers and bad tags fall back like desktop`() {
        val step = TemplateStep.fromJson(
            JsonParser.parseString(
                """{"title": "X", "duration_minutes": "abc",
                   "notify_before_minutes": "нет", "tags": {"a": 1},
                   "description": null}""",
            ).asJsonObject,
        )
        assertEquals(0, step.durationMinutes)
        assertEquals(10, step.notifyBeforeMinutes) // дефолт desktop при мусоре
        assertEquals(emptyList<String>(), step.tags)
        // Пустые time/recurrence пишутся как null, «description» → "".
        val out = step.toJson()
        assertTrue(out.get("time").isJsonNull)
        assertEquals("", out.get("description").asString)
    }

    @Test
    fun `safe tags split list dedupe and hash strip`() {
        val step = TemplateStep.fromJson(
            JsonParser.parseString(
                """{"tags": ["x", " #y ", 5, "x"]}""",
            ).asJsonObject,
        )
        assertEquals(listOf("x", "y", "5"), step.tags)
        val fromString = TemplateStep.fromJson(
            JsonParser.parseString("""{"tags": "a,b c;;d #a"}""").asJsonObject,
        )
        assertEquals(listOf("a", "b", "c", "d"), fromString.tags)
    }

    @Test
    fun `template defaults and key order`() {
        val template = Template.fromJson(JsonParser.parseString("{}").asJsonObject)
        assertTrue(template.id.isNotEmpty())
        assertEquals(Template.UNTITLED, template.name)
        assertTrue(template.createdAt.isNotEmpty())
        template.name = "Ритуал"
        template.steps.add(TemplateStep(title = "Шаг"))
        val out = template.toJson()
        assertEquals(
            listOf("id", "name", "created_at", "steps"),
            out.keySet().take(4).toList(),
        )
        // Нешаговые элементы шагов отбрасываются (isinstance dict).
        val mixed = Template.fromJson(
            JsonParser.parseString(
                """{"id": "t1", "name": "Н", "steps": [{"title": "a"}, "мусор", 7]}""",
            ).asJsonObject,
        )
        assertEquals(1, mixed.steps.size)
    }

    // ─── Хранилище в репозитории ─────────────────────────────────────────────

    @Test
    fun `templates file round trip preserves unknown keys`() {
        val (store, repo) = repository()
        store.writeJson(
            "templates.json",
            JsonParser.parseString(
                """{"templates": [{"id": "t1", "name": "Утро",
                    "created_at": "2026-01-01T08:00:00", "desktop_only": true,
                    "steps": [{"title": "Зарядка", "time": "08:00",
                        "duration_minutes": 30, "recurrence": null,
                        "location": "", "tags": ["спорт"], "description": "",
                        "notify_before_minutes": 5, "extra": 9}]}],
                  "file_meta": "keep"}""",
            ).asJsonObject,
            backup = false,
        )
        repo.load()
        assertEquals(1, repo.templates().size)
        val template = repo.templateById("t1")!!
        assertEquals("Утро", template.name)
        assertEquals("2026-01-01T08:00:00", template.createdAt)
        repo.saveTemplates()
        val root = store.readJsonObject("templates.json")!!
        assertEquals("keep", root.get("file_meta").asString)
        val rawTemplate = root.getAsJsonArray("templates")[0].asJsonObject
        assertTrue(rawTemplate.get("desktop_only").asBoolean)
        assertEquals(9, rawTemplate.getAsJsonArray("steps")[0].asJsonObject.get("extra").asInt)
        // Неизвестные ключи — в конце, известные — в desktop-порядке.
        assertEquals("desktop_only", rawTemplate.keySet().last())
        assertEquals("id", rawTemplate.keySet().first())

        val reload = SmartPlannerRepository(store)
        reload.load()
        assertEquals(1, reload.templates().size)
        assertTrue(reload.loadErrors.isEmpty())
    }

    @Test
    fun `top-level array file is accepted`() {
        val (store, repo) = repository()
        store.writeBytes(
            "templates.json",
            """[{"id": "a1", "name": "Из массива", "steps": []}]"""
                .toByteArray(Charsets.UTF_8),
            backup = false,
        )
        repo.load()
        assertEquals(1, repo.templates().size)
        assertEquals("Из массива", repo.templateById("a1")!!.name)
        assertTrue(repo.loadErrors.isEmpty())
    }

    @Test
    fun `templates sorted by name ignoring case`() {
        val (_, repo) = repository()
        for (name in listOf("баня", "Аренда", "аптека")) {
            repo.putTemplate(Template(name = name))
        }
        // «ап» < «ар»: Unicode-порядок, регистр не важен (casefold ≈ lowercase).
        assertEquals(
            listOf("аптека", "Аренда", "баня"),
            repo.templates().map { it.name },
        )
    }

    @Test
    fun `putTemplate replaces by id or by name`() {
        val (_, repo) = repository()
        val first = Template(name = "Вечер")
        first.steps.add(TemplateStep(title = "Прогулка"))
        repo.putTemplate(first)
        // Другой объект с тем же id (регистр имени другой) — замена по id.
        val second = Template(name = "ВЕЧЕР", createdAt = "2026-05-05T00:00:00")
        second.id = first.id
        second.steps.add(TemplateStep(title = "Книга"))
        repo.putTemplate(second)
        assertEquals(1, repo.templates().size)
        assertEquals("Книга", repo.templateById(first.id)!!.steps.first().title)
        // Другое имя — добавление.
        repo.putTemplate(Template(name = "Утро"))
        assertEquals(2, repo.templates().size)
    }

    @Test
    fun `saveEventAsTemplate reuses id and created at on name clash`() {
        val (_, repo) = repository()
        val event = Event(
            title = "Зарплата", time = "12:00", durationMinutes = 15,
            recurrence = "monthly", location = "банк",
            tags = mutableListOf("финансы"), description = "до 10-го",
            notifyBeforeMinutes = 60,
        )
        val created = repo.saveEventAsTemplate("  Финансы  ", event)
        assertEquals("Финансы", created.name) // trim, как desktop
        assertEquals(1, created.steps.size)
        val step = created.steps.first()
        assertEquals("Зарплата", step.title)
        assertEquals("12:00", step.time)
        assertEquals(15, step.durationMinutes)
        assertEquals("monthly", step.recurrence)
        assertEquals("банк", step.location)
        assertEquals(listOf("финансы"), step.tags)
        assertEquals("до 10-го", step.description)
        assertEquals(60, step.notifyBeforeMinutes)

        val replacement = repo.saveEventAsTemplate(
            "финансы", Event(title = "Другое", time = "09:00"),
        )
        assertEquals(created.id, replacement.id) // замена по имени сохраняет id
        assertEquals(created.createdAt, replacement.createdAt)
        assertEquals(1, repo.templates().size)
        assertEquals("Другое", repo.templateById(created.id)!!.steps.first().title)
    }

    @Test
    fun `empty template name falls back to event title`() {
        val (_, repo) = repository()
        val template = repo.saveEventAsTemplate("   ", Event(title = "Йога"))
        assertEquals("Йога", template.name)
    }

    @Test
    fun `applyTemplate creates events on target date and skips blank titles`() {
        val (store, repo) = repository()
        val template = Template(name = "Утренний ритуал")
        template.steps.add(
            TemplateStep(
                title = "Зарядка", time = "08:00", durationMinutes = 20,
                location = "дом", tags = mutableListOf("здоровье"),
                description = "коврик", notifyBeforeMinutes = 5,
            ),
        )
        template.steps.add(TemplateStep(title = "", time = "08:30")) // пропуск
        template.steps.add(
            TemplateStep(title = "Вода", recurrence = "every_hours:2"),
        )
        repo.putTemplate(template)
        val day = LocalDate.of(2027, 1, 10)
        assertEquals(2, repo.applyTemplate(template.id, day))

        val created = repo.events.filter { it.title == "Зарядка" || it.title == "Вода" }
        assertEquals(2, created.size)
        val workout = created.first { it.title == "Зарядка" }
        assertEquals("2027-01-10", workout.date)
        assertEquals("08:00", workout.time)
        assertEquals(20, workout.durationMinutes)
        assertEquals("дом", workout.location)
        assertEquals(listOf("здоровье"), workout.tags)
        assertEquals("коврик", workout.description)
        assertEquals(5, workout.notifyBeforeMinutes)
        assertFalse(workout.payment)
        assertEquals(PlannerConfig.STATUS_TODO, workout.status)
        assertTrue(workout.createdAt != null && workout.updatedAt != null)
        val water = created.first { it.title == "Вода" }
        assertEquals("every_hours:2", water.recurrence)
        assertNull(water.time)
        // События на диске; templates.json не изменился по составу.
        val root = JsonParser.parseString(
            store.file(JsonStore.EVENTS_FILE).readText(Charsets.UTF_8),
        ).asJsonObject
        assertEquals(
            2,
            root.getAsJsonArray("events").count {
                val title = it.asJsonObject.get("title").asString
                title == "Зарядка" || title == "Вода"
            },
        )
        assertEquals(1, repo.templates().size)
        // Несуществующий шаблон и шаблон без шагов — 0.
        assertEquals(0, repo.applyTemplate("нет-такого", day))
        val empty = repo.putTemplate(Template(name = "Пусто"))
        assertEquals(0, repo.applyTemplate(empty.id, day))
        assertNotEquals(workout.id, water.id)
    }

    @Test
    fun `removeTemplate deletes and saves`() {
        val (store, repo) = repository()
        val template = repo.putTemplate(Template(name = "Временный"))
        assertTrue(repo.removeTemplate(template.id))
        assertFalse(repo.removeTemplate(template.id))
        assertEquals(0, repo.templates().size)
        val root = store.readJsonObject("templates.json")!!
        assertEquals(0, root.getAsJsonArray("templates").size())
    }

    @Test
    fun `corrupt templates file blocks writing and stays untouched`() {
        val (store, repo) = repository()
        val broken = "{ обрезано"
        store.writeBytes("templates.json", broken.toByteArray(), backup = false)
        repo.load()
        assertTrue(repo.loadErrors.any { it.startsWith("templates.json") })
        assertTrue(repo.templates().isEmpty())
        assertTrue(
            store.dataDir.list()!!.any { it.startsWith("templates.json.corrupt-") },
        )
        val error = runCatching { repo.saveTemplates() }.exceptionOrNull()
        assertTrue(error is StoreWriteException)
        val putError = runCatching { repo.putTemplate(Template(name = "Новый")) }.exceptionOrNull()
        assertTrue(putError is StoreWriteException)
        assertEquals(broken, store.file("templates.json").readText(Charsets.UTF_8))
        // Остальные файлы не заблокированы.
        repo.addEvent(Event(title = "Есть"))
        assertTrue(store.exists(JsonStore.EVENTS_FILE))
    }

    @Test
    fun `applyTemplate respects blocked events file`() {
        val (store, repo) = repository()
        val template = Template(name = "Ритуал")
        template.steps.add(TemplateStep(title = "Шаг"))
        repo.putTemplate(template)
        store.writeBytes(
            JsonStore.EVENTS_FILE, "{ сломано".toByteArray(), backup = false,
        )
        repo.load()
        val error = runCatching {
            repo.applyTemplate(template.id, LocalDate.of(2027, 1, 1))
        }.exceptionOrNull()
        assertTrue(error is StoreWriteException)
    }
}
