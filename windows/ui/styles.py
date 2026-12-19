"""Aviqo v3.0 苹果液态玻璃设计语言（Apple Liquid Glass）多主题样式表。

配色参考 Surge / Shadowrocket / Clash Verge 国际化专业风格：
- Obsidian（深空曜石液态玻璃 · 默认）
- Porcelain（苹果冰瓷液态玻璃 · 浅色）
- Midnight（午夜靛蓝液态玻璃 · Shadowrocket 致敬）

说明：100% 使用本机系统字体栈，不加载任何远程字体或外部 CSS。
"""

from __future__ import annotations

from core.models import ThemeName


THEME_PALETTES: dict[ThemeName, dict[str, str]] = {
    ThemeName.OBSIDIAN: {
        "is_dark": "1",
        "window_grad": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0A0E17, stop:0.55 #0F1524, stop:1 #111827)",
        "sidebar_bg": "rgba(17, 23, 36, 0.96)",
        "glass_top": "rgba(38, 48, 69, 0.93)",
        "glass_bot": "rgba(22, 28, 43, 0.90)",
        "glass_border": "rgba(255, 255, 255, 0.13)",
        "glass_specular": "rgba(255, 255, 255, 0.28)",
        "subtle_bg": "rgba(255, 255, 255, 0.09)",
        "text_primary": "#FFFFFF",
        "text_secondary": "#C7D2E8",
        "text_muted": "#A8B6D1",
        "accent": "#0A84FF",
        "accent_2": "#06B6D4",
        "accent_soft": "rgba(10, 132, 255, 0.22)",
        "green": "#30D158",
        "red": "#FF453A",
        "amber": "#FF9F0A",
        "input_bg": "rgba(12, 17, 28, 0.93)",
        "input_border": "rgba(255, 255, 255, 0.14)",
        "code_bg": "rgba(9, 13, 22, 0.96)",
        "nav_hover": "rgba(255, 255, 255, 0.08)",
        "divider": "rgba(255, 255, 255, 0.09)",
    },
    ThemeName.PORCELAIN: {
        "is_dark": "0",
        "window_grad": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #E6EEF8, stop:0.5 #EFF4FA, stop:1 #F6F8FC)",
        "sidebar_bg": "rgba(241, 245, 251, 0.96)",
        "glass_top": "rgba(255, 255, 255, 0.95)",
        "glass_bot": "rgba(247, 250, 255, 0.92)",
        "glass_border": "rgba(15, 23, 42, 0.09)",
        "glass_specular": "rgba(255, 255, 255, 0.96)",
        "subtle_bg": "rgba(15, 23, 42, 0.045)",
        "text_primary": "#0B1220",
        "text_secondary": "#2F3E55",
        "text_muted": "#46586E",
        "accent": "#007AFF",
        "accent_2": "#0EA5E9",
        "accent_soft": "rgba(0, 122, 255, 0.13)",
        "green": "#16A34A",
        "red": "#E11D48",
        "amber": "#D97706",
        "input_bg": "rgba(255, 255, 255, 0.96)",
        "input_border": "rgba(15, 23, 42, 0.14)",
        "code_bg": "rgba(248, 250, 252, 0.92)",
        "nav_hover": "rgba(15, 23, 42, 0.05)",
        "divider": "rgba(15, 23, 42, 0.08)",
    },
    ThemeName.MIDNIGHT: {
        "is_dark": "1",
        "window_grad": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #080E20, stop:0.55 #0E1733, stop:1 #141B3A)",
        "sidebar_bg": "rgba(13, 21, 46, 0.96)",
        "glass_top": "rgba(33, 47, 86, 0.93)",
        "glass_bot": "rgba(18, 27, 52, 0.90)",
        "glass_border": "rgba(148, 163, 255, 0.18)",
        "glass_specular": "rgba(186, 230, 253, 0.34)",
        "subtle_bg": "rgba(148, 163, 255, 0.08)",
        "text_primary": "#FFFFFF",
        "text_secondary": "#D3DCFF",
        "text_muted": "#B3C0F2",
        "accent": "#6366F1",
        "accent_2": "#22D3EE",
        "accent_soft": "rgba(99, 102, 241, 0.25)",
        "green": "#34D399",
        "red": "#FB7185",
        "amber": "#FBBF24",
        "input_bg": "rgba(10, 16, 36, 0.93)",
        "input_border": "rgba(148, 163, 255, 0.20)",
        "code_bg": "rgba(8, 13, 28, 0.96)",
        "nav_hover": "rgba(148, 163, 255, 0.10)",
        "divider": "rgba(148, 163, 255, 0.12)",
    },
}


def get_palette(theme: ThemeName) -> dict[str, str]:
    return THEME_PALETTES.get(theme, THEME_PALETTES[ThemeName.OBSIDIAN])


def is_dark_theme(theme: ThemeName) -> bool:
    return get_palette(theme)["is_dark"] == "1"


def build_stylesheet(theme: ThemeName = ThemeName.OBSIDIAN) -> str:
    p = get_palette(theme)
    return f"""
    QMainWindow, QDialog {{
        background: {p['window_grad']};
        color: {p['text_primary']};
        font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
        font-size: 14px;
        font-weight: 500;
    }}

    QScrollArea, QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}

    QWidget {{
        color: {p['text_primary']};
        font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
        font-size: 14px;
        font-weight: 500;
    }}

    QMenu {{
        background-color: #141B2D;
        color: #FFFFFF;
        border: 1px solid rgba(255, 255, 255, 0.16);
        border-radius: 10px;
        padding: 6px;
        font-size: 14px;
        font-weight: 500;
    }}

    QMenu::item {{
        background-color: transparent;
        color: #FFFFFF;
        padding: 8px 28px 8px 14px;
        border-radius: 6px;
    }}

    QMenu::item:selected {{
        background-color: rgba(10, 132, 255, 0.35);
        color: #FFFFFF;
    }}

    QMenu::item:disabled {{
        color: #A8B6D1;
    }}

    QMenu::separator {{
        height: 1px;
        background-color: rgba(255, 255, 255, 0.14);
        margin: 5px 10px;
    }}

    #Sidebar {{
        background-color: {p['sidebar_bg']};
        border-right: 1px solid {p['divider']};
    }}

    #BrandTitle {{
        font-size: 19px;
        font-weight: 700;
        color: {p['text_primary']};
        letter-spacing: 0px;
    }}

    #BrandSubtitle {{
        font-size: 12px;
        font-weight: 600;
        color: {p['text_secondary']};
        letter-spacing: 0.2px;
    }}

    QPushButton#NavButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 12px;
        padding: 10px 14px;
        text-align: left;
        font-size: 14px;
        font-weight: 600;
        color: {p['text_secondary']};
    }}

    QPushButton#NavButton:hover {{
        background-color: {p['nav_hover']};
        color: {p['text_primary']};
    }}

    QPushButton#NavButton[active="true"] {{
        background-color: {p['accent_soft']};
        border: 1px solid {p['glass_border']};
        color: {p['text_primary']};
        font-weight: 600;
    }}

    QFrame#Card {{
        background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {p['glass_top']}, stop:1 {p['glass_bot']});
        border: 1px solid {p['glass_border']};
        border-top: 1px solid {p['glass_specular']};
        border-radius: 16px;
    }}

    QFrame#SubtleCard {{
        background-color: {p['subtle_bg']};
        border: 1px solid {p['glass_border']};
        border-radius: 13px;
    }}

    QLabel#PageTitle {{
        font-size: 23px;
        font-weight: 700;
        color: {p['text_primary']};
        letter-spacing: 0px;
    }}

    QLabel#SectionTitle {{
        font-size: 15px;
        font-weight: 600;
        color: {p['text_primary']};
    }}

    QLabel#SecondaryText {{
        font-size: 13px;
        font-weight: 500;
        line-height: 1.45;
        color: {p['text_secondary']};
    }}

    QLabel#MutedText {{
        font-size: 12px;
        font-weight: 500;
        line-height: 1.45;
        color: {p['text_muted']};
    }}

    QLabel#HeroTitle {{
        font-size: 21px;
        font-weight: 700;
        color: {p['text_primary']};
        letter-spacing: 0px;
    }}

    QLabel#MetricValue {{
        font-size: 16px;
        font-weight: 700;
        color: {p['text_primary']};
    }}

    QLabel#GlassPill {{
        background-color: {p['subtle_bg']};
        border: 1px solid {p['glass_border']};
        border-radius: 10px;
        padding: 4px 10px;
        font-size: 12px;
        font-weight: 600;
        color: {p['text_secondary']};
    }}

    QLabel#GlassPill[tone="active"] {{
        background-color: {p['accent_soft']};
        border: 1px solid {p['accent']};
        color: {p['text_primary']};
    }}

    QLabel#GlassPill[tone="success"] {{
        background-color: rgba(48, 209, 88, 0.18);
        border: 1px solid {p['green']};
        color: {p['green']};
    }}

    QLabel#GlassPill[tone="warn"] {{
        background-color: rgba(255, 159, 10, 0.18);
        border: 1px solid {p['amber']};
        color: {p['amber']};
    }}

    QLabel#GlassPill[tone="danger"] {{
        background-color: rgba(255, 69, 58, 0.20);
        border: 1px solid {p['red']};
        color: {p['red']};
    }}

    QPushButton {{
        background-color: {p['subtle_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['glass_border']};
        border-top: 1px solid {p['glass_specular']};
        border-radius: 10px;
        padding: 8px 14px;
        font-size: 14px;
        font-weight: 600;
    }}

    QPushButton:hover {{
        background-color: {p['nav_hover']};
    }}

    QPushButton:disabled {{
        color: {p['text_muted']};
    }}

    QPushButton#PrimaryButton {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['accent']}, stop:1 {p['accent_2']});
        color: #FFFFFF;
        border: 1px solid rgba(255, 255, 255, 0.28);
        border-radius: 11px;
        padding: 9px 18px;
        font-size: 14px;
        font-weight: 600;
    }}

    QPushButton#PrimaryButton:hover {{
        border: 1px solid rgba(255, 255, 255, 0.55);
    }}

    QPushButton#ConnectButton {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['accent']}, stop:1 {p['accent_2']});
        color: #FFFFFF;
        border: 1px solid rgba(255, 255, 255, 0.35);
        border-radius: 20px;
        padding: 12px 30px;
        font-size: 15px;
        font-weight: 700;
        min-width: 138px;
    }}

    QPushButton#ConnectButton[connected="true"] {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['red']}, stop:1 #EC4899);
    }}

    QPushButton#DangerButton {{
        background-color: transparent;
        color: {p['red']};
        border: 1px solid {p['glass_border']};
        border-radius: 10px;
        padding: 7px 14px;
        font-weight: 500;
    }}

    QPushButton#DangerButton:hover {{
        background-color: rgba(255, 69, 58, 0.14);
        border-color: {p['red']};
    }}

    QPushButton#SegmentButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 9px;
        padding: 7px 14px;
        font-size: 13px;
        font-weight: 600;
        color: {p['text_secondary']};
    }}

    QPushButton#SegmentButton:hover {{
        color: {p['text_primary']};
    }}

    QPushButton#SegmentButton[selected="true"] {{
        background-color: {p['accent_soft']};
        color: {p['text_primary']};
        font-weight: 600;
        border: 1px solid {p['glass_specular']};
    }}

    QFrame#SegmentContainer {{
        background-color: {p['subtle_bg']};
        border: 1px solid {p['glass_border']};
        border-radius: 11px;
        padding: 3px;
    }}

    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit {{
        background-color: {p['input_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['input_border']};
        border-radius: 9px;
        padding: 7px 10px;
        font-size: 14px;
        font-weight: 500;
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
    }}

    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{
        border: 1.5px solid {p['accent']};
    }}

    QComboBox QAbstractItemView {{
        background-color: {p['input_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['glass_border']};
        selection-background-color: {p['accent_soft']};
    }}

    QPlainTextEdit#CodeView {{
        background-color: {p['code_bg']};
        border: 1px solid {p['glass_border']};
        border-radius: 12px;
        font-family: "SF Mono", "Cascadia Mono", "Consolas", "Courier New", monospace;
        font-size: 13px;
        line-height: 1.5;
        padding: 10px;
    }}

    QTableWidget {{
        background-color: {p['input_bg']};
        border: 1px solid {p['glass_border']};
        border-radius: 14px;
        gridline-color: {p['divider']};
        selection-background-color: {p['accent_soft']};
        selection-color: {p['text_primary']};
        outline: none;
    }}

    QTableWidget::item {{
        padding: 9px 10px;
        border-bottom: 1px solid {p['divider']};
    }}

    QHeaderView::section {{
        background-color: {p['subtle_bg']};
        color: {p['text_secondary']};
        font-weight: 600;
        font-size: 13px;
        border: none;
        border-bottom: 1px solid {p['divider']};
        padding: 8px 10px;
    }}

    QProgressBar#QuotaBar {{
        background-color: {p['subtle_bg']};
        border: 1px solid {p['glass_border']};
        border-radius: 5px;
        height: 8px;
        text-align: center;
    }}

    QProgressBar#QuotaBar::chunk {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p['accent']}, stop:1 {p['accent_2']});
        border-radius: 4px;
    }}

    QProgressBar#QuotaBar[level="warning"]::chunk {{
        background-color: {p['amber']};
    }}

    QProgressBar#QuotaBar[level="tripped"]::chunk {{
        background-color: {p['red']};
    }}

    QCheckBox {{
        spacing: 8px;
        font-size: 14px;
        font-weight: 500;
        color: {p['text_primary']};
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 8px;
        margin: 2px;
    }}

    QScrollBar::handle:vertical {{
        background: {p['text_muted']};
        border-radius: 4px;
        min-height: 28px;
    }}

    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}

    QScrollBar:horizontal {{
        background: transparent;
        height: 8px;
        margin: 2px;
    }}

    QScrollBar::handle:horizontal {{
        background: {p['text_muted']};
        border-radius: 4px;
        min-width: 28px;
    }}

    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}
    """
