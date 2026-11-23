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
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.zshu.data.TianyouItem
import com.example.zshu.ui.ErrorNotice

@Composable
fun TianyouItemsScreen(
    state: TianyouState,
    onBack: () -> Unit,
    onExchange: (String) -> Unit,
    onRetry: () -> Unit
) {
    Column(Modifier.fillMaxSize()) {
        TianyouHeader(title = "道具兑换", coins = state.wallet.coins, onBack = onBack)
        LazyColumn(
            modifier = Modifier.weight(1f),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            item {
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("金币只能兑换虚拟道具", style = MaterialTheme.typography.titleSmall)
                        Text(
                            text = "不支持实物、现金等价物或转赠；每个道具只能兑换一次。",
                            fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        Text(
                            text = "已拥有 ${state.inventory.size} 件",
                            fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                }
            }
            items(state.items, key = { it.id }) { item ->
                ItemCard(
                    item = item,
                    coins = state.wallet.coins,
                    busy = state.busy,
                    onExchange = onExchange
                )
            }
        }
        ErrorNotice(state.error, onRetry = onRetry)
    }
}

@Composable
private fun ItemCard(
    item: TianyouItem,
    coins: Int,
    busy: Boolean,
    onExchange: (String) -> Unit
) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = item.name,
                    style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.weight(1f)
                )
                Text(
                    text = kindText(item.kind),
                    fontSize = 11.sp,
                    color = MaterialTheme.colorScheme.primary
                )
            }
            Text(
                text = item.description,
                fontSize = 12.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = "${item.price} 金币",
                    color = MaterialTheme.colorScheme.primary,
                    fontSize = 13.sp,
                    modifier = Modifier.weight(1f)
                )
                if (item.owned) {
                    Text(
                        text = "已拥有",
                        color = MaterialTheme.colorScheme.tertiary,
                        fontSize = 12.sp
                    )
                } else {
                    Button(
                        onClick = { onExchange(item.id) },
                        enabled = !busy && coins >= item.price
                    ) {
                        Text(if (coins >= item.price) "兑换" else "金币不足")
                    }
                }
            }
        }
    }
}

private fun kindText(kind: String): String = when (kind) {
    "title" -> "称号"
    "frame" -> "头像框"
    "badge" -> "徽章"
    else -> "道具"
}
