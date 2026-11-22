package com.example.zshu

import android.Manifest
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.example.zshu.deeplink.DeepLinkBus
import com.example.zshu.ui.AuthViewModel
import com.example.zshu.ui.LoginScreen
import com.example.zshu.ui.MainScreen
import com.example.zshu.ui.theme.ZshuTheme

class MainActivity : ComponentActivity() {
    private val authViewModel: AuthViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        DeepLinkBus.handle(intent?.data)
        setContent {
            ZshuTheme {
                AppRoot()
            }
        }
    }

    @Composable
    private fun AppRoot() {
        val state by authViewModel.state.collectAsStateWithLifecycle()
        val notificationPermission = androidx.activity.compose.rememberLauncherForActivityResult(
            ActivityResultContracts.RequestPermission()
        ) {}

        LaunchedEffect(Unit) {
            if (Build.VERSION.SDK_INT >= 33) {
                notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }

        when {
            state.restoring -> Box(
                modifier = Modifier.fillMaxSize(),
                contentAlignment = Alignment.Center
            ) {
                CircularProgressIndicator()
            }
            state.user == null -> LoginScreen(
                busy = state.busy,
                error = state.error
            ) { username, password ->
                authViewModel.login(username, password, deviceId())
            }
            else -> MainScreen(
                user = state.user!!,
                onLogout = { authViewModel.logout() }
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
