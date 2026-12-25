package ru.smartplanner.mobile

import android.app.Application
import ru.smartplanner.mobile.data.JsonStore
import ru.smartplanner.mobile.data.SmartPlannerRepository
import ru.smartplanner.mobile.sync.SyncPrefs
import java.io.File

/**
 * Единственный экземпляр хранилища на процесс: репозиторий читается с
 * ``filesDir/data`` (файлы приложения, приватно). Никаких внешних путей
 * без Storage Access Framework.
 */
class SmartPlannerApp : Application() {

    override fun onCreate() {
        super.onCreate()
        DebugReport.install(this)
    }

    val store: JsonStore by lazy { JsonStore(File(filesDir, "data")) }

    val repository: SmartPlannerRepository by lazy { SmartPlannerRepository(store) }

    /** Параметры пары Wi-Fi sync — в приватных SharedPreferences ``sync``. */
    val syncPrefs: SyncPrefs by lazy { SyncPrefs(this) }

    /** Настройки интерфейса (язык, навигация, скрытые вкладки, часы). */
    val uiPrefs: UiPrefs by lazy { UiPrefs(this) }
}
