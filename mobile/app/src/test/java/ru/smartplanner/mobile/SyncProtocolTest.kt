package ru.smartplanner.mobile

import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.sync.SyncApi
import ru.smartplanner.mobile.sync.SyncClient
import ru.smartplanner.mobile.sync.SyncServerException
import ru.smartplanner.mobile.sync.SyncSnapshotException
import java.io.File

/**
 * Протокол v1 (чистые функции, без HTTP-сервера): запросы/ответы,
 * фильтрация имён, снимок из JsonStore и применение ответа.
 */
class SyncProtocolTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun obj(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    private fun store(): JsonStore = JsonStore(tmp.newFolder("data-" + System.nanoTime()))

    // ─── Запросы ─────────────────────────────────────────────────────────────

    @Test
    fun `pair request has code device_name client_time`() {
        val body = SyncApi.pairRequestBody("123456", "P60 Pro", "2026-12-25T10:00:00")
        assertEquals("123456", body.get("code").asString)
        assertEquals("P60 Pro", body.get("device_name").asString)
        assertEquals("2026-12-25T10:00:00", body.get("client_time").asString)
        // Токена в теле пары нет по определению.
        assertFalse(body.has("token"))
    }

    @Test
    fun `sync request keeps null files as JSON null`() {
        val files = mapOf(
            "events.json" to obj("""{"events": []}"""),
            "notes.json" to null,
        )
        val body = SyncApi.syncRequestBody("sync-42", files, "2026-12-25T10:00:00")
        assertEquals("sync-42", body.get("sync_id").asString)
        assertEquals("2026-12-25T10:00:00", body.get("client_time").asString)
        val sent = body.getAsJsonObject("files")
        assertEquals(obj("""{"events": []}"""), sent.get("events.json"))
        assertTrue(sent.get("notes.json").isJsonNull)
        // Токен не в теле (только в заголовке Authorization).
        assertFalse(body.has("token"))
    }

    // ─── Разбор ответов ──────────────────────────────────────────────────────

    @Test
    fun `requireObject passes objects and surfaces server error text`() {
        val ok = SyncApi.requireObject("""{"token": "abc"}""", 200)
        assertEquals("abc", ok.get("token").asString)

        val failure = runCatching {
            SyncApi.requireObject("""{"error": "Код сгорел, введите новый"}""", 403)
        }.exceptionOrNull()
        assertTrue(failure is SyncServerException)
        assertEquals("Код сгорел, введите новый", failure?.message)
        assertEquals(403, (failure as SyncServerException).status)

        // Мусор вместо JSON — тоже ошибка, не тихий успех.
        assertTrue(
            runCatching { SyncApi.requireObject("не json", 200) }
                .exceptionOrNull() is SyncServerException,
        )
        assertTrue(
            runCatching { SyncApi.requireObject("[1,2]", 200) }
                .exceptionOrNull() is SyncServerException,
        )
    }

    @Test
    fun `pair response parses warnings and rejects missing token`() {
        val result = SyncApi.parsePairResponse(
            obj("""{"token": "t1", "device_id": "d1", "warnings": ["время расходится"]}"""),
        )
        assertEquals("t1", result.token)
        assertEquals("d1", result.deviceId)
        assertEquals(listOf("время расходится"), result.warnings)

        assertTrue(
            runCatching { SyncApi.parsePairResponse(obj("""{"device_id": "d1"}""")) }
                .exceptionOrNull() is SyncServerException,
        )
    }

    @Test
    fun `sync response filters files and parses summary safely`() {
        val response = SyncApi.parseSyncResponse(
            obj(
                """
                {
                  "sync_id": "s1",
                  "files": {
                    "events.json": {"events": [{"id": "e1"}], "migrations": ["payments-1"]},
                    "notes.json": {"notes": []},
                    "holidays.json": {"version": 2},
                    "settings.json": {"desktop": true},
                    "events.json.bak-20260101-000000": {},
                    "../evil.json": {},
                    "data/x.json": {}
                  },
                  "summary": {
                    "events.json": {"added": 2, "updated": 1, "deleted": 0, "conflicts": 1},
                    "notes.json": "мусор вместо объекта",
                    "garbage": {"added": "не число"}
                  },
                  "conflicts": [{"kind": "updated_at_lww", "id": "e1"}],
                  "warnings": ["Время телефона отличается"],
                  "world_clocks": ["Europe/Minsk", "Asia/Tokyo", "bad zone", 5, "Europe/Minsk"]
                }
                """.trimIndent(),
            ),
        )
        assertEquals("s1", response.syncId)
        // Опасные и служебные имена отсекаются, остальные — как есть.
        assertEquals(listOf("events.json", "notes.json", "holidays.json"), response.files.keys.toList())
        assertEquals(2, response.summary["events.json"]?.added)
        assertEquals(1, response.summary["events.json"]?.conflicts)
        // notes.json со «мусором» вместо объекта — summary не падает.
        assertFalse(response.summary.containsKey("notes.json"))
        // garbage.intOr("added") не число → 0, без исключения.
        assertEquals(0, response.summary["garbage"]?.added)
        assertEquals(1, response.conflicts)
        assertEquals(listOf("Время телефона отличается"), response.warnings)
        assertEquals(listOf("Europe/Minsk", "Asia/Tokyo"), response.worldClocks)
    }

    @Test
    fun `world clocks parser accepts iana and fixed ids only`() {
        val parsed = SyncApi.parseWorldClocks(
            obj(
                """
                {"world_clocks": [
                  " Europe/Minsk ", "fixed:7200:Минск", "UTC", "bad", "", null, 1,
                  "Europe/Minsk", "America/New_York"
                ]}
                """.trimIndent(),
            ),
        )
        assertEquals(
            listOf("Europe/Minsk", "fixed:7200:Минск", "UTC", "America/New_York"),
            parsed,
        )
        assertEquals(emptyList<String>(), SyncApi.parseWorldClocks(obj("""{"x": 1}""")))
        assertEquals(emptyList<String>(), SyncApi.parseWorldClocks(obj("""{"world_clocks": "нет"}""")))
    }

    // ─── Имена файлов ────────────────────────────────────────────────────────

    @Test
    fun `safe file names`() {
        assertTrue(SyncApi.isSafeFileName("events.json"))
        assertTrue(SyncApi.isSafeFileName("payment_archive.json"))
        assertTrue(SyncApi.isSafeFileName("holidays.json"))
        assertTrue(SyncApi.isSafeFileName("deliveries.json"))
        assertFalse(SyncApi.isSafeFileName("settings.json"))
        assertFalse(SyncApi.isSafeFileName("settings.mobile.json"))
        assertFalse(SyncApi.isSafeFileName("events.json.bak-20260101-000000"))
        assertFalse(SyncApi.isSafeFileName("notes.json.corrupt-20260101-000000"))
        assertFalse(SyncApi.isSafeFileName("../evil.json"))
        assertFalse(SyncApi.isSafeFileName("data/x.json"))
        assertFalse(SyncApi.isSafeFileName("no-extension"))
        assertFalse(SyncApi.isSafeFileName("events.JSON"))
        assertFalse(SyncApi.isSafeFileName(""))
    }

    // ─── Снимок ──────────────────────────────────────────────────────────────

    @Test
    fun `snapshot maps files, missing becomes null, unknown files are not sent`() {
        val s = store()
        s.writeJson("events.json", obj("""{"events": [{"id": "e1"}]}"""))
        s.writeJson("notes.json", obj("""{"notes": []}"""))
        s.writeBytes("holidays.json", "{\"version\": 1}".toByteArray(), backup = false)

        val snapshot = SyncApi.buildSnapshot(s)
        assertEquals(SyncApi.SYNC_FILES, snapshot.keys.toList())
        assertNotNull(snapshot["events.json"])
        assertNotNull(snapshot["notes.json"])
        assertNull(snapshot["deliveries.json"])
        assertNull(snapshot["payment_archive.json"])
    }

    @Test
    fun `broken file aborts snapshot and leaves it untouched`() {
        val s = store()
        s.writeBytes("events.json", "{ это не json".toByteArray(Charsets.UTF_8), backup = false)
        val before = File(s.dataDir, "events.json").readText(Charsets.UTF_8)

        val failure = runCatching { SyncApi.buildSnapshot(s) }.exceptionOrNull()
        assertTrue(failure is SyncSnapshotException)
        assertEquals("events.json", (failure as SyncSnapshotException).fileName)
        // Файл не перезаписан, служебных копий не создано.
        assertEquals(before, File(s.dataDir, "events.json").readText(Charsets.UTF_8))
        assertEquals(listOf("events.json"), s.dataDir.list()?.sorted())
    }

    @Test
    fun `array root counts as broken for snapshot`() {
        val s = store()
        s.writeBytes("notes.json", "[1, 2]".toByteArray(), backup = false)
        assertTrue(
            runCatching { SyncApi.buildSnapshot(s) }.exceptionOrNull() is SyncSnapshotException,
        )
    }

    // ─── Применение ответа ───────────────────────────────────────────────────

    @Test
    fun `apply writes safe files with backup and ignores the rest`() {
        val s = store()
        s.writeJson("events.json", obj("""{"events": [{"id": "old"}]}"""))
        s.writeBytes("templates.json", "{\"untouched\": true}".toByteArray(), backup = false)

        val files = mapOf<String, JsonElement>(
            "events.json" to obj("""{"events": [{"id": "new"}]}"""),
            "notes.json" to obj("""{"notes": [{"id": "n1"}]}"""),
            "holidays.json" to obj("""{"version": 9}"""),
            "settings.json" to obj("""{"desktop": true}"""),
            "broken" to obj("""{"x": 1}"""),
            "skip.json" to JsonParser.parseString("null"),
        )
        val report = SyncApi.applyFiles(s, files)

        assertEquals(listOf("events.json", "notes.json", "holidays.json"), report.written)
        assertEquals(listOf("settings.json", "broken", "skip.json"), report.skipped)
        // Снимок применён.
        assertEquals(
            "new",
            s.readJsonObject("events.json")!!.getAsJsonArray("events")[0]
                .asJsonObject.get("id").asString,
        )
        assertEquals(9, s.readJsonObject("holidays.json")!!.get("version").asInt)
        // Перезаписанный файл имеет бэкап; неучастники не тронуты.
        val backups = s.dataDir.list()?.filter { it.startsWith("events.json.bak-") }
        assertEquals(1, backups?.size)
        assertFalse(s.exists("settings.json"))
        assertEquals("{\"untouched\": true}", String(s.readBytes("templates.json")))
    }

    @Test
    fun `applied snapshot round-trips through repository`() {
        val s = store()
        SyncApi.applyFiles(
            s,
            mapOf(
                "events.json" to obj(
                    """
                    {"events": [{"id": "e1", "title": "От ПК", "date": "2026-04-01",
                      "future_field": {"x": 1}, "recurrence": "every_calendar:1m"}]}
                    """.trimIndent(),
                ),
            ),
        )
        val repo = ru.smartplanner.mobile.data.SmartPlannerRepository(s)
        repo.load()
        val event = repo.eventById("e1")
        assertNotNull(event)
        assertEquals("От ПК", event!!.title)
        assertEquals("every_calendar:1m", event.recurrence)
        // Неизвестное поле пережило применение ответа.
        assertEquals(obj("""{"x": 1}"""), event.toJson().get("future_field"))
        assertTrue(repo.loadErrors.isEmpty())
    }

    // ─── Summary ─────────────────────────────────────────────────────────────

    @Test
    fun `format summary is short and locale-free`() {
        assertNull(SyncApi.formatSummary(emptyMap()))
        val line = SyncApi.formatSummary(
            linkedMapOf(
                "events.json" to ru.smartplanner.mobile.sync.FileCount(2, 1, 0, 1),
                "notes.json" to ru.smartplanner.mobile.sync.FileCount(0, 3, 1, 0),
            ),
        )
        assertEquals("events +2 ~1 -0 · notes +0 ~3 -1", line)
    }

    // ─── Ввод адреса и автопоиск ПК ──────────────────────────────────────────

    @Test
    fun `normalize base url adds scheme and default port`() {
        assertEquals("http://192.168.1.10:8766", SyncClient.normalizeBaseUrl("192.168.1.10"))
        assertEquals(
            "http://192.168.1.10:8766",
            SyncClient.normalizeBaseUrl("http://192.168.1.10:8766/"),
        )
        assertEquals(
            "http://192.168.1.10:9000",
            SyncClient.normalizeBaseUrl("192.168.1.10:9000"),
        )
        assertEquals(
            "https://planner.local:8766",
            SyncClient.normalizeBaseUrl("https://planner.local/"),
        )
        assertEquals("http://[::1]:8766", SyncClient.normalizeBaseUrl("http://[::1]"))
        assertNull(SyncClient.normalizeBaseUrl("   "))
    }

    @Test
    fun `discovery response is parsed strictly`() {
        val good = SyncApi.parseDiscoveryResponse(
            """{"service":"smartplanner","version":1,"port":8766,"name":"DESKTOP-7"}""",
            "192.168.1.10",
        )
        assertNotNull(good)
        assertEquals("192.168.1.10", good!!.host)
        assertEquals(8766, good.port)
        assertEquals("DESKTOP-7", good.name)
        assertEquals("http://192.168.1.10:8766", good.url)

        // Без имени — подставляем PC, а не отбрасываем.
        val noName = SyncApi.parseDiscoveryResponse(
            """{"service":"smartplanner","version":1,"port":8766}""",
            "192.168.1.10",
        )
        assertEquals("PC", noName?.name)

        val bad = listOf(
            """{"service":"other","version":1,"port":8766,"name":"X"}""",
            """{"service":"smartplanner","version":2,"port":8766,"name":"X"}""",
            """{"service":"smartplanner","version":1,"port":0,"name":"X"}""",
            """{"service":"smartplanner","version":1,"port":"8766","name":"X"}""",
            """{"service":"smartplanner","version":1,"port":70000,"name":"X"}""",
            """not json""",
            """[]""",
        )
        for (text in bad) {
            assertNull(text, SyncApi.parseDiscoveryResponse(text, "192.168.1.10"))
        }
        assertNull(
            SyncApi.parseDiscoveryResponse(
                """{"service":"smartplanner","version":1,"port":8766,"name":"X"}""",
                "",
            ),
        )
    }

    // ─── Автосинхронизация: новые поля протокола (2026-12-25) ───────────────

    @Test
    fun `sync request carries applied_sync_id and origin`() {
        val body = SyncApi.syncRequestBody(
            "s1",
            mapOf("events.json" to obj("{\"events\": []}")),
            "2026-12-25T10:00:00",
            appliedSyncId = "",
            origin = "auto",
        )
        assertTrue(body.has("applied_sync_id"))
        assertEquals("", body.get("applied_sync_id").asString)
        assertEquals("auto", body.get("origin").asString)
        // Старый вызов без параметров не добавляет новых полей (совместимость).
        val legacy = SyncApi.syncRequestBody("s2", emptyMap(), "2026-12-25T10:00:00")
        assertFalse(legacy.has("applied_sync_id"))
        assertFalse(legacy.has("origin"))

        val second = SyncApi.syncRequestBody(
            "s3", emptyMap(), "t", appliedSyncId = "s2", origin = "manual",
        )
        assertEquals("s2", second.get("applied_sync_id").asString)
        assertEquals("manual", second.get("origin").asString)
    }

    @Test
    fun `ping proof verifies against token and nonce`() {
        val token = "tok123"
        val nonce = "a1b2c3d4"
        val proof = "fe82248a32cab033f52d673802e4089032233d3c5ff1b340571b6cacf14cc475"
        assertTrue(SyncApi.verifyPingProof(token, nonce, proof))
        assertTrue(SyncApi.verifyPingProof(token, nonce, proof.uppercase()))
        assertFalse(SyncApi.verifyPingProof("other", nonce, proof))
        assertFalse(SyncApi.verifyPingProof(token, "different", proof))
        assertFalse(SyncApi.verifyPingProof(token, nonce, "00" + proof.drop(2)))
        assertFalse(SyncApi.verifyPingProof("", nonce, proof))
        assertFalse(SyncApi.verifyPingProof(token, "", proof))
        assertFalse(SyncApi.verifyPingProof(token, nonce, "не hex"))

        val ping = SyncApi.parsePingResponse(
            obj("""{"app": "Smart Planner", "version": "1.4", "proof": "$proof"}"""),
        )
        assertEquals(proof, ping.proof)
        assertNull(SyncApi.parsePingResponse(obj("""{"app":"x","version":"1"}""")).proof)
    }

    @Test
    fun `status response parses rev and changed`() {
        val changed = SyncApi.parseStatusResponse(obj("""{"rev":"abc123","changed":true}"""))
        assertEquals("abc123", changed.rev)
        assertTrue(changed.changed)
        val same = SyncApi.parseStatusResponse(obj("""{"rev":"abc123","changed":false}"""))
        assertFalse(same.changed)
        val broken = SyncApi.parseStatusResponse(obj("""{"changed":"нет"}"""))
        assertEquals("", broken.rev)
        assertFalse(broken.changed)
    }

    @Test
    fun `sync response parses rev`() {
        val response = SyncApi.parseSyncResponse(
            obj("""{"sync_id":"s1","files":{},"summary":{},"rev":"r-1"}"""),
        )
        assertEquals("r-1", response.rev)
        assertEquals(
            "",
            SyncApi.parseSyncResponse(obj("""{"sync_id":"s1","files":{}}""")).rev,
        )
    }

    @Test
    fun `applyFiles skips identical files without backup`() {
        val s = store()
        s.writeJson("events.json", obj("""{"events":[{"id":"e1"}]}"""))
        val same = obj("""{"events":[{"id":"e1"}]}""")
        val report = SyncApi.applyFiles(s, mapOf("events.json" to same))
        assertTrue(report.written.isEmpty())
        assertEquals(listOf("events.json"), report.unchanged)
        val backups = s.dataDir.list()?.filter { it.startsWith("events.json.bak-") }
        assertTrue(backups.isNullOrEmpty())

        // Изменённый файл пишется и получает бэкап.
        val changed = obj("""{"events":[{"id":"e2"}]}""")
        val report2 = SyncApi.applyFiles(s, mapOf("events.json" to changed))
        assertEquals(listOf("events.json"), report2.written)
        val backups2 = s.dataDir.list()?.filter { it.startsWith("events.json.bak-") }
        assertEquals(1, backups2?.size)
    }
}
