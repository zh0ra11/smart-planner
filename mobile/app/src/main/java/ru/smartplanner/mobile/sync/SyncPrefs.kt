package ru.smartplanner.mobile.sync

import android.content.Context
import android.content.SharedPreferences

/**
 * Параметры пары Wi-Fi sync в ``SharedPreferences`` (файл ``sync``,
 * ``MODE_PRIVATE``): адрес ПК, токен, device_id, флаг первой синхронизации.
 * Не в каталоге данных и не в ``.sp``. Токен используется только как
 * ``Authorization: Bearer`` и нигде больше не пишется (логи/исключения).
 */
class SyncPrefs(context: Context) {

    data class Identity(
        val baseUrl: String,
        val token: String,
        val deviceId: String,
    )

    private val prefs: SharedPreferences =
        context.applicationContext.getSharedPreferences("sync", Context.MODE_PRIVATE)

    /** null — пары нет (нет токена или адреса). */
    fun load(): Identity? {
        val baseUrl = prefs.getString(KEY_BASE_URL, "").orEmpty()
        val token = prefs.getString(KEY_TOKEN, "").orEmpty()
        if (baseUrl.isEmpty() || token.isEmpty()) return null
        return Identity(
            baseUrl = baseUrl,
            token = token,
            deviceId = prefs.getString(KEY_DEVICE_ID, "").orEmpty(),
        )
    }

    /**
     * Новая пара: сохраняет адрес/токен/device_id, сбрасывает состояние
     * прошлой пары (rev, applied, dirty, часы), но оставляет autoSync.
     */
    fun save(baseUrl: String, token: String, deviceId: String) {
        val auto = autoSync
        prefs.edit()
            .clear()
            .putString(KEY_BASE_URL, baseUrl)
            .putString(KEY_TOKEN, token)
            .putString(KEY_DEVICE_ID, deviceId)
            .putBoolean(KEY_AUTO_SYNC, auto)
            .commit()
    }

    /** «Отвязать»: стирает пару и её состояние, autoSync сохраняется. */
    fun clear() {
        val auto = autoSync
        prefs.edit().clear().putBoolean(KEY_AUTO_SYNC, auto).commit()
    }

    /** Новый адрес ПК после автопоиска (токен и состояние пары сохраняются). */
    fun updateBaseUrl(baseUrl: String) {
        prefs.edit().putString(KEY_BASE_URL, baseUrl).apply()
    }

    var firstSyncDone: Boolean
        get() = prefs.getBoolean(KEY_FIRST_DONE, false)
        set(value) {
            prefs.edit().putBoolean(KEY_FIRST_DONE, value).apply()
        }

    /** «Автосинхронизация» в настройках (по умолчанию выключена). */
    var autoSync: Boolean
        get() = prefs.getBoolean(KEY_AUTO_SYNC, false)
        set(value) {
            prefs.edit().putBoolean(KEY_AUTO_SYNC, value).apply()
        }

    /** Последняя известная ревизия данных ПК (для long-poll /v1/status). */
    var lastRev: String
        get() = prefs.getString(KEY_LAST_REV, "") ?: ""
        set(value) {
            prefs.edit().putString(KEY_LAST_REV, value).apply()
        }

    /** sync_id последнего применённого ответа ПК (защита от потери ответа). */
    var appliedSyncId: String
        get() = prefs.getString(KEY_APPLIED, "") ?: ""
        set(value) {
            prefs.edit().putString(KEY_APPLIED, value).apply()
        }

    /** Есть локальные правки, ещё не отправленные на ПК. */
    var dirty: Boolean
        get() = prefs.getBoolean(KEY_DIRTY, false)
        set(value) {
            prefs.edit().putBoolean(KEY_DIRTY, value).apply()
        }

    /** Время последнего успешного sync (мс), 0 — ещё не было. */
    var lastSuccessAt: Long
        get() = prefs.getLong(KEY_LAST_SUCCESS, 0L)
        set(value) {
            prefs.edit().putLong(KEY_LAST_SUCCESS, value).apply()
        }

    /** Список мировых часов ПК на момент прошлого sync (построчно). */
    var lastPcClocks: List<String>
        get() = prefs.getString(KEY_PC_CLOCKS, "")
            .orEmpty()
            .split('\n')
            .map { it.trim() }
            .filter { it.isNotEmpty() }
        set(value) {
            prefs.edit()
                .putString(KEY_PC_CLOCKS, value.distinct().joinToString("\n"))
                .apply()
        }

    /**
     * Один commit() после применения всех файлов: appliedSyncId/lastRev/
     * firstSyncDone/dirty/lastSuccessAt/часы не рассинхронизируются при
     * падении между записями.
     */
    fun commitApplied(
        appliedSyncId: String,
        rev: String,
        firstSyncDone: Boolean = true,
        successAt: Long,
        pcClocks: List<String>,
    ) {
        prefs.edit()
            .putString(KEY_APPLIED, appliedSyncId)
            .putString(KEY_LAST_REV, rev)
            .putBoolean(KEY_FIRST_DONE, firstSyncDone)
            .putBoolean(KEY_DIRTY, false)
            .putLong(KEY_LAST_SUCCESS, successAt)
            .putString(KEY_PC_CLOCKS, pcClocks.distinct().joinToString("\n"))
            .commit()
    }

    private companion object {
        const val KEY_BASE_URL = "base_url"
        const val KEY_TOKEN = "token"
        const val KEY_DEVICE_ID = "device_id"
        const val KEY_FIRST_DONE = "first_sync_done"
        const val KEY_AUTO_SYNC = "auto_sync"
        const val KEY_LAST_REV = "last_rev"
        const val KEY_APPLIED = "applied_sync_id"
        const val KEY_DIRTY = "dirty"
        const val KEY_LAST_SUCCESS = "last_success_at"
        const val KEY_PC_CLOCKS = "last_pc_clocks"
    }
}
