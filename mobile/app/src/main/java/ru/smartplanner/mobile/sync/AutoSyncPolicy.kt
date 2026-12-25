package ru.smartplanner.mobile.sync

/**
 * Чистая политика автосинхронизации (без Android/корутин): тайминги,
 * backoff и решение «синхронизировать / ждать / остановиться» по состоянию.
 * Используется [ru.smartplanner.mobile.ui.PlannerViewModel]; тесты —
 * `AutoSyncPolicyTest` с фиктивным временем.
 *
 * Матрица доступности:
 *  * ПК выкл / телефон авто — попытка при открытии и по кнопке, затем
 *    редкий backoff (30 с → 1 → 2 → 5 мин, jitter ±20%), без спама;
 *  * ПК вкл / телефон авто — синк при открытии, long-poll ревизии и
 *    debounce локальных правок 3 с (не чаще 15 с подряд);
 *  * телефон выкл — ручной запуск на обеих сторонах;
 *  * ПК вкл / телефон выкл — ПК ждёт кнопку телефона (как v1).
 */
object AutoSyncPolicy {

    /** Пауза после локальной правки, мс. */
    const val DEBOUNCE_MS = 3_000L
    /** Максимальная задержка при непрерывных правках, мс. */
    const val DEBOUNCE_MAX_MS = 15_000L
    /** Минимальный интервал между автосинками, мс. */
    const val MIN_AUTO_GAP_MS = 5_000L
    /** Backoff при недоступном ПК: 30 с → 1 → 2 → 5 мин. */
    const val BACKOFF_MIN_MS = 30_000L
    const val BACKOFF_MAX_MS = 300_000L
    /** Long-poll /v1/status, секунды (сервер держит до 25). */
    const val LONG_POLL_WAIT_SECONDS = 25
    /** Синк при открытии пропускается, если успех был меньше 30 с назад. */
    const val SKIP_AFTER_SUCCESS_MS = 30_000L
    /** Автопоиск ПК при смене IP — не чаще раза в 5 минут. */
    const val REDISCOVER_INTERVAL_MS = 300_000L
    /** Больше 6 синков в минуту из-за ревизии — пауза 60 с. */
    const val MAX_SYNCS_PER_MINUTE = 6
    const val RATE_PAUSE_MS = 60_000L

    /** Backoff по числу подряд неудач; jitter в долях (±0.2 = ±20%). */
    fun backoffMs(streak: Int, jitter: Double = 0.0): Long {
        val base = when (streak.coerceAtLeast(1)) {
            1 -> BACKOFF_MIN_MS
            2 -> 60_000L
            3 -> 120_000L
            else -> BACKOFF_MAX_MS
        }
        val factor = 1.0 + jitter.coerceIn(-0.2, 0.2)
        return (base * factor).toLong().coerceAtLeast(1_000L)
    }

    /** Синк при открытии: не слать повторно, если только что был успех. */
    fun shouldSkipOpen(lastSuccessAt: Long, now: Long, dirty: Boolean): Boolean {
        if (dirty || lastSuccessAt <= 0L) return false
        val age = now - lastSuccessAt
        return age in 0 until SKIP_AFTER_SUCCESS_MS
    }

    /** Триггеры автосинка. */
    enum class Trigger { OPEN, LOCAL_EDIT, PC_CHANGED, RETRY }

    data class Input(
        val paired: Boolean,
        val autoSync: Boolean,
        val foreground: Boolean,
        val editing: Boolean,
        val firstSyncBlocked: Boolean,
        val dirty: Boolean,
        val lastSuccessAt: Long,
        val now: Long,
        val nextAllowedAt: Long,
        val syncsLastMinute: Int,
    )

    sealed interface Decision {
        /** Пара/авто выключены или приложение в фоне. */
        data object Stop : Decision

        /** Ждём: открыт редактор, не выбран режим первого sync, backoff или лимит. */
        data object Wait : Decision

        /** Только что был успешный синк и нет правок. */
        data object Skip : Decision

        /** Можно синхронизировать. */
        data object Sync : Decision
    }

    /**
     * Решение для авто-триггера (ручная кнопка обходит авто-политику и
     * запускается отдельно). Чистая функция для JVM-тестов.
     */
    fun decide(input: Input, trigger: Trigger): Decision {
        if (!input.paired || !input.autoSync || !input.foreground) return Decision.Stop
        if (input.editing || input.firstSyncBlocked) return Decision.Wait
        if (input.nextAllowedAt > input.now) return Decision.Wait
        if (input.syncsLastMinute >= MAX_SYNCS_PER_MINUTE) return Decision.Wait
        return when (trigger) {
            Trigger.OPEN -> if (
                shouldSkipOpen(input.lastSuccessAt, input.now, input.dirty)
            ) Decision.Skip else Decision.Sync
            Trigger.LOCAL_EDIT, Trigger.PC_CHANGED, Trigger.RETRY -> Decision.Sync
        }
    }
}
