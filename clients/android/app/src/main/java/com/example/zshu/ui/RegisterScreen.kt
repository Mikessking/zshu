package com.example.zshu.ui

import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.material3.Checkbox
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** App 内注册：客户端预校验与服务端规则一致，注册成功后由 ViewModel 自动登录。 */
@Composable
fun RegisterScreen(
    busy: Boolean,
    error: UiError?,
    onBack: () -> Unit,
    onRegister: (String, String) -> Unit
) {
    var username by rememberSaveable { mutableStateOf("") }
    var password by rememberSaveable { mutableStateOf("") }
    var confirm by rememberSaveable { mutableStateOf("") }
    var agreed by rememberSaveable { mutableStateOf(false) }
    var localError by remember { mutableStateOf<UiError?>(null) }
    val uriHandler = LocalUriHandler.current

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(28.dp),
        verticalArrangement = Arrangement.Top
    ) {
        Spacer(Modifier.height(24.dp))
        Text(
            text = "注册账号",
            fontSize = 28.sp,
            fontWeight = FontWeight.Bold,
            color = MaterialTheme.colorScheme.onBackground
        )
        Spacer(Modifier.height(6.dp))
        Text(
            text = "注册成功后自动登录，账号数据保存在部署服务器",
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            fontSize = 13.sp
        )
        Spacer(Modifier.height(22.dp))
        OutlinedTextField(
            value = username,
            onValueChange = { username = it },
            label = { Text("用户名") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(Modifier.height(6.dp))
        Text(
            "4–20 位，字母开头，可含数字和下划线",
            fontSize = 12.sp,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Spacer(Modifier.height(12.dp))
        OutlinedTextField(
            value = password,
            onValueChange = { password = it },
            label = { Text("密码") },
            singleLine = true,
            visualTransformation = PasswordVisualTransformation(),
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(Modifier.height(12.dp))
        OutlinedTextField(
            value = confirm,
            onValueChange = { confirm = it },
            label = { Text("确认密码") },
            singleLine = true,
            visualTransformation = PasswordVisualTransformation(),
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(Modifier.height(14.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Checkbox(
                checked = agreed,
                onCheckedChange = { agreed = it }
            )
            Text("我已阅读并同意以下条款", fontSize = 13.sp)
        }
        Row(horizontalArrangement = Arrangement.Center, modifier = Modifier.fillMaxWidth()) {
            TextButton(
                onClick = { resolveUrl("/privacy")?.let { uriHandler.openUri(it) } }
            ) {
                Text("隐私政策")
            }
            TextButton(
                onClick = { resolveUrl("/terms")?.let { uriHandler.openUri(it) } }
            ) {
                Text("服务条款")
            }
        }
        val shownError = error ?: localError
        if (shownError != null) {
            Spacer(Modifier.height(8.dp))
            ErrorNotice(shownError)
        }
        Spacer(Modifier.height(18.dp))
        Button(
            onClick = {
                val name = username.trim()
                val problem = UsernameRules.problem(name)
                    ?: PasswordRules.problem(password)
                    ?: if (password != confirm) "两次输入的密码不一致" else null
                if (problem != null) {
                    localError = UiError("无法注册", problem)
                    return@Button
                }
                if (!agreed) {
                    localError = UiError("请先同意条款", "请阅读并勾选隐私政策与服务条款")
                    return@Button
                }
                localError = null
                onRegister(name, password)
            },
            enabled = !busy && username.isNotBlank() && password.isNotBlank() &&
                confirm.isNotBlank() && agreed,
            modifier = Modifier
                .fillMaxWidth()
                .height(48.dp)
        ) {
            Text(if (busy) "注册中…" else "注册")
        }
        TextButton(onClick = onBack) {
            Text("已有账号？返回登录")
        }
    }
}
