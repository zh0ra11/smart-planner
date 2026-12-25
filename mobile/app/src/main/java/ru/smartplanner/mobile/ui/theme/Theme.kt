package ru.smartplanner.mobile.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import ru.smartplanner.mobile.UiPrefs

private val DarkScheme = darkColorScheme(
    primary = AccentBlue,
    onPrimary = InkDeep,
    secondary = AccentMint,
    onSecondary = InkDeep,
    tertiary = WarnAmber,
    onTertiary = InkDeep,
    background = InkDeep,
    onBackground = TextPrimary,
    surface = InkPanel,
    onSurface = TextPrimary,
    surfaceVariant = InkPanel,
    onSurfaceVariant = TextSecondary,
)

// Полностью чёрная тема (AMOLED): фон #000000, поверхности как в desktop
// пресете «Чёрная (OLED)»; контейнеры Material 3 тоже уводим в чёрный.
private val AmoledScheme = darkColorScheme(
    primary = AccentBlue,
    onPrimary = InkDeep,
    secondary = AccentMint,
    onSecondary = InkDeep,
    tertiary = WarnAmber,
    onTertiary = InkDeep,
    background = AmoledBlack,
    onBackground = TextPrimary,
    surface = AmoledSurface,
    onSurface = TextPrimary,
    surfaceVariant = AmoledSurface2,
    onSurfaceVariant = TextSecondary,
    surfaceTint = AccentBlue,
    surfaceBright = AmoledSurface3,
    surfaceDim = AmoledBlack,
    surfaceContainerLowest = AmoledBlack,
    surfaceContainerLow = Color(0xFF050608),
    surfaceContainer = AmoledSurface,
    surfaceContainerHigh = AmoledSurface2,
    surfaceContainerHighest = AmoledSurface3,
    outline = AmoledBorder,
    outlineVariant = AmoledBorder,
)

private val LightScheme = lightColorScheme(
    primary = AccentBlueOnLight,
    secondary = AccentMint,
    tertiary = WarnAmber,
    background = SurfaceLight,
    onBackground = InkOnLight,
    surface = Color(0xFFFFFFFF),
    onSurface = InkOnLight,
    surfaceVariant = Color(0xFFE6EAF0),
    onSurfaceVariant = Color(0xFF4A5360),
)

/** Тема оформления: dark, amoled, light или system (см. UiPrefs). */
@Composable
fun SmartPlannerTheme(
    theme: String = UiPrefs.THEME_DARK,
    content: @Composable () -> Unit,
) {
    val scheme = when (theme) {
        UiPrefs.THEME_LIGHT -> LightScheme
        UiPrefs.THEME_AMOLED -> AmoledScheme
        UiPrefs.THEME_SYSTEM -> if (isSystemInDarkTheme()) DarkScheme else LightScheme
        else -> DarkScheme
    }
    MaterialTheme(colorScheme = scheme, content = content)
}
