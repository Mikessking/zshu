package com.example.zshu.data

import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.HTTP
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

interface ZshuApi {
    @POST("api/v1/auth/login")
    suspend fun login(@Body body: LoginRequest): LoginResponse

    @POST("api/v1/auth/register")
    suspend fun register(@Body body: RegisterRequest): RegisterResponse

    @POST("api/v1/auth/refresh")
    suspend fun refresh(@Body body: RefreshRequest): LoginResponse

    @POST("api/v1/auth/logout")
    suspend fun logout(@Body body: LogoutRequest): SimpleResponse

    @GET("api/auth/me")
    suspend fun me(): MeResponse

    @POST("api/v1/modules/tianshu/cast")
    suspend fun cast(@Body body: CastRequest): CastResponse

    @GET("api/v1/modules/tianshu/casts/sync")
    suspend fun sync(
        @Query("since") since: Long,
        @Query("limit") limit: Int
    ): SyncResponse

    @GET("api/v1/modules/tianshu/casts/{id}")
    suspend fun record(@Path("id") id: Int): RecordResponse

    @GET("api/v1/modules/tianshu/ai/divination/quota")
    suspend fun aiQuota(): AiQuotaResponse

    @POST("api/v1/modules/tianshu/ai/divination")
    suspend fun divination(@Body body: AiDivinationRequest): AiDivinationResponse

    @DELETE("api/v1/modules/tianshu/casts/{id}")
    suspend fun deleteRecord(@Path("id") id: Int): DeleteRecordResponse

    @POST("api/v1/me/push/register")
    suspend fun registerPush(@Body body: PushRegisterRequest): PushRegisterResponse

    @HTTP(method = "DELETE", path = "api/v1/me/push/register", hasBody = true)
    suspend fun unregisterPush(@Body body: PushUnregisterRequest): SimpleResponse

    @POST("api/v1/auth/password")
    suspend fun changePassword(@Body body: PasswordChangeRequest): PasswordChangeResponse

    @POST("api/v1/me/delete")
    suspend fun deleteAccount(@Body body: DeleteAccountRequest): MessageResponse

    @GET("api/v1/me/sessions")
    suspend fun sessions(): SessionsResponse

    @POST("api/v1/me/sessions/revoke")
    suspend fun revokeSession(@Body body: RevokeSessionRequest): RevokeSessionResponse

    @GET("api/v1/me/preferences")
    suspend fun preferences(): PreferencesResponse

    @POST("api/v1/me/preferences")
    suspend fun savePreferences(@Body body: PreferencesInfo): PreferencesResponse

    @POST("api/v1/auth/recovery")
    suspend fun recovery(@Body body: RecoveryRequest): MessageResponse

    @GET("api/v1/app/config")
    suspend fun appConfig(): AppConfigResponse

    @GET("api/v1/modules/tianyou/lobby")
    suspend fun tianyouLobby(): TianyouLobbyResponse

    @POST("api/v1/modules/tianyou/games/{gameId}/start")
    suspend fun tianyouStart(
        @Path("gameId") gameId: String,
        @Body body: TianyouStartRequest
    ): TianyouStartResponse

    @POST("api/v1/modules/tianyou/games/{gameId}/action")
    suspend fun tianyouAction(
        @Path("gameId") gameId: String,
        @Body body: TianyouActionRequest
    ): TianyouActionResponse

    @GET("api/v1/modules/tianyou/sessions/{id}")
    suspend fun tianyouSession(@Path("id") id: Int): TianyouSessionResponse

    @GET("api/v1/modules/tianyou/items")
    suspend fun tianyouItems(): TianyouItemsResponse

    @POST("api/v1/modules/tianyou/exchange")
    suspend fun tianyouExchange(@Body body: TianyouExchangeRequest): TianyouExchangeResponse

    @GET("api/v1/modules/tianyou/ledger")
    suspend fun tianyouLedger(
        @Query("limit") limit: Int,
        @Query("offset") offset: Int
    ): TianyouLedgerResponse
}
