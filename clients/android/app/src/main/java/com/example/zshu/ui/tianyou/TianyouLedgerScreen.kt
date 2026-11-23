package com.example.zshu.ui.tianyou

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.zshu.data.TianyouLedgerEntry
import com.example.zshu.ui.ErrorNotice
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun TianyouLedgerScreen(
    state: TianyouState,
    onBack: () -> Unit,
    onLoadMore: () -> Unit,
    onRetry: () -> Unit
) {
    Column(Modifier.fillMaxSize()) {
        TianyouHeader(title = "金币流水", coins = state.wallet.coins, onBack = onBack)
        LazyColumn(
            modifier = Modifier.weight(1f),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            item {
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                        Text("每一笔金币变动都由服务端记录", style = MaterialTheme.typography.titleSmall)
                        Text(
                            text = "共 ${state.ledgerTotal} 条记录",
                            fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                }
            }
            items(state.ledger, key = { it.id }) { entry ->
                LedgerRow(entry)
                HorizontalDivider(color = MaterialTheme.colorScheme.outline.copy(alpha = 0.35f))
            }
            item {
                if (state.ledgerHasMore) {
                    Button(
                        onClick = onLoadMore,
                        enabled = !state.loading,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text(if (state.loading) "加载中…" else "加载更多")
                    }
                } else if (state.ledger.isEmpty()) {
                    Text(
                        text = "暂无金币记录，先去玩一局吧。",
                        fontSize = 13.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(vertical = 24.dp)
                    )
                }
            }
        }
        ErrorNotice(state.error, onRetry = onRetry)
    }
}

@Composable
private fun LedgerRow(entry: TianyouLedgerEntry) {
    val formatter = remember { SimpleDateFormat("MM-dd HH:mm", Locale.CHINA) }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(Modifier.weight(1f)) {
            Text(kindText(entry.kind), fontSize = 14.sp)
            Text(
                text = formatter.format(Date(entry.ts)) + (if (entry.note.isBlank()) "" else " · ${entry.note}"),
                fontSize = 11.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
        Column(horizontalAlignment = Alignment.End) {
            Text(
                text = (if (entry.amount > 0) "+" else "") + entry.amount,
                fontSize = 14.sp,
                color = if (entry.amount >= 0) {
                    MaterialTheme.colorScheme.tertiary
                } else {
                    MaterialTheme.colorScheme.error
                }
            )
            Text(
                text = "余额 ${entry.balanceAfter}",
                fontSize = 11.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

private fun kindText(kind: String): String = when (kind) {
    "welcome" -> "初次见面"
    "game_reward" -> "游戏奖励"
    "exchange" -> "道具兑换"
    else -> kind
}
