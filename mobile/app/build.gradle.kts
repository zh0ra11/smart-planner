import java.io.FileInputStream
import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Подпись release-APK: mobile/release-signing/keystore.properties (не в git).
// Без файла release собирается неподписанным (для публикации нужен ключ).
val releaseSigningPropsFile = rootProject.file("release-signing/keystore.properties")
val releaseSigningProps = Properties().apply {
    if (releaseSigningPropsFile.exists()) {
        FileInputStream(releaseSigningPropsFile).use { load(it) }
    }
}

android {
    namespace = "ru.smartplanner.mobile"
    compileSdk = 34
    // В Android SDK из Unity 7000.0.0b1 есть только build-tools 36.0.0:
    // фиксируем явно, иначе AGP полезет скачивать свою версию.
    buildToolsVersion = "36.0.0"

    defaultConfig {
        applicationId = "ru.smartplanner.mobile"
        minSdk = 26
        targetSdk = 34
        versionCode = 9
        versionName = "0.3.3"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (releaseSigningPropsFile.exists()) {
            create("release") {
                storeFile = rootProject.file(releaseSigningProps.getProperty("storeFile"))
                storePassword = releaseSigningProps.getProperty("storePassword")
                keyAlias = releaseSigningProps.getProperty("keyAlias")
                keyPassword = releaseSigningProps.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        debug {
            isMinifyEnabled = false
        }
        release {
            // Release-ключ из mobile/release-signing/ (в git не попадает).
            if (releaseSigningPropsFile.exists()) {
                signingConfig = signingConfigs.getByName("release")
            }
            isDebuggable = false
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        compose = true
    }

    composeOptions {
        // Compose compiler 1.5.14 парно требует Kotlin 1.9.24.
        kotlinCompilerExtensionVersion = "1.5.14"
    }

    packaging {
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
    }

    lint {
        // В SDK из Unity 7000 установлена платформа android-37.0, которую lint
        // AGP 8.5.2 не парсит (For input string: "37.0") — release-сборку
        // проверяем тестами и apksigner, без lintVital.
        checkReleaseBuilds = false
    }
}

dependencies {
    // JSON: Gson 2.11.0 — работает на JVM (unit-тесты) и на Android без
    // плагина компилятора; неизвестные поля держим в JsonObject (raw).
    implementation("com.google.code.gson:gson:2.11.0")

    implementation(platform("androidx.compose:compose-bom:2024.06.00"))
    implementation("androidx.activity:activity-compose:1.9.0")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.2")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui-tooling-preview")

    testImplementation("junit:junit:4.13.2")

    debugImplementation("androidx.compose.ui:ui-tooling")
}
