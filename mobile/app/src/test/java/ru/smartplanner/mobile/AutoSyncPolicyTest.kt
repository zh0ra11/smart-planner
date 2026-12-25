package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.sync.AutoSyncPolicy
import ru.smartplanner.mobile.sync.AutoSyncPolicy.Decision
import ru.smartplanner.mobile.sync.AutoSyncPolicy.Input
import ru.smartplanner.mobile.sync.AutoSyncPolicy.Trigger

/** Политика автосинхронизации: тайминги, backoff и 4 случая доступности. */
class AutoSyncPolicyTest {

    private fun input(
        paired: Boolean = true,
        auto: Boolean = true,
        foreground: Boolean = true,
        editing: Boolean = false,
        blocked: Boolean = false,
        dirty: Boolean = true,
        lastSuccessAt: Long = 0L,
        now: Long = 1_000_000L,
        nextAllowedAt: Long = 0L,
        syncsLastMinute: Int = 0,
    ) = Input(
        paired = paired,
        autoSync = auto,
        foreground = foreground,
        editing = editing,
        firstSyncBlocked = blocked,
        dirty = dirty,
        lastSuccessAt = lastSuccessAt,
        now = now,
        nextAllowedAt = nextAllowedAt,
        syncsLastMinute = syncsLastMinute,
    )

    @Test
    fun `backoff grows from 30s to 5min with jitter`() {
        assertEquals(30_000L, AutoSyncPolicy.backoffMs(1))
        assertEquals(60_000L, AutoSyncPolicy.backoffMs(2))
        assertEquals(120_000L, AutoSyncPolicy.backoffMs(3))
        assertEquals(300_000L, AutoSyncPolicy.backoffMs(4))
        assertEquals(300_000L, AutoSyncPolicy.backoffMs(10))
        assertEquals(24_000L, AutoSyncPolicy.backoffMs(1, -0.2))
        assertEquals(36_000L, AutoSyncPolicy.backoffMs(1, 0.2))
        // Jitter ограничен ±20% даже при ошибочном значении.
        assertEquals(36_000L, AutoSyncPolicy.backoffMs(1, 5.0))
        assertEquals(24_000L, AutoSyncPolicy.backoffMs(1, -5.0))
        // Любая странность — не меньше 1 с, без падения.
        assertTrue(AutoSyncPolicy.backoffMs(0) >= 30_000L)
    }

    @Test
    fun `open sync skipped only after recent success without dirty`() {
        assertTrue(AutoSyncPolicy.shouldSkipOpen(1_000_000L, 1_010_000L, dirty = false))
        assertFalse(AutoSyncPolicy.shouldSkipOpen(1_000_000L, 1_040_000L, dirty = false))
        assertFalse(AutoSyncPolicy.shouldSkipOpen(1_000_000L, 1_010_000L, dirty = true))
        assertFalse(AutoSyncPolicy.shouldSkipOpen(0L, 1_010_000L, dirty = false))
        // Часы назад (перевод времени) — не считаем «недавно».
        assertFalse(AutoSyncPolicy.shouldSkipOpen(2_000_000L, 1_000_000L, dirty = false))
    }

    @Test
    fun `pc off phone auto still tries on open and triggers`() {
        // ПК недоступен — это ошибка сети, не состояние политики: политика
        // разрешает попытку при открытии (backoff считает ViewModel).
        val ready = input(lastSuccessAt = 0L, now = 500_000L)
        assertEquals(Decision.Sync, AutoSyncPolicy.decide(ready, Trigger.OPEN))
        // В backoff — ждём, не спамим.
        val backoff = input(
            lastSuccessAt = 0L,
            now = 500_000L,
            nextAllowedAt = 530_000L,
        )
        assertEquals(Decision.Wait, AutoSyncPolicy.decide(backoff, Trigger.OPEN))
        assertEquals(Decision.Wait, AutoSyncPolicy.decide(backoff, Trigger.LOCAL_EDIT))
    }

    @Test
    fun `pc on phone auto syncs on open and changes but skips idle`() {
        val fresh = input(lastSuccessAt = 990_000L, now = 1_000_000L, dirty = false)
        assertEquals(Decision.Skip, AutoSyncPolicy.decide(fresh, Trigger.OPEN))
        val stale = input(lastSuccessAt = 900_000L, now = 1_000_000L, dirty = false)
        assertEquals(Decision.Sync, AutoSyncPolicy.decide(stale, Trigger.OPEN))
        val changed = input(lastSuccessAt = 990_000L, now = 1_000_000L, dirty = false)
        assertEquals(Decision.Sync, AutoSyncPolicy.decide(changed, Trigger.PC_CHANGED))
        val edited = input(lastSuccessAt = 990_000L, now = 1_000_000L, dirty = true)
        assertEquals(Decision.Sync, AutoSyncPolicy.decide(edited, Trigger.LOCAL_EDIT))
    }

    @Test
    fun `phone auto off or background stops auto`() {
        val autoOff = input(auto = false)
        assertEquals(Decision.Stop, AutoSyncPolicy.decide(autoOff, Trigger.OPEN))
        assertEquals(Decision.Stop, AutoSyncPolicy.decide(autoOff, Trigger.LOCAL_EDIT))
        val background = input(foreground = false)
        assertEquals(Decision.Stop, AutoSyncPolicy.decide(background, Trigger.OPEN))
        val unpaired = input(paired = false)
        assertEquals(Decision.Stop, AutoSyncPolicy.decide(unpaired, Trigger.PC_CHANGED))
    }

    @Test
    fun `editing first sync choice and rate limit wait`() {
        val editing = input(editing = true)
        assertEquals(Decision.Wait, AutoSyncPolicy.decide(editing, Trigger.PC_CHANGED))
        val blocked = input(blocked = true)
        assertEquals(Decision.Wait, AutoSyncPolicy.decide(blocked, Trigger.OPEN))
        val limited = input(syncsLastMinute = AutoSyncPolicy.MAX_SYNCS_PER_MINUTE)
        assertEquals(Decision.Wait, AutoSyncPolicy.decide(limited, Trigger.PC_CHANGED))
        val under = input(syncsLastMinute = AutoSyncPolicy.MAX_SYNCS_PER_MINUTE - 1)
        assertEquals(Decision.Sync, AutoSyncPolicy.decide(under, Trigger.PC_CHANGED))
    }
}
