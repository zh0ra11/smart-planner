package ru.smartplanner.mobile.domain

import java.time.LocalDate

/**
 * Чистая раскладка карточки месяца в режиме «Год» (без Android/Compose):
 * 7 колонок, 6 недель. [hit] переводит точку касания в индекс ячейки
 * 0..41, [HEADER] (название месяца → открыть месяц) или [NONE].
 *
 * Раньше год рисовал 504 отдельные `clickable`-ячейки с `Text`; теперь
 * карточка рисуется одним Canvas-узлом через эту раскладку, клик ловит
 * один `pointerInput`. JVM-тест — `YearMonthLayoutTest`.
 */
class YearMonthLayout(
    val year: Int,
    val month: Int,
    val width: Float,
    val header: Float,
    val weekdays: Float,
    val row: Float,
) {
    val cells: List<LocalDate> = MonthGrid.monthGrid(year, month)
    val top: Float = header + weekdays
    val height: Float = top + 6f * row
    val cellW: Float = width / 7f

    fun cx(index: Int): Float = (index % 7 + 0.5f) * cellW
    fun cy(index: Int): Float = top + (index / 7 + 0.5f) * row

    fun hit(x: Float, y: Float): Int {
        if (width <= 0f || cellW <= 0f || row <= 0f) return NONE
        if (x < 0f || x >= width || y < 0f || y >= height) return NONE
        if (y < header) return HEADER
        if (y < top) return NONE
        val col = (x / cellW).toInt().coerceIn(0, 6)
        val week = ((y - top) / row).toInt().coerceIn(0, 5)
        return week * 7 + col
    }

    companion object {
        const val HEADER = -1
        const val NONE = -2
    }
}
