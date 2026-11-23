package com.example.zshu.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.zshu.data.ApiException
import com.example.zshu.data.ProfileCache
import com.example.zshu.data.SessionEvents
import com.example.zshu.data.SessionExpiredException
import com.example.zshu.data.User
import com.example.zshu.data.ZshuRepository
import com.example.zshu.push.PushHelper
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class AuthState(
    val restoring: Boolean = true,
    val user: User? = null,
    val busy: Boolean = false,
    val offline: Boolean = false,
    val error: UiError? = null,
    val registerBusy: Boolean = false,
    val registerError: UiError? = null
)

class AuthViewModel(application: Application) : AndroidViewModel(application) {
    private val repo = ZshuRepository(application)
    private val _state = MutableStateFlow(AuthState())
    val state: StateFlow<AuthState> = _state.asStateFlow()

    init {
        viewModelScope.launch {
            SessionEvents.expired.collect {
                val userId = _state.value.user?.id
                ProfileCache.clear(getApplication<Application>())
                if (userId != null) {
                    // 会话已失效且没有可用 Token，只清本地缓存，不再调用需要认证的推送注销。
                    runCatching { repo.clearCache(userId) }
                }
                _state.value = AuthState(
                    restoring = false,
                    error = UiError("登录已过期", "请重新登录")
                )
            }
        }
        viewModelScope.launch {
            _state.value = restoreState()
            syncPushIfOnline(_state.value)
        }
    }

    fun login(username: String, password: String, deviceId: String) {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            try {
                val user = repo.login(username, password, deviceId)
                ProfileCache.save(getApplication<Application>(), user)
                _state.value = AuthState(restoring = false, user = user)
                syncPushIfOnline(_state.value)
            } catch (error: Exception) {
                _state.update {
                    it.copy(busy = false, error = UiError.login(error))
                }
            }
        }
    }

    fun register(username: String, password: String, deviceId: String) {
        if (_state.value.registerBusy) return
        _state.update { it.copy(registerBusy = true, registerError = null) }
        viewModelScope.launch {
            try {
                val user = repo.register(username, password, deviceId)
                ProfileCache.save(getApplication<Application>(), user)
                _state.value = AuthState(restoring = false, user = user)
                syncPushIfOnline(_state.value)
            } catch (error: Exception) {
                _state.update {
                    it.copy(registerBusy = false, registerError = UiError.register(error))
                }
            }
        }
    }

    fun logout() {
        if (_state.value.busy) return
        val userId = _state.value.user?.id
        _state.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            // 先解绑推送（此时 Token 仍有效），再请求服务端退出。
            runCatching {
                PushHelper.unregisterStoredToken(getApplication<Application>())
            }
            val success = try {
                repo.logout()
            } catch (error: Exception) {
                // 网络不可用：保持登录状态，只提示错误。
                _state.update { it.copy(busy = false, error = logoutError(error)) }
                return@launch
            }
            if (!success) {
                _state.update {
                    it.copy(
                        busy = false,
                        error = UiError("退出失败", "服务端未确认退出，请稍后重试", retryable = true)
                    )
                }
                return@launch
            }
            if (userId != null) {
                runCatching { repo.clearCache(userId) }
            }
            ProfileCache.clear(getApplication<Application>())
            _state.value = AuthState(restoring = false)
        }
    }

    /** 账号注销成功后调用：本地 Token 与缓存已由仓库清理，这里只切回登录页。 */
    fun accountDeleted() {
        viewModelScope.launch {
            runCatching {
                PushHelper.unregisterStoredToken(getApplication<Application>())
            }
            _state.value = AuthState(
                restoring = false,
                error = UiError("账号已注销", "账号与记录已删除")
            )
        }
    }

    /** 离线模式下点“重试”：重新校验会话并尝试同步推送令牌。 */
    fun retryOnline() {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true) }
        viewModelScope.launch {
            val next = restoreState()
            _state.value = next
            syncPushIfOnline(next)
        }
    }

    private suspend fun restoreState(): AuthState {
        val application = getApplication<Application>()
        val cached = ProfileCache.load(application)
        return try {
            val user = repo.restore()
            if (user == null) {
                ProfileCache.clear(application)
                AuthState(restoring = false)
            } else {
                ProfileCache.save(application, user)
                AuthState(restoring = false, user = user)
            }
        } catch (error: SessionExpiredException) {
            ProfileCache.clear(application)
            cached?.id?.let { userId -> runCatching { repo.clearCache(userId) } }
            AuthState(restoring = false, error = UiError.from(error))
        } catch (error: ApiException) {
            if ((error.status == 0 || error.code == "network_error") && cached != null) {
                AuthState(restoring = false, user = cached, offline = true)
            } else {
                ProfileCache.clear(application)
                AuthState(restoring = false, error = UiError.from(error))
            }
        } catch (error: Exception) {
            ProfileCache.clear(application)
            AuthState(restoring = false, error = UiError.from(error))
        }
    }

    private suspend fun syncPushIfOnline(state: AuthState) {
        if (state.user != null && !state.offline) {
            runCatching {
                PushHelper.syncStoredToken(getApplication<Application>())
            }
        }
    }

    private fun logoutError(error: Throwable): UiError {
        if (error is ApiException && (error.status == 0 || error.code == "network_error")) {
            return UiError(
                "网络不可用",
                "网络不可用，未能退出登录，请联网后重试",
                retryable = true
            )
        }
        return UiError("退出失败", error.message ?: "未能退出登录，请稍后重试", retryable = true)
    }
}
