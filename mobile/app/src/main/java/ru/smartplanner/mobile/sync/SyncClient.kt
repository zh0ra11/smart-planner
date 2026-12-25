package ru.smartplanner.mobile.sync

import com.google.gson.JsonObject
import ru.smartplanner.mobile.data.stringOrNull
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.NetworkInterface
import java.net.SocketTimeoutException
import java.net.URL
import java.net.URLEncoder

/**
 * HTTP-клиент протокола v1 на ``HttpURLConnection`` (без новых зависимостей).
 * Таймауты: connect 5 c, read 30 c. Токен — только в заголовке
 * ``Authorization: Bearer``; в тексты исключений он не попадает.
 * Ответы сервера (русские сообщения) показываются как есть.
 */
object SyncClient {

    private const val CONNECT_TIMEOUT_MS = 5_000
    private const val READ_TIMEOUT_MS = 30_000
    private const val LONG_POLL_READ_TIMEOUT_MS = 35_000

    /**
     * Ручка отмены запроса: правка на телефоне или уход в фон прерывают
     * long-poll через ``disconnect()`` (блокирующий read просыпается).
     */
    class RequestHandle {
        @Volatile
        var connection: HttpURLConnection? = null
        @Volatile
        var cancelled: Boolean = false
            private set

        fun attach(opened: HttpURLConnection?) {
            connection = opened
            if (cancelled && opened != null) runCatching { opened.disconnect() }
        }

        fun cancel() {
            cancelled = true
            runCatching { connection?.disconnect() }
        }
    }

    /** Порт HTTP-сервера синхронизации на ПК по умолчанию. */
    const val DEFAULT_PORT = 8766

    /** UDP-порт автопоиска ПК (совпадает с DISCOVERY_PORT в sync_server.py). */
    const val DISCOVERY_PORT = 8767
    private const val DISCOVERY_REQUEST = "SMARTPLANNER_DISCOVER_V1"
    private const val DISCOVERY_TIMEOUT_MS = 2_500L

    /**
     * Приводит ввод к ``http(s)://host:port`` без завершающего слэша;
     * без схемы добавляется ``http://`` (LAN, cleartext), без порта —
     * ``:8766``. null — ввод пуст.
     */
    fun normalizeBaseUrl(input: String): String? {
        var raw = input.trim()
        if (raw.isEmpty()) return null
        if (!raw.startsWith("http://", true) && !raw.startsWith("https://", true)) {
            raw = "http://$raw"
        }
        while (raw.endsWith("/")) raw = raw.substring(0, raw.length - 1)
        val schemeEnd = raw.indexOf("://") + 3
        val authority = raw.substring(schemeEnd).substringBefore("/")
        if (authority.isNotEmpty()) {
            val hostAndPort = if (authority.startsWith("[")) {
                authority.substringAfter(']', "")
            } else {
                authority
            }
            if (!hostAndPort.contains(':')) {
                raw = "$raw:$DEFAULT_PORT"
            }
        }
        return raw
    }

    /**
     * Автопоиск ПК в локальной сети: UDP-broadcast на 255.255.255.255:8767
     * (плюс широковещательные адреса активных интерфейсов), ожидание
     * ответа до ``timeoutMs``. Ошибки сети/таймаут — пустой список.
     */
    fun discover(timeoutMs: Long = DISCOVERY_TIMEOUT_MS): List<Discovered> {
        val found = LinkedHashMap<String, Discovered>()
        var socket: DatagramSocket? = null
        try {
            socket = DatagramSocket()
            socket.broadcast = true
            val payload = DISCOVERY_REQUEST.toByteArray(Charsets.US_ASCII)
            val targets = LinkedHashSet<InetAddress>()
            runCatching { targets.add(InetAddress.getByName("255.255.255.255")) }
            runCatching {
                val interfaces = NetworkInterface.getNetworkInterfaces()
                while (interfaces != null && interfaces.hasMoreElements()) {
                    val iface = interfaces.nextElement()
                    if (!iface.isUp || iface.isLoopback) continue
                    for (address in iface.interfaceAddresses) {
                        val broadcast = address.broadcast ?: continue
                        if (broadcast.address?.size == 4) targets.add(broadcast)
                    }
                }
            }
            if (targets.isEmpty()) return emptyList()
            for (target in targets) {
                runCatching {
                    socket.send(DatagramPacket(payload, payload.size, target, DISCOVERY_PORT))
                }
            }
            val deadline = System.currentTimeMillis() + timeoutMs.coerceAtLeast(100L)
            val buffer = ByteArray(2048)
            while (true) {
                val remaining = deadline - System.currentTimeMillis()
                if (remaining <= 0) break
                socket.soTimeout = remaining.coerceAtMost(500L).toInt()
                val packet = DatagramPacket(buffer, buffer.size)
                try {
                    socket.receive(packet)
                } catch (e: SocketTimeoutException) {
                    continue
                }
                val host = packet.address?.hostAddress ?: continue
                val text = String(packet.data, packet.offset, packet.length, Charsets.UTF_8)
                val discovered = SyncApi.parseDiscoveryResponse(text, host) ?: continue
                found.putIfAbsent("${discovered.host}:${discovered.port}", discovered)
            }
        } catch (e: Exception) {
            // Сеть недоступна / ошибка сокета — просто «не найден».
        } finally {
            runCatching { socket?.close() }
        }
        return found.values.toList()
    }

    fun ping(baseUrl: String, deviceId: String? = null, nonce: String? = null): PingInfo {
        val query = if (!deviceId.isNullOrEmpty() && !nonce.isNullOrEmpty()) {
            "?device=${enc(deviceId)}&nonce=${enc(nonce)}"
        } else {
            ""
        }
        val json = execute(baseUrl, "/v1/ping$query", "GET", body = null, bearer = null)
        return SyncApi.parsePingResponse(json)
    }

    /** Long-poll ревизии: держит соединение до 25 с (read timeout 35 с). */
    fun status(
        baseUrl: String,
        token: String,
        rev: String,
        waitSeconds: Int,
        handle: RequestHandle? = null,
    ): StatusInfo {
        val path = "/v1/status?rev=${enc(rev)}&wait=${waitSeconds.coerceIn(0, 25)}"
        val json = execute(
            baseUrl, path, "GET", body = null, bearer = token,
            readTimeoutMs = LONG_POLL_READ_TIMEOUT_MS, handle = handle,
        )
        return SyncApi.parseStatusResponse(json)
    }

    private fun enc(value: String): String =
        URLEncoder.encode(value, "UTF-8")

    fun pair(
        baseUrl: String,
        code: String,
        deviceName: String,
        clientTime: String,
    ): PairResult {
        val body = SyncApi.pairRequestBody(code, deviceName, clientTime)
        val json = execute(baseUrl, "/v1/pair", "POST", body, bearer = null)
        return SyncApi.parsePairResponse(json)
    }

    fun sync(baseUrl: String, token: String, payloadJson: String): SyncResponse {
        val json = execute(baseUrl, "/v1/sync", "POST", payloadJson, bearer = token)
        return SyncApi.parseSyncResponse(json)
    }

    fun sync(baseUrl: String, token: String, payload: JsonObject): SyncResponse =
        sync(baseUrl, token, ru.smartplanner.mobile.data.JsonStore.GSON.toJson(payload))

    /** Только список мировых часов ПК (GET /v1/world_clocks, без merge файлов). */
    fun worldClocks(baseUrl: String, token: String): List<String> {
        val json = execute(baseUrl, "/v1/world_clocks", "GET", body = null, bearer = token)
        return SyncApi.parseWorldClocks(json)
    }

    private fun execute(
        baseUrl: String,
        path: String,
        method: String,
        body: Any?,
        bearer: String?,
        readTimeoutMs: Int = READ_TIMEOUT_MS,
        handle: RequestHandle? = null,
    ): JsonObject {
        val base = normalizeBaseUrl(baseUrl)
            ?: throw SyncNetworkException("Пустой адрес сервера")
        val bodyText = when (body) {
            null -> null
            is JsonObject -> ru.smartplanner.mobile.data.JsonStore.GSON.toJson(body)
            is String -> body
            else -> body.toString()
        }
        val connection = try {
            val opened = URL(base + path).openConnection()
            if (opened !is HttpURLConnection) {
                throw SyncNetworkException("Неподдерживаемая схема URL")
            }
            opened.apply {
                requestMethod = method
                connectTimeout = CONNECT_TIMEOUT_MS
                readTimeout = readTimeoutMs
                setRequestProperty("Accept", "application/json")
                if (bodyText != null) {
                    doOutput = true
                    setRequestProperty(
                        "Content-Type", "application/json; charset=utf-8",
                    )
                }
                if (!bearer.isNullOrEmpty()) {
                    setRequestProperty("Authorization", "Bearer $bearer")
                }
            }
            if (handle != null) handle.attach(opened)
            opened
        } catch (e: SyncNetworkException) {
            throw e
        } catch (e: IOException) {
            throw SyncNetworkException("Нет связи с ${base}: ${e.message}", e)
        } catch (e: java.net.MalformedURLException) {
            throw SyncNetworkException("Неверный адрес: $base")
        }

        try {
            if (bodyText != null) {
                connection.outputStream.use { it.write(bodyText.toByteArray(Charsets.UTF_8)) }
            }
            val status = connection.responseCode
            val stream = if (status in 200..299) {
                connection.inputStream
            } else {
                connection.errorStream
            }
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            if (status !in 200..299) {
                val message = runCatching {
                    com.google.gson.JsonParser.parseString(text).asJsonObject
                        .stringOrNull("error")
                }.getOrNull()
                throw SyncServerException(status, message ?: "Ошибка HTTP $status")
            }
            return SyncApi.requireObject(text, status)
        } catch (e: SyncServerException) {
            throw e
        } catch (e: SyncNetworkException) {
            throw e
        } catch (e: SocketTimeoutException) {
            throw SyncNetworkException("Сервер не отвечает (таймаут)", e)
        } catch (e: IOException) {
            throw SyncNetworkException("Обрыв соединения с ПК", e)
        } finally {
            runCatching { connection.disconnect() }
            if (handle != null) handle.attach(null)
        }
    }
}
