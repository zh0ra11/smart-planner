package ru.smartplanner.mobile.notifications

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import ru.smartplanner.mobile.R

/**
 * Надёжность напоминаний на разных телефонах (Xiaomi/HyperOS, Samsung One UI,
 * Vivo/OriginOS, Oppo/Realme/OnePlus, Huawei/Honor EMUI, Pixel/AOSP).
 *
 * OEM-прошивки режут фоновые broadcast'ы и не выдают BOOT_COMPLETED без
 * «Автозапуска» / исключения из экономии батареи. Программно добавить себя в
 * whitelist нельзя — можно только открыть нужный системный экран. Точные
 * component-name меняются между версиями ROM, поэтому все запуски идут через
 * [runCatching] с fallback на «Информацию о приложении».
 *
 * Чистая часть ([detect], [autostartCandidates], [guidanceKey]) не трогает
 * Android API и покрыта JVM-тестом [ru.smartplanner.mobile.OemSettingsTest].
 */
object OemSettings {

    enum class Oem { XIAOMI, SAMSUNG, VIVO, OPPO, ONEPLUS, HUAWEI, HONOR, PIXEL, OTHER }

    /** Определение OEM по `Build.MANUFACTURER` / `Build.BRAND`. */
    fun detect(manufacturer: String?, brand: String?): Oem {
        val m = manufacturer.orEmpty().trim().lowercase()
        val b = brand.orEmpty().trim().lowercase()
        fun has(vararg keys: String): Boolean =
            keys.any { m.contains(it) || b.contains(it) }
        // Бренды дочерних марок проверяем раньше материнских.
        return when {
            has("honor") -> Oem.HONOR
            has("huawei") -> Oem.HUAWEI
            has("oneplus") -> Oem.ONEPLUS
            has("xiaomi", "redmi", "poco", "blackshark") -> Oem.XIAOMI
            has("samsung") -> Oem.SAMSUNG
            has("vivo", "iqoo") -> Oem.VIVO
            has("oppo", "realme") -> Oem.OPPO
            has("google", "pixel") -> Oem.PIXEL
            else -> Oem.OTHER
        }
    }

    /**
     * Экран «Автозапуск» для OEM: пары `(package, activity)`, которые
     * пробуются по порядку. Для Pixel/Other — пусто (сразу app-info).
     * Пути не проверены на всех версиях ROM — только runCatching+fallback.
     */
    fun autostartCandidates(oem: Oem): List<Pair<String, String>> = when (oem) {
        Oem.XIAOMI -> listOf(
            "com.miui.securitycenter" to
                "com.miui.permcenter.autostart.AutoStartManagementActivity",
            "com.miui.powerkeeper" to
                "com.miui.powerkeeper.ui.HiddenAppsConfigActivity",
        )
        Oem.HUAWEI, Oem.HONOR -> listOf(
            "com.huawei.systemmanager" to
                "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity",
            "com.huawei.systemmanager" to
                "com.huawei.systemmanager.optimize.process.ProtectActivity",
            "com.honor.systemmanager" to
                "com.honor.systemmanager.startupmgr.ui.StartupNormalAppListActivity",
        )
        Oem.VIVO -> listOf(
            "com.vivo.permissionmanager" to
                "com.vivo.permissionmanager.activity.SoftPermissionDetailActivity",
            "com.iqoo.secure" to
                "com.iqoo.secure.ui.phoneoptimize.AddWhiteListActivity",
            "com.vivo.permissionmanager" to
                "com.vivo.permissionmanager.activity.PurviewTabActivity",
        )
        Oem.OPPO -> listOf(
            "com.coloros.safecenter" to
                "com.coloros.safecenter.permission.startup.StartupAppListActivity",
            "com.coloros.safecenter" to
                "com.coloros.safecenter.startupapp.StartupAppListActivity",
            "com.oppo.safe" to
                "com.oppo.safe.permission.startup.StartupAppListActivity",
            "com.realme.securitycheck" to
                "com.realme.securitycheck.ui.autostart.AutoStartActivity",
        )
        Oem.ONEPLUS -> listOf(
            "com.oneplus.security" to
                "com.oneplus.security.chainlaunch.view.ChainLaunchAppListActivity",
            "com.coloros.safecenter" to
                "com.coloros.safecenter.permission.startup.StartupAppListActivity",
        )
        // Samsung: публичного intent для «Спящих приложений» нет; Pixel/AOSP —
        // штатный Android, автозапуск не нужен.
        Oem.SAMSUNG, Oem.PIXEL, Oem.OTHER -> emptyList()
    }

    /** Строка-инструкция под конкретный OEM (RU/EN в ресурсах). */
    fun guidanceKey(oem: Oem): Int = when (oem) {
        Oem.XIAOMI -> R.string.reliability_hint_xiaomi
        Oem.SAMSUNG -> R.string.reliability_hint_samsung
        Oem.VIVO -> R.string.reliability_hint_vivo
        Oem.OPPO -> R.string.reliability_hint_oppo
        Oem.ONEPLUS -> R.string.reliability_hint_oneplus
        Oem.HUAWEI, Oem.HONOR -> R.string.reliability_hint_huawei
        Oem.PIXEL -> R.string.reliability_hint_pixel
        Oem.OTHER -> R.string.reliability_hint_other
    }

    // ─── Android-часть: открыть системные экраны ─────────────────────────────

    fun currentOem(): Oem = detect(Build.MANUFACTURER, Build.BRAND)

    /** Открыть «Автозапуск»; при неудаче — «Информацию о приложении». */
    fun openAutostart(context: Context): Boolean {
        val app = context.applicationContext
        for ((pkg, cls) in autostartCandidates(currentOem())) {
            val intent = Intent()
                .setClassName(pkg, cls)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            if (runCatching { app.startActivity(intent) }.isSuccess) return true
        }
        return openAppInfo(app)
    }

    fun openAppInfo(context: Context): Boolean {
        val app = context.applicationContext
        return launch(
            app,
            Intent(
                Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.parse("package:${app.packageName}"),
            ),
        )
    }

    /** Экран «Батарея» без запроса REQUEST_IGNORE_BATTERY_OPTIMIZATIONS. */
    fun openBatteryOptimization(context: Context): Boolean {
        val app = context.applicationContext
        return launch(app, Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
    }

    fun openNotificationSettings(context: Context): Boolean {
        val app = context.applicationContext
        return launch(
            app,
            Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, app.packageName),
        )
    }

    fun openChannelSettings(context: Context): Boolean {
        val app = context.applicationContext
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return openNotificationSettings(app)
        return launch(
            app,
            Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, app.packageName)
                .putExtra(
                    Settings.EXTRA_CHANNEL_ID,
                    NotificationReceiver.CHANNEL_ID,
                ),
        ) || openNotificationSettings(app)
    }

    fun openExactAlarms(context: Context): Boolean {
        val app = context.applicationContext
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            val opened = launch(
                app,
                Intent(
                    Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM,
                    Uri.parse("package:${app.packageName}"),
                ),
            )
            if (opened) return true
        }
        return openAppInfo(app)
    }

    private fun launch(app: Context, intent: Intent): Boolean {
        val safe = Intent(intent).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return runCatching { app.startActivity(safe) }.isSuccess
    }
}
