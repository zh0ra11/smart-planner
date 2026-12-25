package ru.smartplanner.mobile.domain

import java.util.Locale

/**
 * Порт ``models.normalize_cost``: стоимость в одном формате —
 * запятая → точка, один знак после точки дополняется до двух
 * (``9,1`` → ``9.10``), ``9`` остаётся ``9``, пустая строка допустима.
 */
fun normalizeCost(value: String?): String {
    var text = (value ?: "").trim().replace(',', '.')
    if (text.endsWith(".")) text = text.substring(0, text.length - 1)
    if (text.matches(Regex("\\d+\\.\\d"))) text += "0"
    return text
}
