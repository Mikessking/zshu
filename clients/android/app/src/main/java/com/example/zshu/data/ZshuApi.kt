package com.example.zshu.data

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.HTTP
import retrofit2.http.POST
import retrofit2.http.Query

interface ZshuApi {
    @POST("api/v1/auth/login")
    suspend fun login(@Body body: LoginRequest): LoginResponse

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

    @POST("api/v1/me/push/register")
    suspend fun registerPush(@Body body: PushRegisterRequest): PushRegisterResponse

    @HTTP(method = "DELETE", path = "api/v1/me/push/register", hasBody = true)
    suspend fun unregisterPush(@Body body: PushUnregisterRequest): SimpleResponse
}
