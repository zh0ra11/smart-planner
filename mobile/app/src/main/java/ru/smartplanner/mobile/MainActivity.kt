package ru.smartplanner.mobile

import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.toArgb
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import ru.smartplanner.mobile.ui.AppRoot
import ru.smartplanner.mobile.ui.PlannerViewModel
import ru.smartplanner.mobile.ui.theme.SmartPlannerTheme

/**
 * Точка входа Phase 1 (Q2): одна Activity, вкладки и редакторы — в
 * [AppRoot]. Репозиторий один на процесс ([SmartPlannerApp]), состояние
 * экранов держит [PlannerViewModel]; загрузка — один раз при старте.
 */
class MainActivity : ComponentActivity() {

    private lateinit var vm: PlannerViewModel

    override fun attachBaseContext(newBase: Context) {
        super.attachBaseContext(AppLocale.wrap(newBase))
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        DebugReport.log(this, "MainActivity.onCreate")
        val app = application as SmartPlannerApp
        val factory = viewModelFactory {
            initializer {
                DebugReport.log(null, "PlannerViewModel.create")
                PlannerViewModel(app.store, app.repository, app.syncPrefs, app, app.uiPrefs)
            }
        }
        vm = ViewModelProvider(this, factory)[PlannerViewModel::class.java]
        DebugReport.log(this, "MainActivity.setContent start")
        setContent {
            val state by vm.state.collectAsState()
            SmartPlannerTheme(theme = state.ui.theme) {
                val background = MaterialTheme.colorScheme.background
                SideEffect {
                    // Системные полосы в цвет фона: в AMOLED — чистый чёрный.
                    window.statusBarColor = background.toArgb()
                    window.navigationBarColor = background.toArgb()
                }
                Surface(
                    color = MaterialTheme.colorScheme.background,
                    modifier = Modifier.fillMaxSize(),
                ) {
                    AppRoot(vm)
                }
            }
        }
        DebugReport.log(this, "MainActivity.onCreate done")
    }

    override fun onStart() {
        super.onStart()
        // Автосинхронизация: приложение на экране — можно синхронизироваться.
        vm.onForeground()
    }

    override fun onStop() {
        super.onStop()
        // Поворот экрана не уводит приложение в фон.
        if (!isChangingConfigurations) vm.onBackground()
    }

    override fun onResume() {
        super.onResume()
        DebugReport.log(this, "MainActivity.onResume")
    }
}
