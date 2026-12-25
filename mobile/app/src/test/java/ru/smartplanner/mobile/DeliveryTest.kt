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
import ru.smartplanner.mobile.data.DeliveryDay
import ru.smartplanner.mobile.data.DeliveryKind
import ru.smartplanner.mobile.data.DeliveryPlan
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.SmartPlannerRepository
import ru.smartplanner.mobile.data.StoreWriteException
import java.io.File
import java.time.LocalDate

/**
 * Доставка (Q6g): JSON 1:1 ``deliveries.json``, неизвестные поля,
 * синхронизация связанных событий, завершение и архив, fail closed.
 */
class DeliveryTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun repository(): Pair<JsonStore, SmartPlannerRepository> {
        val store = JsonStore(tmp.newFolder("delivery-" + System.nanoTime()))
        val repo = SmartPlannerRepository(store)
        repo.load()
        return store to repo
    }

    private fun plan(
        title: String = "Еда",
        history: Boolean = false,
        days: MutableList<DeliveryDay> = mutableListOf(),
    ) = DeliveryPlan(title = title, history = history, days = days)

    @Test
    fun `plan json keeps key order and unknown fields`() {
        val json = JsonParser.parseString(
            """{"id": "p1", "title": "Еда", "description": "адрес", "currency": "USD",
               "history": true, "days": [
                 {"date": "2026-12-26", "kind": "payment", "event_id": "e1",
                  "cost": "10", "description": "за неделю", "done": false, "extra": 7},
                 {"date": "", "kind": "usage"},
                 {"date": "2026-12-27", "kind": "чужой"}
               ], "created_at": "2026-12-25T10:00:00",
               "updated_at": "2026-12-25T11:00:00", "ext": {"x": 1}}""",
        ).asJsonObject
        val parsed = DeliveryPlan.fromJson(json)
        assertEquals("p1", parsed.id)
        assertEquals("USD", parsed.currency)
        assertTrue(parsed.history)
        assertEquals(2, parsed.days.size) // день без даты отброшен
        assertEquals("payment", parsed.days[0].kind)
        assertEquals("e1", parsed.days[0].eventId)
        assertEquals(DeliveryKind.DELIVERY, parsed.days[1].kind) // неизвестный вид → доставка
        val out = parsed.toJson()
        assertEquals(
            listOf(
                "id", "title", "description", "currency", "history", "days",
                "created_at", "updated_at", "ext",
            ),
            out.keySet().toList(),
        )
        assertEquals(7, out.getAsJsonArray("days")[0].asJsonObject.get("extra").asInt)
        assertEquals(1, out.getAsJsonObject("ext").get("x").asInt)
    }

    @Test
    fun `plan defaults fill missing fields like desktop`() {
        val parsed = DeliveryPlan.fromJson(
            JsonParser.parseString("""{"title": "X"}""").asJsonObject,
        )
        assertTrue(parsed.id.isNotEmpty())
        assertEquals("BYN", parsed.currency)
        assertFalse(parsed.history)
        assertTrue(parsed.createdAt.isNotEmpty())
        assertTrue(parsed.updatedAt.isNotEmpty())
    }

    @Test
    fun `add plan syncs delivery and payment events`() {
        val (store, repo) = repository()
        val day1 = "2026-12-26"
        val day2 = "2026-12-27"
        val p = plan(
            days = mutableListOf(
                DeliveryDay(date = day1, kind = DeliveryKind.DELIVERY),
                DeliveryDay(date = day2, kind = DeliveryKind.PAYMENT, cost = "12.50", description = "заказ"),
                DeliveryDay(date = day2, kind = DeliveryKind.USAGE),
            ),
        )
        repo.addDeliveryPlan(p)
        assertEquals(2, repo.events.size)
        val delivery = repo.events.first { it.deliveryKind == DeliveryKind.DELIVERY }
        val payment = repo.events.first { it.deliveryKind == DeliveryKind.PAYMENT }
        assertEquals("Доставка: Еда", delivery.title)
        assertEquals(day1, delivery.date)
        assertEquals(listOf("доставка"), delivery.tags)
        assertFalse(delivery.payment)
        assertEquals("Оплата: Еда", payment.title)
        assertTrue(payment.payment)
        assertEquals("12.50", payment.cost)
        assertEquals("BYN", payment.currency)
        assertEquals("заказ", payment.description)
        assertTrue(p.days.first { it.kind == DeliveryKind.DELIVERY }.eventId.isNotEmpty())
        assertTrue(p.days.first { it.kind == DeliveryKind.PAYMENT }.eventId.isNotEmpty())
        // usage событий не создаёт
        assertEquals("", p.days.first { it.kind == DeliveryKind.USAGE }.eventId)
        // файл записан в формате {plans:[...]}
        val saved = JsonParser.parseString(store.file("deliveries.json").readText()).asJsonObject
        assertEquals(1, saved.getAsJsonArray("plans").size())
        assertNotNull(repo.deliveryPlanById(p.id))
    }

    @Test
    fun `update plan renames events and removes stale days`() {
        val (_, repo) = repository()
        val p = plan(
            days = mutableListOf(
                DeliveryDay(date = "2026-12-26", kind = DeliveryKind.DELIVERY),
                DeliveryDay(date = "2026-12-27", kind = DeliveryKind.PAYMENT),
            ),
        )
        repo.addDeliveryPlan(p)
        val edited = p.clonePlan()
        edited.title = "Новая"
        edited.days.removeAll { it.kind == DeliveryKind.DELIVERY }
        edited.days.first { it.kind == DeliveryKind.PAYMENT }.cost = "99"
        repo.updateDeliveryPlan(edited)
        assertEquals(1, repo.events.size)
        val payment = repo.events.single()
        assertEquals("Оплата: Новая", payment.title)
        assertEquals("99", payment.cost)
        assertTrue(payment.updatedAt != null)
    }

    @Test
    fun `delete plan removes linked events only`() {
        val (_, repo) = repository()
        val p = plan(days = mutableListOf(DeliveryDay(date = "2026-12-26")))
        repo.addDeliveryPlan(p)
        val other = ru.smartplanner.mobile.data.Event(title = "Своё", date = "2026-12-26")
        repo.addEvent(other)
        assertTrue(repo.deleteDeliveryPlan(p.id))
        assertEquals(listOf("Своё"), repo.events.map { it.title })
        assertNull(repo.deliveryPlanById(p.id))
        assertFalse(repo.deleteDeliveryPlan(p.id))
    }

    @Test
    fun `complete delivery with history archives and removes event`() {
        val (_, repo) = repository()
        val date = "2026-12-26"
        val p = plan(history = true, days = mutableListOf(DeliveryDay(date = date)))
        repo.addDeliveryPlan(p)
        val event = repo.events.single()
        assertTrue(repo.setDone(event.id, LocalDate.of(2026, 12, 26), true))
        assertTrue(repo.events.isEmpty())
        val day = repo.deliveryPlanById(p.id)!!.day(date, DeliveryKind.DELIVERY)!!
        assertTrue(day.done)
        val record = repo.archiveRecords().single()
        assertEquals(DeliveryKind.DELIVERY, record.kind)
        assertEquals(date, record.paidOn)
        assertEquals(date, record.dueDate)
        assertEquals(event.id, record.sourceEventId)
    }

    @Test
    fun `complete delivery without history leaves archive empty`() {
        val (_, repo) = repository()
        val p = plan(history = false, days = mutableListOf(DeliveryDay(date = "2026-12-26")))
        repo.addDeliveryPlan(p)
        val event = repo.events.single()
        repo.setDone(event.id, LocalDate.of(2026, 12, 26), true)
        assertTrue(repo.archiveRecords().isEmpty())
        assertTrue(repo.events.isEmpty())
    }

    @Test
    fun `linked payment marks plan day and removes event`() {
        val (_, repo) = repository()
        val date = "2026-12-27"
        val p = plan(
            history = true,
            days = mutableListOf(
                DeliveryDay(date = date, kind = DeliveryKind.PAYMENT, cost = "15"),
            ),
        )
        repo.addDeliveryPlan(p)
        val event = repo.events.single()
        val eventId = event.id
        assertTrue(repo.togglePayment(eventId, LocalDate.of(2026, 12, 27)))
        assertTrue(repo.events.none { it.id == eventId })
        val day = repo.deliveryPlanById(p.id)!!.day(date, DeliveryKind.PAYMENT)!!
        assertTrue(day.done)
        val record = repo.archiveRecords().single()
        assertEquals(DeliveryKind.PAYMENT, record.kind)
        assertEquals(eventId, record.sourceEventId)
        assertEquals("15", record.cost)
    }

    @Test
    fun `linked payment uses plan day date even when paid on another day`() {
        val (_, repo) = repository()
        val planDate = "2026-01-05"
        val p = plan(
            history = true,
            days = mutableListOf(
                DeliveryDay(date = planDate, kind = DeliveryKind.PAYMENT, cost = "5"),
            ),
        )
        repo.addDeliveryPlan(p)
        val event = repo.events.single()
        val today = LocalDate.now()
        assertTrue(repo.togglePayment(event.id, today))
        val day = repo.deliveryPlanById(p.id)!!.day(planDate, DeliveryKind.PAYMENT)!!
        assertTrue(day.done)
        assertEquals(today.toString(), repo.archiveRecords().single().paidOn)
        assertEquals(planDate, repo.archiveRecords().single().dueDate)
    }

    @Test
    fun `corrupt deliveries file blocks writes and is kept`() {
        val (store, repo) = repository()
        val file = File(store.dataDir, "deliveries.json")
        file.writeText("{битый json", Charsets.UTF_8)
        repo.load()
        assertTrue(repo.loadErrors.any { it.startsWith("deliveries.json") })
        val before = file.readText(Charsets.UTF_8)
        var thrown = false
        try {
            repo.addDeliveryPlan(plan(days = mutableListOf(DeliveryDay(date = "2026-12-26"))))
        } catch (e: StoreWriteException) {
            thrown = true
        }
        assertTrue(thrown)
        assertEquals(before, file.readText(Charsets.UTF_8))
    }

    @Test
    fun `legacy top level array loads and saves object`() {
        val (store, repo) = repository()
        File(store.dataDir, "deliveries.json").writeText(
            """[{"id":"p1","title":"Старый","days":[{"date":"2026-12-26","kind":"usage"}]}]""",
            Charsets.UTF_8,
        )
        repo.load()
        assertEquals(1, repo.deliveryPlans().size)
        assertEquals("Старый", repo.deliveryPlans().single().title)
        val p = repo.deliveryPlans().single()
        p.title = "Обновлённый"
        repo.updateDeliveryPlan(p)
        val saved = JsonParser.parseString(store.file("deliveries.json").readText()).asJsonObject
        assertEquals("Обновлённый", saved.getAsJsonArray("plans")[0].asJsonObject.get("title").asString)
    }
}
