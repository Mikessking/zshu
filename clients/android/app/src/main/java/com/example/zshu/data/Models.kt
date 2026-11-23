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
