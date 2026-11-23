package com.example.zshu.push

import android.content.Context
import com.example.zshu.data.TokenStore
import com.example.zshu.data.ZshuRepository
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

object PushHelper {
    fun isConfigured(context: Context): Boolean =
        FirebaseApp.getApps(context).isNotEmpty()

    /**
     * 用户主动开启推送：先取 FCM 令牌并保存。
     * 未登录时只保存，登录成功后由 syncStoredToken 自动上传。
     */
    fun register(context: Context, onResult: (String) -> Unit) {
        if (!isConfigured(context)) {
            onResult("未配置 Firebase（缺少 google-services.json）")
            return
        }
        FirebaseMessaging.getInstance().token
            .addOnSuccessListener { token ->
                PushTokenStore.saveToken(context, token)
                if (!TokenStore.hasToken()) {
                    onResult("推送令牌已保存，登录后会自动开启")
                    return@addOnSuccessListener
                }
                CoroutineScope(Dispatchers.IO).launch {
                    val message = runCatching {
                        ZshuRepository(context).registerPush(
                            token,
                            PushTokenStore.deviceId(context)
                        )
                        "推送已开启"
                    }.getOrElse { it.message ?: "推送注册失败" }
                    withContext(Dispatchers.Main) { onResult(message) }
                }
            }
            .addOnFailureListener { onResult("获取推送令牌失败") }
    }

    /** 登录成功或恢复登录后调用；只有本地已有令牌时才上传。 */
    suspend fun syncStoredToken(context: Context): Boolean {
        val token = PushTokenStore.token(context) ?: return false
        if (!TokenStore.hasToken()) return false
        return runCatching {
            ZshuRepository(context).registerPush(token, PushTokenStore.deviceId(context))
            true
        }.getOrDefault(false)
    }

    /** 退出登录前调用，先解绑服务端设备，再清 Token。 */
    suspend fun unregisterStoredToken(context: Context) {
        val token = PushTokenStore.token(context) ?: return
        if (!TokenStore.hasToken()) return
        runCatching { ZshuRepository(context).unregisterPush(token) }
    }

    /** FCM 令牌轮换：先保存；已登录则先注销旧令牌，再注册新令牌。 */
    fun onNewToken(context: Context, token: String) {
        val previous = PushTokenStore.token(context)
        PushTokenStore.saveToken(context, token)
        if (previous == token) return
        if (!TokenStore.hasToken()) return
        CoroutineScope(Dispatchers.IO).launch {
            // 先解绑旧令牌，避免服务端永久残留无法投递的旧令牌。
            if (!previous.isNullOrBlank()) {
                runCatching { ZshuRepository(context).unregisterPush(previous) }
            }
            runCatching {
                ZshuRepository(context).registerPush(token, PushTokenStore.deviceId(context))
            }
        }
    }
}
