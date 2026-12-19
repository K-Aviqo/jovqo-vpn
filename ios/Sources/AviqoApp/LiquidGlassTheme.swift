// LiquidGlassTheme.swift
// Aviqo v4.1 for iOS — Author: K总
// Apple Liquid Glass design language for iOS 17+ / iOS 26:
// Frosted translucent surfaces, top specular glass rim, soft depth shadow,
// and 3 international palettes (Obsidian, Porcelain, Midnight).

import AviqoCore
import SwiftUI

public struct LiquidGlassPalette {
    public let backgroundTop: Color
    public let backgroundBottom: Color
    public let ambientOrbA: Color
    public let ambientOrbB: Color
    public let cardTint: Color
    public let rimHighlight: Color
    public let accent: Color
    public let accentSecondary: Color
    public let primaryText: Color
    public let secondaryText: Color
    public let success: Color
    public let warning: Color
    public let danger: Color
    public let preferredColorScheme: ColorScheme

    public static func palette(for theme: GlassTheme) -> LiquidGlassPalette {
        switch theme {
        case .obsidian:
            return LiquidGlassPalette(
                backgroundTop: Color(red: 0.05, green: 0.06, blue: 0.10),
                backgroundBottom: Color(red: 0.09, green: 0.11, blue: 0.18),
                ambientOrbA: Color(red: 0.16, green: 0.56, blue: 0.98).opacity(0.28),
                ambientOrbB: Color(red: 0.44, green: 0.28, blue: 0.96).opacity(0.24),
                cardTint: Color(red: 0.07, green: 0.09, blue: 0.15).opacity(0.90),
                rimHighlight: Color.white.opacity(0.32),
                accent: Color(red: 0.25, green: 0.68, blue: 1.0),
                accentSecondary: Color(red: 0.55, green: 0.43, blue: 1.0),
                primaryText: Color.white,
                secondaryText: Color(red: 0.78, green: 0.82, blue: 0.91),
                success: Color(red: 0.20, green: 0.85, blue: 0.56),
                warning: Color(red: 1.0, green: 0.74, blue: 0.25),
                danger: Color(red: 1.0, green: 0.36, blue: 0.40),
                preferredColorScheme: .dark
            )
        case .porcelain:
            return LiquidGlassPalette(
                backgroundTop: Color(red: 0.92, green: 0.95, blue: 0.99),
                backgroundBottom: Color(red: 0.86, green: 0.90, blue: 0.97),
                ambientOrbA: Color(red: 0.28, green: 0.62, blue: 1.0).opacity(0.22),
                ambientOrbB: Color(red: 0.40, green: 0.82, blue: 0.86).opacity(0.20),
                cardTint: Color.white.opacity(0.92),
                rimHighlight: Color.white.opacity(0.88),
                accent: Color(red: 0.05, green: 0.46, blue: 0.94),
                accentSecondary: Color(red: 0.28, green: 0.36, blue: 0.88),
                primaryText: Color(red: 0.09, green: 0.11, blue: 0.16),
                secondaryText: Color(red: 0.18, green: 0.24, blue: 0.33),
                success: Color(red: 0.08, green: 0.64, blue: 0.39),
                warning: Color(red: 0.86, green: 0.52, blue: 0.08),
                danger: Color(red: 0.86, green: 0.20, blue: 0.26),
                preferredColorScheme: .light
            )
        case .midnight:
            return LiquidGlassPalette(
                backgroundTop: Color(red: 0.03, green: 0.07, blue: 0.15),
                backgroundBottom: Color(red: 0.04, green: 0.14, blue: 0.24),
                ambientOrbA: Color(red: 0.08, green: 0.76, blue: 0.86).opacity(0.26),
                ambientOrbB: Color(red: 0.18, green: 0.44, blue: 0.95).opacity(0.24),
                cardTint: Color(red: 0.05, green: 0.09, blue: 0.18).opacity(0.90),
                rimHighlight: Color(red: 0.56, green: 0.88, blue: 1.0).opacity(0.36),
                accent: Color(red: 0.16, green: 0.84, blue: 0.92),
                accentSecondary: Color(red: 0.35, green: 0.62, blue: 1.0),
                primaryText: Color.white,
                secondaryText: Color(red: 0.78, green: 0.82, blue: 0.91),
                success: Color(red: 0.22, green: 0.88, blue: 0.62),
                warning: Color(red: 1.0, green: 0.78, blue: 0.30),
                danger: Color(red: 1.0, green: 0.40, blue: 0.44),
                preferredColorScheme: .dark
            )
        }
    }
}

public struct LiquidGlassBackground: View {
    let palette: LiquidGlassPalette

    public init(palette: LiquidGlassPalette) {
        self.palette = palette
    }

    public var body: some View {
        ZStack {
            LinearGradient(
                colors: [palette.backgroundTop, palette.backgroundBottom],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
            Circle()
                .fill(palette.ambientOrbA)
                .frame(width: 320, height: 320)
                .blur(radius: 75)
                .offset(x: -110, y: -220)
            Circle()
                .fill(palette.ambientOrbB)
                .frame(width: 300, height: 300)
                .blur(radius: 85)
                .offset(x: 130, y: 240)
        }
        .ignoresSafeArea()
    }
}

public struct LiquidGlassCard<Content: View>: View {
    let palette: LiquidGlassPalette
    let cornerRadius: CGFloat
    @ViewBuilder let content: () -> Content

    public init(
        palette: LiquidGlassPalette,
        cornerRadius: CGFloat = 24,
        @ViewBuilder content: @escaping () -> Content
    ) {
        self.palette = palette
        self.cornerRadius = cornerRadius
        self.content = content
    }

    public var body: some View {
        content()
            .padding(16)
            .background {
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .fill(.ultraThinMaterial)
                    .overlay(
                        RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                            .fill(palette.cardTint)
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                            .strokeBorder(
                                LinearGradient(
                                    colors: [
                                        palette.rimHighlight,
                                        palette.rimHighlight.opacity(0.14),
                                        palette.rimHighlight.opacity(0.05)
                                    ],
                                    startPoint: .topLeading,
                                    endPoint: .bottomTrailing
                                ),
                                lineWidth: 1.1
                            )
                    )
            }
            .shadow(color: Color.black.opacity(0.18), radius: 18, x: 0, y: 10)
    }
}

public struct GlassBadge: View {
    let text: String
    let tint: Color

    public init(text: String, tint: Color) {
        self.text = text
        self.tint = tint
    }

    public var body: some View {
        Text(text)
            .font(.system(size: 12.5, weight: .semibold))
            .foregroundStyle(tint)
            .padding(.horizontal, 9)
            .padding(.vertical, 4)
            .background(
                Capsule()
                    .fill(tint.opacity(0.22))
                    .overlay(Capsule().strokeBorder(tint.opacity(0.42), lineWidth: 0.8))
            )
    }
}
