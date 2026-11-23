package com.example.zshu.ui

import com.example.zshu.data.ApiException
import com.example.zshu.data.SessionExpiredException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class UiErrorTest {
    @Test
    fun upgradeErrorCarriesVersionAndAction() {
        val error = UiError.from(
            ApiException(
                status = 426,
                code = "app_upgrade_required",
                message = "版本过低",
                minVersion = "0.2.0",
                updateUrl = "https://example.com/update"
            )
        )

        assertEquals("需要升级", error.title)
        assertTrue(error.message.contains("0.2.0"))
        assertEquals("去升级", error.actionLabel)
        assertEquals("https://example.com/update", error.actionUrl)
    }

    @Test
    fun loginUnauthorizedIsCredentialFailure() {
        val error = UiError.login(
            ApiException(401, "unauthorized", "用户名或密码错误")
        )

        assertEquals("登录失败", error.title)
        assertEquals("用户名或密码错误", error.message)
    }

    @Test
    fun registerConflictAndRateLimitHaveFriendlyTitles() {
        val conflict = UiError.register(
            ApiException(409, "conflict", "用户名已被使用")
        )
        val limited = UiError.register(
            ApiException(429, "rate_limited", "注册过于频繁")
        )

        assertEquals("注册失败", conflict.title)
        assertEquals("用户名已被使用", conflict.message)
        assertEquals("注册太频繁", limited.title)
    }

    @Test
    fun sessionExpiredIsDistinctFromLoginFailure() {
        val error = UiError.from(SessionExpiredException())

        assertEquals("登录已过期", error.title)
    }

    @Test
    fun networkErrorIsRetryable() {
        val error = UiError.from(
            ApiException(0, "network_error", "网络不可用，请检查连接")
        )

        assertEquals("网络不可用", error.title)
        assertTrue(error.retryable)
    }

    @Test
    fun forbiddenAndRateLimitedHaveFriendlyTitles() {
        val forbidden = UiError.from(ApiException(403, "forbidden", "账号已被限制"))
        val limited = UiError.from(ApiException(429, "rate_limited", "请稍后再试"))

        assertEquals("无法继续", forbidden.title)
        assertEquals("操作太频繁", limited.title)
        assertFalse(forbidden.retryable)
        assertFalse(limited.retryable)
    }
}
