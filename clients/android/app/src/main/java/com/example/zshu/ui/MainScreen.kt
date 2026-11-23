package com.example.zshu.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.activity.compose.BackHandler
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.List
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.example.zshu.data.User
import com.example.zshu.deeplink.AppRoute
import com.example.zshu.deeplink.DeepLinkBus
import com.example.zshu.ui.tianyou.TianyouScreen

@Composable
fun MainScreen(
    user: User,
    deviceId: String,
    offline: Boolean,
    error: UiError?,
    onRetry: () -> Unit,
    onLogout: () -> Unit,
    onAccountDeleted: () -> Unit
) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    var detailId by rememberSaveable { mutableIntStateOf(0) }
    var profilePage by rememberSaveable { mutableStateOf("") }
    val route by DeepLinkBus.route.collectAsStateWithLifecycle()

    LaunchedEffect(route) {
        route?.let {
            tab = when (it) {
                AppRoute.CAST -> 0
                AppRoute.HISTORY -> 1
                AppRoute.PROFILE -> 2
            }
            detailId = 0
            profilePage = ""
            DeepLinkBus.consume()
        }
    }

    BackHandler(enabled = detailId > 0 || profilePage.isNotEmpty()) {
        detailId = 0
        profilePage = ""
    }

    Scaffold(
        topBar = {
            Column {
                if (offline) {
                    Surface(
                        color = MaterialTheme.colorScheme.surfaceVariant,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .statusBarsPadding()
                                .padding(horizontal = 16.dp, vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                text = "离线模式：显示本机缓存",
                                modifier = Modifier.weight(1f),
                                fontSize = 13.sp
                            )
                            TextButton(onClick = onRetry) {
                                Text("重试")
                            }
                        }
                    }
                }
                // 已登录状态下的错误（如退出登录失败）复用现有错误提示组件。
                ErrorNotice(error, onRetry = onLogout)
            }
        },
        bottomBar = {
            NavigationBar {
                NavigationBarItem(
                    selected = tab == 0,
                    onClick = { tab = 0; detailId = 0; profilePage = "" },
                    icon = { Icon(Icons.Filled.Star, contentDescription = null) },
                    label = { Text("问卦") }
                )
                NavigationBarItem(
                    selected = tab == 1,
                    onClick = { tab = 1; detailId = 0; profilePage = "" },
                    icon = { Icon(Icons.Filled.List, contentDescription = null) },
                    label = { Text("记录") }
                )
                NavigationBarItem(
                    selected = tab == 2,
                    onClick = { tab = 2; detailId = 0; profilePage = "" },
                    icon = { Icon(Icons.Filled.Person, contentDescription = null) },
                    label = { Text("我的") }
                )
                NavigationBarItem(
                    selected = tab == 3,
                    onClick = { tab = 3; detailId = 0; profilePage = "" },
                    icon = { Icon(Icons.Filled.PlayArrow, contentDescription = null) },
                    label = { Text("天游") }
                )
            }
        }
    ) { padding ->
        Box(Modifier.padding(padding)) {
            when (tab) {
                0 -> CastScreen(userId = user.id)
                1 -> if (detailId > 0) {
                    RecordDetailScreen(
                        userId = user.id,
                        recordId = detailId,
                        onBack = { detailId = 0 },
                        onDeleted = { detailId = 0 }
                    )
                } else {
                    HistoryScreen(userId = user.id, onOpen = { detailId = it })
                }
                2 -> when (profilePage) {
                    PROFILE_PASSWORD -> PasswordChangeScreen(
                        deviceId = deviceId,
                        onBack = { profilePage = "" }
                    )
                    PROFILE_SESSIONS -> SessionsScreen(onBack = { profilePage = "" })
                    PROFILE_PREFERENCES -> PreferencesScreen(onBack = { profilePage = "" })
                    PROFILE_ABOUT -> AboutScreen(onBack = { profilePage = "" })
                    PROFILE_DELETE -> DeleteAccountScreen(
                        user = user,
                        onBack = { profilePage = "" },
                        onDeleted = onAccountDeleted
                    )
                    else -> ProfileScreen(
                        user = user,
                        onOpen = { profilePage = it },
                        onLogout = onLogout
                    )
                }
                else -> TianyouScreen()
            }
        }
    }
}
