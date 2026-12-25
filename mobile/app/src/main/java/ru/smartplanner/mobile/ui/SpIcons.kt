package ru.smartplanner.mobile.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.path
import androidx.compose.ui.unit.dp

/**
 * Собственные векторные иконки вкладок (без material-icons-extended):
 *  * [Clock] — круглые часы со стрелками (вкладка «Время»);
 *  * [Truck] — грузовик (вкладка «Доставка»);
 *  * [CardDollar] — банковская карта со знаком $ (вкладка «Оплаты»).
 */
object SpIcons {

    val Clock: ImageVector by lazy {
        ImageVector.Builder(
            name = "SpClock",
            defaultWidth = 24.dp,
            defaultHeight = 24.dp,
            viewportWidth = 24f,
            viewportHeight = 24f,
        ).apply {
            path(fill = SolidColor(Color.Black)) {
                // Material AccessTime: круг, вырез и стрелки.
                moveTo(11.99f, 2f)
                curveTo(6.47f, 2f, 2f, 6.48f, 2f, 12f)
                curveTo(2f, 17.52f, 6.47f, 22f, 11.99f, 22f)
                curveTo(17.52f, 22f, 22f, 17.52f, 22f, 12f)
                curveTo(22f, 6.48f, 17.52f, 2f, 11.99f, 2f)
                close()
                moveTo(12f, 20f)
                curveTo(7.58f, 20f, 4f, 16.42f, 4f, 12f)
                curveTo(4f, 7.58f, 7.58f, 4f, 12f, 4f)
                curveTo(16.42f, 4f, 20f, 7.58f, 20f, 12f)
                curveTo(20f, 16.42f, 16.42f, 20f, 12f, 20f)
                close()
                moveTo(12.5f, 7f)
                horizontalLineTo(11f)
                verticalLineTo(13f)
                lineTo(16.25f, 16.15f)
                lineTo(17f, 14.92f)
                lineTo(12.5f, 12.25f)
                close()
            }
        }.build()
    }

    val Truck: ImageVector by lazy {
        ImageVector.Builder(
            name = "SpTruck",
            defaultWidth = 24.dp,
            defaultHeight = 24.dp,
            viewportWidth = 24f,
            viewportHeight = 24f,
        ).apply {
            path(fill = SolidColor(Color.Black)) {
                // Material LocalShipping: кабина, кузов и колёса.
                moveTo(20f, 8f)
                horizontalLineToRelative(-3f)
                verticalLineTo(4f)
                horizontalLineTo(3f)
                curveToRelative(-1.1f, 0f, -2f, 0.9f, -2f, 2f)
                verticalLineToRelative(11f)
                horizontalLineToRelative(2f)
                curveToRelative(0f, 1.66f, 1.34f, 3f, 3f, 3f)
                curveTo(7.66f, 20f, 9f, 18.66f, 9f, 17f)
                horizontalLineToRelative(6f)
                curveToRelative(0f, 1.66f, 1.34f, 3f, 3f, 3f)
                curveTo(19.66f, 20f, 21f, 18.66f, 21f, 17f)
                horizontalLineToRelative(2f)
                verticalLineToRelative(-5f)
                lineToRelative(-3f, -4f)
                close()
                moveTo(6f, 18.5f)
                curveToRelative(-0.83f, 0f, -1.5f, -0.67f, -1.5f, -1.5f)
                curveTo(4.5f, 16.17f, 5.17f, 15.5f, 6f, 15.5f)
                curveTo(6.83f, 15.5f, 7.5f, 16.17f, 7.5f, 17f)
                curveTo(7.5f, 17.83f, 6.83f, 18.5f, 6f, 18.5f)
                close()
                moveTo(19.5f, 9.5f)
                lineToRelative(1.96f, 2.5f)
                horizontalLineTo(17f)
                verticalLineTo(9.5f)
                horizontalLineToRelative(2.5f)
                close()
                moveTo(18f, 18.5f)
                curveToRelative(-0.83f, 0f, -1.5f, -0.67f, -1.5f, -1.5f)
                curveTo(16.5f, 16.17f, 17.17f, 15.5f, 18f, 15.5f)
                curveTo(18.83f, 15.5f, 19.5f, 16.17f, 19.5f, 17f)
                curveTo(19.5f, 17.83f, 18.83f, 18.5f, 18f, 18.5f)
                close()
            }
        }.build()
    }

    val CardDollar: ImageVector by lazy {
        ImageVector.Builder(
            name = "SpCardDollar",
            defaultWidth = 24.dp,
            defaultHeight = 24.dp,
            viewportWidth = 24f,
            viewportHeight = 24f,
        ).apply {
            // Контур банковской карты и магнитная полоса.
            path(
                stroke = SolidColor(Color.Black),
                strokeLineWidth = 1.6f,
                strokeLineCap = StrokeCap.Round,
                strokeLineJoin = StrokeJoin.Round,
            ) {
                moveTo(5f, 5f)
                horizontalLineTo(19f)
                curveTo(20.1f, 5f, 21f, 5.9f, 21f, 7f)
                verticalLineTo(17f)
                curveTo(21f, 18.1f, 20.1f, 19f, 19f, 19f)
                horizontalLineTo(5f)
                curveTo(3.9f, 19f, 3f, 18.1f, 3f, 17f)
                verticalLineTo(7f)
                curveTo(3f, 5.9f, 3.9f, 5f, 5f, 5f)
                close()
                moveTo(3f, 9f)
                horizontalLineTo(21f)
            }
            // Знак $ в свободной нижней части карты.
            path(
                stroke = SolidColor(Color.Black),
                strokeLineWidth = 1.3f,
                strokeLineCap = StrokeCap.Round,
                strokeLineJoin = StrokeJoin.Round,
            ) {
                moveTo(12f, 10.7f)
                verticalLineTo(18.1f)
                moveTo(14.6f, 12.2f)
                curveTo(14.1f, 11.5f, 13.4f, 11.2f, 12.5f, 11.2f)
                curveTo(11.3f, 11.2f, 10.3f, 11.8f, 10.3f, 12.8f)
                curveTo(10.3f, 13.8f, 11.2f, 14.2f, 12.5f, 14.5f)
                curveTo(13.8f, 14.8f, 14.8f, 15.2f, 14.8f, 16.2f)
                curveTo(14.8f, 17.2f, 13.8f, 17.8f, 12.5f, 17.8f)
                curveTo(11.4f, 17.8f, 10.6f, 17.4f, 10.1f, 16.5f)
            }
        }.build()
    }
}
