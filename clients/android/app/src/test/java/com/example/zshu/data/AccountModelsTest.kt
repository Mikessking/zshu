package com.example.zshu.data

import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AccountModelsTest {
    private val json = Json { ignoreUnknownKeys = true }

    @Test
    fun parsesSessions() {
        val body = """
            {"ok":true,"total":2,"sessions":[
              {"id":12,"client":"app","device_id":"android-1","created_at":1763600000,"expires_at":1764204800,"current":true},
              {"id":11,"client":"web","device_id":"","created_at":1763500000,"expires_at":1764104800,"current":false}
            ]}
        """.trimIndent()

        val response = json.decodeFromString(SessionsResponse.serializer(), body)

        assertEquals(2, response.total)
        assertEquals(12, response.sessions.first().id)
        assertTrue(response.sessions.first().current)
        assertEquals("web", response.sessions[1].client)
    }

    @Test
    fun parsesPreferencesWithDefaultMode() {
        val body = """
            {"ok":true,"prefs":{"theme":"dark","language":"zh-CN","notify":"off","default_mode":"coin"}}
        """.trimIndent()

        val prefs = json.decodeFromString(PreferencesResponse.serializer(), body).prefs

        assertEquals("dark", prefs.theme)
        assertEquals("off", prefs.notify)
        assertEquals("coin", prefs.defaultMode)
    }

    @Test
    fun parsesRecordDetailWithVals() {
        val body = """
            {"ok":true,"record":{"id":7,"ts":1795339532059,"mode":"数字问卦 · 137 / 246",
            "question":"e2e","hexagram":"天水讼","detail":"乾上 坎下 · 第 6 卦","vals":"[8, 7, 8, 7, 9, 7]",
            "analysis":"","ai_at":0,"ai_model":""}}
        """.trimIndent()

        val record = json.decodeFromString(RecordResponse.serializer(), body).record

        assertEquals("天水讼", record.hexagram)
        assertTrue(record.vals!!.contains("9"))
    }

    @Test
    fun parsesAppConfig() {
        val body = """
            {"ok":true,"app":{"name":"zshu","api_version":"v1","min_version":"0.1.0",
            "latest_version":"0.1.0","update_url":"","privacy_url":"/privacy",
            "terms_url":"/terms","support_url":"/support"},"server_time":"2026-11-22T09:30:00+00:00"}
        """.trimIndent()

        val app = json.decodeFromString(AppConfigResponse.serializer(), body).app

        assertEquals("v1", app!!.apiVersion)
        assertEquals("/privacy", app.privacyUrl)
    }
}
