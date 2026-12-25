package ru.smartplanner.mobile.notifications

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.Build
import ru.smartplanner.mobile.DebugReport
import ru.smartplanner.mobile.MainActivity
import ru.smartplanner.mobile.R
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.SmartPlannerRepository
import java.io.File

/**
 * Показ уведомлений и обработка «Отложить». Экран-канал один — ``events``
 * (HIGH, звук по умолчанию). Никаких сторонних compat-библиотек: чистые
 * платформенные API (minSdk 26).
 *
 *  * ``ACTION_SHOW`` — показать: заголовок/текст либо из extras (снуж),
 *    либо свежие из ``filesDir/data`` по event id; для повторяющегося после
 *    показа — перепланировка следующего вхождения (goAsync + рабочий поток;
 *    расчёт «строго после now» исключает повтор того же момента);
 *  * ``ACTION_SNOOZE`` — снять текущее и поставить через 10 минут;
 *  * при выключенных уведомлениях (API 33+ разрешение/канал) — тихий skip,
 *    приложение не падает.
 */
class NotificationReceiver : BroadcastReceiver() {

    companion object {
        const val ACTION_SHOW = "ru.smartplanner.mobile.action.SHOW"
        const val ACTION_SNOOZE = "ru.smartplanner.mobile.action.SNOOZE"
        const val EXTRA_EVENT_ID = "event_id"
        const val EXTRA_TITLE = "title"
        const val EXTRA_TEXT = "text"
        const val EXTRA_RECURRING = "recurring"
        const val CHANNEL_ID = "events"

        fun show(
            context: Context,
            notificationId: Int,
            title: String,
            text: String,
            eventId: String?,
            recurring: Boolean,
            withSnooze: Boolean,
        ) {
            val app = context.applicationContext
            val manager = app.getSystemService(NotificationManager::class.java) ?: return
            ensureChannel(app, manager)
            if (!manager.areNotificationsEnabled()) {
                DebugReport.log(app, "notification skipped: channel disabled")
                return
            }
            val contentIntent = PendingIntent.getActivity(
                app,
                notificationId,
                Intent(app, MainActivity::class.java).apply {
                    flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP
                },
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val builder = Notification.Builder(app, CHANNEL_ID)
                .setSmallIcon(R.drawable.ic_stat_event)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(Notification.BigTextStyle().bigText(text))
                .setAutoCancel(true)
                .setContentIntent(contentIntent)
                .setWhen(System.currentTimeMillis())
            if (withSnooze) {
                val snoozeIntent = Intent(app, NotificationReceiver::class.java).apply {
                    action = ACTION_SNOOZE
                    putExtra(EXTRA_EVENT_ID, eventId ?: "test")
                    putExtra(EXTRA_TITLE, title)
                    putExtra(EXTRA_TEXT, text)
                }
                val snoozePending = PendingIntent.getBroadcast(
                    app,
                    NotificationScheduler.snoozeRequestCodeFor(eventId ?: "test"),
                    snoozeIntent,
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
                )
                builder.addAction(
                    R.drawable.ic_stat_event,
                    app.getString(R.string.notif_snooze),
                    snoozePending,
                )
            }
            try {
                manager.notify(notificationId, builder.build())
            } catch (t: Throwable) {
                DebugReport.log(app, "notify failed: ${t.javaClass.name}: ${t.message ?: ""}")
            }
        }

        fun ensureChannel(context: Context, manager: NotificationManager) {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return // minSdk 26 — страховка
            if (manager.getNotificationChannel(CHANNEL_ID) != null) return
            val channel = NotificationChannel(
                CHANNEL_ID,
                context.getString(R.string.notif_channel_name),
                NotificationManager.IMPORTANCE_HIGH,
            )
            channel.description = context.getString(R.string.notif_channel_desc)
            // Явные звук/вибрация/видимость на экране блокировки: на части OEM
            // дефолтный звук HIGH-канала оказывается тихим или пропадает.
            channel.enableVibration(true)
            channel.vibrationPattern = longArrayOf(0, 250, 200, 250)
            channel.lockscreenVisibility = Notification.VISIBILITY_PRIVATE
            runCatching {
                channel.setSound(
                    RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION),
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_NOTIFICATION_EVENT)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                        .build(),
                )
            }
            manager.createNotificationChannel(channel)
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        val app = context.applicationContext
        try {
            when (intent.action) {
                ACTION_SNOOZE -> {
                    val eventId = intent.getStringExtra(EXTRA_EVENT_ID) ?: return
                    val title = intent.getStringExtra(EXTRA_TITLE).orEmpty()
                    val text = intent.getStringExtra(EXTRA_TEXT).orEmpty()
                    app.getSystemService(NotificationManager::class.java)
                        ?.cancel(NotificationScheduler.requestCodeFor(eventId))
                    NotificationScheduler.scheduleSnooze(app, title, text, eventId)
                }
                else -> {
                    val eventId = intent.getStringExtra(EXTRA_EVENT_ID) ?: return
                    val title = intent.getStringExtra(EXTRA_TITLE)
                    val text = intent.getStringExtra(EXTRA_TEXT)
                    if (title != null && text != null) {
                        // Снуж: показываем тот же текст.
                        show(
                            app,
                            NotificationScheduler.requestCodeFor(eventId),
                            title, text, eventId, recurring = false, withSnooze = true,
                        )
                        return
                    }
                    // Обычный триггер: свежие данные из хранилища.
                    val event = loadEvent(app, eventId)
                    if (event == null) {
                        DebugReport.log(app, "notification skipped: event $eventId gone")
                        return
                    }
                    val shownTitle = event.title.ifBlank { app.getString(R.string.app_name) }
                    val summary = listOfNotNull(event.date, event.time).joinToString(" ")
                    val body = event.description.ifBlank { summary }
                    show(
                        app,
                        NotificationScheduler.requestCodeFor(eventId),
                        shownTitle,
                        if (body.isBlank()) summary else body,
                        eventId,
                        recurring = event.isRecurring,
                        withSnooze = true,
                    )
                    if (event.isRecurring) {
                        // Следующее вхождение — вне main-потока receiver.
                        // Расчёт «строго после now» не повторяет тот же момент.
                        val pendingResult = goAsync()
                        Thread {
                            try {
                                NotificationScheduler.rescheduleAll(app)
                            } finally {
                                pendingResult.finish()
                            }
                        }.start()
                    }
                }
            }
        } catch (t: Throwable) {
            DebugReport.log(app, "receiver failed: ${t.javaClass.name}: ${t.message ?: ""}")
        }
    }

    private fun loadEvent(app: Context, eventId: String): ru.smartplanner.mobile.data.Event? {
        return try {
            val repository = SmartPlannerRepository(JsonStore(File(app.filesDir, "data")))
            repository.load()
            repository.eventById(eventId)
        } catch (t: Throwable) {
            DebugReport.log(app, "loadEvent failed: ${t.javaClass.name}")
            null
        }
    }
}
