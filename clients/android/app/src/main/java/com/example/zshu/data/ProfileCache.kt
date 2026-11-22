package com.example.zshu.data

import android.content.Context

/** 缓存最近一次登录用户，断网启动时仍能进入个人中心和历史缓存。 */
object ProfileCache {
    private const val FILE = "zshu_profile"
    private const val KEY_ID = "id"
    private const val KEY_NAME = "username"
    private const val KEY_ROLE = "role"

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    fun save(context: Context, user: User) {
        if (user.id <= 0 || user.username.isBlank()) return
        prefs(context).edit()
            .putInt(KEY_ID, user.id)
            .putString(KEY_NAME, user.username)
            .putString(KEY_ROLE, user.role ?: "user")
            .apply()
    }

    fun load(context: Context): User? {
        val store = prefs(context)
        val id = store.getInt(KEY_ID, 0)
        val username = store.getString(KEY_NAME, null)?.takeIf { it.isNotBlank() }
        if (id <= 0 || username == null) return null
        return User(
            id = id,
            username = username,
            role = store.getString(KEY_ROLE, "user") ?: "user"
        )
    }

    fun clear(context: Context) {
        prefs(context).edit().clear().apply()
    }
}
