package ru.smartplanner.mobile.notifications

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import ru.smartplanner.mobile.DebugReport

/**
 * Восстановление напоминаний после перезагрузки и обновления пакета:
 * будильники [android.app.AlarmManager] не переживают reboot, поэтому всё
 * перечитывается из ``filesDir/data``. Работа — в рабочем потоке с
 * [goAsync], чтобы не блокировать main и не превысить лимит receiver.
 */
class BootReceiver : BroadcastReceiver() {

    companion object {
        /** AlarmManager.ACTION_SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED (API 31, строка для API < 31). */
        private const val ACTION_EXACT_ALARM_STATE_CHANGED =
            "android.app.action.SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED"

        private val RESCHEDULE_ACTIONS = setOf(
            Intent.ACTION_BOOT_COMPLETED,
            Intent.ACTION_MY_PACKAGE_REPLACED,
            Intent.ACTION_TIME_CHANGED,
            Intent.ACTION_TIMEZONE_CHANGED,
            ACTION_EXACT_ALARM_STATE_CHANGED,
        )
    }

    override fun onReceive(context: Context, intent: Intent) {
        val action = intent.action ?: return
        if (action !in RESCHEDULE_ACTIONS) {
            return
        }
        val app = context.applicationContext
        DebugReport.log(app, "BootReceiver: $action")
        val pendingResult = goAsync()
        Thread {
            try {
                NotificationScheduler.rescheduleAll(app)
            } catch (t: Throwable) {
                DebugReport.log(
                    app,
                    "boot reschedule failed: ${t.javaClass.name}: ${t.message ?: ""}",
                )
            } finally {
                pendingResult.finish()
            }
        }.start()
    }
}
