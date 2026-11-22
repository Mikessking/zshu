package com.example.zshu.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.zshu.data.SessionEvents
import com.example.zshu.data.SessionExpiredException
import com.example.zshu.data.User
import com.example.zshu.data.ZshuRepository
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
    val error: String? = null
)

class AuthViewModel(application: Application) : AndroidViewModel(application) {
    private val repo = ZshuRepository(application)
    private val _state = MutableStateFlow(AuthState())
    val state: StateFlow<AuthState> = _state.asStateFlow()

    init {
        viewModelScope.launch {
            SessionEvents.expired.collect {
                _state.value = AuthState(
                    restoring = false,
                    error = "登录已过期，请重新登录"
                )
            }
        }
        viewModelScope.launch {
            _state.value = try {
                AuthState(restoring = false, user = repo.restore())
            } catch (error: SessionExpiredException) {
                AuthState(restoring = false, error = error.message)
            } catch (error: Exception) {
                AuthState(restoring = false, error = error.message)
            }
        }
    }

    fun login(username: String, password: String, deviceId: String) {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            try {
                val user = repo.login(username, password, deviceId)
                _state.value = AuthState(restoring = false, user = user)
            } catch (error: Exception) {
                _state.update {
                    it.copy(busy = false, error = error.message ?: "登录失败")
                }
            }
        }
    }

    fun logout() {
        viewModelScope.launch {
            repo.logout()
            _state.value = AuthState(restoring = false)
        }
    }
}
