"""JOVQO VPN 设计系统（v4.3.2 可切换主题，与官网配色统一）。

- 浅色高级（默认）：暖白内容区 #F7F8F7 + 深墨侧栏 #161A18 + 松青 #0F766E 点缀
  （青绿只在主按钮/选中淡底 #EEF6F4/协议胶囊/延迟彩点，不大面积填充）
- 石板灰 · 紫点缀：灰阶为主，紫只在主按钮/选中/当前标签
- 深色高级：中性炭灰（不偏蓝）+ 青绿点缀，选中行淡底
三级文字灰阶、取消全局粗体；100% 系统字体，不加载远程字体。
"""

from __future__ import annotations

from core.models import ThemeName

import sys as _sys
from pathlib import Path as _Path


def _check_icon_url() -> str:
    base = _Path(getattr(_sys, '_MEIPASS', _Path(__file__).resolve().parent.parent))
    return (base / 'assets' / 'check.png').as_posix()


THEME_PALETTES: dict[ThemeName, dict[str, str]] = {
    # A 浅色高级（默认，与官网示意图同配色）：深墨侧栏 + 暖白内容 + 松青点缀
    ThemeName.PORCELAIN: {
        "is_dark": "0",
        "window_grad": "#F7F8F7",
        "sidebar_bg": "#161A18",
        "sidebar_text": "#EEF2F0", "sidebar_secondary": "#A7B3AD",
        "sidebar_muted": "#8B968F", "sidebar_hover": "#202623",
        "sidebar_active_bg": "#262D2A", "sidebar_accent": "#5EC4B8",
        "sidebar_border": "#2A312E", "sidebar_card_bg": "#1A1F1D",
        "glass_top": "#FFFFFF", "glass_bot": "#FFFFFF",
        "glass_border": "#E1E6E2", "glass_specular": "#FFFFFF",
        "subtle_bg": "#EEF1EF",
        "text_primary": "#161A18", "text_secondary": "#4C5651", "text_muted": "#7C8781",
        "accent": "#0F766E", "accent_2": "#0B5A54", "on_accent": "#FFFFFF",
        "accent_soft": "#EEF6F4",
        "capsule_bg": "#E6F2F0", "capsule_text": "#0B5A54",
        "green": "#16A34A", "red": "#B91C1C", "amber": "#D97706",
        "input_bg": "#FFFFFF", "input_border": "#C4CDC8", "code_bg": "#FBFCFB",
        "nav_hover": "#EEF1EF", "divider": "#E1E6E2",
    },
    # C 石板灰 + 少量紫点缀（浅色侧栏，维持原样）
    ThemeName.MIDNIGHT: {
        "is_dark": "0",
        "window_grad": "#F8FAFC",
        "sidebar_bg": "#F1F5F9",
        "sidebar_text": "#0F172A", "sidebar_secondary": "#475569",
        "sidebar_muted": "#64748B", "sidebar_hover": "#E8EEF5",
        "sidebar_active_bg": "#EDE9FE", "sidebar_accent": "#6D28D9",
        "sidebar_border": "#E2E8F0", "sidebar_card_bg": "#FFFFFF",
        "glass_top": "#FFFFFF", "glass_bot": "#FFFFFF",
        "glass_border": "#E2E8F0", "glass_specular": "#FFFFFF",
        "subtle_bg": "#F1F5F9",
        "text_primary": "#0F172A", "text_secondary": "#475569", "text_muted": "#64748B",
        "accent": "#6D28D9", "accent_2": "#6D28D9", "on_accent": "#FFFFFF",
        "accent_soft": "#EDE9FE",
        "capsule_bg": "#EDE9FE", "capsule_text": "#6D28D9",
        "green": "#15803D", "red": "#DC2626", "amber": "#B45309",
        "input_bg": "#FFFFFF", "input_border": "#CBD5E1", "code_bg": "#F8FAFC",
        "nav_hover": "#E8EEF5", "divider": "#E2E8F0",
    },
    # B 深色高级：中性炭灰（不偏蓝）+ 青绿点缀，选中行淡底不填满绿
    ThemeName.OBSIDIAN: {
        "is_dark": "1",
        "window_grad": "#171918",
        "sidebar_bg": "#101211",
        "sidebar_text": "#EEF2F0", "sidebar_secondary": "#A7B3AD",
        "sidebar_muted": "#7C8781", "sidebar_hover": "#1E2220",
        "sidebar_active_bg": "#262C2A", "sidebar_accent": "#5EC4B8",
        "sidebar_border": "#2A2F2D", "sidebar_card_bg": "#171918",
        "glass_top": "#1E2120", "glass_bot": "#1B1E1D",
        "glass_border": "#2E3331", "glass_specular": "#2E3331",
        "subtle_bg": "#232726",
        "text_primary": "#EEF2F0", "text_secondary": "#A7B3AD", "text_muted": "#7C8781",
        "accent": "#14B8A6", "accent_2": "#0F766E", "on_accent": "#04211D",
        "accent_soft": "#17302C",
        "capsule_bg": "#17302C", "capsule_text": "#5EC4B8",
        "green": "#34D399", "red": "#F87171", "amber": "#FBBF24",
        "input_bg": "#1B1E1D", "input_border": "#343A37", "code_bg": "#101211",
        "nav_hover": "#232726", "divider": "#2A2F2D",
    },
}


def get_palette(theme: ThemeName) -> dict[str, str]:
    return THEME_PALETTES.get(theme, THEME_PALETTES[ThemeName.PORCELAIN])


def is_dark_theme(theme: ThemeName) -> bool:
    return get_palette(theme)["is_dark"] == "1"


def build_stylesheet(theme: ThemeName = ThemeName.PORCELAIN, font_scale: float = 1.0) -> str:
    p = get_palette(theme)
    css = f"""
    QMainWindow, QDialog {{
        background: {p['window_grad']};
        color: {p['text_primary']};
        font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif;
        font-size: 15px;
        font-weight: 400;
    }}

    QScrollArea, QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}

    QWidget {{
        color: {p['text_primary']};
        font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif;
        font-size: 15px;
        font-weight: 400;
    }}

    QMenu {{
        background-color: {p['input_bg']};
        color: {p['text_primary']};
        border: 1px solid {p['glass_border']};
        border-radius: 10px;
        padding: 6px;
        font-size: 15px;
        font-weight: 400;
    }}

    QMenu::item {{
        background-color: transparent;
        color: {p['text_primary']};
        padding: 8px 28px 8px 14px;
        border-radius: 6px;
    }}

    QMenu::item:selected {{
        background-color: {p['accent_soft']};
        color: {p['text_primary']};
    }}

    QMenu::item:disabled {{
        color: {p['text_muted']};
    }}

    QMenu::separator {{
        height: 1px;
        background-color: {p['divider']};
        margin: 5px 10px;
    }}

    #Sidebar {{
        background-color: {p['sidebar_bg']};
        border-right: 1px solid {p['sidebar_border']};
    }}

    #BrandTitle {{
        font-size: 19px;
        font-weight: 700;
        color: {p['text_primary']};
        letter-spacing: 0px;
    }}

    #BrandSubtitle {{
        font-size: 14px;
        font-weight: 400;
        color: {p['text_secondary']};
        letter-spacing: 0.2px;
    }}

    QPushButton#NavButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 12px;
        padding: 10px 14px;
        text-align: left;
        font-size: 15px;
        font-weight: 400;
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
        font-weight: 400;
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
        font-size: 16px;
        font-weight: 600;
        color: {p['text_primary']};
    }}

    QLabel#SecondaryText {{
        font-size: 15px;
        font-weight: 400;
        line-height: 1.45;
        color: {p['text_secondary']};
    }}

    QLabel#MutedText {{
        font-size: 14px;
        font-weight: 400;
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
        padding: 6px 14px;
        font-size: 14px;
        font-weight: 400;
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
        border-radius: 9px;
        padding: 7px 10px;
        font-size: 14px;
        font-weight: 400;
    }}

    QPushButton:hover {{
        background-color: {p['nav_hover']};
    }}

    QPushButton:pressed {{
        background-color: {p['accent_soft']};
        border: 1px solid {p['accent']};
    }}

    QPushButton#NavButton:pressed {{
        background-color: {p['accent_soft']};
        color: {p['text_primary']};
    }}

    QPushButton#PrimaryButton:pressed, QPushButton#ConnectButton:pressed {{
        border: 1px solid rgba(255, 255, 255, 0.85);
    }}

    QPushButton#SegmentButton:pressed {{
        background-color: {p['accent_soft']};
        color: {p['text_primary']};
    }}

    QPushButton:disabled {{
        color: {p['text_muted']};
    }}

    QPushButton#PrimaryButton {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['accent']}, stop:1 {p['accent_2']});
        color: {p['on_accent']};
        border: 1px solid rgba(255, 255, 255, 0.28);
        border-radius: 11px;
        padding: 9px 18px;
        font-size: 15px;
        font-weight: 400;
    }}

    QPushButton#PrimaryButton:hover {{
        border: 1px solid rgba(255, 255, 255, 0.55);
    }}

    QPushButton#ConnectButton {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['accent']}, stop:1 {p['accent_2']});
        color: {p['on_accent']};
        border: 1px solid rgba(255, 255, 255, 0.35);
        border-radius: 20px;
        padding: 12px 30px;
        font-size: 16px;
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
        font-size: 15px;
        font-weight: 400;
    }}

    QPushButton#DangerButton:hover {{
        background-color: rgba(255, 69, 58, 0.14);
        border-color: {p['red']};
    }}

    QPushButton#SegmentButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 9px;
        padding: 8px 14px;
        font-size: 15px;
        font-weight: 400;
        color: {p['text_secondary']};
    }}

    QPushButton#SegmentButton:hover {{
        color: {p['text_primary']};
    }}

    QPushButton#SegmentButton[selected="true"] {{
        background-color: {p['accent_soft']};
        color: {p['text_primary']};
        font-weight: 400;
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
        font-size: 15px;
        font-weight: 400;
        selection-background-color: {p['accent']};
        selection-color: #FFFFFF;
        placeholder-text-color: {p['text_muted']};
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
        font-size: 14px;
        font-weight: 400;
        line-height: 1.5;
        padding: 10px;
    }}

    QTableWidget QTableCornerButton::section {{
        background-color: {p['input_bg']};
        border: none;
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
        padding: 4px 10px;
        font-size: 14px;
        font-weight: 400;
        border-bottom: 1px solid {p['divider']};
    }}

    QHeaderView::section {{
        background-color: {p['input_bg']};
        color: {p['text_secondary']};
        font-weight: 400;
        font-size: 15px;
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
        font-size: 15px;
        font-weight: 400;
        color: {p['text_primary']};
    }}

    QCheckBox::indicator {{
        width: 18px;
        height: 18px;
        border-radius: 5px;
        border: 1.5px solid {p['input_border']};
        background: {p['input_bg']};
    }}

    QCheckBox::indicator:hover {{
        border-color: {p['accent']};
    }}

    QCheckBox::indicator:checked {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['accent']}, stop:1 {p['accent_2']});
        border-color: {p['accent']};
        image: url("{_check_icon_url()}");
    }}

    QCheckBox::indicator:disabled {{
        background: {p['subtle_bg']};
        border-color: {p['divider']};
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

    #VersionBadge {{
        background-color: {p['subtle_bg']};
        border: 1px solid {p['glass_border']};
        border-radius: 6px; padding: 1px 7px;
        font-size: 11px; font-weight: 500; color: {p['text_muted']};
    }}
    QPushButton#LangButton, QPushButton#ThemeButton {{
        background-color: transparent; border: 1px solid transparent;
        border-radius: 8px; padding: 6px 12px; text-align: left;
        font-size: 13px; font-weight: 400; color: {p['text_muted']};
    }}
    QPushButton#LangButton:hover, QPushButton#ThemeButton:hover {{
        background-color: {p['nav_hover']}; color: {p['text_secondary']};
    }}
    QFrame#SidebarDivider {{ background-color: {p['divider']}; max-height: 1px; border: none; }}
    QLabel#PageSubtitle {{ font-size: 13px; font-weight: 400; color: {p['text_muted']}; }}
    QLabel#StatusPill {{
        background-color: {p['accent_soft']}; border: 1px solid {p['glass_border']};
        border-radius: 14px; padding: 4px 12px;
        font-size: 12px; font-weight: 500; color: {p['text_secondary']};
    }}
    QLabel#ProtocolCapsule {{
        background-color: {p['capsule_bg']}; border: 1px solid {p['glass_border']}; border-radius: 6px; padding: 2px 8px;
        font-size: 11px; font-weight: 600; color: {p['capsule_text']};
    }}
    QLabel#LatencyLabel {{ font-size: 14px; font-weight: 400; color: {p['text_primary']}; padding-left: 10px; }}
    QLabel#NodeFooter {{ font-size: 12px; font-weight: 400; color: {p['text_muted']}; }}
    QTableWidget::item:selected {{
        background-color: {p['accent_soft']};
        color: {p['text_primary']};
        border: none;
    }}
    QRadioButton {{ spacing: 4px; font-weight: 400; color: {p['text_secondary']}; }}
    QRadioButton::indicator {{
        width: 12px; height: 12px; border-radius: 7px;
        border: 1.5px solid {p['input_border']}; background: {p['input_bg']};
    }}
    QRadioButton::indicator:checked {{
        border: 1.5px solid {p['accent']}; background: {p['accent']};
    }}
    QPushButton#NavButton {{ font-weight: 500; }}
    QPushButton#NavButton[active="true"] {{
        border-left: 3px solid {p['accent']};
        color: {p['accent']}; font-weight: 600;
    }}

    /* ---- 侧栏专属配色（浅色主题为深墨侧栏，文字/图标走 sidebar_*） ---- */
    #Sidebar QLabel#BrandTitle {{ color: {p['sidebar_text']}; }}
    #Sidebar #VersionBadge {{
        background-color: {p['sidebar_card_bg']}; border: 1px solid {p['sidebar_border']};
        color: {p['sidebar_muted']};
    }}
    #Sidebar QPushButton#NavButton {{ color: {p['sidebar_secondary']}; }}
    #Sidebar QPushButton#NavButton:hover {{
        background-color: {p['sidebar_hover']}; color: {p['sidebar_text']};
    }}
    #Sidebar QPushButton#NavButton[active="true"] {{
        background-color: {p['sidebar_active_bg']};
        border: 1px solid {p['sidebar_border']};
        border-left: 3px solid {p['sidebar_accent']};
        color: {p['sidebar_text']}; font-weight: 600;
    }}
    #Sidebar QFrame#Card {{
        background: {p['sidebar_card_bg']};
        border: 1px solid {p['sidebar_border']};
    }}
    #Sidebar QLabel#SecondaryText {{ color: {p['sidebar_secondary']}; }}
    #Sidebar QLabel#MutedText {{ color: {p['sidebar_muted']}; }}
    #Sidebar QFrame#SidebarDivider {{ background-color: {p['sidebar_border']}; }}
    #Sidebar QPushButton#LangButton, #Sidebar QPushButton#ThemeButton {{
        color: {p['sidebar_muted']};
    }}
    #Sidebar QPushButton#LangButton:hover, #Sidebar QPushButton#ThemeButton:hover {{
        background-color: {p['sidebar_hover']}; color: {p['sidebar_text']};
    }}
    """
    if font_scale and abs(font_scale - 1.0) > 0.01:
        # 大字模式：只放大字号，不动布局尺寸/圆角
        import re as _re
        css = _re.sub(r"font-size: (\d+)px",
                      lambda m: f"font-size: {round(int(m.group(1)) * font_scale)}px", css)
    return css
