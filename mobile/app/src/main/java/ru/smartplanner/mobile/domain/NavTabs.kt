package ru.smartplanner.mobile.domain

/**
 * Раскладка вкладок навигации: какие показывать прямо на панели, какие
 * уходят в «Ещё». Нижняя панель — не больше 5 элементов вместе с «Ещё»
 * (4 вкладки + «Ещё»); боковая — все нескрытые одном списком.
 */
object NavTabs {

    const val BOTTOM_MAX_ITEMS = 5

    fun directTabs(all: List<String>, hidden: Set<String>, side: Boolean): List<String> {
        if (side) return all.filter { it !in hidden }
        val visible = all.filter { it !in hidden }
        val hasHidden = all.any { it in hidden }
        return if (hasHidden || visible.size > BOTTOM_MAX_ITEMS) {
            visible.take(BOTTOM_MAX_ITEMS - 1)
        } else {
            visible.take(BOTTOM_MAX_ITEMS)
        }
    }

    fun overflowTabs(all: List<String>, hidden: Set<String>, side: Boolean): List<String> {
        val direct = directTabs(all, hidden, side).toSet()
        return all.filter { it !in direct }
    }
}
