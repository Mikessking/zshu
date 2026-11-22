package com.example.zshu.ui.theme

import androidx.compose.material3.MaterialTheme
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

@Composable
fun ZshuTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = ZshuColors, content = content)
}
