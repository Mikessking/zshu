package com.example.zshu.push

import android.content.Context
import android.provider.Settings
import com.example.zshu.data.ZshuRepository
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

object PushHelper {
    /** 没有 google-services.json 时返回提示，不影响登录与起卦。 */
    fun register(context: Context, onResult: (String) -> Unit) {
        if (FirebaseApp.getApps(context).isEmpty()) {
            onResult("未配置 Firebase（缺少 google-services.json）")
            return
        }
        FirebaseMessaging.getInstance().token
            .addOnSuccessListener { token ->
                val deviceId = Settings.Secure.getString(
                    context.contentResolver,
                    Settings.Secure.ANDROID_ID
                ) ?: ""
                CoroutineScope(Dispatchers.IO).launch {
                    val message = runCatching {
                        ZshuRepository(context).registerPush(token, deviceId)
                        "推送已开启"
                    }.getOrElse { it.message ?: "推送注册失败" }
                    withContext(Dispatchers.Main) { onResult(message) }
                }
            }
            .addOnFailureListener { onResult("获取推送令牌失败") }
    }
}
