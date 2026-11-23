package com.example.zshu.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.zshu.data.ApiException
import com.example.zshu.data.CastRecord
import com.example.zshu.data.ZshuRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class HistoryState(
    val records: List<CastRecord> = emptyList(),
    val loading: Boolean = false,
    val offline: Boolean = false,
    val error: UiError? = null
)

class HistoryViewModel(application: Application) : AndroidViewModel(application) {
    private val repo = ZshuRepository(application)
    private val _state = MutableStateFlow(HistoryState())
    val state: StateFlow<HistoryState> = _state.asStateFlow()
    private var userId: Int? = null
    private var loading = false

    /** 每次进入记录页都重新读缓存并增量同步，确保删除后的列表立即一致。 */
    fun start(userId: Int) {
        this.userId = userId
        load(userId)
    }

    fun refresh() {
        if (loading) return
        userId?.let { load(it) }
    }

    private fun load(userId: Int) {
        // 防重入：连续点击刷新时不叠加并发同步请求。
        if (loading) return
        loading = true
        viewModelScope.launch {
            try {
                val cached = repo.loadCache(userId)
                _state.value = HistoryState(records = cached.records, loading = true)
                val synced = repo.sync(userId)
                _state.value = HistoryState(records = synced.records)
            } catch (error: Exception) {
                val network = error is ApiException &&
                    (error.status == 0 || error.code == "network_error")
                val uiError = UiError.from(error)
                _state.update {
                    it.copy(
                        loading = false,
                        offline = network,
                        error = if (network && it.records.isNotEmpty()) null else uiError
                    )
                }
            } finally {
                loading = false
            }
        }
    }
}
