package com.example.zshu.ui

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import com.example.zshu.data.User
import com.example.zshu.push.PushHelper

@Composable
fun ProfileScreen(
    user: User,
    onOpen: (String) -> Unit,
    onLogout: () -> Unit
) {
    val context = LocalContext.current
    var pushMessage by remember { mutableStateOf("") }
    var permissionDenied by remember { mutableStateOf(false) }

    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        permissionDenied = !granted
        if (granted) {
            PushHelper.register(context) { message -> pushMessage = message }
        } else {
            pushMessage = "通知权限被拒绝，可在系统设置中开启"
        }
    }

    fun requestPush() {
        if (!PushHelper.isConfigured(context)) {
            PushHelper.register(context) { message -> pushMessage = message }
            return
        }
        val needsPermission = Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS
            ) != PackageManager.PERMISSION_GRANTED
        if (needsPermission) {
            permissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else {
            permissionDenied = false
            PushHelper.register(context) { message -> pushMessage = message }
        }
    }

    Column(
        Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(24.dp)
    ) {
        Text(user.username, style = MaterialTheme.typography.headlineSmall)
        Spacer(Modifier.height(8.dp))
        Text(
            text = "数据保存在部署服务器；断网时读取本机离线缓存。",
            fontSize = 13.sp,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Spacer(Modifier.height(20.dp))
        Button(onClick = { requestPush() }) {
            Text("开启推送")
        }
        if (pushMessage.isNotBlank()) {
            Spacer(Modifier.height(8.dp))
            Text(pushMessage, fontSize = 13.sp)
        }
        if (permissionDenied) {
            TextButton(onClick = { openNotificationSettings(context) }) {
                Text("去系统设置")
            }
        }

        Spacer(Modifier.height(20.dp))
        HorizontalDivider()
        MenuRow("修改密码", "定期更换密码更安全") { onOpen(PROFILE_PASSWORD) }
        MenuRow("登录设备", "查看并下线其他设备") { onOpen(PROFILE_SESSIONS) }
        MenuRow("偏好设置", "主题与默认起卦方式") { onOpen(PROFILE_PREFERENCES) }
        MenuRow("关于", "版本、隐私政策与支持") { onOpen(PROFILE_ABOUT) }
        MenuRow("注销账号", "永久删除账号与记录", danger = true) { onOpen(PROFILE_DELETE) }
        HorizontalDivider()

        Spacer(Modifier.height(24.dp))
        OutlinedButton(
            onClick = onLogout,
            modifier = Modifier.fillMaxWidth()
        ) {
            Text("退出登录")
        }
    }
}

@Composable
private fun MenuRow(
    title: String,
    subtitle: String,
    danger: Boolean = false,
    onClick: () -> Unit
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick)
            .padding(vertical = 14.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(Modifier.weight(1f)) {
            Text(
                title,
                fontSize = 16.sp,
                color = if (danger) {
                    MaterialTheme.colorScheme.error
                } else {
                    MaterialTheme.colorScheme.onSurface
                }
            )
            Text(
                subtitle,
                fontSize = 12.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
        Text("›", fontSize = 20.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

const val PROFILE_PASSWORD = "password"
const val PROFILE_SESSIONS = "sessions"
const val PROFILE_PREFERENCES = "preferences"
const val PROFILE_ABOUT = "about"
const val PROFILE_DELETE = "delete"

private fun openNotificationSettings(context: Context) {
    val intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).apply {
        putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    }
    runCatching { context.startActivity(intent) }
}
