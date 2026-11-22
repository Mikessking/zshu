package com.example.zshu.data

import android.content.Context
import com.example.zshu.ZshuApp
import com.example.zshu.config.AppConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import retrofit2.HttpException
import java.io.IOException

class ApiException(
    val status: Int,
    val code: String?,
    message: String,
    val minVersion: String? = null,
    val updateUrl: String? = null
) : Exception(message)

class ZshuRepository(context: Context = ZshuApp.instance) {
    private val appContext = context.applicationContext
    private val cache = OfflineCache(appContext)
    private val api get() = ApiClient.api

    suspend fun login(username: String, password: String, deviceId: String): User {
        val result = call(allowRefresh = false) {
            api.login(LoginRequest(username = username, password = password, deviceId = deviceId))
        }
        TokenStore.save(result.accessToken, result.refreshToken)
        return result.user
    }

    suspend fun restore(): User? {
        if (!TokenStore.hasToken()) return null
        return call { api.me() }.user
    }

    suspend fun logout() {
        runCatching { call(allowRefresh = false) { api.logout(LogoutRequest(false)) } }
        TokenStore.clear()
    }

    suspend fun cast(mode: String, numbers: List<Int>, question: String): CastInfo =
        call { api.cast(CastRequest(mode = mode, numbers = numbers, question = question)) }.cast

    suspend fun loadCache(userId: Int): OfflineCache.Stored =
        withContext(Dispatchers.IO) { cache.load(userId) }

    /** 增量同步：服务端返回删除墓碑与 server_time 游标，合并后写入本地缓存。 */
    suspend fun sync(userId: Int): OfflineCache.Stored = withContext(Dispatchers.IO) {
        var cursor = cache.load(userId).lastSync
        var hasMore = true
        while (hasMore) {
            val page = call { api.sync(cursor, AppConfig.syncLimit) }
            cache.merge(userId, page.casts, page.deleted, page.serverTime)
            cursor = page.serverTime
            hasMore = page.hasMore
        }
        cache.load(userId)
    }

    suspend fun registerPush(token: String, deviceId: String) {
        call {
            api.registerPush(
                PushRegisterRequest(
                    token = token,
                    deviceId = deviceId,
                    appVersion = AppConfig.appVersion
                )
            )
        }
    }

    suspend fun unregisterPush(token: String) {
        call { api.unregisterPush(PushUnregisterRequest(token)) }
    }

    suspend fun clearCache(userId: Int) {
        withContext(Dispatchers.IO) { cache.clear(userId) }
    }

    private suspend fun <T> call(
        allowRefresh: Boolean = true,
        block: suspend () -> T
    ): T {
        val usedAccessToken = TokenStore.access
        return try {
            block()
        } catch (error: HttpException) {
            if (allowRefresh && error.code() == 401 && !usedAccessToken.isNullOrBlank()) {
                when (SessionRefreshers.default.refreshAfter(usedAccessToken)) {
                    RefreshOutcome.REFRESHED -> return retryAfterRefresh(block)
                    RefreshOutcome.EXPIRED -> throw SessionExpiredException()
                    RefreshOutcome.RETRY -> throw ApiException(
                        0,
                        "network_error",
                        "网络不可用，请稍后重试"
                    )
                }
            }
            throw mapHttpError(error)
        } catch (error: IOException) {
            throw ApiException(0, "network_error", "网络不可用，请检查连接")
        }
    }

    private suspend fun <T> retryAfterRefresh(block: suspend () -> T): T {
        return try {
            block()
        } catch (error: HttpException) {
            if (error.code() == 401) {
                SessionRefreshers.default.expireNow()
                throw SessionExpiredException()
            }
            throw mapHttpError(error)
        } catch (error: IOException) {
            throw ApiException(0, "network_error", "网络不可用，请检查连接")
        }
    }

    private fun mapHttpError(error: HttpException): ApiException {
        val envelope = error.response()?.errorBody()?.string()?.let { raw ->
            runCatching {
                ApiClient.json.decodeFromString(ErrorEnvelope.serializer(), raw)
            }.getOrNull()
        }
        return ApiException(
            error.code(),
            envelope?.code,
            envelope?.error ?: "请求失败（${error.code()}）",
            envelope?.minAppVersion,
            envelope?.updateUrl
        )
    }
}
