package com.example.zshu.ui.theme

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/** 主题偏好本地保存；服务端偏好只作为跨设备同步副本。 */
object ThemeStore {
    const val SYSTEM = "system"
    const val LIGHT = "light"
    const val DARK = "dark"

    private const val FILE = "zshu_theme"
    private const val KEY = "mode"
    private val allowed = setOf(SYSTEM, LIGHT, DARK)

    var mode by mutableStateOf(SYSTEM)
        private set

    fun init(context: Context) {
        val saved = context.applicationContext
            .getSharedPreferences(FILE, Context.MODE_PRIVATE)
            .getString(KEY, SYSTEM)
        mode = saved?.takeIf { it in allowed } ?: SYSTEM
    }

    fun set(context: Context, value: String) {
        val safe = value.takeIf { it in allowed } ?: SYSTEM
        mode = safe
        context.applicationContext
            .getSharedPreferences(FILE, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY, safe)
            .apply()
    }
}
