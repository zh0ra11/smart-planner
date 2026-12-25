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
import ru.smartplanner.mobile.data.PaymentRecord
import ru.smartplanner.mobile.data.PlannerConfig
import ru.smartplanner.mobile.data.SmartPlannerRepository
import ru.smartplanner.mobile.data.StoreWriteException
import java.time.LocalDate

/**
 * Оплаты и архив — порт сценариев ``tests/test_1_10_payment_cycle.py`` и
 * ``tests/test_1_4_payments_archive.py`` на мобильный репозиторий
 * (JVM, без HTTP/Android). Даты считаем от фактического «сегодня».
 */
class PaymentArchiveTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun today(): LocalDate = LocalDate.now()

    /** День 5 не «переезжает» при plusMonths — monthly расчёт точен. */
    private fun overdueOrigin(today: LocalDate): LocalDate =
        today.withDayOfMonth(5).minusMonths(2)

    private fun futureOrigin(today: LocalDate): LocalDate =
        today.withDayOfMonth(5).plusMonths(1)

    private fun repository(): Pair<JsonStore, SmartPlannerRepository> {
        val store = JsonStore(tmp.newFolder("pay-" + System.nanoTime()))
        val repo = SmartPlannerRepository(store)
        repo.load()
        return store to repo
    }

    @Test
    fun `one-time payment with history archives record and removes event`() {
        val (store, repo) = repository()
        val day = today()
        repo.addEvent(
            Event.fromJson(
                JsonParser.parseString(
                    """{"id": "loan", "title": "Кредит", "payment": true,
                        "payment_history": true, "cost": "120", "currency": "BYN",
                        "date": "${day.plusDays(5)}", "mobile_extra": 5}""",
                ).asJsonObject,
            ),
        )
        assertTrue(repo.togglePayment("loan", day))
        // Событие уходит из events.json — остаётся только в архиве.
        assertNull(repo.eventById("loan"))
        val records = repo.archiveRecords()
        assertEquals(1, records.size)
        assertEquals("loan", records[0].sourceEventId)
        assertEquals(day.toString(), records[0].paidOn)
        assertEquals(day.plusDays(5).toString(), records[0].dueDate)
        assertEquals("120 BYN", records[0].amountLabel)
        // Снимок события в записи хранит и неизвестное поле.
        assertEquals(5, records[0].eventData.get("mobile_extra").asInt)

        val root = store.readJsonObject("payment_archive.json")!!
        assertEquals("records", root.keySet().first())
        assertEquals(1, root.getAsJsonArray("records").size())

        val reload = SmartPlannerRepository(store)
        reload.load()
        assertEquals(1, reload.archiveRecords().size)
    }

    @Test
    fun `one-time payment without history does not touch archive file`() {
        val (store, repo) = repository()
        repo.addEvent(
            Event(
                id = "taxi", title = "Такси", payment = true,
                date = today().toString(),
            ),
        )
        assertTrue(repo.togglePayment("taxi", today()))
        assertNull(repo.eventById("taxi"))
        assertEquals(emptyList<PaymentRecord>(), repo.archiveRecords())
        assertFalse(store.exists("payment_archive.json"))
    }

    @Test
    fun `setDone on payment routes through toggle payment`() {
        val (store, repo) = repository()
        repo.addEvent(
            Event(
                id = "net", title = "Интернет", payment = true,
                paymentHistory = true, cost = "35", date = today().plusDays(2).toString(),
            ),
        )
        assertTrue(repo.setDone("net", today(), true))
        assertNull(repo.eventById("net"))
        assertEquals(1, store.readJsonObject("payment_archive.json")!!
            .getAsJsonArray("records").size())
        // События нет — повторная отметка невозможна.
        assertFalse(repo.setDone("net", today(), false))
    }

    @Test
    fun `recurring payment closes overdue due first and advances`() {
        val (_, repo) = repository()
        val origin = overdueOrigin(today())
        repo.addEvent(
            Event(
                id = "rent", title = "Аренда", payment = true, paymentHistory = true,
                date = origin.toString(), recurrence = "monthly",
            ),
        )
        // Просроченный срок остаётся текущим, пока не оплачен.
        assertEquals(origin.toString(), repo.paymentDueDate(repo.eventById("rent")!!))
        assertTrue(repo.togglePayment("rent", today()))
        val record = repo.archiveRecords().first()
        assertEquals(origin.toString(), record.dueDate)
        assertEquals(
            origin.plusMonths(1).toString(),
            repo.paymentDueDate(repo.eventById("rent")!!),
        )
    }

    @Test
    fun `two payments on one day close two periods`() {
        val (_, repo) = repository()
        val origin = overdueOrigin(today())
        val day = today()
        repo.addEvent(
            Event(
                id = "rent", title = "Аренда", payment = true, paymentHistory = true,
                date = origin.toString(), recurrence = "monthly",
            ),
        )
        assertTrue(repo.togglePayment("rent", day))
        // Следующий срок (origin+1m) ещё в просрочке — клик платит его.
        assertTrue(repo.togglePayment("rent", day))
        val records = repo.archiveRecords()
        assertEquals(2, records.size)
        assertEquals(
            listOf(origin.toString(), origin.plusMonths(1).toString()),
            records.mapNotNull { it.dueDate }.sorted(),
        )
        assertEquals(
            origin.plusMonths(2).toString(),
            repo.paymentDueDate(repo.eventById("rent")!!),
        )
    }

    @Test
    fun `second click after future payment unmarks and removes record`() {
        val (_, repo) = repository()
        val origin = futureOrigin(today())
        val day = today()
        repo.addEvent(
            Event(
                id = "school", title = "Школа", payment = true, paymentHistory = true,
                date = origin.toString(), recurrence = "monthly",
            ),
        )
        assertTrue(repo.togglePayment("school", day))
        // Единственная отметка на сегодня и срок в будущем — клик снимает её.
        assertFalse(repo.togglePayment("school", day))
        val event = repo.eventById("school")!!
        assertEquals(emptyList<String>(), event.habitLog)
        assertEquals(PlannerConfig.STATUS_TODO, event.status)
        assertEquals(emptyList<PaymentRecord>(), repo.archiveRecords())
        // Срок снова открыт.
        assertEquals(origin.toString(), repo.paymentDueDate(event))
    }

    @Test
    fun `recurring without history keeps marks only in habit log`() {
        val (store, repo) = repository()
        val origin = overdueOrigin(today())
        val day = today()
        repo.addEvent(
            Event(
                id = "dow", title = "Коммуналка", payment = true,
                date = origin.toString(), recurrence = "monthly",
            ),
        )
        assertTrue(repo.togglePayment("dow", day))
        assertTrue(repo.togglePayment("dow", day)) // просрочка ещё есть — вторая отметка
        val event = repo.eventById("dow")!!
        // Порт desktop: habit_log.append без проверки — отметки за день дублируются.
        assertEquals(listOf(day.toString(), day.toString()), event.habitLog)
        assertEquals(PlannerConfig.STATUS_DONE, event.status)
        assertEquals(emptyList<PaymentRecord>(), repo.archiveRecords())
        assertFalse(store.exists("payment_archive.json"))
    }

    @Test
    fun `archive record without due date falls back to paid on occurrence`() {
        val (store, repo) = repository()
        repo.addEvent(
            Event(
                id = "rent", title = "Аренда", payment = true,
                date = "2026-01-01", recurrence = "monthly",
            ),
        )
        store.writeJson(
            "payment_archive.json",
            JsonParser.parseString(
                """{"records": [{"id": "x", "source_event_id": "rent",
                    "paid_on": "2025-12-20", "due_date": null,
                    "kind": "payment", "archived_at": "2025-12-20T10:00:00"}]}""",
            ).asJsonObject,
            backup = false,
        )
        repo.load()
        // next_occurrence(event, 2025-12-20) = 2026-01-01 — январь закрыт.
        assertEquals("2026-02-01", repo.paymentDueDate(repo.eventById("rent")!!))
    }

    @Test
    fun `archive json round trip preserves unknown fields`() {
        val (store, repo) = repository()
        store.writeJson(
            "payment_archive.json",
            JsonParser.parseString(
                """{"records": [{"id": "r1", "title": "Городской телефон",
                    "kind": "payment", "cost": "45", "currency": "BYN",
                    "paid_on": "2026-12-01", "due_date": "2026-12-01",
                    "recurrence": null, "description": "",
                    "source_event_id": "gone", "event_data": {},
                    "archived_at": "2026-12-01T09:00:00", "ext": {"a": 1}}],
                    "meta": "keep"}""",
            ).asJsonObject,
            backup = false,
        )
        repo.load()
        assertEquals(1, repo.archiveRecords().size)
        repo.saveArchive()
        val root = store.readJsonObject("payment_archive.json")!!
        assertEquals("keep", root.get("meta").asString)
        val record = root.getAsJsonArray("records")[0].asJsonObject
        assertEquals(1, record.getAsJsonObject("ext").get("a").asInt)
        // Неизвестные ключи записи — в конце, известные — в порядке desktop.
        assertEquals("ext", record.keySet().last())
        assertEquals("id", record.keySet().first())

        val reload = SmartPlannerRepository(store)
        reload.load()
        assertEquals("gone", reload.archiveRecords().first().sourceEventId)
        assertTrue(reload.loadErrors.isEmpty())
    }

    @Test
    fun `broken archive blocks writing and leaves file untouched`() {
        val (store, repo) = repository()
        val day = today()
        repo.addEvent(
            Event(
                id = "loan", title = "Кредит", payment = true, paymentHistory = true,
                date = day.plusDays(3).toString(),
            ),
        )
        store.writeBytes("payment_archive.json", "{ оборвано".toByteArray(), backup = false)
        val eventsBefore = store.readBytes("events.json").toList()

        repo.load()
        assertTrue(repo.loadErrors.any { it.startsWith("payment_archive.json") })
        assertTrue(repo.archiveRecords().isEmpty())
        assertTrue(
            store.dataDir.list()!!.any { it.startsWith("payment_archive.json.corrupt-") },
        )

        val error = runCatching { repo.saveArchive() }.exceptionOrNull()
        assertTrue(error is StoreWriteException)
        // Отметка с историей падает на записи архива; событие не удалено,
        // events.json на диске не тронут.
        val failure = runCatching { repo.togglePayment("loan", day) }.exceptionOrNull()
        assertTrue(failure is StoreWriteException)
        assertEquals(eventsBefore, store.readBytes("events.json").toList())
        // setDone для оплаты идёт через togglePayment — та же ошибка.
        assertTrue(
            runCatching { repo.setDone("loan", day, true) }.exceptionOrNull()
                is StoreWriteException,
        )
        assertTrue(store.exists(JsonStore.EVENTS_FILE))
    }

    @Test
    fun `deletePaymentRecord unmarks event and reopens due`() {
        val (_, repo) = repository()
        val origin = overdueOrigin(today())
        val day = today()
        repo.addEvent(
            Event(
                id = "rent", title = "Аренда", payment = true, paymentHistory = true,
                date = origin.toString(), recurrence = "monthly",
            ),
        )
        repo.togglePayment("rent", day)
        val record = repo.archiveRecords().first()
        assertTrue(repo.deletePaymentRecord(record.id))
        val event = repo.eventById("rent")!!
        assertEquals(emptyList<String>(), event.habitLog)
        assertEquals(PlannerConfig.STATUS_TODO, event.status)
        assertEquals(origin.toString(), repo.paymentDueDate(event))
        assertFalse(repo.deletePaymentRecord("нет-такого"))
    }

    @Test
    fun `clearPaymentArchive removes records and unmarks events`() {
        val (_, repo) = repository()
        val day = today()
        val origin = futureOrigin(day)
        repo.addEvent(
            Event(
                id = "a", title = "А", payment = true, paymentHistory = true,
                date = origin.toString(), recurrence = "monthly",
            ),
        )
        repo.addEvent(
            Event(
                id = "b", title = "Б", payment = true, paymentHistory = true,
                date = origin.plusMonths(1).toString(), recurrence = "monthly",
            ),
        )
        repo.togglePayment("a", day)
        repo.togglePayment("b", day)
        assertEquals(2, repo.archiveRecords().size)
        assertEquals(2, repo.clearPaymentArchive())
        assertEquals(emptyList<PaymentRecord>(), repo.archiveRecords())
        // У обоих событий сняты отметки и статусы.
        for (id in listOf("a", "b")) {
            val event = repo.eventById(id)!!
            assertEquals(id.toString() + " habitLog", emptyList<String>(), event.habitLog)
            assertEquals(PlannerConfig.STATUS_TODO, event.status)
        }
        assertEquals(0, repo.clearPaymentArchive())
    }

    @Test
    fun `payments sorted by due date, undated last`() {
        val (_, repo) = repository()
        repo.addEvent(Event(id = "late", title = "В", payment = true, date = "2026-03-01"))
        repo.addEvent(Event(id = "soon", title = "А", payment = true, date = "2026-02-01"))
        repo.addEvent(Event(id = "none", title = "Б", payment = true))
        repo.addEvent(Event(id = "plain", title = "Задача"))
        assertEquals(listOf("soon", "late", "none"), repo.payments().map { it.id })
    }

    @Test
    fun `to_event restores unpaid copy`() {
        val source = Event(
            id = "src", title = "Проект", payment = true, paymentHistory = true,
            cost = "70", currency = "USD", date = "2026-11-10",
            recurrence = "monthly", description = "описание",
        )
        val record = PaymentRecord.fromEvent(source, "2026-11-12", "2026-11-10")
        val restored = record.toEvent(null)
        assertEquals("2026-11-10", restored.date)
        assertTrue(restored.payment)
        assertTrue(restored.paymentHistory)
        assertEquals("70 USD", restored.costLabel())
        assertEquals("monthly", restored.recurrence)
        assertEquals(emptyList<String>(), restored.habitLog)
        assertEquals(PlannerConfig.STATUS_TODO, restored.status)
        assertNotEquals(source.id, restored.id)

        val delivery = PaymentRecord.fromEvent(
            Event(id = "d", title = "Доставка", payment = true, deliveryKind = "delivery"),
            "2026-12-01", null,
        )
        assertEquals("delivery", delivery.kind)
        val asEvent = delivery.toEvent("2026-12-20")
        assertFalse(asEvent.payment)
        assertFalse(asEvent.paymentHistory)
        assertEquals("", asEvent.cost)
        assertEquals("2026-12-20", asEvent.date)
    }
}
