package com.example.zshu.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.zshu.data.CastInfo
import com.example.zshu.data.CastLine
import com.example.zshu.data.LocalPrefs
import com.example.zshu.data.ZshuRepository
import kotlinx.coroutines.launch

/** 起卦方式：与服务端 cast.py 的 mode 取值一一对应。 */
private data class CastMode(val key: String, val label: String, val hint: String)

private val castModes = listOf(
    CastMode("random", "随机", "均匀随机 · 单动爻"),
    CastMode("coin", "铜钱", "三枚铜钱 · 六掷成卦"),
    CastMode("number", "数字", "两个数字 · 一卦一动爻")
)

@Composable
fun CastScreen() {
    val repo = remember { ZshuRepository() }
    val scope = rememberCoroutineScope()
    var mode by remember {
        mutableStateOf(LocalPrefs.defaultMode.takeIf { key -> castModes.any { it.key == key } } ?: castModes.first().key)
    }
    var first by remember { mutableStateOf("") }
    var second by remember { mutableStateOf("") }
    var question by remember { mutableStateOf("") }
    var result by remember { mutableStateOf<CastInfo?>(null) }
    var error by remember { mutableStateOf<UiError?>(null) }
    var busy by remember { mutableStateOf(false) }
    val currentMode = castModes.firstOrNull { it.key == mode } ?: castModes.first()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp)
    ) {
        Text("起卦", style = MaterialTheme.typography.titleMedium)
        Spacer(Modifier.height(12.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            castModes.forEach { item ->
                FilterChip(
                    selected = mode == item.key,
                    onClick = {
                        if (mode != item.key) {
                            mode = item.key
                            result = null
                            error = null
                        }
                    },
                    label = { Text(item.label) }
                )
            }
        }
        Spacer(Modifier.height(8.dp))
        Text(
            text = currentMode.hint,
            fontSize = 12.sp,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )

        if (mode == "number") {
            Spacer(Modifier.height(12.dp))
            OutlinedTextField(
                value = first,
                onValueChange = { first = it.filter(Char::isDigit) },
                label = { Text("第一个数（1-1000000000）") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(
                value = second,
                onValueChange = { second = it.filter(Char::isDigit) },
                label = { Text("第二个数（1-1000000000）") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.fillMaxWidth()
            )
        }

        Spacer(Modifier.height(12.dp))
        OutlinedTextField(
            value = question,
            onValueChange = { question = it },
            label = { Text("想问的事（可选）") },
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(Modifier.height(16.dp))
        Button(
            onClick = {
                val numbers: List<Int>
                if (mode == "number") {
                    val a = first.toIntOrNull()
                    val b = second.toIntOrNull()
                    if (a == null || b == null) {
                        error = UiError("输入有误", "请填写两个数字")
                        return@Button
                    }
                    numbers = listOf(a, b)
                } else {
                    numbers = emptyList()
                }
                busy = true
                error = null
                scope.launch {
                    try {
                        result = repo.cast(mode, numbers, question)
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
            Text(if (busy) "起卦中…" else "起卦")
        }
        if (error != null) {
            Spacer(Modifier.height(12.dp))
            ErrorNotice(error)
        }
        result?.let { info ->
            Spacer(Modifier.height(20.dp))
            CastResultCard(info)
        }
    }
}

@Composable
private fun CastResultCard(info: CastInfo) {
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp)) {
            Text(info.ben.name, style = MaterialTheme.typography.titleLarge)
            info.ben.meaning?.let {
                Spacer(Modifier.height(4.dp))
                Text(it, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }

            val related = listOfNotNull(
                info.hu?.let { "互卦 ${it.name}" },
                info.bian?.let { "变卦 ${it.name}" },
                info.cuo?.let { "错卦 ${it.name}" },
                info.zong?.let { "综卦 ${it.name}" }
            )
            if (related.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
                Text(
                    related.joinToString("  ·  "),
                    fontSize = 13.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }

            if (info.lines.isNotEmpty()) {
                Spacer(Modifier.height(12.dp))
                HorizontalDivider()
                Spacer(Modifier.height(10.dp))
                info.lines.sortedByDescending { it.index }.forEach { line ->
                    CastLineRow(line)
                }
                info.linesText?.let {
                    Spacer(Modifier.height(8.dp))
                    Text(it, fontSize = 12.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                info.movingText?.let {
                    Spacer(Modifier.height(4.dp))
                    Text("动爻：$it", fontSize = 13.sp)
                }
            }

            info.detail?.let {
                Spacer(Modifier.height(10.dp))
                Text(it, fontSize = 13.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            info.tiyong?.let {
                Spacer(Modifier.height(8.dp))
                Text(it, fontSize = 14.sp)
            }
        }
    }
}

@Composable
private fun CastLineRow(line: CastLine) {
    val color = if (line.moving) {
        MaterialTheme.colorScheme.primary
    } else {
        MaterialTheme.colorScheme.onSurfaceVariant
    }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp)
    ) {
        Text(line.name, modifier = Modifier.width(56.dp), fontSize = 14.sp)
        Text(
            lineValueLabel(line.value),
            modifier = Modifier.weight(1f),
            fontSize = 14.sp,
            color = color,
            fontWeight = if (line.moving) FontWeight.Bold else FontWeight.Normal
        )
        if (line.moving) {
            Text("动", fontSize = 12.sp, color = color)
        }
    }
}

private fun lineValueLabel(value: Int): String = when (value) {
    6 -> "老阴"
    7 -> "少阳"
    8 -> "少阴"
    9 -> "老阳"
    else -> value.toString()
}
