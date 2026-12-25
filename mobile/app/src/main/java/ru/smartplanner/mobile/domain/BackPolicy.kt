package ru.smartplanner.mobile.domain

/**
 * Чистая логика кнопки/жеста «Назад» на корневом экране (без Android):
 *
 * * [EXIT] — закрыть приложение сразу;
 * * [DOUBLE] — первое нажатие показывает подсказку, повторное в течение
 *   [WINDOW_MS] закрывает приложение;
 * * [DEFAULT_TAB] — если открыта не страница по умолчанию, первое нажатие
 *   открывает её и взводит подсказку; повторное в течение [WINDOW_MS]
 *   закрывает приложение.
 */
object BackPolicy {
    const val WINDOW_MS = 2000L
    const val EXIT = "exit"
    const val DEFAULT_TAB = "default_tab"
    const val DOUBLE = "double"

    /** Нормализация значения из настроек: неизвестное → «два раза». */
    fun normalize(value: String?): String = when (value) {
        EXIT -> EXIT
        DEFAULT_TAB -> DEFAULT_TAB
        DOUBLE -> DOUBLE
        else -> DOUBLE
    }

    /**
     * Решение по нажатию «Назад».
     *
     * @param behavior значение настройки (exit/default_tab/double)
     * @param onDefaultTab открыта ли сейчас страница по умолчанию
     * @param sinceLastPressMs миллисекунд с прошлого нажатия (большое
     *   число, если прошлого нажатия не было или окно истекло)
     */
    fun decide(
        behavior: String,
        onDefaultTab: Boolean,
        sinceLastPressMs: Long,
    ): BackAction = when (normalize(behavior)) {
        EXIT -> BackAction.EXIT
        DEFAULT_TAB -> when {
            !onDefaultTab -> BackAction.OPEN_DEFAULT_AND_HINT
            sinceLastPressMs in 0..WINDOW_MS -> BackAction.EXIT
            else -> BackAction.SHOW_HINT
        }
        else -> if (sinceLastPressMs in 0..WINDOW_MS) {
            BackAction.EXIT
        } else {
            BackAction.SHOW_HINT
        }
    }
}

/** Что сделать при нажатии «Назад» на корневом экране. */
enum class BackAction { EXIT, SHOW_HINT, OPEN_DEFAULT_AND_HINT }
