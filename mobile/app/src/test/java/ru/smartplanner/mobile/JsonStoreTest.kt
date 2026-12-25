package ru.smartplanner.mobile

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.Note
import ru.smartplanner.mobile.data.SmartPlannerRepository
import ru.smartplanner.mobile.data.SpBundle
import ru.smartplanner.mobile.data.StoreReadException
import ru.smartplanner.mobile.data.EventFile
import java.io.File
import java.io.FileOutputStream
import java.time.LocalDate

/** JsonStore: атомарная запись, бэкапы, повреждённый файл без перезаписи. */
class JsonStoreTest {

    @get:Rule
    val tmp = TemporaryFolder()

    private fun store(): JsonStore = JsonStore(tmp.newFolder("data"))

    private fun obj(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    @Test
    fun `write then read keeps content`() {
        val s = store()
        s.writeJson("events.json", obj("""{"events": []}"""))
        val back = s.readJsonObject("events.json")!!
        assertEquals(obj("""{"events": []}"""), back)
        // Первая запись бэкапить не с чего.
        assertTrue(s.dataFileNames() == listOf("events.json"))
    }

    @Test
    fun `overwrite creates bak copy`() {
        val s = store()
        s.writeJson("events.json", obj("""{"events": [], "v": 1}"""))
        s.writeJson("events.json", obj("""{"events": [], "v": 2}"""))
        val backups = tmp.root.walkTopDown().filter {
            it.name.startsWith("events.json.bak-")
        }.toList()
        assertEquals(1, backups.size)
        val backup = JsonParser.parseString(
            backups.single().readText(Charsets.UTF_8)
        ).asJsonObject
        assertEquals(obj("""{"events": [], "v": 1}"""), backup)
        assertEquals(obj("""{"events": [], "v": 2}"""), s.readJsonObject("events.json")!!)
    }

    @Test
    fun `corrupt file is preserved and reported, not overwritten`() {
        val s = store()
        val broken = "{ not json"
        s.writeBytes("events.json", broken.toByteArray(Charsets.UTF_8), backup = false)
        val error = runCatching { s.readJsonObject("events.json") }
            .exceptionOrNull()
        assertTrue(error is StoreReadException)
        // Исходные байты на месте — хранилище не «починили» перезаписью.
        assertEquals(broken, File(s.dataDir, "events.json").readText(Charsets.UTF_8))
        // Рядом создана копия .corrupt-…
        val copies = s.dataDir.listFiles()?.filter { it.name.contains(".corrupt-") }
        assertEquals(1, copies?.size)
    }

    @Test
    fun `tmp file is removed after successful write`() {
        val s = store()
        s.writeJson("notes.json", obj("""{"notes": []}"""))
        assertFalse(File(s.dataDir, "notes.json.tmp").exists())
    }
}

/** .sp bundle: все JSON-файлы round-trip'ятся, неизвестные — побайтно. */
class SpBundleTest {

    @get:Rule
    val tmp = TemporaryFolder()

    @Test
    fun `export then import preserves known and unknown files byte-for-byte`() {
        val source = JsonStore(tmp.newFolder("src"))
        source.writeJson(
            "events.json",
            obj("""{"events": [{"id": "e1", "title": "Тест"}], "migrations": ["payments-1"]}"""),
        )
        source.writeJson("notes.json", obj("""{"notes": []}"""))
        // Неизвестные файлы — побайтно, включая unusual formatting.
        val deliveriesRaw = "{\n  \"plans\": [ {\"id\":\"d1\",\"odd\":1.5} ]\n}\n"
        source.writeBytes("deliveries.json", deliveriesRaw.toByteArray(Charsets.UTF_8), backup = false)
        source.writeBytes("payment_archive.json", "{\"records\": []}".toByteArray(), backup = false)

        val zip = File(tmp.root, "bundle.sp")
        SpBundle.export(source, zip)

        val target = JsonStore(tmp.newFolder("dst"))
        val result = SpBundle.import(target, zip)
        assertTrue(result.imported.containsAll(listOf("events.json", "notes.json", "deliveries.json", "payment_archive.json")))
        // Неизвестный файл вернулся без изменений.
        assertEquals(deliveriesRaw, String(target.readBytes("deliveries.json"), Charsets.UTF_8))
        val events = target.readJsonObject("events.json")!!
        assertEquals("payments-1", events.getAsJsonArray("migrations")[0].asString)
    }

    @Test
    fun `settings json is skipped on import`() {
        val source = JsonStore(tmp.newFolder("src2"))
        source.writeBytes("settings.json", "{\"desktop\": true}".toByteArray(), backup = false)
        val zip = File(tmp.root, "bundle2.sp")
        SpBundle.export(source, zip)
        val target = JsonStore(tmp.newFolder("dst2"))
        val result = SpBundle.import(target, zip)
        assertTrue(result.skipped.contains("settings.json"))
        assertFalse(target.exists("settings.json"))
    }

    @Test
    fun `broken json in bundle aborts import without writing`() {
        val source = JsonStore(tmp.newFolder("src3"))
        source.writeJson("events.json", obj("""{"events": []}"""))
        val zip = File(tmp.root, "bundle3.sp")
        SpBundle.export(source, zip)
        // Подменим содержимое на битое, переупаковав вручную.
        java.util.zip.ZipOutputStream(FileOutputStream(zip)).use { out ->
            out.putNextEntry(java.util.zip.ZipEntry("data/events.json"))
            out.write("{ broken".toByteArray(Charsets.UTF_8))
            out.closeEntry()
        }
        val target = JsonStore(tmp.newFolder("dst3"))
        val error = runCatching { SpBundle.import(target, zip) }.exceptionOrNull()
        assertTrue(error is StoreReadException)
        assertFalse(target.exists("events.json"))
    }

    @Test
    fun `stream export import round trip`() {
        val source = JsonStore(tmp.newFolder("src4"))
        source.writeJson("events.json", obj("""{"events": [{"id": "s", "title": "Ток"}]}"""))
        source.writeBytes("holidays.json", "{\"holidays\": []}".toByteArray(), backup = false)
        val out = java.io.ByteArrayOutputStream()
        SpBundle.export(source, out, "bundle.sp")

        val target = JsonStore(tmp.newFolder("dst4"))
        val result = SpBundle.import(
            target, java.io.ByteArrayInputStream(out.toByteArray()), "bundle.sp",
        )
        assertEquals(listOf("events.json", "holidays.json"), result.imported)
        assertEquals("{\"holidays\": []}", String(target.readBytes("holidays.json")))
        assertEquals("s", target.readJsonObject("events.json")!!
            .getAsJsonArray("events")[0].asJsonObject.get("id").asString)
    }

    private fun obj(text: String): JsonObject = JsonParser.parseString(text).asJsonObject
}
