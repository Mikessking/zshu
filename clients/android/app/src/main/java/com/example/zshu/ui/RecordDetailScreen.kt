package com.example.zshu.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.zshu.data.ApiException
import com.example.zshu.data.CastRecord
import com.example.zshu.data.ZshuRepository
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun RecordDetailScreen(
    userId: Int,
    recordId: Int,
    onBack: () -> Unit,
    onDeleted: () -> Unit
) {
    val repo = remember { ZshuRepository() }
    val scope = rememberCoroutineScope()
    var record by remember { mutableStateOf<CastRecord?>(null) }
    var loading by remember { mutableStateOf(true) }
    var offline by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<UiError?>(null) }
    var deleting by remember { mutableStateOf(false) }
    var askDelete by remember { mutableStateOf(false) }
    var reload by remember { mutableIntStateOf(0) }

    LaunchedEffect(recordId, reload) {
        loading = true
        error = null
        offline = false
        try {
            record = repo.record(recordId)
        } catch (e: Exception) {
            val cached = runCatching {
                repo.loadCache(userId).records.firstOrNull { it.id == recordId }
            }.getOrNull()
            val network = e is ApiException && (e.status == 0 || e.code == "network_error")
            if (cached != null && network) {
                record = cached
                offline = true
            } else {
                error = UiError.from(e)
            }
        } finally {
            loading = false
        }
    }

    Column(Modifier.fillMaxSize()) {
        ScreenHeader("记录详情", onBack)
        when {
            loading -> Box(
                Modifier
                    .fillMaxWidth()
                    .weight(1f),
                contentAlignment = Alignment.Center
            ) { CircularProgressIndicator() }
            record == null -> Column(
                Modifier
                    .fillMaxWidth()
                    .weight(1f)
                    .padding(16.dp)
            ) {
                ErrorNotice(error ?: UiError("加载失败", "记录不存在或已被删除"))
                TextButton(onClick = { reload++ }) { Text("重试") }
            }
            else -> {
                val item = record!!
                Column(
                    Modifier
                        .fillMaxWidth()
                        .weight(1f)
                        .verticalScroll(rememberScrollState())
                        .padding(16.dp)
                ) {
                    Text(item.hexagram, style = MaterialTheme.typography.titleLarge)
                    if (offline) {
                        Spacer(Modifier.height(4.dp))
                        Text(
                            "离线：显示本机缓存",
                            fontSize = 12.sp,
                            color = MaterialTheme.colorScheme.primary
                        )
                    }
                    Spacer(Modifier.height(4.dp))
                    Text(
                        item.mode,
                        fontSize = 13.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    Text(
                        formatTime(item.ts),
                        fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    if (item.question.isNotBlank()) {
                        Spacer(Modifier.height(12.dp))
                        Text("所问：${item.question}", fontSize = 15.sp)
                    }

                    val values = parseVals(item.vals)
                    if (values.isNotEmpty()) {
                        Spacer(Modifier.height(12.dp))
                        HorizontalDivider()
                        Spacer(Modifier.height(8.dp))
                        values.indices.reversed().forEach { index ->
                            DetailLineRow(index = index, value = values[index])
                        }
                        movingText(values)?.let {
                            Spacer(Modifier.height(6.dp))
                            Text("动爻：$it", fontSize = 13.sp)
                        }
                    }

                    item.detail?.takeIf { it.isNotBlank() }?.let {
                        Spacer(Modifier.height(12.dp))
                        Text(it, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    item.analysis?.takeIf { it.isNotBlank() }?.let {
                        Spacer(Modifier.height(14.dp))
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(14.dp)) {
                                Text("AI 解卦", style = MaterialTheme.typography.titleSmall)
                                Spacer(Modifier.height(6.dp))
                                Text(it, fontSize = 14.sp)
                            }
                        }
                    }
                }
                if (error != null) {
                    ErrorNotice(error)
                }
                OutlinedButton(
                    onClick = { askDelete = true },
                    enabled = !deleting,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(16.dp)
                ) {
                    Text(if (deleting) "删除中…" else "删除这条记录")
                }
            }
        }
    }

    if (askDelete) {
        AlertDialog(
            onDismissRequest = { if (!deleting) askDelete = false },
            title = { Text("删除记录") },
            text = { Text("删除后不可恢复，确认删除这条问卦记录？") },
            confirmButton = {
                TextButton(
                    enabled = !deleting,
                    onClick = {
                        deleting = true
                        scope.launch {
                            try {
                                repo.deleteRecord(userId, recordId)
                                askDelete = false
                                onDeleted()
                            } catch (e: Exception) {
                                error = UiError.from(e)
                                askDelete = false
                                deleting = false
                            }
                        }
                    }
                ) { Text("删除") }
            },
            dismissButton = {
                TextButton(enabled = !deleting, onClick = { askDelete = false }) {
                    Text("取消")
                }
            }
        )
    }
}

@Composable
private fun DetailLineRow(index: Int, value: Int) {
    val yang = value == 7 || value == 9
    val moving = value == 6 || value == 9
    val color = if (moving) {
        MaterialTheme.colorScheme.primary
    } else {
        MaterialTheme.colorScheme.onSurfaceVariant
    }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp)
    ) {
        Text(lineName(index, yang), modifier = Modifier.width(56.dp), fontSize = 14.sp)
        Text(
            lineValueLabel(value),
            modifier = Modifier.weight(1f),
            fontSize = 14.sp,
            color = color,
            fontWeight = if (moving) FontWeight.Bold else FontWeight.Normal
        )
        if (moving) {
            Text("动", fontSize = 12.sp, color = color)
        }
    }
}

private val positions = listOf("初", "二", "三", "四", "五", "上")

internal fun lineName(index: Int, yang: Boolean): String = when (index) {
    0 -> if (yang) "初九" else "初六"
    5 -> if (yang) "上九" else "上六"
    else -> (if (yang) "九" else "六") + positions.getOrElse(index) { "" }
}

private fun lineValueLabel(value: Int): String = when (value) {
    6 -> "老阴"
    7 -> "少阳"
    8 -> "少阴"
    9 -> "老阳"
    else -> value.toString()
}

/** 服务端存的是 JSON 文本，例如 "[8, 7, 8, 7, 9, 7]"；自下而上。 */
internal fun parseVals(raw: String?): List<Int> {
    if (raw.isNullOrBlank()) return emptyList()
    return Regex("\\d+")
        .findAll(raw)
        .mapNotNull { it.value.toIntOrNull() }
        .filter { it in 6..9 }
        .toList()
}

private fun movingText(values: List<Int>): String? {
    val names = values.mapIndexedNotNull { index, value ->
        if (value == 6 || value == 9) lineName(index, value == 9) else null
    }
    return names.takeIf { it.isNotEmpty() }?.joinToString("、")
}

private fun formatTime(ts: Long): String {
    if (ts <= 0) return ""
    val formatter = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA)
    return formatter.format(Date(ts))
}
