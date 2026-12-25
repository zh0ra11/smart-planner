package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.domain.NavTabs

class NavTabsTest {
    private val all = listOf("A", "B", "C", "D", "E", "F", "G")

    @Test
    fun `bottom bar takes four tabs and moves the rest to more`() {
        val direct = NavTabs.directTabs(all, emptySet(), side = false)
        assertEquals(listOf("A", "B", "C", "D"), direct)
        assertEquals(listOf("E", "F", "G"), NavTabs.overflowTabs(all, emptySet(), side = false))
    }

    @Test
    fun `hidden tabs go to more and do not consume direct slots`() {
        val hidden = setOf("B", "E")
        assertEquals(listOf("A", "C", "D", "F"), NavTabs.directTabs(all, hidden, side = false))
        assertEquals(listOf("B", "E", "G"), NavTabs.overflowTabs(all, hidden, side = false))
    }

    @Test
    fun `few tabs need no more item`() {
        val small = listOf("A", "B", "C", "D")
        assertEquals(small, NavTabs.directTabs(small, emptySet(), side = false))
        assertTrue(NavTabs.overflowTabs(small, emptySet(), side = false).isEmpty())
    }

    @Test
    fun `hidden tab creates more even when visible tabs fit`() {
        val small = listOf("A", "B", "C")
        val hidden = setOf("C")
        assertEquals(listOf("A", "B"), NavTabs.directTabs(small, hidden, side = false))
        assertEquals(listOf("C"), NavTabs.overflowTabs(small, hidden, side = false))
    }

    @Test
    fun `side rail shows all visible tabs and hidden only in more`() {
        val hidden = setOf("C")
        assertEquals(listOf("A", "B", "D", "E", "F", "G"), NavTabs.directTabs(all, hidden, side = true))
        assertEquals(listOf("C"), NavTabs.overflowTabs(all, hidden, side = true))
    }

    @Test
    fun `all hidden keeps more reachable`() {
        assertEquals(emptyList<String>(), NavTabs.directTabs(all, all.toSet(), side = false))
        assertEquals(all, NavTabs.overflowTabs(all, all.toSet(), side = false))
    }
}
