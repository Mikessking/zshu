package com.example.zshu.ui.tianyou

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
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
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.example.zshu.data.TianyouGame
import com.example.zshu.data.TianyouLobbyResponse
import com.example.zshu.ui.ErrorNotice

@Composable
fun TianyouScreen() {
    val viewModel: TianyouViewModel = viewModel()
    val state by viewModel.state.collectAsStateWithLifecycle()
    var page by rememberSaveable { mutableStateOf("lobby") }
    var sessionId by rememberSaveable { mutableIntStateOf(0) }

    LaunchedEffect(state.startedSessionId) {
        val started = state.startedSessionId
        if (started > 0) {
            sessionId = started
            page = state.session?.gameId ?: "lobby"
            viewModel.consumeStarted()
        }
    }

    LaunchedEffect(page) {
        when (page) {
            "lobby" -> viewModel.loadLobby()
            "items" -> viewModel.loadItems()
            "ledger" -> viewModel.loadLedger(true)
        }
    }

    fun backToLobby() {
        page = "lobby"
        sessionId = 0
        viewModel.loadLobby()
    }

    BackHandler(enabled = page != "lobby") { backToLobby() }

    when (page) {
        "guess", "memory" -> {
            LaunchedEffect(sessionId) {
                if (sessionId > 0 && state.session?.id != sessionId) {
                    viewModel.loadSession(sessionId)
                }
            }
            if (page == "guess") {
                GuessGameScreen(
                    viewModel = viewModel,
                    state = state,
                    sessionId = sessionId,
                    onBack = { backToLobby() },
                    onAgain = {
                        page = "lobby"
                        sessionId = 0
                        viewModel.startGame("guess")
                    }
                )
            } else {
                MemoryGameScreen(
                    viewModel = viewModel,
                    state = state,
                    sessionId = sessionId,
                    onBack = { backToLobby() },
                    onAgain = {
                        page = "lobby"
                        sessionId = 0
                        viewModel.startGame("memory")
                    }
                )
            }
        }
        "items" -> TianyouItemsScreen(
            state = state,
            onBack = { backToLobby() },
            onExchange = viewModel::exchange,
            onRetry = viewModel::loadItems
        )
        "ledger" -> TianyouLedgerScreen(
            state = state,
            onBack = { backToLobby() },
            onLoadMore = { viewModel.loadLedger(false) },
            onRetry = { viewModel.loadLedger(true) }
        )
        else -> TianyouLobbyScreen(
            state = state,
            onRetry = viewModel::loadLobby,
            onStart = viewModel::startGame,
            onOpenSession = { id, gameId ->
                sessionId = id
                page = gameId
            },
            onItems = { page = "items" },
            onLedger = { page = "ledger" }
        )
    }
}

@Composable
internal fun TianyouHeader(
    title: String,
    coins: Int,
    onBack: (() -> Unit)? = null,
    onItems: (() -> Unit)? = null,
    onLedger: (() -> Unit)? = null
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        if (onBack != null) {
            TextButton(onClick = onBack) { Text("返回") }
        }
        Text(
            text = title,
            style = MaterialTheme.typography.titleMedium,
            modifier = Modifier.weight(1f)
        )
        Text(
            text = "金币 $coins",
            color = MaterialTheme.colorScheme.primary,
            fontSize = 13.sp,
            modifier = Modifier.padding(horizontal = 6.dp)
        )
        if (onItems != null) TextButton(onClick = onItems) { Text("道具") }
        if (onLedger != null) TextButton(onClick = onLedger) { Text("流水") }
    }
}

@Composable
private fun TianyouLobbyScreen(
    state: TianyouState,
    onRetry: () -> Unit,
    onStart: (String) -> Unit,
    onOpenSession: (Int, String) -> Unit,
    onItems: () -> Unit,
    onLedger: () -> Unit
) {
    Column(Modifier.fillMaxSize()) {
        TianyouHeader(
            title = "天游",
            coins = state.wallet.coins,
            onItems = onItems,
            onLedger = onLedger
        )
        when {
            state.loading && state.lobby == null -> Box(
                Modifier.fillMaxSize(),
                contentAlignment = Alignment.Center
            ) { CircularProgressIndicator() }
            else -> LazyColumn(
                modifier = Modifier.weight(1f),
                contentPadding = androidx.compose.foundation.layout.PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                item { DailyCard(state.lobby) }
                if ((state.lobby?.games ?: emptyList()).isEmpty()) {
                    item {
                        Text(
                            text = "暂无可玩玩法，请联系管理员开启。",
                            fontSize = 13.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                }
                items(state.lobby?.games ?: emptyList(), key = { it.id }) { game ->
                    GameCard(
                        game = game,
                        lobby = state.lobby,
                        busy = state.busy,
                        onStart = onStart,
                        onOpenSession = onOpenSession
                    )
                }
                item {
                    Text(
                        text = "游戏免费参与，金币只用于兑换称号、头像框、徽章等虚拟道具。",
                        fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            }
        }
        ErrorNotice(state.error, onRetry = onRetry)
    }
}

@Composable
private fun DailyCard(lobby: TianyouLobbyResponse?) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("今日进度", style = MaterialTheme.typography.titleSmall)
            val daily = lobby?.daily
            ProgressLine(
                label = "游玩次数",
                value = daily?.plays ?: 0,
                total = daily?.playsLimit ?: 30
            )
            ProgressLine(
                label = "金币奖励",
                value = daily?.reward ?: 0,
                total = daily?.rewardLimit ?: 300
            )
            Text(
                text = "已拥有道具 ${lobby?.inventory?.size ?: 0} 件",
                fontSize = 12.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

@Composable
private fun ProgressLine(label: String, value: Int, total: Int) {
    val fraction = if (total <= 0) 0f else (value.toFloat() / total).coerceIn(0f, 1f)
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row {
            Text(label, fontSize = 12.sp, modifier = Modifier.weight(1f))
            Text("$value / $total", fontSize = 12.sp)
        }
        Box(
            Modifier
                .fillMaxWidth()
                .height(6.dp)
                .clip(RoundedCornerShape(3.dp))
                .background(MaterialTheme.colorScheme.surfaceVariant)
        ) {
            Box(
                Modifier
                    .fillMaxWidth(fraction)
                    .fillMaxHeight()
                    .background(MaterialTheme.colorScheme.primary)
            )
        }
    }
}

@Composable
private fun GameCard(
    game: TianyouGame,
    lobby: TianyouLobbyResponse?,
    busy: Boolean,
    onStart: (String) -> Unit,
    onOpenSession: (Int, String) -> Unit
) {
    val active = lobby?.activeSessions?.firstOrNull {
        it.gameId == game.id && it.status == "active"
    }
    val playsLeft = lobby?.daily?.playsLeft ?: 0
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = game.name,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.weight(1f)
                )
                Text(
                    text = game.rewardHint,
                    color = MaterialTheme.colorScheme.primary,
                    fontSize = 12.sp
                )
            }
            Text(game.description, fontSize = 13.sp)
            Text(
                text = game.rules,
                fontSize = 12.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (active != null) {
                    Button(
                        onClick = { onOpenSession(active.id, game.id) },
                        enabled = !busy
                    ) { Text("继续对局") }
                }
                Button(
                    onClick = { onStart(game.id) },
                    enabled = !busy && playsLeft > 0
                ) {
                    Text(
                        when {
                            playsLeft <= 0 -> "今日次数已用完"
                            active != null -> "新开一局"
                            else -> "开始游戏"
                        }
                    )
                }
            }
        }
    }
}
