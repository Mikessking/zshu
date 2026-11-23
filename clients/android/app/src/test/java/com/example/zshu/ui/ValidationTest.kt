package com.example.zshu.ui

import com.example.zshu.config.AppConfig
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ValidationTest {
    @Test
    fun passwordRulesMatchServer() {
        assertEquals("密码需为 8–32 个字符", PasswordRules.problem("Ab1"))
        assertTrue(PasswordRules.problem("abcdefgh")!!.contains("大写"))
        assertTrue(PasswordRules.problem("ABCDEFGH")!!.contains("小写"))
        assertTrue(PasswordRules.problem("Abcdefgh")!!.contains("数字"))
        assertNull(PasswordRules.problem("Abcdef12"))
    }

    @Test
    fun usernameRulesMatchServer() {
        assertEquals("请输入用户名", UsernameRules.problem(""))
        assertEquals("用户名需为 4–20 个字符", UsernameRules.problem("abc"))
        assertTrue(UsernameRules.problem("1abcd")!!.contains("字母开头"))
        assertTrue(UsernameRules.problem("ab-cd")!!.contains("只能包含"))
        assertNull(UsernameRules.problem("user_01"))
    }

    @Test
    fun lineNamesFollowYarrowConvention() {
        assertEquals("初六", lineName(0, false))
        assertEquals("初九", lineName(0, true))
        assertEquals("六二", lineName(1, false))
        assertEquals("九四", lineName(3, true))
        assertEquals("上六", lineName(5, false))
        assertEquals("上九", lineName(5, true))
    }

    @Test
    fun parsesStoredVals() {
        assertEquals(listOf(8, 7, 8, 7, 9, 7), parseVals("[8, 7, 8, 7, 9, 7]"))
        assertEquals(listOf(6), parseVals("[6]"))
        assertEquals(emptyList<Int>(), parseVals(""))
        assertEquals(emptyList<Int>(), parseVals(null))
    }

    @Test
    fun resolvesRelativeLegalLinks() {
        assertEquals("https://example.com/privacy", resolveUrl("https://example.com/privacy"))
        assertEquals(AppConfig.baseUrl.trimEnd('/') + "/privacy", resolveUrl("/privacy"))
        assertNull(resolveUrl(""))
    }
}
