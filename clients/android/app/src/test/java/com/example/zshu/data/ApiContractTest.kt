package com.example.zshu.data

import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory

/** 用 MockWebServer 校验 Retrofit 契约：路径、方法与请求体字段。 */
class ApiContractTest {
    private lateinit var server: MockWebServer
    private lateinit var api: ZshuApi

    @Before
    fun setUp() {
        server = MockWebServer()
        server.start()
        api = Retrofit.Builder()
            .baseUrl(server.url("/"))
            .addConverterFactory(
                ApiClient.json.asConverterFactory("application/json".toMediaType())
            )
            .build()
            .create(ZshuApi::class.java)
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    private fun json(body: String) {
        server.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setHeader("Content-Type", "application/json")
                .setBody(body)
        )
    }

    @Test
    fun registerUsesDocumentedPath() = runBlocking {
        json("""{"ok":true,"user":{"id":3,"username":"newuser","role":"user"}}""")

        val result = api.register(RegisterRequest(username = "newuser", password = "Passw0rd"))

        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/api/v1/auth/register", request.path)
        val body = request.body.readUtf8()
        assertTrue(body.contains("\"username\":\"newuser\""))
        assertTrue(body.contains("\"password\":\"Passw0rd\""))
        assertEquals("newuser", result.user.username)
    }

    @Test
    fun recordAndDeleteUseDocumentedPaths() = runBlocking {
        json(
            """
            {"ok":true,"record":{"id":9,"ts":1795339532059,"mode":"数字问卦 · 1 / 2",
            "question":"q","hexagram":"天水讼","detail":"乾上 坎下","vals":"[7,7,7,7,7,7]"}}
            """.trimIndent()
        )
        json("""{"ok":true,"deleted":1,"id":9}""")

        val record = api.record(9).record
        val get = server.takeRequest()
        assertEquals("GET", get.method)
        assertEquals("/api/v1/modules/tianshu/casts/9", get.path)
        assertEquals("天水讼", record.hexagram)

        api.deleteRecord(9)
        val delete = server.takeRequest()
        assertEquals("DELETE", delete.method)
        assertEquals("/api/v1/modules/tianshu/casts/9", delete.path)
    }

    @Test
    fun accountEndpointsUseDocumentedPaths() = runBlocking {
        json("""{"ok":true,"sessions":[],"total":0}""")
        api.sessions()
        assertEquals("/api/v1/me/sessions", server.takeRequest().path)

        json("""{"ok":true,"prefs":{"theme":"","language":"","notify":"","default_mode":""}}""")
        api.preferences()
        assertEquals("/api/v1/me/preferences", server.takeRequest().path)

        json("""{"ok":true,"app":{"api_version":"v1","privacy_url":"/privacy"}}""")
        api.appConfig()
        assertEquals("/api/v1/app/config", server.takeRequest().path)

        json("""{"ok":true,"sessions":[],"total":0}""")
        api.revokeSession(RevokeSessionRequest(all = true, keepCurrent = true))
        val revoke = server.takeRequest()
        assertEquals("POST", revoke.method)
        assertEquals("/api/v1/me/sessions/revoke", revoke.path)
    }

    @Test
    fun aiEndpointsUseDocumentedPathsAndPayload() = runBlocking {
        json(
            """
            {"ok":true,"configured":true,"daily_limit":5,"used":1,
            "remaining":4,"min_interval":20}
            """.trimIndent()
        )
        val quota = api.aiQuota()
        val quotaRequest = server.takeRequest()
        assertEquals("GET", quotaRequest.method)
        assertEquals("/api/v1/modules/tianshu/ai/divination/quota", quotaRequest.path)
        assertTrue(quota.configured)
        assertEquals(4, quota.remaining)
        assertEquals(20, quota.minInterval)

        json(
            """
            {"ok":true,"content":"AI 回答","latency_ms":1200,
            "remaining":3,"daily_limit":5,"record_id":12}
            """.trimIndent()
        )
        val answer = api.divination(
            AiDivinationRequest(
                time = "2026-11-23 10:00:00",
                mode = "数字问卦 · 1 / 2",
                question = "测试",
                vals = listOf(7, 8, 7, 8, 7, 8),
                castId = 12
            )
        )
        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/api/v1/modules/tianshu/ai/divination", request.path)
        val body = request.body.readUtf8()
        assertTrue(body.contains("\"vals\":[7,8,7,8,7,8]"))
        assertTrue(body.contains("\"cast_id\":12"))
        assertEquals("AI 回答", answer.content)
        assertEquals(12, answer.recordId)
    }

    @Test
    fun savePreferencesSendsDefaultMode() = runBlocking {
        json("""{"ok":true,"prefs":{"theme":"dark","default_mode":"coin"}}""")

        api.savePreferences(
            PreferencesInfo(theme = "dark", language = "zh-CN", notify = "on", defaultMode = "coin")
        )
        val request = server.takeRequest()
        assertEquals("POST", request.method)
        assertEquals("/api/v1/me/preferences", request.path)
        val body = request.body.readUtf8()
        assertTrue(body.contains("\"default_mode\":\"coin\""))
        assertTrue(body.contains("\"theme\":\"dark\""))
    }
}
