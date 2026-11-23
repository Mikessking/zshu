package com.example.zshu.ui.tianyou

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.zshu.data.TianyouActionResult
import com.example.zshu.data.TianyouDaily
import com.example.zshu.data.TianyouItem
import com.example.zshu.data.TianyouLedgerEntry
import com.example.zshu.data.TianyouLobbyResponse
import com.example.zshu.data.TianyouSession
import com.example.zshu.data.TianyouWallet
import com.example.zshu.data.ZshuRepository
import com.example.zshu.ui.UiError
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import java.util.UUID

data class TianyouState(
    val lobby: TianyouLobbyResponse? = null,
    val session: TianyouSession? = null,
    val action: TianyouActionResult? = null,
    val reward: Int = 0,
    val rewardCapped: Boolean = false,
    val startedSessionId: Int = 0,
    val items: List<TianyouItem> = emptyList(),
    val inventory: List<TianyouItem> = emptyList(),
    val wallet: TianyouWallet = TianyouWallet(),
    val daily: TianyouDaily = TianyouDaily(),
    val ledger: List<TianyouLedgerEntry> = emptyList(),
    val ledgerTotal: Int = 0,
    val ledgerHasMore: Boolean = false,
    val loading: Boolean = false,
    val busy: Boolean = false,
    val error: UiError? = null
)

class TianyouViewModel(application: Application) : AndroidViewModel(application) {
    private val repo = ZshuRepository(application)
    private val _state = MutableStateFlow(TianyouState())
    val state: StateFlow<TianyouState> = _state.asStateFlow()
    private var ledgerLoading = false

    fun clearError() {
        _state.update { it.copy(error = null) }
    }

    fun consumeStarted() {
        _state.update { it.copy(startedSessionId = 0) }
    }

    private fun applyWallet(
        state: TianyouState,
        wallet: TianyouWallet,
        daily: TianyouDaily
    ): TianyouState = state.copy(
        wallet = wallet,
        daily = daily,
        lobby = state.lobby?.copy(wallet = wallet, daily = daily)
    )

    private fun fail(error: Throwable) {
        _state.update {
            it.copy(loading = false, busy = false, error = UiError.from(error))
        }
    }

    fun loadLobby() {
        if (_state.value.loading) return
        _state.update { it.copy(loading = true, error = null) }
        viewModelScope.launch {
            try {
                val lobby = repo.tianyouLobby()
                _state.update {
                    applyWallet(
                        it.copy(
                            lobby = lobby,
                            inventory = lobby.inventory,
                            loading = false
                        ),
                        lobby.wallet,
                        lobby.daily
                    )
                }
            } catch (error: Exception) {
                fail(error)
            }
        }
    }

    fun startGame(gameId: String) {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            try {
                val result = repo.tianyouStart(gameId, UUID.randomUUID().toString())
                _state.update {
                    applyWallet(
                        it.copy(
                            session = result.session,
                            action = null,
                            reward = 0,
                            rewardCapped = false,
                            startedSessionId = result.session.id,
                            busy = false
                        ),
                        result.wallet,
                        result.daily
                    )
                }
            } catch (error: Exception) {
                fail(error)
            }
        }
    }

    fun loadSession(sessionId: Int) {
        _state.update { it.copy(loading = true, error = null) }
        viewModelScope.launch {
            try {
                val result = repo.tianyouSession(sessionId)
                _state.update {
                    applyWallet(
                        it.copy(
                            session = result.session,
                            action = null,
                            reward = result.session.reward,
                            rewardCapped = false,
                            loading = false
                        ),
                        result.wallet,
                        result.daily
                    )
                }
            } catch (error: Exception) {
                fail(error)
            }
        }
    }

    fun guess(sessionId: Int, guess: Int) {
        act(sessionId, guess = guess)
    }

    fun flip(sessionId: Int, index: Int) {
        act(sessionId, index = index)
    }

    private fun act(sessionId: Int, guess: Int? = null, index: Int? = null) {
        val session = _state.value.session
        if (_state.value.busy || session == null || session.status != "active") return
        _state.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            try {
                val result = repo.tianyouAction(
                    gameId = session.gameId,
                    sessionId = sessionId,
                    requestId = UUID.randomUUID().toString(),
                    guess = guess,
                    index = index
                )
                _state.update {
                    applyWallet(
                        it.copy(
                            session = result.session,
                            action = result.result,
                            reward = result.reward,
                            rewardCapped = result.rewardCapped,
                            busy = false
                        ),
                        result.wallet,
                        result.daily
                    )
                }
            } catch (error: Exception) {
                fail(error)
            }
        }
    }

    fun loadItems() {
        _state.update { it.copy(loading = true, error = null) }
        viewModelScope.launch {
            try {
                val result = repo.tianyouItems()
                _state.update {
                    applyWallet(
                        it.copy(
                            items = result.items,
                            inventory = result.inventory,
                            loading = false
                        ),
                        result.wallet,
                        it.daily
                    )
                }
            } catch (error: Exception) {
                fail(error)
            }
        }
    }

    fun exchange(itemId: String) {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            try {
                val result = repo.tianyouExchange(itemId, UUID.randomUUID().toString())
                _state.update {
                    applyWallet(
                        it.copy(
                            items = it.items.map { item ->
                                if (item.id == result.item.id) result.item else item
                            },
                            inventory = result.inventory,
                            busy = false
                        ),
                        result.wallet,
                        it.daily
                    )
                }
            } catch (error: Exception) {
                fail(error)
            }
        }
    }

    fun loadLedger(reset: Boolean) {
        if (ledgerLoading) return
        ledgerLoading = true
        val offset = if (reset) 0 else _state.value.ledger.size
        _state.update {
            it.copy(
                loading = true,
                ledger = if (reset) emptyList() else it.ledger,
                error = null
            )
        }
        viewModelScope.launch {
            try {
                val result = repo.tianyouLedger(limit = 20, offset = offset)
                _state.update {
                    val entries = if (reset) result.entries else it.ledger + result.entries
                    applyWallet(
                        it.copy(
                            ledger = entries,
                            ledgerTotal = result.total,
                            ledgerHasMore = offset + result.entries.size < result.total,
                            loading = false
                        ),
                        it.wallet,
                        it.daily
                    )
                }
            } catch (error: Exception) {
                fail(error)
            } finally {
                ledgerLoading = false
            }
        }
    }
}
