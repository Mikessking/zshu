package com.example.zshu.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class User(
    val id: Int,
    val username: String,
    val role: String? = null,
    val banned: Boolean? = null,
    @SerialName("ai_daily_limit") val aiDailyLimit: Int? = null,
    @SerialName("created_at") val createdAt: Long? = null
)

@Serializable
data class LoginRequest(
    val username: String,
    val password: String,
    val client: String = "app",
    @SerialName("device_id") val deviceId: String
)

@Serializable
data class RegisterRequest(
    val username: String,
    val password: String
)

@Serializable
data class RegisterResponse(
    val ok: Boolean,
    val user: User
)

@Serializable
data class RefreshRequest(@SerialName("refresh_token") val refreshToken: String)

@Serializable
data class LogoutRequest(val all: Boolean = false)

@Serializable
data class LoginResponse(
    val ok: Boolean,
    val user: User,
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("expires_in") val expiresIn: Long? = null
)

@Serializable
data class MeResponse(val ok: Boolean, val user: User)

@Serializable
data class SimpleResponse(val ok: Boolean, val deleted: Int? = null)

@Serializable
data class CastRecord(
    val id: Int,
    val ts: Long,
    val mode: String,
    val question: String,
    val hexagram: String,
    val detail: String,
    val vals: String? = null,
    val analysis: String? = null,
    @SerialName("ai_at") val aiAt: Long? = null,
    @SerialName("ai_model") val aiModel: String? = null
)

@Serializable
data class SyncResponse(
    val ok: Boolean,
    val casts: List<CastRecord>,
    val deleted: List<Int>,
    @SerialName("server_time") val serverTime: Long,
    @SerialName("has_more") val hasMore: Boolean
)

@Serializable
data class CastRequest(
    val mode: String = "random",
    val numbers: List<Int> = emptyList(),
    val question: String,
    val save: Boolean = true
)

@Serializable
data class HexagramSummary(
    val name: String,
    val meaning: String? = null,
    val bin: String? = null,
    @SerialName("order_no") val orderNo: Int? = null
)

@Serializable
data class CastLine(
    val index: Int,
    val position: String,
    val name: String,
    val value: Int,
    val yang: Boolean,
    val moving: Boolean
)

@Serializable
data class CastInfo(
    val time: String? = null,
    val mode: String? = null,
    val question: String? = null,
    val vals: List<Int> = emptyList(),
    val ben: HexagramSummary,
    val hu: HexagramSummary? = null,
    val bian: HexagramSummary? = null,
    val cuo: HexagramSummary? = null,
    val zong: HexagramSummary? = null,
    val lines: List<CastLine> = emptyList(),
    @SerialName("lines_text") val linesText: String? = null,
    @SerialName("moving_text") val movingText: String? = null,
    val detail: String? = null,
    val tiyong: String? = null,
    @SerialName("record_id") val recordId: Int? = null
)

@Serializable
data class AiQuotaResponse(
    val ok: Boolean,
    val configured: Boolean = false,
    @SerialName("daily_limit") val dailyLimit: Int = 0,
    val used: Int = 0,
    val remaining: Int = 0,
    @SerialName("min_interval") val minInterval: Int = 0
)

@Serializable
data class AiDivinationRequest(
    val time: String,
    val mode: String,
    val question: String,
    val vals: List<Int>,
    @SerialName("cast_id") val castId: Int? = null
)

@Serializable
data class AiDivinationResponse(
    val ok: Boolean,
    val content: String,
    @SerialName("latency_ms") val latencyMs: Long? = null,
    val remaining: Int? = null,
    @SerialName("daily_limit") val dailyLimit: Int? = null,
    @SerialName("record_id") val recordId: Int? = null
)

@Serializable
data class CastResponse(
    val ok: Boolean,
    val cast: CastInfo
)

@Serializable
data class PushRegisterRequest(
    val token: String,
    val platform: String = "android",
    @SerialName("device_id") val deviceId: String,
    @SerialName("app_version") val appVersion: String
)

@Serializable
data class PushUnregisterRequest(val token: String)

@Serializable
data class PushRegisterResponse(
    val ok: Boolean,
    @SerialName("provider_configured") val providerConfigured: Boolean? = null
)

@Serializable
data class ErrorEnvelope(
    val ok: Boolean? = null,
    val error: String? = null,
    val code: String? = null,
    @SerialName("min_app_version") val minAppVersion: String? = null,
    @SerialName("update_url") val updateUrl: String? = null
)

@Serializable
data class RecordResponse(val ok: Boolean, val record: CastRecord)

@Serializable
data class DeleteRecordResponse(
    val ok: Boolean,
    val deleted: Int? = null,
    val id: Int? = null
)

@Serializable
data class MessageResponse(val ok: Boolean, val message: String? = null)

@Serializable
data class PasswordChangeRequest(
    @SerialName("old_password") val oldPassword: String,
    @SerialName("new_password") val newPassword: String,
    @SerialName("device_id") val deviceId: String
)

@Serializable
data class PasswordChangeResponse(
    val ok: Boolean,
    val message: String? = null,
    val user: User? = null,
    @SerialName("access_token") val accessToken: String? = null,
    @SerialName("refresh_token") val refreshToken: String? = null
)

@Serializable
data class DeleteAccountRequest(val password: String, val confirm: String)

@Serializable
data class SessionInfo(
    val id: Int,
    val client: String? = null,
    @SerialName("device_id") val deviceId: String? = null,
    @SerialName("created_at") val createdAt: Long? = null,
    @SerialName("expires_at") val expiresAt: Long? = null,
    val current: Boolean = false
)

@Serializable
data class SessionsResponse(
    val ok: Boolean,
    val sessions: List<SessionInfo> = emptyList(),
    val total: Int = 0
)

@Serializable
data class RevokeSessionRequest(
    @SerialName("session_id") val sessionId: Int? = null,
    val all: Boolean? = null,
    @SerialName("keep_current") val keepCurrent: Boolean? = null
)

@Serializable
data class RevokeSessionResponse(
    val ok: Boolean,
    val revoked: Int = 0,
    val message: String? = null
)

@Serializable
data class PreferencesInfo(
    val theme: String = "",
    val language: String = "",
    val notify: String = "",
    @SerialName("default_mode") val defaultMode: String = ""
)

@Serializable
data class PreferencesResponse(val ok: Boolean, val prefs: PreferencesInfo)

@Serializable
data class RecoveryRequest(
    val username: String,
    val contact: String,
    val note: String = ""
)

@Serializable
data class AppInfo(
    @SerialName("api_version") val apiVersion: String? = null,
    @SerialName("min_version") val minVersion: String? = null,
    @SerialName("latest_version") val latestVersion: String? = null,
    @SerialName("update_url") val updateUrl: String? = null,
    @SerialName("privacy_url") val privacyUrl: String? = null,
    @SerialName("terms_url") val termsUrl: String? = null,
    @SerialName("support_url") val supportUrl: String? = null
)

@Serializable
data class AppConfigResponse(
    val ok: Boolean,
    val app: AppInfo? = null,
    @SerialName("server_time") val serverTime: String? = null
)

@Serializable
data class TianyouWallet(
    val coins: Int = 0,
    @SerialName("updated_at") val updatedAt: Long = 0
)

@Serializable
data class TianyouDaily(
    val day: String = "",
    val plays: Int = 0,
    @SerialName("plays_limit") val playsLimit: Int = 0,
    @SerialName("plays_left") val playsLeft: Int = 0,
    val reward: Int = 0,
    @SerialName("reward_limit") val rewardLimit: Int = 0,
    @SerialName("reward_left") val rewardLeft: Int = 0
)

@Serializable
data class TianyouGame(
    val id: String,
    val name: String,
    val description: String = "",
    val rules: String = "",
    @SerialName("reward_hint") val rewardHint: String = ""
)

@Serializable
data class TianyouState(
    val min: Int = 1,
    val max: Int = 100,
    val low: Int = 1,
    val high: Int = 100,
    val guesses: List<Int> = emptyList(),
    val attempts: Int = 0,
    @SerialName("attempts_left") val attemptsLeft: Int = 0,
    @SerialName("max_attempts") val maxAttempts: Int = 7,
    val rows: Int = 4,
    val columns: Int = 4,
    val total: Int = 8,
    val matched: List<Int> = emptyList(),
    val first: Int? = null,
    val cells: Int = 16
)

@Serializable
data class TianyouSession(
    val id: Int,
    @SerialName("game_id") val gameId: String = "",
    @SerialName("game_name") val gameName: String = "",
    val status: String = "active",
    val state: TianyouState = TianyouState(),
    val reward: Int = 0,
    @SerialName("created_at") val createdAt: Long = 0,
    @SerialName("expires_at") val expiresAt: Long = 0,
    @SerialName("finished_at") val finishedAt: Long = 0
)

@Serializable
data class TianyouLobbyResponse(
    val ok: Boolean,
    val wallet: TianyouWallet = TianyouWallet(),
    val daily: TianyouDaily = TianyouDaily(),
    val games: List<TianyouGame> = emptyList(),
    @SerialName("active_sessions") val activeSessions: List<TianyouSession> = emptyList(),
    val inventory: List<TianyouItem> = emptyList()
)

@Serializable
data class TianyouStartRequest(@SerialName("request_id") val requestId: String)

@Serializable
data class TianyouStartResponse(
    val ok: Boolean,
    val session: TianyouSession,
    val wallet: TianyouWallet = TianyouWallet(),
    val daily: TianyouDaily = TianyouDaily()
)

@Serializable
data class TianyouActionRequest(
    @SerialName("session_id") val sessionId: Int,
    @SerialName("request_id") val requestId: String,
    val guess: Int? = null,
    val index: Int? = null
)

@Serializable
data class TianyouRevealedCard(
    val index: Int,
    val value: String = ""
)

@Serializable
data class TianyouActionResult(
    val guess: Int? = null,
    val hint: String = "",
    val attempts: Int = 0,
    @SerialName("attempts_left") val attemptsLeft: Int = 0,
    val revealed: List<TianyouRevealedCard> = emptyList(),
    val pair: Boolean = false,
    val matched: List<Int> = emptyList(),
    val first: Int? = null,
    val second: Int? = null
)

@Serializable
data class TianyouActionResponse(
    val ok: Boolean,
    val session: TianyouSession,
    val result: TianyouActionResult = TianyouActionResult(),
    val reward: Int = 0,
    @SerialName("reward_capped") val rewardCapped: Boolean = false,
    val wallet: TianyouWallet = TianyouWallet(),
    val daily: TianyouDaily = TianyouDaily()
)

@Serializable
data class TianyouSessionResponse(
    val ok: Boolean,
    val session: TianyouSession,
    val wallet: TianyouWallet = TianyouWallet(),
    val daily: TianyouDaily = TianyouDaily()
)

@Serializable
data class TianyouItem(
    val id: String,
    val name: String,
    val description: String = "",
    val kind: String = "",
    val price: Int = 0,
    val owned: Boolean = false,
    @SerialName("acquired_at") val acquiredAt: Long = 0
)

@Serializable
data class TianyouItemsResponse(
    val ok: Boolean,
    val items: List<TianyouItem> = emptyList(),
    val wallet: TianyouWallet = TianyouWallet(),
    val inventory: List<TianyouItem> = emptyList()
)

@Serializable
data class TianyouExchangeRequest(
    @SerialName("item_id") val itemId: String,
    @SerialName("request_id") val requestId: String
)

@Serializable
data class TianyouExchangeResponse(
    val ok: Boolean,
    val item: TianyouItem,
    val duplicate: Boolean = false,
    val wallet: TianyouWallet = TianyouWallet(),
    val inventory: List<TianyouItem> = emptyList()
)

@Serializable
data class TianyouLedgerEntry(
    val id: Int,
    val ts: Long,
    val kind: String = "",
    val amount: Int = 0,
    @SerialName("balance_after") val balanceAfter: Int = 0,
    @SerialName("ref_type") val refType: String = "",
    @SerialName("ref_id") val refId: String = "",
    val note: String = ""
)

@Serializable
data class TianyouLedgerResponse(
    val ok: Boolean,
    val entries: List<TianyouLedgerEntry> = emptyList(),
    val total: Int = 0,
    val limit: Int = 20,
    val offset: Int = 0,
    @SerialName("has_more") val hasMore: Boolean = false
)
