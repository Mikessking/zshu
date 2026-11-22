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
