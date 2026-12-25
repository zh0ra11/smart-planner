package ru.smartplanner.mobile.sync

import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonNull
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import java.security.MessageDigest
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.boolOr
import ru.smartplanner.mobile.data.intOr
import ru.smartplanner.mobile.data.stringListOrNull
import ru.smartplanner.mobile.data.stringOrNull
import ru.smartplanner.mobile.domain.TimeCalc

/** Снимок телефона собрать нельзя (битый/нечитаемый файл) — sync не начинается. */
class SyncSnapshotException(val fileName: String, reason: String) :
    Exception("$fileName: $reason")

/** Ответ сервера с кодом вне 2xx или полем ``error``; текст сервера — как есть. */
class SyncServerException(val status: Int, message: String) : Exception(message)

/** Сеть/таймаут — сервер не ответил корректным HTTP. */
class SyncNetworkException(message: String, cause: Throwable? = null) :
    Exception(message, cause)

/** Старый ПК без proof/status: автосинхронизация недоступна, ручная работает. */
class SyncAutoUnsupportedException(message: String) : Exception(message)

/** Ответ ПК на /v1/ping; proof — HMAC-SHA256(sha256hex(token), nonce) для авто. */
data class PingInfo(
    val app: String,
    val version: String,
    val proof: String? = null,
)

/** Ответ /v1/status: ревизия данных ПК и признак изменения. */
data class StatusInfo(val rev: String, val changed: Boolean)

/** Ответ ПК на UDP-поиск (``SMARTPLANNER_DISCOVER_V1``). */
data class Discovered(val host: String, val port: Int, val name: String) {
    val url: String get() = "http://$host:$port"
}

data class PairResult(
    val token: String,
    val deviceId: String,
    val warnings: List<String>,
)

/** Счётчики merge по одному файлу: {added, updated, deleted, conflicts}. */
data class FileCount(
    val added: Int = 0,
    val updated: Int = 0,
    val deleted: Int = 0,
    val conflicts: Int = 0,
)

data class SyncResponse(
    val syncId: String,
    val files: Map<String, JsonElement>,
    val summary: Map<String, FileCount>,
    val conflicts: Int,
    val warnings: List<String>,
    /** Список мировых часов ПК (``world_clocks``), если ПК его прислал. */
    val worldClocks: List<String> = emptyList(),
    /** Ревизия данных ПК после merge (SHA-256), пусто у старого ПК. */
    val rev: String = "",
)

/** written — реально изменённые файлы; unchanged — совпали байт-в-байт. */
class ApplyReport(
    val written: List<String>,
    val skipped: List<String>,
    val unchanged: List<String> = emptyList(),
)

/**
 * Чистые (без Android) функции протокола v1 из ``src/sync_server.py``:
 * сериализация запросов, разбор ответов/ошибок, сборка снимка из
 * [JsonStore] и применение ответа. Тесты — JVM, без HTTP-сервера.
 *
 * Токен передаётся только в заголовке ``Authorization: Bearer`` — его нет
 * в телах запросов и в текстах исключений.
 */
object SyncApi {

    /** Файлы двусторонней синхронизации (TWO_WAY_FILES сервера). */
    val SYNC_FILES: List<String> = listOf(
        "events.json",
        "notes.json",
        "deliveries.json",
        "payment_archive.json",
    )

    private val SAFE_NAME = Regex("^[A-Za-z0-9_.\\-]+\\.json$")

    /**
     * Безопасное имя файла данных: без слэшей, только ``.json``;
     * служебные ``settings*.json`` и копии ``*.bak-*``/``*.corrupt-*``
     * из ответа сервера не применяются.
     */
    fun isSafeFileName(name: String): Boolean =
        SAFE_NAME.matches(name) &&
            name != "settings.json" &&
            name != "settings.mobile.json" &&
            !name.contains(".bak-") &&
            !name.contains(".corrupt-")

    /**
     * Снимок четырёх файлов синхронизации: нет файла → null; битый JSON →
     * [SyncSnapshotException] (файл на диске не трогается, синхронизация
     * не начинается).
     */
    fun buildSnapshot(store: JsonStore): Map<String, JsonObject?> {
        val out = LinkedHashMap<String, JsonObject?>()
        for (name in SYNC_FILES) {
            if (!store.exists(name)) {
                out[name] = null
                continue
            }
            val text = runCatching { String(store.readBytes(name), Charsets.UTF_8) }
                .getOrElse { throw SyncSnapshotException(name, "файл не читается") }
            val parsed = runCatching { JsonParser.parseString(text) }
                .getOrNull()
            if (parsed == null || !parsed.isJsonObject) {
                throw SyncSnapshotException(name, "битый JSON — почините или удалите файл")
            }
            out[name] = parsed.asJsonObject
        }
        return out
    }

    fun pairRequestBody(code: String, deviceName: String, clientTime: String): JsonObject {
        val body = JsonObject()
        body.addProperty("code", code)
        body.addProperty("device_name", deviceName)
        body.addProperty("client_time", clientTime)
        return body
    }

    /**
     * Тело ``/v1/sync``: ``{sync_id, files: {…|null}, client_time}``.
     * null-значения (режим «Заменить телефон данными ПК») пишутся как
     * JSON-null — сервер тогда возвращает снимок ПК без изменений.
     */
    fun syncRequestBody(
        syncId: String,
        files: Map<String, JsonObject?>,
        clientTime: String,
        appliedSyncId: String? = null,
        origin: String? = null,
    ): JsonObject {
        val body = JsonObject()
        body.addProperty("sync_id", syncId)
        val filesObject = JsonObject()
        for ((name, value) in files) {
            if (value == null) filesObject.add(name, JsonNull.INSTANCE)
            else filesObject.add(name, value)
        }
        body.add("files", filesObject)
        body.addProperty("client_time", clientTime)
        if (appliedSyncId != null) {
            body.addProperty("applied_sync_id", appliedSyncId)
        }
        if (origin != null) {
            body.addProperty("origin", origin)
        }
        return body
    }

    /** Разбор тела ответа: не JSON-объект или поле ``error`` → исключение. */
    fun requireObject(text: String, status: Int): JsonObject {
        val element = runCatching { JsonParser.parseString(text) }.getOrNull()
        if (element == null || !element.isJsonObject) {
            throw SyncServerException(status, "Некорректный ответ сервера (HTTP $status)")
        }
        val obj = element.asJsonObject
        val error = obj.stringOrNull("error")
        if (error != null) {
            throw SyncServerException(status, error)
        }
        return obj
    }

    fun parsePingResponse(json: JsonObject): PingInfo = PingInfo(
        app = json.stringOrNull("app") ?: "",
        version = json.stringOrNull("version") ?: "",
        proof = json.stringOrNull("proof"),
    )

    fun parseStatusResponse(json: JsonObject): StatusInfo = StatusInfo(
        rev = json.stringOrNull("rev") ?: "",
        changed = json.boolOr("changed", false),
    )

    /**
     * Проверка proof из ``/v1/ping``: HMAC-SHA256(sha256hex(token), nonce)
     * в hex. Защищает от чужого устройства на сохранённом IP: без токена
     * доказательство не подделать.
     */
    fun verifyPingProof(token: String, nonce: String, proof: String): Boolean {
        if (token.isEmpty() || nonce.isEmpty() || proof.isEmpty()) return false
        return runCatching {
            val key = sha256Hex(token).toByteArray(Charsets.US_ASCII)
            val mac = Mac.getInstance("HmacSHA256")
            mac.init(SecretKeySpec(key, "HmacSHA256"))
            val expected = mac.doFinal(nonce.toByteArray(Charsets.US_ASCII))
            val expectedHex = expected.joinToString("") { "%02x".format(it) }
            MessageDigest.isEqual(
                expectedHex.toByteArray(Charsets.US_ASCII),
                proof.lowercase().toByteArray(Charsets.US_ASCII),
            )
        }.getOrDefault(false)
    }

    private fun sha256Hex(text: String): String {
        val digest = MessageDigest.getInstance("SHA-256")
            .digest(text.toByteArray(Charsets.UTF_8))
        return digest.joinToString("") { "%02x".format(it) }
    }

    /**
     * Разбор UDP-ответа поиска ПК: ``{service:"smartplanner", version:1,
     * port:<1..65535>, name:"<hostname>"}``. Чужой/битый пакет → null.
     */
    fun parseDiscoveryResponse(text: String, host: String): Discovered? {
        if (host.isBlank()) return null
        val element = runCatching { JsonParser.parseString(text) }.getOrNull() ?: return null
        if (!element.isJsonObject) return null
        val json = element.asJsonObject
        if (json.stringOrNull("service") != "smartplanner") return null
        val versionElement = json.get("version")
        if (versionElement == null || !versionElement.isJsonPrimitive ||
            !versionElement.asJsonPrimitive.isNumber
        ) return null
        if (runCatching { versionElement.asInt }.getOrNull() != 1) return null
        val portElement = json.get("port") ?: return null
        if (!portElement.isJsonPrimitive || !portElement.asJsonPrimitive.isNumber) return null
        val port = runCatching { portElement.asInt }.getOrNull() ?: return null
        if (port !in 1..65535) return null
        val name = json.stringOrNull("name")?.trim().orEmpty().ifEmpty { "PC" }
        return Discovered(host = host, port = port, name = name.take(80))
    }

    fun parsePairResponse(json: JsonObject): PairResult {
        val token = json.stringOrNull("token")
            ?: throw SyncServerException(200, "В ответе пары нет token")
        return PairResult(
            token = token,
            deviceId = json.stringOrNull("device_id") ?: "",
            warnings = json.stringListOrNull("warnings"),
        )
    }

    /** Ответ ``/v1/sync``; summary/conflicts/warnings разбираются безопасно. */
    fun parseSyncResponse(json: JsonObject): SyncResponse {
        val files = LinkedHashMap<String, JsonElement>()
        (json.get("files") as? JsonObject)?.entrySet()?.forEach { (name, value) ->
            if (isSafeFileName(name) && value != null && value.isJsonObject) {
                files[name] = value
            }
        }
        val summary = LinkedHashMap<String, FileCount>()
        (json.get("summary") as? JsonObject)?.entrySet()?.forEach { (name, value) ->
            if (value != null && value.isJsonObject) {
                val counters = value.asJsonObject
                summary[name] = FileCount(
                    added = counters.intOr("added", 0),
                    updated = counters.intOr("updated", 0),
                    deleted = counters.intOr("deleted", 0),
                    conflicts = counters.intOr("conflicts", 0),
                )
            }
        }
        var conflicts = (json.get("conflicts") as? com.google.gson.JsonArray)?.size() ?: 0
        if (conflicts == 0) {
            conflicts = summary.values.sumOf { it.conflicts }
        }
        return SyncResponse(
            syncId = json.stringOrNull("sync_id") ?: "",
            files = files,
            summary = summary,
            conflicts = conflicts,
            warnings = json.stringListOrNull("warnings"),
            worldClocks = parseWorldClocks(json),
            rev = json.stringOrNull("rev") ?: "",
        )
    }

    /**
     * Разбор ``world_clocks`` из ответа ПК: только непустые строки с
     * поддерживаемым поясом (IANA или ``fixed:<секунды>:<город>``), без
     * повторов, не больше 100. Битые элементы пропускаются поштучно.
     */
    fun parseWorldClocks(json: JsonObject): List<String> {
        val array = json.get("world_clocks") as? JsonArray ?: return emptyList()
        val out = ArrayList<String>()
        val seen = HashSet<String>()
        for (element in array) {
            if (element == null || !element.isJsonPrimitive ||
                !element.asJsonPrimitive.isString
            ) continue
            val value = element.asString.trim()
            if (!TimeCalc.isValidClockId(value)) continue
            if (seen.add(value)) out.add(value)
            if (out.size >= 100) break
        }
        return out
    }

    /**
     * Применение ответа: безопасные JSON-объекты пишутся атомарно с
     * бэкапом ([JsonStore.writeBytes]); null/небезопасные имена пропускаются.
     */
    fun applyFiles(store: JsonStore, files: Map<String, JsonElement>): ApplyReport {
        val written = ArrayList<String>()
        val skipped = ArrayList<String>()
        val unchanged = ArrayList<String>()
        for ((name, value) in files) {
            if (!isSafeFileName(name) || value.isJsonNull || !value.isJsonObject) {
                skipped.add(name)
                continue
            }
            val bytes = JsonStore.GSON.toJson(value.asJsonObject).toByteArray(Charsets.UTF_8)
            // Совпадающий файл не перезаписываем: без лишнего бэкапа, диска
            // и ложного сигнала «данные изменились» для UI/напоминаний.
            if (store.exists(name)) {
                val old = runCatching { store.readBytes(name) }.getOrNull()
                if (old != null && old.contentEquals(bytes)) {
                    unchanged.add(name)
                    continue
                }
            }
            store.writeBytes(name, bytes, backup = true)
            written.add(name)
        }
        return ApplyReport(written, skipped, unchanged)
    }

    /** Краткая строка summary для UI: ``events +2 ~1 -0 · notes +0 ~1 -0``. */
    fun formatSummary(summary: Map<String, FileCount>): String? {
        if (summary.isEmpty()) return null
        val line = summary.entries.joinToString(" · ") { (name, count) ->
            val short = name.removeSuffix(".json")
            "$short +${count.added} ~${count.updated} -${count.deleted}"
        }
        return line
    }
}
