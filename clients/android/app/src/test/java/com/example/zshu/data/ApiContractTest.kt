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
