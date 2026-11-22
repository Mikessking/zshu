package com.example.zshu.deeplink

import android.net.Uri
import com.example.zshu.config.AppConfig
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

enum class AppRoute {
    CAST,
    HISTORY,
    PROFILE
}

/** 统一处理 zshu:// 自定义 scheme 与 https App Links。 */
object DeepLinkBus {
    private val _route = MutableStateFlow<AppRoute?>(null)
    val route: StateFlow<AppRoute?> = _route.asStateFlow()

    fun handle(uri: Uri?) {
        if (uri == null) return
        val route = when {
            uri.scheme?.lowercase() == AppConfig.deepLinkScheme -> when (uri.host?.lowercase()) {
                "history" -> AppRoute.HISTORY
                "me", "login" -> AppRoute.PROFILE
                else -> AppRoute.CAST
            }
            uri.scheme?.lowercase() == "https" &&
                uri.host?.lowercase() == AppConfig.linkHost -> when {
                uri.path?.startsWith("/m/tianshu/history") == true -> AppRoute.HISTORY
                uri.path?.startsWith("/m/tianshu") == true -> AppRoute.CAST
                uri.path?.startsWith("/me") == true -> AppRoute.PROFILE
                else -> null
            }
            else -> null
        }
        if (route != null) _route.value = route
    }

    fun consume() {
        _route.value = null
    }
}
