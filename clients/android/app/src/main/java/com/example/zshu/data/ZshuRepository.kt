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

    /** 注册接口不签发会话，注册成功后立即走一次 App 登录。 */
    suspend fun register(username: String, password: String, deviceId: String): User {
        call(allowRefresh = false) {
            api.register(RegisterRequest(username = username, password = password))
        }
        return login(username, password, deviceId)
    }

    suspend fun restore(): User? {
        if (!TokenStore.hasToken()) return null
        return call { api.me() }.user
    }

    /**
     * 退出登录。
     * 只有服务端确认退出（200）或会话已失效（401）时才清本地 Token；
     * 网络错误保持登录状态并抛出明确错误，其他错误返回 false。
     */
    suspend fun logout(): Boolean {
        return try {
            call(allowRefresh = false) { api.logout(LogoutRequest(false)) }
            TokenStore.clear()
            true
        } catch (error: SessionExpiredException) {
            TokenStore.clear()
            true
        } catch (error: ApiException) {
            when {
                error.status == 401 || error.code == "unauthorized" -> {
                    TokenStore.clear()
                    true
                }
                error.status == 0 || error.code == "network_error" ->
                    throw ApiException(0, "network_error", "网络不可用，未能退出登录，请联网后重试")
                else -> false
            }
        }
    }

    suspend fun cast(mode: String, numbers: List<Int>, question: String): CastInfo =
        call { api.cast(CastRequest(mode = mode, numbers = numbers, question = question)) }.cast

    suspend fun aiQuota(): AiQuotaResponse = call { api.aiQuota() }

    /**
     * AI 解卦：服务端会把回答写入当前记录（cast_id）或新建记录。
     * 返回后由界面异步刷新本地缓存，避免回读记录拖慢回答展示。
     */
    suspend fun aiDivination(
        info: CastInfo,
        question: String
    ): AiDivinationResponse {
        val vals = info.vals.ifEmpty {
            info.lines.sortedBy { it.index }.map { it.value }
        }
        if (vals.size != 6) {
            throw ApiException(0, "bad_cast", "卦象数据不完整，请重新起卦")
        }
        return call {
            api.divination(
                AiDivinationRequest(
                    time = info.time.orEmpty(),
                    mode = info.mode.orEmpty(),
                    question = question,
                    vals = vals,
                    castId = info.recordId?.takeIf { it > 0 }
                )
            )
        }
    }

    /**
     * 回读单条记录并写入本地缓存。
     * 服务端只更新 analysis，不改变 ts，增量同步不会重新带回这条记录。
     */
    suspend fun refreshCachedRecord(userId: Int, recordId: Int) {
        if (recordId <= 0) return
        val record = call { api.record(recordId) }.record
        withContext(Dispatchers.IO) { cache.update(userId, record) }
    }

    suspend fun record(id: Int): CastRecord = call { api.record(id) }.record

    /** 删除服务端记录，同时清掉本地缓存，离线时不会“复活”。 */
    suspend fun deleteRecord(userId: Int, id: Int): Boolean {
        val result = call { api.deleteRecord(id) }
        withContext(Dispatchers.IO) { cache.remove(userId, id) }
        return result.ok
    }

    /** 改密成功后服务端会作废旧会话，必须保存响应里的新 Token。 */
    suspend fun changePassword(oldPassword: String, newPassword: String, deviceId: String): String {
        val result = call {
            api.changePassword(
                PasswordChangeRequest(
                    oldPassword = oldPassword,
                    newPassword = newPassword,
                    deviceId = deviceId
                )
            )
        }
        val access = result.accessToken
        val refresh = result.refreshToken
        if (!access.isNullOrBlank() && !refresh.isNullOrBlank()) {
            TokenStore.save(access, refresh)
        }
        return result.message ?: "密码已更新"
    }

    /** 注销账号：成功后立即清理本地 Token、离线缓存与用户缓存。 */
    suspend fun deleteAccount(userId: Int, password: String, confirm: String) {
        call { api.deleteAccount(DeleteAccountRequest(password = password, confirm = confirm)) }
        TokenStore.clear()
        withContext(Dispatchers.IO) { cache.clear(userId) }
        ProfileCache.clear(appContext)
    }

    suspend fun sessions(): List<SessionInfo> = call { api.sessions() }.sessions

    suspend fun revokeSession(sessionId: Int): Int =
        call { api.revokeSession(RevokeSessionRequest(sessionId = sessionId)) }.revoked

    suspend fun revokeOtherSessions(): Int =
        call { api.revokeSession(RevokeSessionRequest(all = true, keepCurrent = true)) }.revoked

    suspend fun preferences(): PreferencesInfo = call { api.preferences() }.prefs

    suspend fun savePreferences(prefs: PreferencesInfo): PreferencesInfo =
        call { api.savePreferences(prefs) }.prefs

    suspend fun recovery(username: String, contact: String, note: String): String =
        call { api.recovery(RecoveryRequest(username = username, contact = contact, note = note)) }
            .message ?: "找回申请已提交"

    suspend fun appConfig(): AppInfo? = call { api.appConfig() }.app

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

    suspend fun tianyouLobby(): TianyouLobbyResponse = call { api.tianyouLobby() }

    suspend fun tianyouStart(gameId: String, requestId: String): TianyouStartResponse =
        call { api.tianyouStart(gameId, TianyouStartRequest(requestId)) }

    suspend fun tianyouAction(
        gameId: String,
        sessionId: Int,
        requestId: String,
        guess: Int? = null,
        index: Int? = null
    ): TianyouActionResponse = call {
        api.tianyouAction(
            gameId,
            TianyouActionRequest(
                sessionId = sessionId,
                requestId = requestId,
                guess = guess,
                index = index
            )
        )
    }

    suspend fun tianyouSession(id: Int): TianyouSessionResponse =
        call { api.tianyouSession(id) }

    suspend fun tianyouItems(): TianyouItemsResponse = call { api.tianyouItems() }

    suspend fun tianyouExchange(itemId: String, requestId: String): TianyouExchangeResponse =
        call { api.tianyouExchange(TianyouExchangeRequest(itemId, requestId)) }

    suspend fun tianyouLedger(limit: Int = 20, offset: Int = 0): TianyouLedgerResponse =
        call { api.tianyouLedger(limit, offset) }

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
