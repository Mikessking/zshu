package com.example.zshu.data

import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import retrofit2.HttpException
import java.io.IOException

enum class RefreshOutcome {
    REFRESHED,
    EXPIRED,
    RETRY
}

/**
 * 刷新令牌协调器。
 *
 * 并发请求同时遇到 401 时，只有一个协程真正调用刷新接口；
 * 其余协程等待后发现 access token 已变化，直接重试原请求。
 */
object SessionRefresher {
    private val mutex = Mutex()

    suspend fun refreshAfter(usedAccessToken: String?): RefreshOutcome {
        if (usedAccessToken.isNullOrBlank()) {
            return RefreshOutcome.EXPIRED
        }
        return mutex.withLock {
            val current = TokenStore.access
            if (current.isNullOrBlank()) {
                return@withLock RefreshOutcome.EXPIRED
            }
            // 其他协程已经完成刷新，当前请求可以直接重试。
            if (current != usedAccessToken) {
                return@withLock RefreshOutcome.REFRESHED
            }
            val refreshToken = TokenStore.refresh?.takeIf { it.isNotBlank() }
                ?: return@withLock expire()
            try {
                val result = ApiClient.api.refresh(RefreshRequest(refreshToken))
                TokenStore.save(result.accessToken, result.refreshToken)
                RefreshOutcome.REFRESHED
            } catch (error: HttpException) {
                if (error.code() == 401 || error.code() == 403) {
                    expire()
                } else {
                    RefreshOutcome.RETRY
                }
            } catch (error: IOException) {
                // 断网或超时：保留令牌，让用户恢复网络后重试。
                RefreshOutcome.RETRY
            } catch (error: Exception) {
                RefreshOutcome.RETRY
            }
        }
    }

    /** 刷新后的重试仍然 401，说明会话已失效。 */
    fun expireNow() {
        TokenStore.clear()
        SessionEvents.notifyExpired()
    }

    private fun expire(): RefreshOutcome {
        expireNow()
        return RefreshOutcome.EXPIRED
    }
}
