package com.example.zshu.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val Paper = Color(0xFFF4EEE2)
private val Ink = Color(0xFF241F1A)
private val Gold = Color(0xFF8A6D3B)

private val ZshuColors = lightColorScheme(
    primary = Gold,
    onPrimary = Color(0xFFFFFDF8),
    background = Paper,
    onBackground = Ink,
    surface = Color(0xFFFBF7EE),
    onSurface = Ink,
    surfaceVariant = Color(0xFFFAF5E9),
    onSurfaceVariant = Color(0xFF7D715F),
    outline = Color(0xFFD9CDB8),
    error = Color(0xFF9C2B2B)
)

private val ZshuDarkColors = darkColorScheme(
    primary = Color(0xFFD8B97C),
    onPrimary = Color(0xFF2B2215),
    background = Color(0xFF17130E),
    onBackground = Color(0xFFF0E8D9),
    surface = Color(0xFF211B14),
    onSurface = Color(0xFFF0E8D9),
    surfaceVariant = Color(0xFF2A2319),
    onSurfaceVariant = Color(0xFFBDAF99),
    outline = Color(0xFF4D4233),
    error = Color(0xFFE39A9A)
)

@Composable
fun ZshuTheme(content: @Composable () -> Unit) {
    val dark = when (ThemeStore.mode) {
        ThemeStore.LIGHT -> false
        ThemeStore.DARK -> true
        else -> isSystemInDarkTheme()
    }
    MaterialTheme(
        colorScheme = if (dark) ZshuDarkColors else ZshuColors,
        content = content
    )
}
