# Smart Planner — Android (mobile/)

Kotlin + Jetpack Compose, один модуль `:app`. План и правила формата данных —
[`../docs/PLAN-ANDROID-APK.md`](../docs/PLAN-ANDROID-APK.md). Здесь
слой данных (Q1), Phase-1 UI (Q2) и Wi-Fi синхронизация с ПК по протоколу v1
(Q4): `sync/` — клиент `src/sync_server.py`, секция в настройках.

## Версии (зафиксированы, перепроверить при первой сборке)

| Компонент | Версия | Где |
|---|---|---|
| AGP | 8.5.2 | `build.gradle.kts` |
| Gradle | 8.7 | `gradle/wrapper/gradle-wrapper.properties` |
| Kotlin | 1.9.24 | `build.gradle.kts` |
| Compose compiler | 1.5.14 (пара Kotlin 1.9.24) | `app/build.gradle.kts` |
| Compose BOM | 2024.06.00 | `app/build.gradle.kts` |
| activity-compose | 1.9.0 | `app/build.gradle.kts` |
| JSON | Gson 2.11.0 (выбран: round-trip unknown полей через `JsonObject`, работает в JVM-тестах без Robolectric) | `app/build.gradle.kts` |
| compileSdk / targetSdk / minSdk | 34 / 34 / 26 | `app/build.gradle.kts` |
| buildToolsVersion | **36.0.0** (единственная в SDK из Unity 7000) | `app/build.gradle.kts` |

`java.time` используется напрямую — при minSdk 26 desugaring не нужен.

## Чего намеренно нет

- `gradle/wrapper/gradle-wrapper.jar` — бинарный jar не коммитится из Linux;
  скрипты `gradlew`/`gradlew.bat` — стандартные из Gradle 8.7. На Windows
  достаньте jar из `gradle-8.7-bin.zip`
  (`gradle-8.7/lib/plugins/gradle-wrapper-main-*.jar` не нужен — проще
  один раз выполнить `gradle wrapper --gradle-version 8.7` в этой папке,
  он перезапишет и скрипты, и properties без расхождений).
- `local.properties` — путь к SDK задаётся окружением, не файлом в git.
- Firebase/GMS/ML Kit — никаких; разрешения: `INTERNET`, `POST_NOTIFICATIONS`, `SCHEDULE_EXACT_ALARM` + `USE_EXACT_ALARM` (Android 14+), `RECEIVE_BOOT_COMPLETED`.

## Сборка на Windows

```powershell
$env:JAVA_HOME   = 'C:\Program Files\Unity\Hub\Editor\7000.0.0b1\Editor\Data\PlaybackEngines\AndroidPlayer\OpenJDK'
$env:ANDROID_HOME = 'C:\Program Files\Unity\Hub\Editor\7000.0.0b1\Editor\Data\PlaybackEngines\AndroidPlayer\SDK'
Set-Location -LiteralPath 'D:\!WSL\MY\SmartCalendar\mobile'
.\gradlew.bat assembleDebug
# APK: app\build\outputs\apk\debug\app-debug.apk
```

Если каталога `AndroidPlayer\SDK\licenses\` нет — создать и заглушить
соглашения (AGP иначе полезет скачивать компоненты), либо один раз
прогнать `sdkmanager --licenses`. `adb` там же в `platform-tools`.
Проверка телефона: `adb shell getprop ro.build.version.sdk`.

Unit-тесты (чистый JVM, Android не нужен):

```powershell
.\gradlew.bat testDebugUnitTest
```

Release-APK (подпись release-ключом из `release-signing/`, см. ниже):

```powershell
.\gradlew.bat :app:testDebugUnitTest :app:assembleDebug :app:assembleRelease
# debug:   app\build\outputs\apk\debug\app-debug.apk
# release: app\build\outputs\apk\release\app-release.apk
```

`lintVitalRelease` отключён в `app/build.gradle.kts` (`lint { checkReleaseBuilds = false }`):
в Android SDK из Unity 7000 есть платформа `android-37.0`, которую lint AGP 8.5.2
не парсит (`For input string: "37.0"`); release проверяется JVM-тестами и
`apksigner verify`.

## Релизная подпись

- Ключ и пароли лежат в `mobile/release-signing/` (в `.gitignore`, в Git не
  попадают): `smartplanner-release.jks` (PKCS12, RSA 4096, alias `smartplanner`,
  срок 10000 дней) и `keystore.properties`. `app/build.gradle.kts` читает
  `keystore.properties`, если файл есть; без него release собирается
  неподписанным.
- **Обязательно сделайте резервную копию** обоих файлов вне репозитория.
  Потеря ключа/пароля = невозможность обновлять установленный release-APK
  (Android не поставит APK с другой подписью поверх старого).
- Сертификат release: `CN=Smart Planner, OU=Android, O=z.h.0.r.a, L=Minsk, C=BY`;
  SHA-256 отпечаток `9b6e60f750b1828436a8d89e8a11caba0352da8eb413426b18b2299e07a4c961`;
  подпись APK Scheme v2, `application-debuggable` отсутствует (`false`).
- Debug-APK подписан автоматическим `%USERPROFILE%\.android\debug.keystore`
  этого ПК. Он ставится поверх 0.3.2/0.3.3 debug (P60 Pro), но не подходит для
  публикации: на другой машине ключ другой — обновление поверх не встанет
  (`INSTALL_FAILED_UPDATE_INCOMPATIBLE`), а отладочная сборка извлекаема через
  `run-as`.
- Release-APK **не ставится поверх debug-сборки** на P60 Pro (другая подпись).
  Перед переходом на release: экспорт `.sp` или синхронизация с ПК → удалить
  debug → установить release → импортировать `.sp` → заново спарить sync.
  Либо продолжать обновлять debug-сборку на этом ПК. `applicationId`
  (`ru.smartplanner.mobile`) не менять; `versionCode` повышать при каждом
  релизе (сейчас 9 / 0.3.3).

## Структура

```
mobile/
  settings.gradle.kts / build.gradle.kts / gradle.properties
  gradle/wrapper/gradle-wrapper.properties      # jar добавляется на Windows
  app/src/main/AndroidManifest.xml              # INTERNET, POST_NOTIFICATIONS,
                                              # SCHEDULE_EXACT_ALARM + USE_EXACT_ALARM,
                                              # RECEIVE_BOOT_COMPLETED
  app/src/main/res/
    values/strings.xml            (EN default)  values-ru/strings.xml (RU)
    values/themes.xml             # XML-тема окна, Material3 — в Compose
    mipmap-anydpi-v26/, drawable/ # векторная иконка без бинарников
  app/src/main/java/ru/smartplanner/mobile/
    MainActivity.kt               # хост UI: AppLocale.wrap, тема, AppRoot, VM
    SmartPlannerApp.kt            # store/repository/syncPrefs/uiPrefs на процесс
    UiPrefs.kt                    # SharedPreferences("ui"): язык, тема, меню, вкладки,
                                  # режим календаря, часы, «Назад», страница по умолчанию
    AppLocale.kt                  # локаль system/ru/en через attachBaseContext
    ui/SpIcons.kt                 # свои векторные иконки: часы, грузовик, карта с $
    ui/theme/                     # Material 3: тёмная/AMOLED/светлая/системная
    ui/                           # PlannerViewModel, AppRoot (низ/бок/справа + «Ещё»),
                                  # CalendarScreen (1м/3м/Год, пикер, свайп),
                                  # PlansScreen, PaymentsScreen (сворачиваемая история),
                                  # TimeScreen (часы + sync с ПК), HabitsScreen,
                                  # ImportantScreen, DeliveryScreen, EventEditorScreen,
                                  # NotesScreen, NoteEditorScreen, SettingsScreen
                                  # (SAF .sp + sync + шаблоны + интерфейс), Components, EventDraft
    data/
      Config.kt        # STATUS_TODO/STATUS_DONE и прочее — как config.py
      Json.kt          # аккуратные читалки полей JsonObject
      Event.kt         # порт models.Event: все 25 полей + raw unknown
      Note.kt          # порт notes.Note + parse_note_tags
      EventFile.kt     # events/migrations/unknown top-level
      JsonStore.kt     # filesDir/data/: tmp+fsync+rename, .bak-/.corrupt-, байт-в-байт
      SpBundle.kt      # .sp: ZIP manifest.json + data/*.json (все файлы)
      PaymentArchive.kt # порт payment_archive.PaymentRecord (12 ключей + raw)
      Templates.kt     # порт templates.py: Template/TemplateStep + _safe_tags
      Delivery.kt      # порт delivery.py: DeliveryPlan/DeliveryDay (raw unknown)
      SmartPlannerRepository.kt  # CRUD, дата, habit_log, поиск, архив, шаблоны,
                                 # доставка (sync связанных событий, архив)
    domain/
      Time.kt          # ISO как Python isoformat (микросекунды 6 цифр)
      MonthGrid.kt     # раскладка месяца: 42 ячейки с понедельника
      YearMonthLayout.kt # чистая раскладка карточки месяца «Года» (hit-test 42 ячеек)
      NotificationPlan.kt # ближайший триггер напоминания (чистая логика)
      CustomInterval.kt # порт recurrence.py: 1h3d2m1y, перенос на конец месяца
      Recurrence.kt    # порт storage.py: next_occurrence, matches_date, between
      Normalize.kt     # normalize_cost
      TimeCalc.kt      # сдвиг дат, calendar_diff, формат, fixed-пояса ПК
      CalendarView.kt  # режимы 1м/3м/Год, месяцы и диапазон сетки
      HabitStats.kt    # серия, 7 дней, отметки, всего дней привычки
      ImportantDates.kt # дата отметки «Важного»: yearly — текущий год
      BackPolicy.kt    # чистая логика «Назад»: exit / default_tab / double
      NavTabs.kt       # раскладка вкладок: панель + «Ещё» (низ/бок/справа)
    sync/
      SyncApi.kt       # чистые функции протокола v1.1: applied_sync_id/origin/rev,
                       # status, proof, снимок/применение (совпавшие файлы не пишутся)
      SyncClient.kt    # HttpURLConnection: ping(device,nonce)/pair/sync/status
                       # (long-poll 25 с, RequestHandle.cancel), таймауты 5/30/35 c
      SyncPrefs.kt     # SharedPreferences("sync"): base_url/token/device_id/first_sync_done,
                       # autoSync, lastRev, appliedSyncId, dirty, lastSuccessAt, lastPcClocks
      AutoSyncPolicy.kt # backoff 30с→5мин, debounce 3/15 с, лимит 6/мин, decide()
    notifications/
      NotificationScheduler.kt # AlarmManager: постановка/снятие/снуж/тест
      NotificationReceiver.kt  # показ уведомления, канал events (звук/вибрация/visibility),
                               # ACTION_SNOOZE
      BootReceiver.kt          # BOOT_COMPLETED / MY_PACKAGE_REPLACED / TIME_SET /
                               # TIMEZONE_CHANGED / SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED
                               # → rescheduleAll
      OemSettings.kt           # OEM-детект, автозапуск/батарея/уведомления, подсказки
  app/src/test/java/ru/smartplanner/mobile/
    SerializationTest.kt   # round-trip unknown-полей, статусы, отсутствие updated_at
    RecurrenceTest.kt      # monthly 31, 29 февраля, day_of_month, every_calendar, через полночь
    JsonStoreTest.kt       # атомарность, бэкапы, corruption без перезаписи
    RepositoryTest.kt      # habit_log, даты, поиск, миграции
    MonthGridTest.kt       # 42 ячейки, старт с пн, старты 1-го с вс/пн/ср, 2028-02-29, через год
    PaymentArchiveTest.kt  # оплаты: архив, просрочка, снятие, fail-closed, toEvent
    NotificationPlanTest.kt # триггеры напоминаний: all-day/timed/повторы/прошедшие/битые
    SyncProtocolTest.kt    # запросы/ответы v1, фильтрация имён, снимок, применение с бэкапом
    QuickInputParserTest.kt # RU/EN фразы: даты/время/повторы/теги против desktop parser
    TemplatesTest.kt      # шаблоны: JSON 1:1, put/save_event/apply/remove, fail-closed
    DeliveryTest.kt       # доставка: JSON 1:1, события, завершение/архив, fail-closed
    TimeCalcTest.kt       # сдвиг дат, конец месяца/29.02, calendar_diff, формат, fixed-пояса
    CalendarViewTest.kt   # режимы 1м/3м/Год, месяцы ±1, диапазон сетки
    CalendarEventDaysTest.kt # eventDaysBetween == обход по дням; habits/important
    HabitStatsTest.kt     # серия, неделя, всего отметок/дней, старт привычки
    ImportantDatesTest.kt # yearly-отметка в текущем году, 29.02, месяцы
    BackPolicyTest.kt     # «Назад»: exit, default_tab, два нажатия за 2 с
    NavTabsTest.kt        # низ 4+«Ещё», скрытые, боковая панель
```

## Правила формата (кратко, детали — план §3)

- Статусы — русские строки `"Не готово"`/`"Готово"`.
- Отсутствующие `created_at`/`updated_at` **не фабрируются** при чтении и не
  пишутся обратно; `touch()` вызывается только при реальной правке.
- Неизвестные поля событий/заметок и неизвестные файлы
  (`deliveries.json`, `templates.json`, `holidays.json`,
  `payment_archive.json`) round-trip'ятся без изменений; `migrations`
  сохраняется и пишется отсортированным.
- Отметка «Готово» у привычки/оплаты/повтора — в `habit_log` на дату,
  `status` не меняется; у разового — в `status`.
- `.sp` — ZIP `manifest.json` + `data/*.json`; при импорте `settings.json`
  пропускается, битый JSON в архиве отменяет импорт целиком (fail closed).

## Что добавлено в Q2 (Phase 1 UI)

Минимальный рабочий UI на Compose Material 3; без GMS, без облаков, новых
разрешений и тяжёлых зависимостей (добавлена только
`androidx.lifecycle:lifecycle-viewmodel-compose:2.8.2`).

Вкладки снизу: **Сегодня · Планы · Заметки · Настройки** (тёмная тема
сохранена). Редакторы — полноэкранные поверх вкладок (без навигационной
библиотеки — один уровень вложенности).

| Файл | Что |
|---|---|
| `SmartPlannerApp.kt` | один `JsonStore`/репозиторий на процесс (`filesDir/data`) |
| `MainActivity.kt` | хост: тема + `AppRoot`, ViewModel через factory |
| `ui/PlannerViewModel.kt` | состояние экранов (`StateFlow`), все операции с диском на `Dispatchers.IO`; сообщения об ошибках — ресурс (`Msg`), `StoreRead/WriteException` не роняют UI |
| `ui/EventDraft.kt` | чистая логика формы: валидация даты/времени, `normalizeTime`, применение к существующему `Event` на месте (unknown-поля не теряются), `filterNotesByQuery`, `formatDay` |
| `ui/AppRoot.kt` | Scaffold: вкладки, FAB, snackbar, оверлеи редакторов |
| `ui/PlansScreen.kt` | все события с датой ближайшего вхождения (`effectiveDate`), поиск `searchEvents`, строка с датой вхождения для отметки; выполненные скрыты по умолчанию, FilterChip «Показать/Скрыть выполненные» |
| `ui/EventEditorScreen.kt` | title/date(валидация)/time/description/tags, выбор повторения (пресеты + свободная строка `every_days:`/`every_calendar:`), switch payment/habit/important/notify, стоимость+валюта (циклическая кнопка BYN→USD→EUR→RUB), «Готово сегодня», удаление с подтверждением |
| `ui/NotesScreen.kt` | `notesSorted()` (новые сверху), поиск, фильтр-чипы по папкам-тегам + «Без тега» |
| `ui/NoteEditorScreen.kt` | тело + теги (`formatNoteTags`/`parseNoteTags`), сохранение/удаление |
| `ui/SettingsScreen.kt` | счётчики, ошибки загрузки, экспорт/импорт `.sp` через SAF (`CreateDocument`/`OpenDocument`), поток операций |
| `ui/Components.kt` | `EventRow`, шапки, точка цвета, `recurrenceLabel`, collectAsState-value |

`data/SpBundle.kt` — потоковые перегрузки `export(OutputStream)`/`import(InputStream)`:
чтение и запись архива SAF без temp-файлов вне `filesDir/data`; файловые
версии сохранены (тесты). `data/`, `domain/`, формат JSON и модели — без
изменений (только добавлены зависимости в `app/build.gradle.kts` и
`android:name=".SmartPlannerApp"` в манифест).

Строки: ~45 новых ключей в `values/strings.xml` (EN) и `values-ru/strings.xml`
(RU). `placeholder_*` и счётчики из Phase 0 переиспользованы.

Тесты Q2: `EventDraftTest.kt` (валидация, нормализация, unknown-поля,
фильтры, `formatDay`); в `JsonStoreTest.kt` добавлен round-trip
потоковых перегрузок `.sp` (File-версии и ранее исправленные Windows-тесты
не тронуты).

## Что добавлено в Q4 (Wi-Fi синхронизация с ПК)

Клиент протокола v1 настольного `src/sync_server.py` (порт 8766). Слияние
делает ПК (`sync_merge`), телефон только отправляет свои файлы и применяет
ответ. Новых зависимостей нет: Gson (уже есть) + `HttpURLConnection`.
Новых разрешений нет — добавлен только `android:usesCleartextTraffic="true"`
(HTTP только LAN, TLS в v1 сознательно не делаем, план §6.2).

| Файл | Что |
|---|---|
| `sync/SyncApi.kt` | чистые функции (JVM-тестируемые): `SYNC_FILES` (events/notes/deliveries/payment_archive), `isSafeFileName` (`^[A-Za-z0-9_.\-]+\.json$`, исключая `settings*.json`, `*.bak-*`, `*.corrupt-*`), `buildSnapshot` (нет файла → null; битый JSON → `SyncSnapshotException`, файл не трогается), `pairRequestBody`/`syncRequestBody` (null-файлы пишутся как JSON-null — режим «Заменить»), `parsePingResponse`/`parsePairResponse`/`parseSyncResponse` (summary `{file:{added,updated,deleted,conflicts}}`, `conflicts[]`, `warnings[]` — всё безопасно, мусор не роняет), `applyFiles` (только безопасные имена, через `writeBytes(backup=true)`), `formatSummary`, `requireObject` (поле `error` → `SyncServerException`, текст сервера как есть) |
| `sync/SyncClient.kt` | HTTP: connect 5 c / read 30 c, `Accept: application/json`, `Content-Type: application/json; charset=utf-8`; `normalizeBaseUrl` (добавляет `http://`, режет хвостовые `/`); токен **только** в заголовке `Authorization: Bearer` — его нет в телах, URL и текстах исключений; не-2xx читает `errorStream` и парсит `{error}` |
| `sync/SyncPrefs.kt` | `SharedPreferences("sync", MODE_PRIVATE)`: `base_url`/`token`/`device_id`/`first_sync_done`; вне каталога данных и `.sp`; `clear()` — «Отвязать» |
| `ui/PlannerViewModel.kt` | `SyncState` в `State.sync` (baseUrl/paired/busy/statusMessage/syncSummary/conflictsCount/warnings/canRetry/showModeDialog); `connectSync` (ping→pair→сохранить), `disconnectSync`, `syncNow`, `chooseSyncMode(replace)`, `cancelSyncMode`, `retrySync`. Первый sync при непустом телефоне и `!first_sync_done` — диалог «Объединить (рекомендуется)/Заменить телефон данными ПК»; «Заменить» шлёт четыре null (ПК не меняется). При сетевой/серверной ошибке `sync_id`+payload держатся в памяти — «Повторить» шлёт тот же `sync_id` (сервер идемпотентен). Успех: `applyFiles` → `repository.load()` → `rebuild()`, summary/warnings/conflicts в UI (warnings ≤3). Сеть и диск — только `Dispatchers.IO` |
| `ui/SettingsScreen.kt` | секция «Синхронизация с ПК»: поля адреса и 6-значного кода, статус «Подключено: …», кнопки Подключить/Синхронизировать/Отвязать/Повторить, busy-индикатор, статус/summary/conflicts/warnings, подсказка про одну Wi-Fi сеть и «Синхронизация с Android» на ПК; `AlertDialog` выбора режима |
| `data/Json.kt` | добавлен `internal stringListOrNull` (для `warnings`); остальное без изменений |

Строки: 25 ключей `sync_*` в `values/strings.xml` (EN) и `values-ru/strings.xml`
(RU); `sync_address_hint` (`http://192.168.1.10:8766`) — `translatable="false"`
в обоих файлах, наборы ключей совпадают (кроме `app_name`, как в Q2).

Тесты Q4: `SyncProtocolTest.kt` (11 тестов, JVM, без HTTP-сервера) — тела
pair/sync (включая null → JSON-null и отсутствие токена в теле), `requireObject`
с русским `error` и мусором, разбор pair/sync-ответов и фильтрация опасных
имён, матрица `isSafeFileName`, снимок из временного `JsonStore` (отсутствующий
файл → null, неизвестные файлы не отправляются), битый JSON → исключение и файл
не изменён (без sidecar-копий), применение ответа (written/skipped, бэкап,
неучастники не тронуты), round-trip применённого события через репозиторий
(unknown-поле выживает), `formatSummary`.

## Что добавлено в Q6a (вкладка «Календарь»)

Пятая вкладка нижней навигации: **Сегодня · Календарь · Планы · Заметки ·
Настройки**. Новых зависимостей нет (иконки — `material-icons-core`, уже
подключён через BOM): «Календарь» — `Icons.Filled.DateRange`, «Сегодня»
перевешена на `Icons.Filled.Done`, чтобы не дублировать глиф.

| Файл | Что |
|---|---|
| `domain/MonthGrid.kt` | чистая раскладка: `monthGrid(year, month)` — ровно 42 даты, первая — понедельник недели 1-го числа (`TemporalAdjusters.previousOrSame(MONDAY)`); формат данных не затронут |
| `ui/CalendarScreen.kt` | заголовок «Месяц год» из `R.array.months_full`, кнопки ‹ / «Сегодня» / ›; сетка 7×6 с подписями пн–вс; дни вне месяца приглушены (alpha 0.4), сегодняшний — цвет `primary`, выбранный — круг `primary`; точка под числом, если `vm.eventsOn(date)` непусто (множество «занятых» дат считается один раз на 42 ячейки, `remember(grid, state)`); агенда выбранного дня: `EventRow` с чекбоксом (`vm.setDone(id, selected, !doneOn)`) и открытием редактора (`vm.openEventEditor`), пустое состояние `calendar_empty`; месяц/выбор — локально в `rememberSaveable` (epochDay Long) |
| `ui/PlannerViewModel.kt` | `Tab.CALENDAR` в enum; `eventsOn(day)` — обёртка над `repository.eventsForDate` (чтение памяти, не диска) |
| `ui/AppRoot.kt` | вкладка в `NavigationBar`, ветки `when` (FAB создания события работает и на календаре) |
| `res/values/arrays.xml`, `res/values-ru/arrays.xml` | `months_full` (12, именительный падеж) и `weekdays_short` (7, пн–вс) — имена и длины совпадают |

Строки: `tab_calendar`, `calendar_month_title` (`%1$s %2$d`),
`calendar_goto_today`, `calendar_empty` — в `values/strings.xml` (EN) и
`values-ru/strings.xml` (RU); наборы ключей совпадают (кроме `app_name`).

Тесты Q6a: `MonthGridTest.kt` (8 тестов, чистый JVM) — инвариант 42 ячеек/понедельника
для всех месяцев 2026, старт месяца с пн (06-2026), вс (11-2026, индекс 1-го = 6),
ср (07-2026, индекс 2), високосный 02-2028 (содержит 29.02, конец 12.03), переходы
через год в обе стороны (12-2026 → январь, 01-2027 → декабрь), счётчик дней
соседних месяцев. Даты проверены вычислением на Python (2026-12-25).

## Что добавлено в Q6b (локальные уведомления)

Напоминания о событиях без новых зависимостей: платформенные
`AlarmManager`/`Notification` (minSdk 26), канал `events`, «Отложить 10 мин»,
перепланировка после перезагрузки. Тестовое уведомление и управление
разрешениями — в «Настройках».

| Файл | Что |
|---|---|
| `domain/NotificationPlan.kt` | чистый расчёт `nextTrigger(event, now)`: только `notify`; нет даты → null; разовое — дата+время (all-day → 00:00, N04), прошедшее → null; повторяющееся — `Recurrence.nextOccurrenceDateTime(event, now)` (строго «после now», без зацикливания) |
| `notifications/NotificationScheduler.kt` | `reschedule(context, events)` (VM, IO) и `rescheduleAll(context)` (BOOT/REPLACED/после показа — читает `filesDir/data` сам; при битых файлах ничего не отменяет); `setExactAndAllowWhileIdle` при `canScheduleExactAlarms()` (API<31 — всегда), иначе `setAndAllowWhileIdle`, `SecurityException` → inexact; `PendingIntent.getBroadcast` `FLAG_UPDATE_CURRENT\|FLAG_IMMUTABLE`, requestCode = хэш id события (0x40000000 — снуж); список id в SharedPreferences `notifications` — снятие удалённых; `scheduleSnooze`, `showTest`; ошибки — только `DebugReport.log` |
| `notifications/NotificationReceiver.kt` | `ACTION_SHOW` — текст из extras (снуж) или свежий из хранилища по id; канал HIGH, `BigTextStyle`, small icon `R.drawable.ic_stat_event` (vector), тап → `MainActivity`, экшен «Отложить 10 мин» → `ACTION_SNOOZE` (cancel + `scheduleSnooze`); для повтора после показа — `rescheduleAll` в `goAsync`-потоке; при выключенных уведомлениях — тихий skip |
| `notifications/BootReceiver.kt` | `BOOT_COMPLETED` / `MY_PACKAGE_REPLACED` → `rescheduleAll` в потоке с `goAsync` |
| `ui/PlannerViewModel.kt` | параметр `appContext: Context? = null`; `rescheduleNotifications()` после загрузки в init, в конце `runIo` (save/delete/setDone), после импорта `.sp` и после успешного sync — все на `Dispatchers.IO` |
| `ui/SettingsScreen.kt` | карточка «Уведомления»: статус уведомлений (`areNotificationsEnabled`), статус точных будильников (`canScheduleExactAlarms`, API 31+), «Разрешить уведомления» (API 33+, `RequestPermission`), «Разрешить точные будильники» (`ACTION_REQUEST_SCHEDULE_EXACT_ALARM`, fallback — `ACTION_APPLICATION_DETAILS_SETTINGS`), «Проверить уведомление», подсказка EMUI; статусы перечитываются на каждый `ON_RESUME` (`LocalLifecycleOwner` + `LifecycleEventObserver`) |
| `AndroidManifest.xml` | разрешения `POST_NOTIFICATIONS`, `SCHEDULE_EXACT_ALARM`, `RECEIVE_BOOT_COMPLETED`; receivers: `NotificationReceiver` (exported=false), `BootReceiver` (exported=true — широковещания шлёт система) |
| `res/drawable/ic_stat_event.xml` | белый vector-силуэт часов для status bar |

Строки: 14 ключей `notif_*` в обеих локалях (`notif_title`,
`notif_status_on/off`, `notif_exact_on/off`, `notif_allow`, `notif_allow_exact`,
`notif_test`, `notif_emui_hint`, `notif_channel_name/desc`, `notif_snooze`,
`notif_test_title/text`).

Тесты Q6b: `NotificationPlanTest.kt` (16 тестов, чистый JVM) — all-day 00:00,
timed, прошедшие/daily-до-и-после-времени, weekly→понедельник, monthly→15.01,
`day_of_month:7`, `every_days:10`, `every_hours:6`, `notify=false`, даты нет,
битое время → полночь, числовое вне границ → кламп, неподдерживаемый повтор → null.

## Что добавлено в Q6c (оплаты и архив)

Паритет оплат с desktop (`src/payment_archive.py`, `storage.py:
toggle_payment/_toggle_one_time_payment/_sync_archive_record_removed/
payment_due_date/_payment_closed_occurrences`). Формат
``payment_archive.json`` 1:1 (``{"records": [...]}``, порядок ключей
``to_dict``, unknown-поля записи и верха файла сохраняются). Файл уже
участвует в sync (TWO_WAY_FILES) и ``.sp`` — ничего в формате не менялось.

| Файл | Что |
|---|---|
| `data/PaymentArchive.kt` | `PaymentRecord` (порт класса): 12 известных ключей + raw-unknown; `amountLabel`, `fromEvent(kind = delivery_kind → "payment")`, `toJson` (порядок desktop, null у due/recurrence), `fromJson` (falsy-дефолты как ``str(x or …)``), `toEvent(when)` — новый id, пустой habit_log, статус TODO, снятие delivery-привязок; kind=delivery → payment=false/cost="" |
| `data/SmartPlannerRepository.kt` | `archiveList: MutableList<PaymentRecord>` + `unknownArchiveTop` вместо `ArchiveMark`; загрузка fail-closed (`blockedFiles`/`loadErrors`); `saveArchive()` (атомарно, бэкап, blocked→`StoreWriteException`); `archiveRecords()` (сорт (paid_on, archived_at) desc — порт `records()`); `payments()` (порт сортировки: срок, без даты в конце, title casefold); `togglePayment(eventId, day, dueDate=null)` — точный порт `toggle_payment`: разовая → `_toggle_one_time_payment` (отметка+архив при history и **удаление события**; снятие → `remove_for`), повторяющаяся — closed-периоды (due_date → fallback next_occurrence(paid_on) + «остатки» отметок по порядку с вычетом архивных paid_on), повторная оплата в тот же день при оставшейся просрочке, снятие отметки/записи (victim = max(due_date, archived_at)), `payment_history=false` — только habit_log (дубли отметок за день, как desktop); ветвь `linked_payment` (планы доставок) опущена — плана доставки на телефоне нет; `setDone` для payment делегирует `togglePayment` (порт `set_done_on`); `deletePaymentRecord`/`clearPaymentArchive` + `_sync_archive_record_removed` |
| `ui/PlannerViewModel.kt` | `Tab.PAYMENTS`; `State.payments: List<PaymentRow(displayDate, overdue, event)>` и `State.archive` (пересчёт в `rebuild()`); методы `togglePayment`, `deleteArchiveRecord`, `clearArchive` (через `runIo` → rebuild + rescheduleNotifications) |
| `ui/PaymentsScreen.kt` | список оплат: чекбокс «оплачено сегодня» → `togglePayment(id, сегодня)`, сумма (`costLabel`), срок (`payment_due_date` — просрочка остаётся текущей), метка «Просрочено», тап → редактор; секция «История оплат»: записи (сумма, «оплата дд.мм.гггг», «за дд.мм.гггг»), удаление с подтверждением, «Очистить историю» с подтверждением; пустые состояния |
| `ui/EventEditorScreen.kt`, `ui/EventDraft.kt` | переключатель «История» (`payment_history`) у оплаты — включается с телефона |
| `ui/AppRoot.kt` | вкладка «Оплаты» (иконка `Icons.Filled.ShoppingCart`, material-icons-core) между «Планы» и «Заметки»; FAB создания события сохранён |

Строки: 13 ключей (tab_payments/payments_*/f_payment_history) в обеих
локалях; кнопки подтверждений переиспользуют существующие
`btn_delete`/`btn_cancel`.

Тесты Q6c: `PaymentArchiveTest.kt` (14 тестов, JVM, TemporaryFolder) —
one-time с историей (архив + удаление события + unknown-поле в снимке +
перезагрузка), one-time без истории (файл не создаётся), `setDone` →
togglePayment, закрытие просрочки + продвижение срока, две оплаты в один
день (2 периода), снятие отметки при будущем сроке (запись удалена, срок
открыт, статус TODO), payment_history=off — только habit_log с дублями
(как desktop), fallback due→paid_on, round-trip unknown-полей записи и верха
файла (порядок ключей), битый архив → loadErrors/.corrupt-sidecar/блокировка
записи/`events.json` не тронут, `deletePaymentRecord` открывает срок,
`clearPaymentArchive` снимает отметки, сортировка `payments()`, `toEvent`
(копия неоплаченной; delivery-ветка).

## Проверено на устройстве (2026-12-26)

- Пользователь подтвердил: Android 0.3.2 и 0.3.3 устанавливаются и работают на
  Huawei P60 Pro (MNA-LX9, Android 12 / API 31): «в целом всё работает как
  надо, странностей не заметил», жесты «Назад» работают, календарь быстрый.
- Логи `DebugReport` 0.3.3 (23:15–23:16, лежали в
  `mobile/app/build/outputs/apk/debug/log/`): запуск чистый, `events=351
  errors=0`, `notifications: scheduled=30`, ошибок и падений 0.3.3 нет. В
  секции `last crash` — только историческая запись 0.3.1
  (`IllegalFormatConversionException` в `AppRoot`, исправлено в 0.3.2).
- Не проверено: release-APK 0.3.3 на устройстве; отдельные сценарии
  автосинхронизации (4 случая доступности) в живой паре телефон+ПК;
  Xiaomi/Pixel/Samsung/Vivo и их OEM-экраны; запрос `POST_NOTIFICATIONS` на
  Android 13+; скорость «Года» в release против debug; реальные скриншоты
  Android UI (устройство не подключено к adb).

## Не проверено (обновлено после Q6i)

- Q6i (0.3.2) собрана на Windows (212 JVM-тестов, APK ОК): исправлен краш
  синхронизации часов (`%1$d` → `%1$s` в `time_clocks_synced` и
  `msg_templates_applied`), кнопка «Часы с ПК» перенесена в «Планы» справа
  от «Показать выполненные»; дефолты нового телефона (язык системный,
  тема системная, меню справа, все вкладки включены); «Назад» в редакторах
  и диалогах, настройка «Кнопка «Назад»» (`exit` / `default_tab` / `double`)
  и страница по умолчанию (`defaultTab`); Android «Важное» отмечает yearly
  в текущем году (`ImportantDates`). На живом P60 Pro проверена 0.3.1:
  календарь быстрый, изменения замечены; найденные дефекты исправлены в
  Q6i. Q6i на устройстве ещё не проверялась (в т.ч. дефолты на чистой
  установке).


- Q6c не компилировался и не запускался на Linux (нет SDK):
  `PaymentArchive.kt`, правки `SmartPlannerRepository.kt` (архив/toggle),
  `PaymentsScreen.kt`, VM/AppRoot/редактор, 13 строк. Остальное — как после
  Q6b (см. ниже).
- Q6b не компилировался и не запускался на Linux (нет SDK):
  `NotificationPlan`, `notifications/*`, карточка в `SettingsScreen`, правки
  VM/manifest. Проверено статически: скобки всех `.kt`, `R.string.*` и
  `R.drawable.ic_stat_event` против ресурсов, XML манифеста/drawable,
  ожидаемые даты тестов — вручную по читаемому коду `Recurrence`.
- Q2–Q6a собраны и приняты на Windows (0.1.2, 80 тестов).
- Поведение на P60 Pro (API 31, EMUI): на API 31 диалог `RequestPermission`
  не показывается (кнопка только 33+) — там включение видно по статусу;
  `SCHEDULE_EXACT_ALARM` на Android 12 предоставляется при установке;
  реальную доставку после BOOT и без «Защищённых приложений» EMUI —
  только на устройстве.
  Не компилировались на Linux: новый `SyncPrefs.kt` (пересобран без
  core-ktx: явный `edit().putString(...).apply()`), sync-часть
  `PlannerViewModel.kt`, секция sync в `SettingsScreen.kt`, 25 строк `sync_*`,
  `SyncProtocolTest.kt`. Ожидаемые ошибки, если будут, — только там.
  Проверка строк пересделана корректно (`grep -rhoE 'R\.string\.[A-Za-z0-9_]+'`
  + `comm`): все используемые ключи определены в обоих локалях, EN/RU
  совпадают, кроме намеренного `app_name`/`sync_address_hint`.
- Разумные риски компиляции Q4: (1) устаревание `Icons.Filled.ArrowBack`
  (должно быть предупреждением, не ошибкой; при осечке —
  `Icons.AutoMirrored.Filled.ArrowBack`); (2) `@ExperimentalMaterial3Api`
  не используется намеренно — `TopAppBar`/`DatePicker` заменены простыми
  Row/текстовым полем; (3) `CreateDocument("application/zip")` деприкейчен
  в activity 1.9 — работает.
- Реальный обмен с `sync_server.py` (pair с кодом, rate-limit, идемпотентность
  `sync_id`, 401/403/413 тексты, применение merged-файлов) — только на живом
  ПК+телефоне: включить «Синхронизацию с Android», ping/pair, первый sync с
  диалогом режима, «Повторить» после обрыва (должен уйти тот же `sync_id`),
  `settings.json` в ответе сервера не должен попасть в `filesDir/data`.
  В логах токена быть не должно (исключения его не содержат).
- Поведение SAF на EMUI (mime `application/octet-stream` у «.sp»),
  реальные списки/отметки на телефоне — проверить после установки APK.
- UI-скриншотные тесты не делались (нет Robolectric — по ТЗ).
- Компиляция и сборка APK — только на Windows (см. выше).
- Матрица AGP↔Gradle↔Compose — план помечает «не сверено»; версии взяты из
  §2 плана (AGP 8.5.2 требует Gradle ≥8.7 — совместим; Compose compiler
  1.5.14 ↔ Kotlin 1.9.24 — официальная пара).
- Ожидаемые значения повторений в тестах сверены прогоном `src/recurrence.py`
  и `src/storage.py` на живом Python (2026-12-25); чистая логика Q2
  (EventDraft/фильтры) — тестами `EventDraftTest`, но тоже без прогона на
  этой машине.

## Q6d — быстрый ввод фраз (2026-12-25)

- `domain/QuickInputParser.kt` — чистый Kotlin/JVM парсер RU/EN фраз
  (`parse(text, today, now)` → `Parsed(title, date, time, recurrence,
  durationMinutes, tags, location)`): относительные даты, дни недели,
  явные даты RU/EN/ISO/DD.MM, время и диапазоны, длительности,
  относительные часы, повторения (`daily/weekly/biweekly/monthly/yearly/
  day_of_month:N/every_days:N/every_hours:N`), теги `#`, место `@`,
  очистка заголовка. Совместим с desktop `src/parser.py` по основным
  фразам; вход нормализуется `ё→е` (заголовок тоже без `ё`).
- `ui/EventEditorScreen.kt` — карточка «Быстрый ввод» для нового события:
  поле + «Разобрать» (IME Done), заполняет черновик; при нераспознанной
  фразе показывает подсказку и не меняет черновик.
- `ui/EventDraft.kt` — добавлены `location` и `durationMinutes`
  (round-trip в `applyTo`/`fromEvent`).
- `QuickInputParserTest.kt` — 31 JVM-тест (даты, время, диапазоны,
  длительности, относительные часы, повторы, дни недели, теги/место,
  RU/EN, пустой ввод).

## Q6e — шаблоны событий (2026-12-25)

- `data/Templates.kt` — порт `src/templates.py`: `TemplateStep`
  (8 ключей в порядке `to_dict`, `time`/`recurrence` пишутся null,
  `_safe_tags`: строка по `[,;\s]+` / список, `#` спереди, уникальные;
  битые/отрицательные `duration_minutes` → 0, битый
  `notify_before_minutes` → 10), `Template` (`id`/`name`/`created_at`
  falsy → uuid/«Без названия»/now, `steps` — только объекты);
  неизвестные поля шага/шаблона — raw в конце.
- `SmartPlannerRepository` — загрузка `templates.json` в `load()`
  (объект `{templates:[…]}` или массив сверху; верхнеуровневые unknown
  сохраняются; перечитывается после `.sp`-импорта), `saveTemplates()`
  (атомарно, fail closed через `blockedFiles`), `templates()` (сорт по
  имени без регистра — порт `all()`), `templateById/putTemplate`
  (замена по id или имени, порт `put`), `removeTemplate`,
  `saveEventAsTemplate(name, event)` (порт `save_event`: шаг из события,
  при совпадении имени — те же id/created_at), `applyTemplate(id, day)`
  (порт `apply`: события шагов с непустым title на дату, payment=false,
  timestamp'ы сейчас; возвращает число; templates не трогает).
  `save_day` (мультишаговый ритуал из дня) на телефоне не портировано —
  нет экрана выбора дня набора; одношаговые шаблоны из редактора.
- `ui/PlannerViewModel.kt` — `State.templates` (в `rebuild()`), методы
  `applyTemplate(id, date)`, `saveDraftAsTemplate(draft, name)`
  (draft→Event→saveEventAsTemplate), `deleteTemplate(id)`; сообщения —
  `msg_templates_applied`/`templates_saved` через `State.message` (снэкбар).
- `ui/SettingsScreen.kt` — карточка «Шаблоны» (перед «Синхронизацией»):
  поле даты (по умолчанию сегодня, inline-ошибка формата), список
  шаблонов (имя + превью первого шага: время, длительность, «шагов: N» —
  порт `preview_template`), кнопка «Применить» (выключена при битой
  дате), удаление с подтверждением, пустое состояние.
- `ui/EventEditorScreen.kt` — кнопка «Сохранить как шаблон» над Save
  (активна при непустом title) → диалог имени (по умолчанию title) →
  `vm.saveDraftAsTemplate`.
- `QuickInputParser`/родительские правки Q6d не тронуты; sync-файлы
  (TWO_WAY) не менялись — `templates.json` уходит только с `.sp`.
- Строки: 14 ключей `templates_*`/`msg_templates_applied` в обеих
  локалях. Тесты: `TemplatesTest.kt` — 13 JVM-тестов (round-trip и
  порядок ключей с unknown, `_safe_tags`, битые числа, сортировка,
  put по id/имени, save_event, apply с датами/пропуском пустого title,
  remove, битый файл → loadErrors/sidecar/блокировка, blocked events
  при apply).

## Q6f — UI, автопоиск ПК и уведомления оплат (2026-12-25)

- **Вкладки:** «Сегодня» и «Календарь» объединены — 5 вкладок
  (`CALENDAR, PLANS, PAYMENTS, NOTES, SETTINGS`), по умолчанию
  «Календарь» (месяц + агенда сегодняшнего дня, кнопка «Сегодня» в
  заголовке месяца возвращает к текущему дню). `Tab.TODAY` и
  `ui/TodayScreen.kt` удалены.
- **«Планы»:** выполненные события скрыты по умолчанию
  (`event.doneOn(day)`, день строки = `displayDate` или сегодня);
  FilterChip «Показать выполненные» / «Скрыть выполненные»; если всё
  скрыто — подсказка `plans_all_completed_hidden`; поиск уважает фильтр.
- **Ввод адреса:** `SyncClient.normalizeBaseUrl` — схема `http://` и
  порт `8766` по умолчанию (`192.168.1.10` → `http://192.168.1.10:8766`,
  явный порт и IPv6-скобки сохраняются); `sync_address_hint` без схемы.
  `sync_hint` и устаревший `settings_sp_hint` обновлены.
- **Автопоиск ПК:** `SyncClient.discover(timeoutMs=2500)` — UDP broadcast
  `SMARTPLANNER_DISCOVER_V1` на `255.255.255.255:8767` и broadcast-адреса
  активных IPv4-интерфейсов, приём ответов до таймаута, дедупликация по
  host+port; `SyncApi.parseDiscoveryResponse` строго проверяет
  `service=="smartplanner"`, `version==1`, `port` 1..65535 (число),
  `name` (пусто → «PC»). Ошибки сети → пустой список. В настройках
  кнопка «Найти ПК» (недоступна при busy/discovering), найденный адрес
  подставляется в поле `remember(sync.baseUrl)`, статус
  `sync_found`/`sync_not_found`; блоки `discovering/discoveredUrl/
  discoveredName` в `SyncState`, метод `vm.discoverSync()`.
  Протокол ПК: `src/sync_server.py` UDP-порт 8767, HTTP 8766.
- **Уведомления повторяющихся оплат:** `NotificationPlan.nextTrigger`
  принимает `paymentDueDate`; для `event.payment && event.isRecurring`
  триггер считается по ближайшему незакрытому сроку
  (`repository.paymentDueDate`), а не по закрытому ранней оплатой
  вхождению; если срок просрочен и не закрыт — сам он не напоминает, но
  следующие периоды идут по обычному расписанию (`Recurrence`), чтобы
  просрочка не глушила все будущие напоминания; null/битая дата → не
  планируется.
  `NotificationScheduler.reschedule(..., paymentDueDate)` и
  `rescheduleAll` (свой репозиторий) передают `repository.paymentDueDate`;
  `vm.rescheduleNotifications` — тоже.
- Строки RU/EN: `plans_show_completed`, `plans_hide_completed`,
  `plans_all_completed_hidden`, `sync_find`, `sync_searching`,
  `sync_found`, `sync_not_found`; `sync_address_hint` изменён в обеих
  локалях; удалена мёртвая `tab_today`. Тесты:
  `NotificationPlanTest` +4 (20), `SyncProtocolTest` +2 (14) — всего
  **161 тест**, сборка Windows OK, версия **0.2.1** (versionCode 5).
- По аудиту qwen4: `connectSync` получил общий catch (busy не зависает),
  `url`/`code` в настройках — `rememberSaveable`; пустой поиск в
  «Планах» показывает `empty_search` даже при скрытых выполненных.

## Q6g — доставка, «Время», язык и настраиваемая навигация (2026-12-25)

- **Доставка:** порт `src/delivery.py` 1:1 (`Delivery.kt`: `DeliveryPlan`,
  `DeliveryDay`, виды `delivery|payment|usage`, неизвестные поля raw);
  загрузка/запись `deliveries.json` (`{plans:[...]}`, принимает и старый
  массив, fail-closed при битом файле). `SmartPlannerRepository`:
  `add/update/deleteDeliveryPlan`, `syncDeliveryPlan` создаёт/обновляет/
  удаляет связанные события «Доставка: <план>» и «Оплата: <план>» с тегом
  «доставка»; `setDone` для delivery-события → `completeDelivery` (день
  плана `done`, при `history` запись в `payment_archive.json` с kind
  delivery, событие удаляется); `togglePayment` для связанной оплаты
  обновляет день плана (`completePayment`) и удаляет событие. UI:
  вкладка «Доставка» (карточки планов, период, сводка, удаление), экран
  редактора (название/описание/валюта/история, месяц с режимами
  «Доставка/Оплата/Использование», клик — отметить/снять, долгое нажатие —
  очистить день, для оплаты диалог суммы/описания, счётчики). События
  доставки/оплаты работают в «Планах», «Оплатах» и архиве.
- **«Время»:** `TimeScreen.kt` — 5 подразделов: мировые часы (пресеты
  городов + свой пояс, добавление/удаление, часы/дата/UTC-смещение,
  список хранится в `UiPrefs.worldClocks`), таймер (пресеты 5/15/30/60,
  свои минуты/секунды, старт/пауза/сброс), секундомер (сотые, круги, сброс),
  Pomodoro (работа/отдых, автосмена фаз, круги, пропустить/сброс),
  калькулятор дат (сдвиг в прошлое/будущее на минуты/часы/дни/месяцы/годы
  и «Прошло времени» от даты). Чистая логика — `TimeCalc.kt`.
- **Интерфейс (настройки):** `UiPrefs.kt` (`SharedPreferences("ui")`):
  язык `system|ru|en` (`AppLocale.wrap` в `MainActivity.attachBaseContext`,
  смена — `Activity.recreate()`), тема `dark|light|system` (применяется в
  `MainActivity`), расположение меню `bottom|side` (`NavigationBar` или
  `NavigationRail`), вкладки: чекбоксы «показывать», скрытые и лишние
  уходят в «Ещё» (`AlertDialog`); `NavTabs.kt` — правило: снизу до 4
  вкладок + «Ещё», сбоку все нескрытые. Вкладок 7: Календарь · Планы ·
  Оплаты · Время · Заметки · Доставка · Настройки.
- Строки RU/EN: все новые ключи `time_*`, `delivery_*`, `settings_*`,
  `tab_time/tab_delivery/tab_more`, `btn_close`; наборы совпадают (кроме
  `app_name`). Тесты: `DeliveryTest` (11), `TimeCalcTest` (5),
  `NavTabsTest` (6) — всего **183 теста**, 0 fail, сборка Windows OK,
  версия **0.3.0** (versionCode 6).

## Q6h — Android 0.3.1: AMOLED, меню справа, привычки/важное, календарь (2026-12-25)

- **Тема AMOLED:** `UiPrefs.THEME_AMOLED` (`settings_theme_amoled`),
  `AmoledScheme` в `ui/theme/Theme.kt`: фон `#000000`, поверхности
  `#08090C/#0D0F14/#151821` (как пресет «Чёрная (OLED)» на Windows),
  контейнеры Material 3 переведены в чёрный; системные полосы в цвет фона.
- **Меню «Снизу / Сбоку / Справа»:** `UiPrefs.NAV_RIGHT`; `AppRoot`
  показывает справа узкую панель 44 dp по центру правого края — только
  значки 20 dp без подписей (`RightIconRail`), скрытые вкладки в «Ещё».
  Сбоку — прежний `NavigationRail` с подписями.
- **Иконки:** `ui/SpIcons.kt` (без новых зависимостей): `SpIcons.Clock`
  (круглые часы), `SpIcons.Truck` (грузовик), `SpIcons.CardDollar`
  (банковская карта со знаком `$`).
- **Оплаты:** история свёрнута по умолчанию (`rememberSaveable = false`),
  заголовок с количеством и стрелкой раскрывает/сворачивает записи и
  «Очистить историю».
- **Привычки и Важное:** новые вкладки `Tab.HABITS` и `Tab.IMPORTANT`
  (`HabitsScreen.kt`, `ImportantScreen.kt`), внизу — в «Ещё», на
  боковой/правой панели видны сразу. «Привычки»: серия, отметки за 7 дней,
  «Отметить сегодня»/«Сегодня сделано», всего отметок и дней; `HabitStats.kt`
  — порт `habit_*` desktop; новая привычка открывает редактор с
  `habit = true`. «Важное»: события по месяцам без учёта года (как desktop
  `important_widget`), выбор месяца, события без даты внизу; новое —
  редактор с `important = true`. В `SmartPlannerRepository` добавлены
  `habits()`, `important()`, `eventDaysBetween()`.
- **Синхронизация часов с ПК:** desktop `SyncServer` отдаёт
  `GET /v1/world_clocks` (Bearer) и добавляет `world_clocks` в ответ
  `/v1/sync`; список берётся из live `Settings` (`settings=self.settings`
  из `MainWindow → SyncDialog → SyncServer`), иначе из `settings.json`,
  иначе `Europe/Minsk, Europe/Moscow, UTC`. Android `SyncClient.worldClocks`,
  `SyncApi.parseWorldClocks` (IANA или `fixed:<сек>:<город>`, без дублей,
  до 100), `PlannerViewModel.syncWorldClocks`: кнопка «Синхронизировать с
  ПК» в «Время → Часы»; при полном sync часы тоже обновляются. Ошибки/нет
  пары — сообщением в снэкбаре; файлы данных не трогаются.
- **Календарь:** режимы `1м / 3м / Год` (`CalendarView.kt`, сохраняется в
  `UiPrefs.calendarMode`, по умолчанию `3m` как на ПК); 1м — один месяц,
  3м — предыдущий/текущий/следующий, Год — 12 месяцев сеткой 2 колонки с
  переходом к месяцу по дню/заголовку. Пикер месяца и года (год ±1/±10),
  кнопка «Сегодня», шапка месяца, свайп влево/вправо. Ускорение: вместо
  42 вызовов `eventsForDate` — один проход `eventDaysBetween` (проверено
  тестом на совпадение с обходом по дням), ключ `remember` —
  `eventsRevision` вместо всего `State` (убирает дорогое глубокое сравнение
  и лишние пересчёты), `LazyColumn`/`LazyVerticalGrid`.
- **Напоминания:** в форме события после переключателя «Напоминать» —
  строка «Когда напоминать» с диалогом (в момент события; 10/30 мин;
  1/12 ч; 1/3/7 дн; своё значение в минутах). `EventDraft.notifyBeforeMinutes`
  сохраняется в `notify_before_minutes`; `NotificationPlan` вычитает
  lead-time из момента вхождения (повторы ищут первое будущее срабатывание,
  оплаты — от открытого срока; отрицательное значение = 0).
- Строки RU/EN добавлены в обе локали (наборы совпадают, кроме `app_name`).
  Тесты Android: +22 (`NotificationPlanTest` 26, `EventDraftTest` 8,
  `CalendarViewTest` 4, `CalendarEventDaysTest` 3, `HabitStatsTest` 6,
  `TimeCalcTest` 6, `SyncProtocolTest` 15) — всего **205 тестов**, 0 fail;
  APK `mobile/app/build/outputs/apk/debug/app-debug.apk` 9 852 405 Б,
  SHA-256 `158948cd11926626ee1c3e47ef76a7e4ba52efc0018fda019d79c9190a232a61`,
  версия **0.3.1** (versionCode 7).

## Q6i — Android 0.3.2: часы в «Планах», дефолты, «Назад», «Важное» (2026-12-25)

- **Краш синхронизации часов:** в `strings.xml` (RU/EN)
  `time_clocks_synced` и `msg_templates_applied` были `%1$d`, а `Msg.args` —
  строки (`count.toString()`); `stringResource(id, *args)` бросал
  `IllegalFormatConversionException: d != java.lang.String`. Оба формата
  переведены на `%1$s`.
- **Кнопка «Часы с ПК» в «Планах»:** `OutlinedButton` с иконкой `Refresh`
  справа от `FilterChip` «Показать/Скрыть выполненные»; подпись
  «Часы с ПК» / «PC clocks» (`plans_sync_clocks`), при запросе —
  «Синхронизация…» (`time_sync_pc_busy`), `enabled = !state.clocksBusy`.
  Из «Время → Часы» кнопка и параметры `syncing`/`onSyncPc` удалены.
  Результат/ошибка — через `state.message` в snackbar (`Plans → Часы с ПК`
  вызывает тот же `PlannerViewModel.syncWorldClocks()`).
- **Дефолты нового телефона:** `UiPrefs` и `UiState`/`loadUiState`:
  язык `LANG_SYSTEM`, тема `THEME_SYSTEM` (fallback тоже), меню
  `NAV_RIGHT`, `hiddenTabs` пуст (все вкладки включены), `backBehavior`
  `double`, `defaultTab` `CALENDAR`.
- **«Назад»:** `domain/BackPolicy.kt` — чистая логика (окно 2 с):
  `exit` → закрыть сразу; `double` (дефолт) → первое нажатие показывает
  Toast «Нажмите «Назад» ещё раз, чтобы выйти», второе в течение 2 с
  закрывает; `default_tab` → если открыта не страница по умолчанию, первое
  нажатие открывает её и показывает Toast, второе в течение 2 с закрывает
  (на самой странице по умолчанию — то же двойное подтверждение). В
  `AppRoot`: `BackHandler { vm.closeEditor() }` для полноэкранных редакторов
  (заметка, событие, новое, доставка); у AlertDialog «Назад» обрабатывает
  `onDismissRequest` (корневой обработчик выключен при открытом «Ещё»).
  В настройках — карточка «Кнопка «Назад»» с тремя режимами и выбор
  «Страница по умолчанию» (чипы всех вкладок); приложение стартует на
  `defaultTab`, `setDefaultTab` снимает вкладку со скрытых, скрытие вкладки
  по умолчанию переводит выбор на первую видимую. `Context.findActivity()`
  перенесена из `SettingsScreen` в `Components.kt`.
- **Android «Важное»:** `domain/ImportantDates.kt` — `markDate(event, today)`:
  для `yearly` вхождение в текущем году (29.02 в невисокосный год —
  исходная дата), для остальных — дата события, без даты — сегодня;
  `month(event)` для группировки. `ImportantScreen` использует `markDate`
  для `EventRow`/`setDone` (подпись даты остаётся исходной).
- **Desktop «Важное»** (в этом же коммите рабочего дерева): `EventCard`
  получил `done_date` (отдельно от `display_date`); `ImportantWidget`
  `_occurrence_date(event, today)` для `yearly` — дата в текущем году,
  `_add_card` передаёт `done_date`, `_toggle` ставит/снимает отметку на
  ту же дату. Тесты: `test_important_widget_marks_yearly_birthday_in_current_year`,
  `test_important_occurrence_date_rules`,
  `test_event_card_done_date_is_separate_from_display_date`.
- Строки RU/EN добавлены в обе локали (наборы совпадают, кроме `app_name`).
  Тесты Android: +7 (`BackPolicyTest` 4, `ImportantDatesTest` 3) — всего
  **212 тестов**, 0 fail; APK `mobile/app/build/outputs/apk/debug/app-debug.apk`
  9 453 592 Б, SHA-256
  `d38fe9c1046cf7d8b267a305e26e006ba0a7e0a3eb0e69f9f597792fec4d823d`,
  версия **0.3.2** (versionCode 8).

## Q6j — Android 0.3.3: «Год» Canvas, автосинхронизация, мульти-OEM (2026-12-25/26)

- **«Календарь → Год»:** `LazyVerticalGrid` оставлен, карточка месяца заменена
  одним узлом `YearMonthCanvas` (`drawWithCache` + заранее измеренные
  `YearInk` через `rememberTextMeasurer`, один `pointerInput` с hit-test по
  чистой `domain/YearMonthLayout.kt`); 504 `clickable`/`Text` больше не
  пересоздаются, новых библиотек нет. Клик по заголовку открывает месяц,
  ripple и отдельные семантические ячейки убраны. `YearMonthLayoutTest` (5).
- **«Планы» и прокрутки:** кнопка «Синхронизировать» (`plans_sync_full`) делает
  полный `vm.syncNow()`, snackbar итога; диалог первого sync «Объединить/
  Заменить» поднят в `AppRoot`; `syncWorldClocks`/`clocksBusy` удалены.
  `HorizontalScrollRow` + `ScrollHintArrow` (`‹`/`›` поверх краёв, клик ±180)
  в «Времени», заметках, настройках и «Планах».
- **Автосинхронизация:** `SyncPrefs` (`autoSync` дефолт false, сохраняется при
  save/clear, `lastRev`, `appliedSyncId`, `dirty`, `lastSuccessAt`,
  `lastPcClocks`, `commitApplied()` одним commit); `SyncApi`
  (`applied_sync_id`/`origin`/`rev`, `parseStatusResponse`, `verifyPingProof`,
  `applyFiles` не перезаписывает совпавшие файлы); `SyncClient` (`RequestHandle`
  для отмены long-poll, `ping(device, nonce)`, `status(rev, wait)` с read-
  timeout 35 с); `AutoSyncPolicy.kt` (backoff 30/60/120/300 с ±20%, debounce
  3 с / max 15 с, skip open <30 с, лимит 6 синков/мин, пауза ≥5 с, `decide`
  для 4 случаев) + `AutoSyncPolicyTest` (6). `PlannerViewModel`: `syncMutex` +
  `dataMutex` + `localRev` (правка во время запроса отбрасывает ответ и
  пересобирает снимок), dirty до записи, `onForeground`/`onBackground` из
  `MainActivity` (`onStart`/`onStop`, кроме смены конфигурации), long-poll
  `/v1/status` + локальный сигнал, rediscover не чаще 5 мин с проверкой proof,
  мировые часы при авто не перезаписываются без изменений на ПК, первый sync
  непустого телефона — диалог, отмена → «Ожидает выбора», ошибки авто — в
  настройках, snackbar/busy только для ручного, 401 останавливает авто.
  `MainActivity` получает VM через `ViewModelProvider`. Desktop-протокол v1.1 —
  см. корневой `docs/STATUS.md` (ping proof, `/v1/status`, `applied_sync_id`/
  `acked`).
- **Мульти-OEM (P0/P1):** `USE_EXACT_ALARM` + `SCHEDULE_EXACT_ALARM`;
  `BootReceiver` + `TIME_SET`/`TIMEZONE_CHANGED`/`SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED`;
  `ensureChannel` — явные звук/вибрация/`VISIBILITY_PRIVATE`; одноразовый
  запрос `POST_NOTIFICATIONS` при первом событии с напоминанием
  (`UiPrefs.notifPromptShown`, `State.promptNotifPermission`, launcher в
  `AppRoot`); `OemSettings.kt` (detect/autostartCandidates/guidanceKey +
  intents авто/батарея/уведомления/канал/exact с fallback на app-info),
  карточка «Надёжность напоминаний» + `reliability_*` RU/EN, `OemSettingsTest`
  (4).
- **Сборка/релиз:** 232 JVM-теста, 0 fail (Windows Gradle 8.7,
  `:app:testDebugUnitTest :app:assembleDebug :app:assembleRelease`).
  Debug APK 9 982 057 Б SHA-256
  `fd40a19bac8161d1dc1afa895958a9d38331a8438fd0751b86d36b4dfe67358e`;
  release APK (`app-release.apk`, подписан release-ключом, v2) 6 493 119 Б
  SHA-256 `654be313b5a6c34e9f89d4462d93ee55f8fb93de4c3db27d271b59fd3b80ee4b`,
  версия 0.3.3 / versionCode 9, `debuggable=false`.

## Диагностика запуска (0.1.1)

- `DebugReport.kt` ставит обработчик необработанных исключений в
  `SmartPlannerApp.onCreate()`; при падении пишет
  `Download/smartplanner-crash-YYYYMMDD-HHMMSS.txt` (Android 10+ через
  MediaStore, без разрешений; на API 26–28 — app-specific
  `Android/data/ru.smartplanner.mobile/files/Download`) с версией ОС/устройства,
  версией приложения, stack trace и журналом шагов запуска (`debug.log` во
  внутреннем каталоге).
- В «Настройках» карточка «Диагностика» → «Сохранить лог в Загрузки» пишет
  `Download/smartplanner-log-*.txt` (текущий журнал + последний crash).
- `minSdk = 26` (Android 8+), целевое устройство API 31 (Android 12) совместимо.
- Версия: `versionCode 2`, `versionName "0.1.1"`.
