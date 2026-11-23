package com.example.zshu.data

import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import retrofit2.HttpException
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
    fun tianyouEndpointsUseDocumentedPathsAndPayload() = runBlocking {
        json(
            """
            {"ok":true,"wallet":{"coins":100,"updated_at":1},
            "daily":{"day":"2026-11-23","plays":0,"plays_limit":30,"plays_left":30,
            "reward":0,"reward_limit":300,"reward_left":300},
            "games":[{"id":"guess","name":"猜数字","reward_hint":"最高 60 金币"}],
            "active_sessions":[],"inventory":[]}
            """.trimIndent()
        )
        val lobby = api.tianyouLobby()
        val lobbyRequest = server.takeRequest()
        assertEquals("GET", lobbyRequest.method)
        assertEquals("/api/v1/modules/tianyou/lobby", lobbyRequest.path)
        assertEquals(100, lobby.wallet.coins)
        assertEquals("guess", lobby.games.first().id)

        json(
            """
            {"ok":true,"session":{"id":12,"game_id":"guess","game_name":"猜数字",
            "status":"active","state":{"low":1,"high":100,"attempts":0,"attempts_left":7},
            "reward":0,"created_at":1,"expires_at":2,"finished_at":0},
            "wallet":{"coins":100},"daily":{"plays":1,"plays_limit":30,"plays_left":29}}
            """.trimIndent()
        )
        val started = api.tianyouStart("guess", TianyouStartRequest("start-12345678"))
        val startRequest = server.takeRequest()
        assertEquals("POST", startRequest.method)
        assertEquals("/api/v1/modules/tianyou/games/guess/start", startRequest.path)
        assertTrue(startRequest.body.readUtf8().contains("\"request_id\":\"start-12345678\""))
        assertEquals(12, started.session.id)
        assertEquals(7, started.session.state.attemptsLeft)

        json(
            """
            {"ok":true,"session":{"id":12,"game_id":"guess","game_name":"猜数字",
            "status":"active","state":{"low":43,"high":100,"attempts":1,"attempts_left":6},
            "reward":0,"created_at":1,"expires_at":2,"finished_at":0},
            "result":{"guess":42,"hint":"low","attempts":1,"attempts_left":6},
            "reward":0,"reward_capped":false,
            "wallet":{"coins":100},"daily":{"plays":1,"plays_limit":30,"plays_left":29}}
            """.trimIndent()
        )
        val action = api.tianyouAction(
            "guess",
            TianyouActionRequest(sessionId = 12, requestId = "action-12345678", guess = 42)
        )
        val actionRequest = server.takeRequest()
        assertEquals("POST", actionRequest.method)
        assertEquals("/api/v1/modules/tianyou/games/guess/action", actionRequest.path)
        val actionBody = actionRequest.body.readUtf8()
        assertTrue(actionBody.contains("\"session_id\":12"))
        assertTrue(actionBody.contains("\"guess\":42"))
        assertEquals("low", action.result.hint)

        json(
            """
            {"ok":true,"item":{"id":"badge_dice","name":"骰子徽章","description":"",
            "kind":"badge","price":60,"owned":true},"duplicate":false,
            "wallet":{"coins":40},"inventory":[]}
            """.trimIndent()
        )
        val exchange = api.tianyouExchange(
            TianyouExchangeRequest(itemId = "badge_dice", requestId = "buy-12345678")
        )
        val exchangeRequest = server.takeRequest()
        assertEquals("POST", exchangeRequest.method)
        assertEquals("/api/v1/modules/tianyou/exchange", exchangeRequest.path)
        val exchangeBody = exchangeRequest.body.readUtf8()
        assertTrue(exchangeBody.contains("\"item_id\":\"badge_dice\""))
        assertTrue(exchangeBody.contains("\"request_id\":\"buy-12345678\""))
        assertEquals(40, exchange.wallet.coins)

        json(
            """
            {"ok":true,"entries":[{"id":1,"ts":1795400000000,"kind":"game_reward",
            "amount":20,"balance_after":120,"ref_type":"game","ref_id":"12",
            "note":"完成 猜数字"}],"total":1,"limit":20,"offset":0,"has_more":false}
            """.trimIndent()
        )
        val ledger = api.tianyouLedger(limit = 20, offset = 0)
        val ledgerRequest = server.takeRequest()
        assertEquals("GET", ledgerRequest.method)
        assertEquals("/api/v1/modules/tianyou/ledger?limit=20&offset=0", ledgerRequest.path)
        assertEquals(1, ledger.total)
        assertEquals(20, ledger.entries.first().amount)
    }

    @Test
    fun tianyouConflictReturnsDocumentedCode() = runBlocking {
        server.enqueue(
            MockResponse()
                .setResponseCode(409)
                .setHeader("Content-Type", "application/json")
                .setBody(
                    """{"ok":false,"error":"request_id 已用于其他操作","code":"request_id_conflict"}"""
                )
        )

        try {
            api.tianyouAction(
                "guess",
                TianyouActionRequest(
                    sessionId = 12,
                    requestId = "dup-12345678",
                    guess = 50
                )
            )
            fail("expected HttpException")
        } catch (error: HttpException) {
            assertEquals(409, error.code())
            val body = error.response()?.errorBody()?.string().orEmpty()
            assertTrue(body.contains("request_id_conflict"))
        }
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
