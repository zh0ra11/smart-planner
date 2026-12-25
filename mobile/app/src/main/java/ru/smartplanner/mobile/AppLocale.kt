package ru.smartplanner.mobile

import android.content.Context
import android.content.res.Configuration
import java.util.Locale

/**
 * Локаль интерфейса без AppCompat: оборачиваем базовый контекст Activity
 * в ``attachBaseContext`` по сохранённому языку (system/ru/en). Смена языка
 * в настройках сохраняет pref и вызывает ``Activity.recreate()``.
 */
object AppLocale {

    fun wrap(base: Context): Context {
        val mode = UiPrefs(base).language
        val systemLocale = base.resources.configuration.locales[0]
        val locale = when (mode) {
            UiPrefs.LANG_RU -> Locale("ru", "RU")
            UiPrefs.LANG_EN -> Locale.ENGLISH
            else -> systemLocale
        }
        Locale.setDefault(locale)
        if (mode != UiPrefs.LANG_RU && mode != UiPrefs.LANG_EN) return base
        val config = Configuration(base.resources.configuration)
        config.setLocale(locale)
        return base.createConfigurationContext(config)
    }
}
