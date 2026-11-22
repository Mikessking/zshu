package com.example.zshu.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.List
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.example.zshu.data.User
import com.example.zshu.deeplink.AppRoute
import com.example.zshu.deeplink.DeepLinkBus

@Composable
fun MainScreen(user: User, onLogout: () -> Unit) {
    var tab by rememberSaveable { mutableIntStateOf(0) }
    val route by DeepLinkBus.route.collectAsStateWithLifecycle()

    LaunchedEffect(route) {
        route?.let {
            tab = when (it) {
                AppRoute.CAST -> 0
                AppRoute.HISTORY -> 1
                AppRoute.PROFILE -> 2
            }
            DeepLinkBus.consume()
        }
    }

    Scaffold(
        bottomBar = {
            NavigationBar {
                NavigationBarItem(
                    selected = tab == 0,
                    onClick = { tab = 0 },
                    icon = { Icon(Icons.Filled.Star, contentDescription = null) },
                    label = { Text("问卦") }
                )
                NavigationBarItem(
                    selected = tab == 1,
                    onClick = { tab = 1 },
                    icon = { Icon(Icons.Filled.List, contentDescription = null) },
                    label = { Text("记录") }
                )
                NavigationBarItem(
                    selected = tab == 2,
                    onClick = { tab = 2 },
                    icon = { Icon(Icons.Filled.Person, contentDescription = null) },
                    label = { Text("我的") }
                )
            }
        }
    ) { padding ->
        Box(Modifier.padding(padding)) {
            when (tab) {
                0 -> CastScreen()
                1 -> HistoryScreen(userId = user.id)
                else -> ProfileScreen(user = user, onLogout = onLogout)
            }
        }
    }
}
