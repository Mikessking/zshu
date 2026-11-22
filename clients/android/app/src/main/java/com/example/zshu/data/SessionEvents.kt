package com.example.zshu.data

import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow

class SessionExpiredException : Exception("登录已过期，请重新登录")

/**
 * 全局会话事件：刷新令牌失败时通知界面回到登录页。
 * 只在令牌确实失效时发出；临时断网不会触发。
 */
object SessionEvents {
    private val _expired = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
    val expired: SharedFlow<Unit> = _expired.asSharedFlow()

    fun notifyExpired() {
        _expired.tryEmit(Unit)
    }
}
