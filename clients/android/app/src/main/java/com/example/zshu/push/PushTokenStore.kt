package com.example.zshu.push

import android.content.Context
import android.provider.Settings

/** 保存 FCM 令牌与设备标识；未登录时先落本地，登录后再上传。 */
object PushTokenStore {
    private const val FILE = "zshu_push"
    private const val KEY_TOKEN = "fcm_token"
    private const val KEY_DEVICE = "device_id"

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    fun token(context: Context): String? =
        prefs(context).getString(KEY_TOKEN, null)?.takeIf { it.isNotBlank() }

    fun saveToken(context: Context, token: String) {
        if (token.isBlank()) return
        prefs(context).edit().putString(KEY_TOKEN, token).apply()
    }

    fun deviceId(context: Context): String {
        val store = prefs(context)
        val saved = store.getString(KEY_DEVICE, null)
        if (!saved.isNullOrBlank()) return saved
        val value = Settings.Secure.getString(
            context.contentResolver,
            Settings.Secure.ANDROID_ID
        ) ?: ""
        store.edit().putString(KEY_DEVICE, value).apply()
        return value
    }
}
