package com.example.zshu

import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.core.view.WindowCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.example.zshu.deeplink.DeepLinkBus
import com.example.zshu.ui.AuthViewModel
import com.example.zshu.ui.LoginScreen
import com.example.zshu.ui.MainScreen
import com.example.zshu.ui.theme.ThemeStore
import com.example.zshu.ui.theme.ZshuTheme

class MainActivity : ComponentActivity() {
    private val authViewModel: AuthViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        DeepLinkBus.handle(intent?.data)
        setContent {
            val dark = when (ThemeStore.mode) {
                ThemeStore.LIGHT -> false
                ThemeStore.DARK -> true
                else -> isSystemInDarkTheme()
            }
            SideEffect {
                WindowCompat.getInsetsController(window, window.decorView).apply {
                    isAppearanceLightStatusBars = !dark
                    isAppearanceLightNavigationBars = !dark
                }
            }
            ZshuTheme {
                AppRoot()
            }
        }
    }

    @Composable
    private fun AppRoot() {
        val state by authViewModel.state.collectAsStateWithLifecycle()

        when {
            state.restoring -> Box(
                modifier = Modifier.fillMaxSize(),
                contentAlignment = Alignment.Center
            ) {
                CircularProgressIndicator()
            }
            state.user == null -> LoginScreen(
                busy = state.busy,
                error = state.error,
                onLogin = { username, password ->
                    authViewModel.login(username, password, deviceId())
                },
                registerBusy = state.registerBusy,
                registerError = state.registerError,
                onRegister = { username, password ->
                    authViewModel.register(username, password, deviceId())
                }
            )
            else -> MainScreen(
                user = state.user!!,
                deviceId = deviceId(),
                offline = state.offline,
                error = state.error,
                onRetry = { authViewModel.retryOnline() },
                onLogout = { authViewModel.logout() },
                onAccountDeleted = { authViewModel.accountDeleted() }
            )
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        DeepLinkBus.handle(intent.data)
    }

    private fun deviceId(): String =
        Settings.Secure.getString(contentResolver, Settings.Secure.ANDROID_ID) ?: ""
}
