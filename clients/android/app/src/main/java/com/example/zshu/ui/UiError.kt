package com.example.zshu.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.zshu.data.ApiException
import com.example.zshu.data.SessionExpiredException

data class UiError(
    val title: String,
    val message: String,
    val actionLabel: String? = null,
    val actionUrl: String? = null,
    val retryable: Boolean = false
) {
    companion object {
        fun from(error: Throwable): UiError {
            if (error is SessionExpiredException) {
                return UiError("登录已过期", error.message ?: "请重新登录")
            }
            if (error is ApiException) {
                val message = error.message ?: "请稍后重试"
                return when {
                    error.status == 426 || error.code == "app_upgrade_required" -> {
                        val minimum = error.minVersion?.takeIf { it.isNotBlank() }
                        UiError(
                            title = "需要升级",
                            message = if (minimum != null) {
                                "当前版本过低，最低需要 $minimum。"
                            } else {
                                "当前版本过低，请升级后再使用。"
                            },
                            actionLabel = error.updateUrl
                                ?.takeIf { it.isNotBlank() }
                                ?.let { "去升级" },
                            actionUrl = error.updateUrl?.takeIf { it.isNotBlank() }
                        )
                    }
                    error.status == 403 -> UiError("无法继续", message)
                    error.status == 429 || error.code == "rate_limited" ->
                        UiError("操作太频繁", message)
                    error.status == 401 || error.code == "unauthorized" ->
                        UiError("登录已过期", message)
                    error.status == 0 || error.code == "network_error" ->
                        UiError("网络不可用", message, retryable = true)
                    error.status == 409 || error.code == "conflict" ->
                        UiError("无法完成", message)
                    else -> UiError("操作失败", message, retryable = true)
                }
            }
            return UiError("操作失败", error.message ?: "请稍后重试", retryable = true)
        }

        /** 登录页的 401 是密码错误，不是会话过期。 */
        fun login(error: Throwable): UiError {
            if (error is ApiException && (error.status == 401 || error.code == "unauthorized")) {
                return UiError("登录失败", error.message ?: "用户名或密码错误")
            }
            return from(error)
        }

        /** 注册接口的 409/429 需要与登录失败区分，避免误导用户。 */
        fun register(error: Throwable): UiError {
            if (error is ApiException) {
                when {
                    error.status == 409 -> return UiError(
                        "注册失败",
                        error.message ?: "用户名已被使用"
                    )
                    error.status == 429 || error.code == "rate_limited" -> return UiError(
                        "注册太频繁",
                        error.message ?: "请稍后再试"
                    )
                }
            }
            return from(error)
        }
    }
}

@Composable
fun ErrorNotice(error: UiError?, onRetry: (() -> Unit)? = null) {
    if (error == null) return
    val uriHandler = LocalUriHandler.current
    Column(
        Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 8.dp)
    ) {
        Text(
            text = error.title,
            style = MaterialTheme.typography.titleSmall,
            color = MaterialTheme.colorScheme.error
        )
        Text(
            text = error.message,
            fontSize = 13.sp,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        val url = error.actionUrl
        val label = error.actionLabel
        if (!url.isNullOrBlank() && label != null) {
            TextButton(onClick = { uriHandler.openUri(url) }) {
                Text(label)
            }
        } else if (error.retryable && onRetry != null) {
            TextButton(onClick = onRetry) {
                Text("重试")
            }
        }
    }
}
