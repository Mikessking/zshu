package com.example.zshu.data

import android.content.Context
import android.content.SharedPreferences

/** 本机个人偏好；服务端 /me/preferences 是跨设备副本。 */
object LocalPrefs {
    private const val FILE = "zshu_prefs"
    private const val KEY_DEFAULT_MODE = "default_mode"
    private val allowedModes = setOf("random", "coin", "number")

    private lateinit var prefs: SharedPreferences

    fun init(context: Context) {
        prefs = context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)
    }

    var defaultMode: String
        get() = prefs.getString(KEY_DEFAULT_MODE, "random")
            ?.takeIf { it in allowedModes } ?: "random"
        set(value) {
            val safe = value.takeIf { it in allowedModes } ?: "random"
            prefs.edit().putString(KEY_DEFAULT_MODE, safe).apply()
        }
}
