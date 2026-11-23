package com.example.zshu.ui.tianyou

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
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
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.zshu.ui.ErrorNotice

@Composable
fun GuessGameScreen(
    viewModel: TianyouViewModel,
    state: TianyouState,
    sessionId: Int,
    onBack: () -> Unit,
    onAgain: () -> Unit
) {
    val session = state.session?.takeIf { it.id == sessionId }
    var guessText by rememberSaveable { mutableStateOf("") }
    var localError by remember { mutableStateOf<String?>(null) }

    Column(Modifier.fillMaxSize()) {
        TianyouHeader(title = "猜数字", coins = state.wallet.coins, onBack = onBack)
        when {
            session == null && state.loading -> Box(
                Modifier.fillMaxSize(),
                contentAlignment = Alignment.Center
            ) { CircularProgressIndicator() }
            session == null -> Column(Modifier.padding(16.dp)) {
                Text("对局没有加载成功。", color = MaterialTheme.colorScheme.onSurfaceVariant)
                ErrorNotice(state.error, onRetry = { viewModel.loadSession(sessionId) })
            }
            else -> Column(
                Modifier
                    .fillMaxSize()
                    .verticalScroll(rememberScrollState())
                    .padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Text(
                    text = "1–100，最多 7 次。猜得越快，金币奖励越高。",
                    fontSize = 13.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    InfoTile(
                        label = "剩余次数",
                        value = "${session.state.attemptsLeft} 次",
                        modifier = Modifier.weight(1f)
                    )
                    InfoTile(
                        label = "可能范围",
                        value = if (session.state.low <= session.state.high) {
                            "${session.state.low} – ${session.state.high}"
                        } else {
                            "—"
                        },
                        modifier = Modifier.weight(1f)
                    )
                    InfoTile(
                        label = "已猜次数",
                        value = "${session.state.attempts} 次",
                        modifier = Modifier.weight(1f)
                    )
                }

                if (session.status == "active") {
                    val hint = state.action?.hint
                    if (!hint.isNullOrBlank()) {
                        Text(
                            text = when (hint) {
                                "low" -> "上一次猜小了，再大一点"
                                "high" -> "上一次猜大了，再小一点"
                                "correct" -> "猜中了"
                                else -> ""
                            },
                            color = MaterialTheme.colorScheme.primary,
                            fontSize = 13.sp
                        )
                    }
                    OutlinedTextField(
                        value = guessText,
                        onValueChange = {
                            guessText = it.filter { char -> char.isDigit() }.take(3)
                            localError = null
                        },
                        label = { Text("输入 1–100") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier.fillMaxWidth()
                    )
                    if (localError != null) {
                        Text(
                            text = localError.orEmpty(),
                            color = MaterialTheme.colorScheme.error,
                            fontSize = 12.sp
                        )
                    }
                    Button(
                        onClick = {
                            val value = guessText.trim().toIntOrNull()
                            if (value == null || value !in 1..100) {
                                localError = "请输入 1–100 之间的整数"
                            } else {
                                localError = null
                                guessText = ""
                                viewModel.guess(sessionId, value)
                            }
                        },
                        enabled = !state.busy,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text(if (state.busy) "提交中…" else "提交猜测")
                    }
                    if (session.state.guesses.isNotEmpty()) {
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text("猜测记录", style = MaterialTheme.typography.titleSmall)
                                session.state.guesses.takeLast(10).forEachIndexed { index, guess ->
                                    Row(Modifier.fillMaxWidth()) {
                                        Text("第 ${index + 1} 次", fontSize = 12.sp)
                                        Spacer(Modifier.weight(1f))
                                        Text("$guess", fontSize = 13.sp)
                                    }
                                }
                            }
                        }
                    }
                } else {
                    val won = session.status == "won"
                    Card(Modifier.fillMaxWidth()) {
                        Column(
                            Modifier
                                .fillMaxWidth()
                                .padding(20.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            Text(
                                text = if (won) "本局完成" else "本局结束",
                                style = MaterialTheme.typography.titleMedium
                            )
                            Text(
                                text = if (won) "你猜中了秘密数字。" else "7 次机会已经用完。",
                                fontSize = 13.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                            Text(
                                text = "+${state.reward} 金币",
                                color = MaterialTheme.colorScheme.primary,
                                style = MaterialTheme.typography.headlineSmall
                            )
                            if (state.rewardCapped) {
                                Text(
                                    text = "今日金币奖励已达上限，本局未再发放金币。",
                                    fontSize = 12.sp,
                                    color = MaterialTheme.colorScheme.error
                                )
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Button(onClick = onAgain) { Text("再来一局") }
                                TextButton(onClick = onBack) { Text("返回大厅") }
                            }
                        }
                    }
                }
                ErrorNotice(state.error)
            }
        }
    }
}

@Composable
internal fun InfoTile(label: String, value: String, modifier: Modifier = Modifier) {
    Card(modifier) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(label, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, style = MaterialTheme.typography.titleSmall)
        }
    }
}
