// LiquidGlassTheme.swift
// Aviqo v4.1 for macOS · 作者：K总
// 苹果液态玻璃设计语言（Apple Liquid Glass：半透明毛玻璃 + 顶缘高光折射 + 三套国际化配色）

import AviqoCore
import SwiftUI

struct LiquidGlassBackground: View {
    let theme: GlassTheme

    var body: some View {
        LinearGradient(
            colors: gradientColors,
            startPoint: .topLeading,
            endPoint: .bottomTrailing
        )
        .ignoresSafeArea()
    }

    private var gradientColors: [Color] {
        switch theme {
        case .obsidian:
            return [Color(red: 0.04, green: 0.055, blue: 0.09), Color(red: 0.07, green: 0.09, blue: 0.15)]
        case .porcelain:
            return [Color(red: 0.90, green: 0.93, blue: 0.97), Color(red: 0.96, green: 0.97, blue: 0.99)]
        case .midnight:
            return [Color(red: 0.03, green: 0.05, blue: 0.13), Color(red: 0.08, green: 0.11, blue: 0.23)]
        }
    }
}

struct LiquidGlassCard<Content: View>: View {
    let theme: GlassTheme
    @ViewBuilder let content: () -> Content

    var body: some View {
        content()
            .padding(18)
            .background(
                RoundedRectangle(cornerRadius: 18, style: .continuous)
                    .fill(theme == .porcelain ? Color.white.opacity(0.92) : Color(red: 0.08, green: 0.10, blue: 0.16).opacity(0.92))
                    .overlay(
                        RoundedRectangle(cornerRadius: 18, style: .continuous)
                            .strokeBorder(
                                LinearGradient(
                                    colors: [
                                        Color.white.opacity(theme == .porcelain ? 0.95 : 0.34),
                                        Color.cyan.opacity(0.18),
                                        Color.white.opacity(0.06),
                                    ],
                                    startPoint: .topLeading,
                                    endPoint: .bottomTrailing
                                ),
                                lineWidth: 1.1
                            )
                    )
                    .shadow(color: .black.opacity(theme == .porcelain ? 0.07 : 0.32), radius: 16, x: 0, y: 8)
            )
    }
}

struct GlassPillBadge: View {
    let text: String
    let active: Bool
    var tint: Color = .cyan

    var body: some View {
        Text(text)
            .font(.system(size: 12.5, weight: .semibold, design: .rounded))
            .padding(.horizontal, 10)
            .padding(.vertical, 4)
            .background(
                Capsule()
                    .fill(active ? tint.opacity(0.26) : Color.primary.opacity(0.16))
                    .overlay(Capsule().strokeBorder(active ? tint.opacity(0.75) : Color.white.opacity(0.12), lineWidth: 1))
            )
            .foregroundStyle(active ? tint : Color.primary.opacity(0.90))
    }
}

// 字体清晰度优化（与 Windows 版同步）：次要文字高对比，深色 #C7D2E8 / 浅色 #2F3E55
extension Color {
    static func aviqoSecondary(_ theme: GlassTheme) -> Color {
        theme == .porcelain
            ? Color(red: 0.18, green: 0.24, blue: 0.33)
            : Color(red: 0.78, green: 0.82, blue: 0.91)
    }
}
