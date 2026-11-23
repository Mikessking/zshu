package com.example.zshu.ui.tianyou

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.zshu.data.TianyouSession
import com.example.zshu.ui.ErrorNotice
import kotlinx.coroutines.delay

@Composable
fun MemoryGameScreen(
    viewModel: TianyouViewModel,
    state: TianyouState,
    sessionId: Int,
    onBack: () -> Unit,
    onAgain: () -> Unit
) {
    val session = state.session?.takeIf { it.id == sessionId }
    val values = remember { mutableStateMapOf<Int, String>() }

    LaunchedEffect(state.action) {
        val action = state.action ?: return@LaunchedEffect
        action.revealed.forEach { card -> values[card.index] = card.value }
        if (!action.pair && action.revealed.size == 2) {
            delay(850)
            val matched = (state.session?.state?.matched ?: emptyList()).toSet()
            action.revealed.forEach { card ->
                if (!matched.contains(card.index)) values.remove(card.index)
            }
        }
    }

    Column(Modifier.fillMaxSize()) {
        TianyouHeader(title = "记忆翻牌", coins = state.wallet.coins, onBack = onBack)
        when {
            session == null && state.loading -> Box(
                Modifier.fillMaxSize(),
                contentAlignment = Alignment.Center
            ) { CircularProgressIndicator() }
            session == null -> Column(Modifier.padding(16.dp)) {
                Text("对局没有加载成功。", color = MaterialTheme.colorScheme.onSurfaceVariant)
                ErrorNotice(state.error, onRetry = { viewModel.loadSession(sessionId) })
            }
            else -> MemoryBoard(
                session = session,
                busy = state.busy,
                values = values,
                walletCoins = state.wallet.coins,
                reward = state.reward,
                rewardCapped = state.rewardCapped,
                onFlip = { index -> viewModel.flip(sessionId, index) },
                onAgain = onAgain,
                onBack = onBack
            )
        }
        if (session != null) {
            ErrorNotice(state.error)
        }
    }
}

@Composable
private fun MemoryBoard(
    session: TianyouSession,
    busy: Boolean,
    values: MutableMap<Int, String>,
    walletCoins: Int,
    reward: Int,
    rewardCapped: Boolean,
    onFlip: (Int) -> Unit,
    onAgain: () -> Unit,
    onBack: () -> Unit
) {
    val matched = session.state.matched.toSet()
    val active = session.status == "active"

    Column(Modifier.fillMaxSize()) {
        Column(
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Text(
                text = "翻开 4×4 牌阵，找出全部 8 对相同的牌。",
                fontSize = 13.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                InfoTile(
                    label = "已配对",
                    value = "${matched.size / 2} / ${session.state.total}",
                    modifier = Modifier.weight(1f)
                )
                InfoTile(
                    label = "配对尝试",
                    value = "${session.state.attempts} 次",
                    modifier = Modifier.weight(1f)
                )
                InfoTile(
                    label = "金币",
                    value = "$walletCoins",
                    modifier = Modifier.weight(1f)
                )
            }
        }

        LazyVerticalGrid(
            columns = GridCells.Fixed(4),
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f)
                .padding(horizontal = 16.dp),
            contentPadding = PaddingValues(bottom = 12.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            items((0 until session.state.cells).toList()) { index ->
                val isMatched = matched.contains(index)
                val isFirst = session.state.first == index
                val value = values[index]
                val revealed = value != null || isMatched || isFirst
                val enabled = active && !busy && !isMatched && value == null && !isFirst
                Box(
                    modifier = Modifier
                        .aspectRatio(1f)
                        .clip(RoundedCornerShape(12.dp))
                        .background(
                            if (revealed) MaterialTheme.colorScheme.primaryContainer
                            else MaterialTheme.colorScheme.surfaceVariant
                        )
                        .clickable(enabled = enabled) { onFlip(index) },
                    contentAlignment = Alignment.Center
                ) {
                    Text(
                        text = value ?: when {
                            isMatched -> "已"
                            isFirst -> "?"
                            else -> ""
                        },
                        style = MaterialTheme.typography.headlineSmall,
                        color = if (revealed) {
                            MaterialTheme.colorScheme.onPrimaryContainer
                        } else {
                            MaterialTheme.colorScheme.onSurfaceVariant
                        }
                    )
                }
            }
        }

        if (!active) {
            Card(
                Modifier
                    .fillMaxWidth()
                    .padding(16.dp)
            ) {
                Column(
                    Modifier
                        .fillMaxWidth()
                        .padding(18.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Text(
                        text = if (session.status == "won") "全部配对完成" else "本局结束",
                        style = MaterialTheme.typography.titleMedium
                    )
                    Text(
                        text = "共用了 ${session.state.attempts} 次配对尝试。",
                        fontSize = 13.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    Text(
                        text = "+$reward 金币",
                        color = MaterialTheme.colorScheme.primary,
                        style = MaterialTheme.typography.headlineSmall
                    )
                    if (rewardCapped) {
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
    }
}
