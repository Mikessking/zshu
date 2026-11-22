package com.example.zshu.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.zshu.data.ZshuRepository
import kotlinx.coroutines.launch

@Composable
fun RecoveryScreen(onBack: () -> Unit) {
    val repo = remember { ZshuRepository() }
    val scope = rememberCoroutineScope()
    var username by remember { mutableStateOf("") }
    var contact by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<UiError?>(null) }
    var message by remember { mutableStateOf<String?>(null) }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader("账号找回", onBack)
        Column(
            Modifier
                .fillMaxWidth()
                .weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(20.dp)
        ) {
            Text(
                "提交申请后由管理员核实联系方式并重置密码，不会自动重置。",
                fontSize = 13.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Spacer(Modifier.height(16.dp))
            OutlinedTextField(
                value = username,
                onValueChange = { username = it },
                label = { Text("用户名") },
                singleLine = true,
                enabled = message == null,
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = contact,
                onValueChange = { contact = it },
                label = { Text("联系方式（手机号或邮箱）") },
                singleLine = true,
                enabled = message == null,
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = note,
                onValueChange = { note = it },
                label = { Text("备注（可选）") },
                enabled = message == null,
                modifier = Modifier.fillMaxWidth()
            )
            if (error != null) {
                Spacer(Modifier.height(12.dp))
                ErrorNotice(error)
            }
            message?.let {
                Spacer(Modifier.height(14.dp))
                Card(Modifier.fillMaxWidth()) {
                    Text(it, Modifier.padding(14.dp), fontSize = 14.sp)
                }
            }
            Spacer(Modifier.height(18.dp))
            if (message == null) {
                Button(
                    onClick = {
                        if (username.isBlank() || contact.isBlank()) {
                            error = UiError("信息不完整", "请填写用户名和联系方式")
                            return@Button
                        }
                        busy = true
                        error = null
                        scope.launch {
                            try {
                                message = repo.recovery(username.trim(), contact.trim(), note.trim())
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
                    Text(if (busy) "提交中…" else "提交找回申请")
                }
            } else {
                TextButton(onClick = onBack, modifier = Modifier.fillMaxWidth()) {
                    Text("返回登录")
                }
            }
        }
    }
}
