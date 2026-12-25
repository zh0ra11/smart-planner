package ru.smartplanner.mobile.notifications

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import ru.smartplanner.mobile.DebugReport
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.data.Event
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.SmartPlannerRepository
import ru.smartplanner.mobile.domain.NotificationPlan
import java.io.File
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * Постановка напоминаний через [AlarmManager] и [NotificationReceiver].
 *
 *  * PendingIntent только на broadcast нашего receiver; requestCode —
 *    стабильный хэш id события (0x40000000 — бит «снуж»), данных-секретов нет;
 *  * точные будильники — при `canScheduleExactAlarms()` (API 31+) или ниже
 *    31; при [SecurityException] — fallback на inexact `setAndAllowWhileIdle`;
 *  * список запланированных id живёт в SharedPreferences ``notifications``
 *    (вне каталога данных) — удалённые/выключенные события снимаются;
 *  * ошибки не роняют вызывающий код: всё пишется в [DebugReport.log].
 */
object NotificationScheduler {

    private const val PREFS = "notifications"
    private const val KEY_IDS = "scheduled_ids"
    private const val SNOOZE_MILLIS = 10 * 60_000L

    /** Стабильный requestCode уведомления события. */
    fun requestCodeFor(eventId: String): Int = eventId.hashCode() and 0x3FFFFFFF

    /** Тот же id, но «Отложить» — отдельный код, чтобы не перезаписывать основной. */
    fun snoozeRequestCodeFor(eventId: String): Int =
        (eventId.hashCode() and 0x3FFFFFFF) or 0x40000000

    /**
     * Перепланировать под список событий — вызывать с рабочего потока
     * (после repository.load()/правок во ViewModel).
     */
    fun reschedule(
        context: Context,
        events: List<Event>,
        paymentDueDate: (Event) -> String? = { null },
    ) {
        runCatching { doReschedule(context, events, paymentDueDate) }
            .onFailure { logFailure(context, "reschedule", it) }
    }

    /**
     * Перепланировать всё из ``filesDir/data`` — после загрузки/BOOT/замены
     * пакета. Свой [JsonStore]/репозиторий: receiver живёт вне ViewModel.
     */
    fun rescheduleAll(context: Context) {
        runCatching {
            val app = context.applicationContext
            val store = JsonStore(File(app.filesDir, "data"))
            val repository = SmartPlannerRepository(store)
            repository.load()
            if (repository.events.isEmpty() && repository.loadErrors.isNotEmpty()) {
                // Битые файлы: не отменяем уже поставленные будильники.
                DebugReport.log(
                    app,
                    "notifications: skip rescheduleAll, loadErrors=${repository.loadErrors.size}",
                )
                return
            }
            doReschedule(app, repository.events) { ev -> repository.paymentDueDate(ev) }
        }.onFailure { logFailure(context, "rescheduleAll", it) }
    }

    /** «Отложить» — тот же текст через 10 минут. */
    fun scheduleSnooze(context: Context, title: String, text: String, eventId: String) {
        runCatching {
            val app = context.applicationContext
            val manager = app.getSystemService(Context.ALARM_SERVICE) as? AlarmManager ?: return
            val triggerAt = System.currentTimeMillis() + SNOOZE_MILLIS
            val pending = snoozePendingIntent(app, eventId, title, text)
            try {
                if (canExact(app, manager)) {
                    manager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pending)
                } else {
                    manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pending)
                }
            } catch (e: SecurityException) {
                manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pending)
            }
        }.onFailure { logFailure(context, "scheduleSnooze", it) }
    }

    /** Мгновенное тестовое уведомление из «Настроек». */
    fun showTest(context: Context) {
        runCatching {
            NotificationReceiver.show(
                context = context,
                notificationId = requestCodeFor("test"),
                title = context.getString(R.string.notif_test_title),
                text = context.getString(R.string.notif_test_text),
                eventId = null,
                recurring = false,
                withSnooze = false,
            )
        }.onFailure { logFailure(context, "showTest", it) }
    }

    // ─── внутреннее ──────────────────────────────────────────────────────────

    private fun doReschedule(
        context: Context,
        events: List<Event>,
        paymentDueDate: (Event) -> String?,
    ) {
        val app = context.applicationContext
        val manager = app.getSystemService(Context.ALARM_SERVICE) as? AlarmManager ?: return
        val prefs = app.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val previous = (prefs.getStringSet(KEY_IDS, emptySet()) ?: emptySet()).toSet()
        val now = LocalDateTime.now()
        val scheduled = LinkedHashSet<String>()
        var exactLost = false

        for (event in events) {
            val trigger = NotificationPlan.nextTrigger(event, now, paymentDueDate(event))
                ?: continue
            scheduled.add(event.id)
            val millis = trigger.atZone(ZoneId.systemDefault()).toInstant().toEpochMilli()
            val pending = showPendingIntent(app, event.id, existingOnly = false) ?: continue
            try {
                if (!exactLost && canExact(app, manager)) {
                    manager.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, millis, pending)
                } else {
                    manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, millis, pending)
                }
            } catch (e: SecurityException) {
                // Пользователь отозвал точные будильники — inexact fallback.
                exactLost = true
                runCatching {
                    manager.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, millis, pending)
                }.onFailure { logFailure(app, "alarm set", it) }
            } catch (e: Exception) {
                logFailure(app, "alarm set", e)
            }
        }

        // Снять будильники событий, которые больше не планируются.
        for (id in previous - scheduled) {
            val pending = showPendingIntent(app, id, existingOnly = true) ?: continue
            runCatching { manager.cancel(pending) }
                .onFailure { logFailure(app, "alarm cancel", it) }
            runCatching { pending.cancel() }
        }
        prefs.edit().putStringSet(KEY_IDS, scheduled).apply()
        DebugReport.log(app, "notifications: scheduled=${scheduled.size} of events=${events.size}")
    }

    /** API < 31 — точные доступны всегда; 31+ — спросить разрешение. */
    private fun canExact(context: Context, manager: AlarmManager): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.S || manager.canScheduleExactAlarms()

    private fun showPendingIntent(
        context: Context,
        eventId: String,
        existingOnly: Boolean,
    ): PendingIntent? {
        val intent = Intent(context, NotificationReceiver::class.java).apply {
            action = NotificationReceiver.ACTION_SHOW
            putExtra(NotificationReceiver.EXTRA_EVENT_ID, eventId)
        }
        val flags = if (existingOnly) {
            // Только поиск уже существующего — для отмены удалённых событий.
            PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE
        } else {
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        }
        return PendingIntent.getBroadcast(context, requestCodeFor(eventId), intent, flags)
    }

    private fun snoozePendingIntent(
        context: Context,
        eventId: String,
        title: String,
        text: String,
    ): PendingIntent {
        val intent = Intent(context, NotificationReceiver::class.java).apply {
            action = NotificationReceiver.ACTION_SHOW
            putExtra(NotificationReceiver.EXTRA_EVENT_ID, eventId)
            putExtra(NotificationReceiver.EXTRA_TITLE, title)
            putExtra(NotificationReceiver.EXTRA_TEXT, text)
        }
        return PendingIntent.getBroadcast(
            context, snoozeRequestCodeFor(eventId), intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
    }

    private fun logFailure(context: Context, where: String, t: Throwable) {
        DebugReport.log(
            context,
            "notifications $where failed: ${t.javaClass.name}: ${t.message ?: ""}",
        )
    }
}
