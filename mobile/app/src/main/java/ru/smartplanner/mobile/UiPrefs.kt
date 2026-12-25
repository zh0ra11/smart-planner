package ru.smartplanner.mobile

import android.content.Context
import android.content.SharedPreferences
import ru.smartplanner.mobile.domain.BackPolicy
import ru.smartplanner.mobile.domain.CalendarView
import java.time.ZoneId

/**
 * Настройки интерфейса телефона (``SharedPreferences("ui")``): язык,
 * расположение навигации (снизу/сбоку/справа), тема (тёмная/AMOLED/светлая/
 * системная), скрытые в «Ещё» вкладки, режим календаря, мировые часы,
 * поведение кнопки «Назад» и страница по умолчанию.
 * В ``settings.json``/``.sp`` не попадают.
 *
 * Дефолты нового телефона: язык системный, тема системная, меню справа,
 * все вкладки включены, «Назад» — нажать два раза.
 */
class UiPrefs(context: Context) {

    private val prefs: SharedPreferences =
        context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    var language: String
        get() = prefs.getString(KEY_LANGUAGE, LANG_SYSTEM) ?: LANG_SYSTEM
        set(value) {
            val normalized = if (value == LANG_RU || value == LANG_EN) value else LANG_SYSTEM
            prefs.edit().putString(KEY_LANGUAGE, normalized).apply()
        }

    /** Тема оформления: dark, amoled, light или system (по умолчанию). */
    var theme: String
        get() = prefs.getString(KEY_THEME, THEME_SYSTEM) ?: THEME_SYSTEM
        set(value) {
            val normalized = when (value) {
                THEME_DARK, THEME_AMOLED, THEME_LIGHT, THEME_SYSTEM -> value
                else -> THEME_SYSTEM
            }
            prefs.edit().putString(KEY_THEME, normalized).apply()
        }

    /** Расположение меню: bottom, side или right (по умолчанию). */
    var navPosition: String
        get() = prefs.getString(KEY_NAV, NAV_RIGHT) ?: NAV_RIGHT
        set(value) {
            val normalized = when (value) {
                NAV_BOTTOM, NAV_SIDE, NAV_RIGHT -> value
                else -> NAV_RIGHT
            }
            prefs.edit().putString(KEY_NAV, normalized).apply()
        }

    /** Режим календаря: 1m, 3m (как на ПК по умолчанию) или year. */
    var calendarMode: String
        get() = CalendarView.normalizeMode(prefs.getString(KEY_CALENDAR_MODE, CalendarView.MODE_3M))
        set(value) {
            prefs.edit().putString(KEY_CALENDAR_MODE, CalendarView.normalizeMode(value)).apply()
        }

    var hiddenTabs: Set<String>
        get() = prefs.getStringSet(KEY_HIDDEN_TABS, emptySet())?.toSet() ?: emptySet()
        set(value) {
            prefs.edit().putStringSet(KEY_HIDDEN_TABS, value.toSet()).apply()
        }

    /** Поведение «Назад»: exit, default_tab или double (по умолчанию). */
    var backBehavior: String
        get() = BackPolicy.normalize(prefs.getString(KEY_BACK_BEHAVIOR, BACK_DOUBLE))
        set(value) {
            prefs.edit().putString(KEY_BACK_BEHAVIOR, BackPolicy.normalize(value)).apply()
        }

    /** Страница по умолчанию: имя вкладки PlannerViewModel.Tab. */
    var defaultTab: String
        get() = prefs.getString(KEY_DEFAULT_TAB, DEFAULT_TAB_NAME) ?: DEFAULT_TAB_NAME
        set(value) {
            val normalized = value.trim().ifEmpty { DEFAULT_TAB_NAME }
            prefs.edit().putString(KEY_DEFAULT_TAB, normalized).apply()
        }

    /** Одноразовый запрос POST_NOTIFICATIONS (Android 13+) уже показывали. */
    var notifPromptShown: Boolean
        get() = prefs.getBoolean(KEY_NOTIF_PROMPT, false)
        set(value) {
            prefs.edit().putBoolean(KEY_NOTIF_PROMPT, value).apply()
        }

    var worldClocks: List<String>
        get() {
            val raw = prefs.getString(KEY_WORLD_CLOCKS, null)
            val parsed = raw?.split('\n')?.map { it.trim() }?.filter { it.isNotEmpty() }
            if (!parsed.isNullOrEmpty()) return parsed
            return listOf(ZoneId.systemDefault().id)
        }
        set(value) {
            prefs.edit().putString(KEY_WORLD_CLOCKS, value.distinct().joinToString("\n")).apply()
        }

    companion object {
        const val LANG_SYSTEM = "system"
        const val LANG_RU = "ru"
        const val LANG_EN = "en"
        const val NAV_BOTTOM = "bottom"
        const val NAV_SIDE = "side"
        const val NAV_RIGHT = "right"
        const val THEME_DARK = "dark"
        const val THEME_AMOLED = "amoled"
        const val THEME_LIGHT = "light"
        const val THEME_SYSTEM = "system"
        const val BACK_EXIT = BackPolicy.EXIT
        const val BACK_DEFAULT_TAB = BackPolicy.DEFAULT_TAB
        const val BACK_DOUBLE = BackPolicy.DOUBLE
        const val DEFAULT_TAB_NAME = "CALENDAR"

        private const val PREFS_NAME = "ui"
        private const val KEY_LANGUAGE = "language"
        private const val KEY_THEME = "theme"
        private const val KEY_NAV = "nav_position"
        private const val KEY_CALENDAR_MODE = "calendar_mode"
        private const val KEY_HIDDEN_TABS = "hidden_tabs"
        private const val KEY_WORLD_CLOCKS = "world_clocks"
        private const val KEY_BACK_BEHAVIOR = "back_behavior"
        private const val KEY_DEFAULT_TAB = "default_tab"
        private const val KEY_NOTIF_PROMPT = "notif_prompt_shown"
    }
}
