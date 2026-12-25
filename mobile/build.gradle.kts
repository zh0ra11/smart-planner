// Корневой build-файл: только версии плагинов.
// Матрица AGP 8.5.2 ↔ Gradle 8.7 ↔ Kotlin 1.9.24 ↔ compose-compiler 1.5.14
// зафиксирована в docs/PLAN-ANDROID-APK.md §2; перепроверить при первой
// сборке на Windows.
plugins {
    id("com.android.application") version "8.5.2" apply false
    id("org.jetbrains.kotlin.android") version "1.9.24" apply false
}
