package com.example.zshu.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.zshu.config.AppConfig
import com.example.zshu.data.AppInfo
import com.example.zshu.data.LocalPrefs
import com.example.zshu.data.PreferencesInfo
import com.example.zshu.data.SessionInfo
import com.example.zshu.data.User
import com.example.zshu.data.ZshuRepository
import com.example.zshu.ui.theme.ThemeStore
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun PasswordChangeScreen(deviceId: String, onBack: () -> Unit) {
    val repo = remember { ZshuRepository() }
    val scope = rememberCoroutineScope()
    var oldPassword by remember { mutableStateOf("") }
    var newPassword by remember { mutableStateOf("") }
    var confirmPassword by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<UiError?>(null) }
    var message by remember { mutableStateOf<String?>(null) }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader("修改密码", onBack)
        Column(
            Modifier
                .fillMaxWidth()
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp)
        ) {
            Text(
                text = "修改成功后其他设备会退出登录，当前设备保持登录。",
                fontSize = 13.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Spacer(Modifier.height(12.dp))
            OutlinedTextField(
                value = oldPassword,
                onValueChange = { oldPassword = it },
                label = { Text("原密码") },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = newPassword,
                onValueChange = { newPassword = it },
                label = { Text("新密码（8–32 位，含大小写与数字）") },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = confirmPassword,
                onValueChange = { confirmPassword = it },
                label = { Text("确认新密码") },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth()
            )
            if (error != null) {
                Spacer(Modifier.height(10.dp))
                ErrorNotice(error)
            }
            message?.let {
                Spacer(Modifier.height(10.dp))
                Text(it, color = MaterialTheme.colorScheme.primary, fontSize = 14.sp)
            }
            Spacer(Modifier.height(16.dp))
            Button(
                onClick = {
                    val problem = PasswordRules.problem(newPassword)
                    when {
                        oldPassword.isBlank() -> error = UiError("输入有误", "请输入原密码")
                        problem != null -> error = UiError("密码不符合要求", problem)
                        newPassword != confirmPassword ->
                            error = UiError("输入有误", "两次输入的新密码不一致")
                        else -> {
                            busy = true
                            error = null
                            message = null
                            scope.launch {
                                try {
                                    message = repo.changePassword(oldPassword, newPassword, deviceId)
                                    oldPassword = ""; newPassword = ""; confirmPassword = ""
                                } catch (e: Exception) {
                                    error = UiError.from(e)
                                } finally {
                                    busy = false
                                }
                            }
                        }
                    }
                },
                enabled = !busy,
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(if (busy) "提交中…" else "确认修改")
            }
        }
    }
}

@Composable
fun SessionsScreen(onBack: () -> Unit) {
    val repo = remember { ZshuRepository() }
    val scope = rememberCoroutineScope()
    var sessions by remember { mutableStateOf<List<SessionInfo>>(emptyList()) }
    var loading by remember { mutableStateOf(true) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<UiError?>(null) }
    var message by remember { mutableStateOf<String?>(null) }
    var reload by remember { mutableIntStateOf(0) }

    LaunchedEffect(reload) {
        loading = true
        error = null
        try {
            sessions = repo.sessions()
        } catch (e: Exception) {
            error = UiError.from(e)
        } finally {
            loading = false
        }
    }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader("登录设备", onBack) {
            TextButton(
                enabled = !busy && sessions.any { !it.current },
                onClick = {
                    busy = true
                    scope.launch {
                        try {
                            val count = repo.revokeOtherSessions()
                            message = "已退出 $count 台其他设备"
                            reload++
                        } catch (e: Exception) {
                            error = UiError.from(e)
                        } finally {
                            busy = false
                        }
                    }
                }
            ) { Text("退出其他设备") }
        }
        Column(
            Modifier
                .fillMaxWidth()
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp)
        ) {
            message?.let {
                Text(it, color = MaterialTheme.colorScheme.primary, fontSize = 13.sp)
                Spacer(Modifier.height(8.dp))
            }
            when {
                loading -> Box(
                    Modifier
                        .fillMaxWidth()
                        .padding(vertical = 40.dp),
                    contentAlignment = Alignment.Center
                ) { CircularProgressIndicator() }
                sessions.isEmpty() && error == null -> Text(
                    "暂无有效登录设备",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(vertical = 24.dp)
                )
                else -> sessions.forEach { session ->
                    SessionRow(
                        session = session,
                        busy = busy,
                        onRevoke = {
                            busy = true
                            scope.launch {
                                try {
                                    repo.revokeSession(session.id)
                                    message = "该设备已下线"
                                    reload++
                                } catch (e: Exception) {
                                    error = UiError.from(e)
                                } finally {
                                    busy = false
                                }
                            }
                        }
                    )
                    HorizontalDivider(color = MaterialTheme.colorScheme.outline.copy(alpha = 0.4f))
                }
            }
            if (error != null) {
                Spacer(Modifier.height(12.dp))
                ErrorNotice(error, onRetry = { reload++ })
            }
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun SessionRow(session: SessionInfo, busy: Boolean, onRevoke: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = when (session.client) {
                        "app" -> "App 客户端"
                        "web" -> "网页端"
                        else -> session.client ?: "未知客户端"
                    },
                    fontSize = 15.sp
                )
                if (session.current) {
                    Text(
                        "  当前设备",
                        fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.primary
                    )
                }
            }
            if (!session.deviceId.isNullOrBlank()) {
                Text(
                    session.deviceId,
                    fontSize = 12.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            formatSessionTime(session.createdAt)?.let {
                Text(it, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        if (!session.current) {
            TextButton(enabled = !busy, onClick = onRevoke) { Text("下线") }
        }
    }
}

@Composable
fun PreferencesScreen(onBack: () -> Unit) {
    val context = LocalContext.current
    val repo = remember { ZshuRepository() }
    val scope = rememberCoroutineScope()
    var loading by remember { mutableStateOf(true) }
    var theme by remember { mutableStateOf(ThemeStore.mode) }
    var defaultMode by remember { mutableStateOf(LocalPrefs.defaultMode) }
    var notifyOn by remember { mutableStateOf(true) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<UiError?>(null) }
    var message by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(Unit) {
        try {
            val prefs = repo.preferences()
            if (prefs.theme in setOf(ThemeStore.SYSTEM, ThemeStore.LIGHT, ThemeStore.DARK)) {
                theme = prefs.theme
                ThemeStore.set(context, prefs.theme)
            }
            if (prefs.defaultMode in setOf("random", "coin", "number")) {
                defaultMode = prefs.defaultMode
                LocalPrefs.defaultMode = prefs.defaultMode
            }
            notifyOn = prefs.notify != "off"
        } catch (e: Exception) {
            error = UiError.from(e)
        } finally {
            loading = false
        }
    }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader("偏好设置", onBack)
        if (loading) {
            Box(Modifier.fillMaxWidth().padding(40.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator()
            }
            return@Column
        }
        Column(
            Modifier
                .fillMaxWidth()
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp)
        ) {
            Text("主题", style = MaterialTheme.typography.titleSmall)
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(
                    ThemeStore.SYSTEM to "跟随系统",
                    ThemeStore.LIGHT to "浅色",
                    ThemeStore.DARK to "深色"
                ).forEach { (key, label) ->
                    FilterChip(
                        selected = theme == key,
                        onClick = {
                            theme = key
                            ThemeStore.set(context, key)
                        },
                        label = { Text(label) }
                    )
                }
            }
            Spacer(Modifier.height(20.dp))
            Text("默认起卦方式", style = MaterialTheme.typography.titleSmall)
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(
                    "random" to "随机",
                    "coin" to "铜钱",
                    "number" to "数字"
                ).forEach { (key, label) ->
                    FilterChip(
                        selected = defaultMode == key,
                        onClick = { defaultMode = key },
                        label = { Text(label) }
                    )
                }
            }
            Spacer(Modifier.height(20.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("通知偏好", style = MaterialTheme.typography.titleSmall)
                    Text(
                        "仅作为偏好记录，实际推送需要在“我的”页开启权限。",
                        fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                Switch(checked = notifyOn, onCheckedChange = { notifyOn = it })
            }
            if (error != null) {
                Spacer(Modifier.height(12.dp))
                ErrorNotice(error)
            }
            message?.let {
                Spacer(Modifier.height(12.dp))
                Text(it, color = MaterialTheme.colorScheme.primary, fontSize = 14.sp)
            }
            Spacer(Modifier.height(20.dp))
            Button(
                onClick = {
                    busy = true
                    error = null
                    message = null
                    scope.launch {
                        try {
                            repo.savePreferences(
                                PreferencesInfo(
                                    theme = theme,
                                    language = "zh-CN",
                                    notify = if (notifyOn) "on" else "off",
                                    defaultMode = defaultMode
                                )
                            )
                            ThemeStore.set(context, theme)
                            LocalPrefs.defaultMode = defaultMode
                            message = "偏好已保存"
                        } catch (e: Exception) {
                            error = UiError.from(e)
                        } finally {
                            busy = false
                        }
                    }
                },
                enabled = !busy,
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(if (busy) "保存中…" else "保存偏好")
            }
        }
    }
}

@Composable
fun AboutScreen(onBack: () -> Unit) {
    val repo = remember { ZshuRepository() }
    val uriHandler = LocalUriHandler.current
    var info by remember { mutableStateOf<AppInfo?>(null) }
    var error by remember { mutableStateOf<UiError?>(null) }
    var reload by remember { mutableIntStateOf(0) }

    LaunchedEffect(reload) {
        error = null
        try {
            info = repo.appConfig()
        } catch (e: Exception) {
            error = UiError.from(e)
        }
    }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader("关于", onBack)
        Column(
            Modifier
                .fillMaxWidth()
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp)
        ) {
            Text("天枢", style = MaterialTheme.typography.titleLarge)
            Spacer(Modifier.height(6.dp))
            Text("客户端版本 ${AppConfig.appVersion}", fontSize = 14.sp)
            info?.latestVersion?.let {
                Text("服务端最新版本 $it", fontSize = 13.sp)
            }
            info?.apiVersion?.let {
                Text("接口版本 $it", fontSize = 13.sp)
            }
            Spacer(Modifier.height(6.dp))
            Text(
                AppConfig.baseUrl,
                fontSize = 12.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Spacer(Modifier.height(16.dp))
            HorizontalDivider()
            AboutLink("隐私政策", info?.privacyUrl) { uriHandler.openUri(it) }
            AboutLink("服务条款", info?.termsUrl) { uriHandler.openUri(it) }
            AboutLink("帮助与支持", info?.supportUrl) { uriHandler.openUri(it) }
            if (error != null) {
                Spacer(Modifier.height(12.dp))
                ErrorNotice(error, onRetry = { reload++ })
            }
        }
    }
}

@Composable
private fun AboutLink(label: String, path: String?, onOpen: (String) -> Unit) {
    val url = resolveUrl(path) ?: return
    TextButton(onClick = { onOpen(url) }, modifier = Modifier.fillMaxWidth()) {
        Text(label, modifier = Modifier.fillMaxWidth())
    }
}

internal fun resolveUrl(path: String?): String? {
    val value = path?.trim().orEmpty()
    if (value.isBlank()) return null
    return if (value.startsWith("http://") || value.startsWith("https://")) {
        value
    } else {
        AppConfig.baseUrl.trimEnd('/') + "/" + value.trimStart('/')
    }
}

@Composable
fun DeleteAccountScreen(user: User, onBack: () -> Unit, onDeleted: () -> Unit) {
    val repo = remember { ZshuRepository() }
    val scope = rememberCoroutineScope()
    var password by remember { mutableStateOf("") }
    var confirm by remember { mutableStateOf("") }
    var ask by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<UiError?>(null) }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader("注销账号", onBack)
        Column(
            Modifier
                .fillMaxWidth()
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(16.dp)
        ) {
            Text(
                "注销后账号、问卦记录、偏好与 AI 使用记录将全部删除，且无法恢复。",
                fontSize = 14.sp,
                color = MaterialTheme.colorScheme.error
            )
            Spacer(Modifier.height(16.dp))
            OutlinedTextField(
                value = password,
                onValueChange = { password = it },
                label = { Text("当前密码") },
                singleLine = true,
                visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = confirm,
                onValueChange = { confirm = it },
                label = { Text("输入 DELETE 确认") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            if (error != null) {
                Spacer(Modifier.height(12.dp))
                ErrorNotice(error)
            }
            Spacer(Modifier.height(16.dp))
            OutlinedButton(
                onClick = { ask = true },
                enabled = !busy && password.isNotBlank() && confirm == "DELETE",
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(if (busy) "注销中…" else "永久注销账号")
            }
        }
    }

    if (ask) {
        AlertDialog(
            onDismissRequest = { if (!busy) ask = false },
            title = { Text("确认注销") },
            text = { Text("账号 ${user.username} 将被永久删除，所有问卦记录无法恢复。") },
            confirmButton = {
                TextButton(
                    enabled = !busy,
                    onClick = {
                        busy = true
                        ask = false
                        scope.launch {
                            try {
                                repo.deleteAccount(user.id, password, confirm)
                                onDeleted()
                            } catch (e: Exception) {
                                error = UiError.from(e)
                                busy = false
                            }
                        }
                    }
                ) { Text("确认注销") }
            },
            dismissButton = {
                TextButton(enabled = !busy, onClick = { ask = false }) { Text("取消") }
            }
        )
    }
}

private fun formatSessionTime(ts: Long?): String? {
    if (ts == null || ts <= 0) return null
    val formatter = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA)
    return "登录于 " + formatter.format(Date(ts * 1000))
}
