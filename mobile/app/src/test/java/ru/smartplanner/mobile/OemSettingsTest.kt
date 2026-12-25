package ru.smartplanner.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.smartplanner.mobile.notifications.OemSettings
import ru.smartplanner.mobile.notifications.OemSettings.Oem

/** Определение OEM, кандидаты автозапуска и строки-инструкции (чистая часть). */
class OemSettingsTest {

    @Test
    fun `detect maps manufacturers and sub-brands`() {
        assertEquals(Oem.XIAOMI, OemSettings.detect("Xiaomi", "Redmi"))
        assertEquals(Oem.XIAOMI, OemSettings.detect("Xiaomi", "POCO"))
        assertEquals(Oem.XIAOMI, OemSettings.detect("Xiaomi", "Xiaomi"))
        assertEquals(Oem.SAMSUNG, OemSettings.detect("samsung", "samsung"))
        assertEquals(Oem.VIVO, OemSettings.detect("vivo", "iQOO"))
        assertEquals(Oem.OPPO, OemSettings.detect("OPPO", "realme"))
        assertEquals(Oem.ONEPLUS, OemSettings.detect("OnePlus", "OnePlus"))
        assertEquals(Oem.HUAWEI, OemSettings.detect("HUAWEI", "HUAWEI"))
        assertEquals(Oem.HONOR, OemSettings.detect("HONOR", "HONOR"))
        assertEquals(Oem.PIXEL, OemSettings.detect("Google", "Pixel"))
        assertEquals(Oem.OTHER, OemSettings.detect("Motorola", "moto"))
        assertEquals(Oem.OTHER, OemSettings.detect("", ""))
        assertEquals(Oem.OTHER, OemSettings.detect(null, null))
        // Регистр и пробелы не важны.
        assertEquals(Oem.XIAOMI, OemSettings.detect(" xiaomi ", " REDMI "))
    }

    @Test
    fun `autostart candidates are non-empty for OEMs that block boot`() {
        for (oem in listOf(Oem.XIAOMI, Oem.HUAWEI, Oem.HONOR, Oem.VIVO, Oem.OPPO, Oem.ONEPLUS)) {
            val candidates = OemSettings.autostartCandidates(oem)
            assertTrue("$oem должен иметь кандидатов", candidates.isNotEmpty())
            assertEquals(candidates.size, candidates.toSet().size)
            for ((pkg, cls) in candidates) {
                assertTrue(pkg.isNotBlank() && cls.isNotBlank())
                assertTrue(cls.contains("."))
            }
        }
        assertTrue(
            OemSettings.autostartCandidates(Oem.XIAOMI).any {
                it.first == "com.miui.securitycenter" &&
                    it.second == "com.miui.permcenter.autostart.AutoStartManagementActivity"
            },
        )
        assertTrue(
            OemSettings.autostartCandidates(Oem.VIVO).any {
                it.first == "com.vivo.permissionmanager"
            },
        )
        assertTrue(
            OemSettings.autostartCandidates(Oem.HUAWEI).any {
                it.first == "com.huawei.systemmanager"
            },
        )
    }

    @Test
    fun `pixel samsung other have no direct autostart intent`() {
        assertEquals(emptyList<Pair<String, String>>(), OemSettings.autostartCandidates(Oem.PIXEL))
        assertEquals(emptyList<Pair<String, String>>(), OemSettings.autostartCandidates(Oem.SAMSUNG))
        assertEquals(emptyList<Pair<String, String>>(), OemSettings.autostartCandidates(Oem.OTHER))
    }

    @Test
    fun `guidance key is a valid string resource for every OEM`() {
        val keys = Oem.values().map { OemSettings.guidanceKey(it) }
        for ((index, key) in keys.withIndex()) {
            assertNotEquals("нет строки для ${Oem.values()[index]}", 0, key)
        }
        // Huawei/Honor делят одну инструкцию EMUI, остальные — разные.
        assertEquals(OemSettings.guidanceKey(Oem.HUAWEI), OemSettings.guidanceKey(Oem.HONOR))
        assertNotEquals(
            OemSettings.guidanceKey(Oem.XIAOMI),
            OemSettings.guidanceKey(Oem.SAMSUNG),
        )
    }
}
