package com.example.zshu.data

import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.delay
import kotlinx.coroutines.test.runTest
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.HttpException
import retrofit2.Response

class SessionRefresherTest {
    private class FakeTokens(
        var accessToken: String?,
        var refreshToken: String?
    ) : SessionTokenStore {
        override fun access(): String? = accessToken
        override fun refresh(): String? = refreshToken

        override fun save(accessToken: String, refreshToken: String) {
            this.accessToken = accessToken
            this.refreshToken = refreshToken
        }

        override fun clear() {
            accessToken = null
            refreshToken = null
        }
    }

    private fun response(access: String, refresh: String) = LoginResponse(
        ok = true,
        user = User(id = 1, username = "tester"),
        accessToken = access,
        refreshToken = refresh
    )

    @Test
    fun concurrentRequestsRefreshOnlyOnce() = runTest {
        val tokens = FakeTokens("old", "r1")
        var calls = 0
        val refresher = SessionRefresher(
            tokens = tokens,
            refreshCall = {
                calls++
                delay(50)
                response("new", "r2")
            },
            onExpired = {}
        )

        val results = awaitAll(
            async { refresher.refreshAfter("old") },
            async { refresher.refreshAfter("old") }
        )

        assertEquals(1, calls)
        assertTrue(results.all { it == RefreshOutcome.REFRESHED })
        assertEquals("new", tokens.accessToken)
        assertEquals("r2", tokens.refreshToken)
    }

    @Test
    fun alreadyRefreshedTokenSkipsNetwork() = runTest {
        val tokens = FakeTokens("new", "r2")
        var calls = 0
        val refresher = SessionRefresher(
            tokens = tokens,
            refreshCall = {
                calls++
                response("newer", "r3")
            },
            onExpired = {}
        )

        val outcome = refresher.refreshAfter("old")

        assertEquals(RefreshOutcome.REFRESHED, outcome)
        assertEquals(0, calls)
    }

    @Test
    fun missingRefreshTokenExpiresAndClears() = runTest {
        val tokens = FakeTokens("old", null)
        var expired = 0
        val refresher = SessionRefresher(
            tokens = tokens,
            refreshCall = { error("不应发起刷新请求") },
            onExpired = { expired++ }
        )

        val outcome = refresher.refreshAfter("old")

        assertEquals(RefreshOutcome.EXPIRED, outcome)
        assertEquals(1, expired)
        assertNull(tokens.accessToken)
    }

    @Test
    fun networkFailureKeepsTokensForRetry() = runTest {
        val tokens = FakeTokens("old", "r1")
        val refresher = SessionRefresher(
            tokens = tokens,
            refreshCall = { throw java.io.IOException("offline") },
            onExpired = {}
        )

        val outcome = refresher.refreshAfter("old")

        assertEquals(RefreshOutcome.RETRY, outcome)
        assertEquals("old", tokens.accessToken)
        assertEquals("r1", tokens.refreshToken)
    }

    @Test
    fun rejectedRefreshTokenExpiresSession() = runTest {
        val tokens = FakeTokens("old", "r1")
        var expired = 0
        val refresher = SessionRefresher(
            tokens = tokens,
            refreshCall = {
                val body = "{}".toResponseBody("application/json".toMediaType())
                throw HttpException(Response.error<Any>(401, body))
            },
            onExpired = { expired++ }
        )

        val outcome = refresher.refreshAfter("old")

        assertEquals(RefreshOutcome.EXPIRED, outcome)
        assertEquals(1, expired)
        assertNull(tokens.accessToken)
        assertNull(tokens.refreshToken)
    }
}
