// LiquidGlassTheme.kt
// Aviqo v4.1 for Android · 作者：K总 · Jetpack Compose 苹果液态玻璃视觉系统
package com.k.aviqo.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.k.aviqo.core.GlassTheme

object LiquidGlassPalette {
    fun bgBrush(theme: GlassTheme): Brush = when (theme) {
        GlassTheme.OBSIDIAN -> Brush.linearGradient(listOf(Color(0xFF0A0E17), Color(0xFF111827)))
        GlassTheme.PORCELAIN -> Brush.linearGradient(listOf(Color(0xFFE8EFF8), Color(0xFFF6F8FC)))
        GlassTheme.MIDNIGHT -> Brush.linearGradient(listOf(Color(0xFF080E20), Color(0xFF141B3A)))
    }

    fun cardBrush(theme: GlassTheme): Brush = when (theme) {
        GlassTheme.OBSIDIAN -> Brush.verticalGradient(listOf(Color(0xEB263045), Color(0xE6161C2B)))
        GlassTheme.PORCELAIN -> Brush.verticalGradient(listOf(Color(0xF2FFFFFF), Color(0xE6F4F8FD)))
        GlassTheme.MIDNIGHT -> Brush.verticalGradient(listOf(Color(0xEB212F56), Color(0xE6121B34)))
    }

    fun borderBrush(theme: GlassTheme): Brush = Brush.linearGradient(
        listOf(
            if (theme == GlassTheme.PORCELAIN) Color(0xF5FFFFFF) else Color(0x52FFFFFF),
            Color(0x3838BDF8),
            Color(0x14FFFFFF)
        )
    )

    fun textPrimary(theme: GlassTheme): Color =
        if (theme == GlassTheme.PORCELAIN) Color(0xFF0B1220) else Color(0xFFFFFFFF)

    fun textSecondary(theme: GlassTheme): Color =
        if (theme == GlassTheme.PORCELAIN) Color(0xFF2F3E55) else Color(0xFFC7D2E8)
}

@Composable
fun LiquidGlassCard(
    theme: GlassTheme,
    modifier: Modifier = Modifier,
    content: @Composable BoxScope.() -> Unit
) {
    val shape = RoundedCornerShape(18.dp)
    Box(
        modifier = modifier
            .fillMaxWidth()
            .clip(shape)
            .background(LiquidGlassPalette.cardBrush(theme))
            .border(1.dp, LiquidGlassPalette.borderBrush(theme), shape)
            .padding(16.dp),
        content = content
    )
}
