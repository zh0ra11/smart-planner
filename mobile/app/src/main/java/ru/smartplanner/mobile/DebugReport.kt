package ru.smartplanner.mobile

import android.content.ContentValues
import android.content.Context
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.util.Log
import java.io.File
import java.io.IOException
import java.io.PrintWriter
import java.io.StringWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Диагностика для отладки на устройстве: txt-отчёт и журнал шагов запуска.
 *
 *  * [install] ставит обработчик необработанных исключений: при падении
 *    пишет полный stack trace + журнал в ``Download/smartplanner-crash-*.txt``
 *    (Android 10+, MediaStore, без разрешений) и во внутренний
 *    ``filesDir/crash-last.txt``;
 *  * [saveCurrentReport] — ручное сохранение отчёта из «Настроек» в
 *    ``Download/smartplanner-log-*.txt``;
 *  * на Android 8–9 (API 26–28) публичная папка «Загрузки» недоступна без
 *    разрешения, поэтому там отчёт пишется в app-specific каталог
 *    ``Android/data/<пакет>/files/Download``.
 *
 * Содержимое не содержит токенов и данных пользователя: только версия ОС,
 * модель устройства, версия приложения, журнал шагов и stack trace.
 */
object DebugReport {
    private const val TAG = "SmartPlanner"
    private const val INTERNAL_LOG = "debug.log"
    private const val LAST_CRASH = "crash-last.txt"
    private const val MAX_LOG_BYTES = 256 * 1024
    private const val MAX_LOG_TAIL = 64 * 1024

    @Volatile
    private var appContext: Context? = null

    @Volatile
    private var installed = false

    private val lock = Any()

    /** Ставит обработчик падений и запоминает контекст приложения. */
    fun install(context: Context) {
        val app = context.applicationContext
        appContext = app
        if (installed) return
        synchronized(lock) {
            if (installed) return
            val previous = Thread.getDefaultUncaughtExceptionHandler()
            Thread.setDefaultUncaughtExceptionHandler(CrashHandler(app, previous))
            installed = true
        }
        try {
            File(app.filesDir, INTERNAL_LOG).writeText("", Charsets.UTF_8)
        } catch (_: Throwable) {
        }
        log(app, "Application.onCreate")
    }

    /** Добавляет строку в журнал (файл ограничен 256 КБ). Никогда не бросает. */
    fun log(context: Context?, message: String) {
        val ctx = context?.applicationContext ?: appContext ?: return
        val safe = message.replace('\n', ' ')
        val line = "${timestamp()} $safe\n"
        synchronized(lock) {
            try {
                val file = File(ctx.filesDir, INTERNAL_LOG)
                if (file.exists() && file.length() > MAX_LOG_BYTES) {
                    file.writeText("", Charsets.UTF_8)
                }
                file.appendText(line, Charsets.UTF_8)
            } catch (_: Throwable) {
                // Журнал не должен мешать работе приложения.
            }
        }
        try {
            Log.i(TAG, safe)
        } catch (_: Throwable) {
        }
    }

    /**
     * Сохраняет текущий отчёт в «Загрузки»; возвращает путь для показа
     * пользователю или null, если записать не удалось.
     */
    fun saveCurrentReport(context: Context): String? {
        return try {
            val text = buildReport(context, null, null)
            val name = "smartplanner-log-${fileStamp()}.txt"
            saveToDownloads(context, name, text)
        } catch (e: Throwable) {
            log(context, "saveCurrentReport failed: ${e.javaClass.name}: ${e.message}")
            null
        }
    }

    /**
     * Записывает crash-отчёт при падении; возвращает путь/описание.
     * Вызывается из [CrashHandler] и может вызываться явно (например,
     * если ошибка поймана в Activity).
     */
    fun recordCrash(
        context: Context,
        error: Throwable,
        thread: Thread = Thread.currentThread(),
    ): String? {
        val app = context.applicationContext
        val report = buildReport(app, error, thread)
        try {
            File(app.filesDir, LAST_CRASH).writeText(report, Charsets.UTF_8)
        } catch (_: Throwable) {
        }
        return try {
            val name = "smartplanner-crash-${fileStamp()}.txt"
            saveToDownloads(app, name, report)
        } catch (e: Throwable) {
            log(app, "recordCrash save failed: ${e.javaClass.name}: ${e.message}")
            null
        }
    }

    private fun buildReport(
        context: Context,
        error: Throwable?,
        thread: Thread?,
    ): String {
        val out = StringBuilder()
        out.appendLine("Smart Planner debug report")
        out.appendLine("time=${timestamp()}")
        out.appendLine("manufacturer=${Build.MANUFACTURER}")
        out.appendLine("model=${Build.MODEL}")
        out.appendLine("device=${Build.DEVICE}")
        out.appendLine("android=${Build.VERSION.RELEASE} sdk=${Build.VERSION.SDK_INT}")
        out.appendLine("appVersion=${appVersion(context)}")
        out.appendLine("package=${context.packageName}")
        if (thread != null) {
            out.appendLine("thread=${thread.name} id=${thread.id}")
        }
        if (error != null) {
            out.appendLine()
            out.appendLine("=== exception ===")
            val writer = StringWriter()
            error.printStackTrace(PrintWriter(writer))
            out.appendLine(writer.toString())
        }
        val debugLog = readTail(File(context.filesDir, INTERNAL_LOG), MAX_LOG_TAIL)
        if (debugLog.isNotBlank()) {
            out.appendLine()
            out.appendLine("=== log ===")
            out.append(debugLog)
            if (!debugLog.endsWith("\n")) out.appendLine()
        }
        if (error == null) {
            val lastCrash = readTail(File(context.filesDir, LAST_CRASH), 16 * 1024)
            if (lastCrash.isNotBlank()) {
                out.appendLine()
                out.appendLine("=== last crash ===")
                out.append(lastCrash)
                if (!lastCrash.endsWith("\n")) out.appendLine()
            }
        }
        return out.toString()
    }

    private fun appVersion(context: Context): String {
        return try {
            val info = context.packageManager.getPackageInfo(context.packageName, 0)
            info.versionName ?: "?"
        } catch (_: Throwable) {
            "?"
        }
    }

    private fun readTail(file: File, maxBytes: Int): String {
        return try {
            if (!file.exists()) return ""
            val length = file.length()
            if (length <= maxBytes) {
                file.readText(Charsets.UTF_8)
            } else {
                val bytes = file.readBytes()
                String(bytes, bytes.size - maxBytes, maxBytes, Charsets.UTF_8)
            }
        } catch (_: Throwable) {
            ""
        }
    }

    /** Пишет текст в папку «Загрузки»; возвращает человекочитаемый путь. */
    private fun saveToDownloads(
        context: Context,
        fileName: String,
        text: String,
    ): String {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val resolver = context.contentResolver
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, fileName)
                put(MediaStore.Downloads.MIME_TYPE, "text/plain")
                put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS)
                put(MediaStore.Downloads.IS_PENDING, 1)
            }
            val collection = MediaStore.Downloads.EXTERNAL_CONTENT_URI
            val uri = resolver.insert(collection, values)
                ?: throw IOException("MediaStore вернул пустой Uri")
            try {
                val stream = resolver.openOutputStream(uri)
                    ?: throw IOException("нет потока записи MediaStore")
                stream.use { out ->
                    out.write(text.toByteArray(Charsets.UTF_8))
                    out.flush()
                }
            } catch (e: Throwable) {
                try {
                    resolver.delete(uri, null, null)
                } catch (_: Throwable) {
                }
                throw e
            }
            val done = ContentValues().apply {
                put(MediaStore.Downloads.IS_PENDING, 0)
            }
            resolver.update(uri, done, null, null)
            return "Download/$fileName"
        }
        val dir = context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)
            ?: File(context.filesDir, "Download")
        if (!dir.exists() && !dir.mkdirs()) {
            throw IOException("не создан каталог ${dir.absolutePath}")
        }
        val file = File(dir, fileName)
        file.writeText(text, Charsets.UTF_8)
        return file.absolutePath
    }

    private fun timestamp(): String =
        SimpleDateFormat("yyyy-MM-dd HH:mm:ss.SSS", Locale.US).format(Date())

    private fun fileStamp(): String =
        SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(Date())

    private class CrashHandler(
        private val context: Context,
        private val previous: Thread.UncaughtExceptionHandler?,
    ) : Thread.UncaughtExceptionHandler {
        override fun uncaughtException(thread: Thread, error: Throwable) {
            try {
                log(context, "CRASH ${error.javaClass.name}: ${error.message ?: ""}")
                recordCrash(context, error, thread)
            } catch (_: Throwable) {
                // Не мешаем стандартному обработчику.
            }
            if (previous != null && previous !is CrashHandler) {
                previous.uncaughtException(thread, error)
            } else {
                android.os.Process.killProcess(android.os.Process.myPid())
                kotlin.system.exitProcess(10)
            }
        }
    }
}
