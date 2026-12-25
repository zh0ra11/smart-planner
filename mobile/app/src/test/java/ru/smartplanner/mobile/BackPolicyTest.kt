package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Test
import ru.smartplanner.mobile.domain.BackAction
import ru.smartplanner.mobile.domain.BackPolicy

class BackPolicyTest {

    @Test
    fun `normalize defaults to double press`() {
        assertEquals("double", BackPolicy.normalize(null))
        assertEquals("double", BackPolicy.normalize("unknown"))
        assertEquals("exit", BackPolicy.normalize("exit"))
        assertEquals("default_tab", BackPolicy.normalize("default_tab"))
        assertEquals("double", BackPolicy.normalize("double"))
    }

    @Test
    fun `exit closes immediately on any tab`() {
        assertEquals(
            BackAction.EXIT,
            BackPolicy.decide("exit", onDefaultTab = false, sinceLastPressMs = 50),
        )
        assertEquals(
            BackAction.EXIT,
            BackPolicy.decide("exit", onDefaultTab = true, sinceLastPressMs = Long.MAX_VALUE),
        )
    }

    @Test
    fun `double requires two presses within two seconds`() {
        assertEquals(
            BackAction.SHOW_HINT,
            BackPolicy.decide("double", onDefaultTab = true, sinceLastPressMs = 5000),
        )
        assertEquals(
            BackAction.SHOW_HINT,
            BackPolicy.decide("double", onDefaultTab = true, sinceLastPressMs = BackPolicy.WINDOW_MS + 1),
        )
        assertEquals(
            BackAction.EXIT,
            BackPolicy.decide("double", onDefaultTab = true, sinceLastPressMs = 0),
        )
        assertEquals(
            BackAction.EXIT,
            BackPolicy.decide("double", onDefaultTab = true, sinceLastPressMs = BackPolicy.WINDOW_MS),
        )
        assertEquals(
            BackAction.EXIT,
            BackPolicy.decide("double", onDefaultTab = false, sinceLastPressMs = 100),
        )
    }

    @Test
    fun `default tab opens default page first then closes within two seconds`() {
        assertEquals(
            BackAction.OPEN_DEFAULT_AND_HINT,
            BackPolicy.decide("default_tab", onDefaultTab = false, sinceLastPressMs = 100),
        )
        assertEquals(
            BackAction.EXIT,
            BackPolicy.decide("default_tab", onDefaultTab = true, sinceLastPressMs = 1500),
        )
        assertEquals(
            BackAction.EXIT,
            BackPolicy.decide("default_tab", onDefaultTab = true, sinceLastPressMs = 2000),
        )
        assertEquals(
            BackAction.SHOW_HINT,
            BackPolicy.decide("default_tab", onDefaultTab = true, sinceLastPressMs = 2001),
        )
        assertEquals(
            BackAction.SHOW_HINT,
            BackPolicy.decide("default_tab", onDefaultTab = true, sinceLastPressMs = Long.MAX_VALUE),
        )
    }
}
