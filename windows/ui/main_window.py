"""Aviqo v4.0 苹果液态玻璃旗舰主窗口（作者：K总）。

全量功能：
- 苹果液态玻璃 3 主题 + Windows 11 DWM 原生毛玻璃 + 页面淡入过渡动画
- 双核心引擎（Xray-core + sing-box）支持 6 大协议：VLESS+REALITY+Vision / VMess / Trojan / Shadowsocks / Hysteria2 / TUIC
- 负载均衡（leastPing/roundRobin/random）+ 故障转移（主备高可用）+ 节点延迟高自动切换 + 断线指数退避自动重连
- 扫一扫导入节点二维码（屏幕截屏 / 图片文件 / 本地摄像头三合一离线扫码）+ 剪贴板智能批量导入 + 离线二维码分享
- TUN 虚拟网卡模式 + Windows 系统代理 + 局域网共享（含可选账户认证）
- Kill Switch 防火墙断线锁死保护 + DNS 防泄漏 DoH 加固与一键检测 + 配置加密存储（DPAPI / AES-256-GCM）+ 自动备份与 SHA-256 校验恢复
- 流量统计（上传/下载/总计）+ 流量熔断提醒 + 连接时长 + 一键测出口 IP + 节点订阅 + 规则订阅 + 开机自启 + 全局快捷键 + 快捷方式
"""

from __future__ import annotations

from ctypes import wintypes
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time

from PySide6.QtCore import QAbstractNativeEventFilter, QEasingCurve, QEvent, QObject, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.auto_switch import AutoSwitchPolicy
from core.autostart import AutostartManager
from core.backup import BackupInfo, BackupManager
from core.crypto_store import CryptoStorageError, is_dpapi_supported
from core.dns_leak import DnsLeakReport, run_dns_leak_test
from core.exit_ip import query_exit_ip
from core.hotkey import WM_HOTKEY, WindowsGlobalHotkey
from core.kill_switch import KillSwitchManager
from core.lan_share import check_port_available, detect_lan_ipv4_addresses
from core.latency import (
    find_fastest_node,
    measure_nodes_tcp_batch,
    measure_proxy_http_latency,
    measure_tcp_latency,
    sort_nodes_by_latency,
)
from core.log_store import LogEntry, LogStore
from core.models import (
    APP_AUTHOR,
    APP_NAME,
    APP_VERSION,
    PRESET_EXIT_IP_URLS,
    PRESET_HOTKEYS,
    AppSettings,
    BalancerMode,
    BreakerAction,
    ExitIpInfo,
    LatencyMode,
    LatencyResult,
    PoolStrategy,
    ProxyNode,
    RoutingMode,
    RuleSubscriptionItem,
    SubscriptionItem,
    ThemeName,
    TrafficSnapshot,
    TunEngine,
    format_bytes,
)
from core.paths import AppPaths
from core.qr_scanner import QrScanError, decode_qr_from_camera, decode_qr_from_image_file
from core.reconnect import ReconnectManager
from core.rule_subscription import (
    RuleSubscriptionError,
    fetch_rule_subscription_text,
    parse_rule_list_content,
)
from core.shortcuts import ShortcutManager
from core.singbox_config import generate_singbox_config
from core.storage import LocalConfigStore
from core.subscription import SubscriptionError, fetch_subscription_text, parse_subscription_content
from core.system_proxy import SystemProxyManager
from core.traffic_guard import QuotaStatus, TrafficGuard
from core.tun_mode import Tun2SocksRunner, check_tun_readiness, is_windows_admin, relaunch_as_admin
from core.uri_parser import ProxyUriError, build_proxy_uri, parse_clipboard_nodes, parse_proxy_uri
from core.xray_config import generate_xray_config, inspect_assets
from core.xray_runner import XrayRunner
from core.xray_stats import TrafficStatsCollector
from ui.glass_effects import apply_windows_liquid_glass
from ui.i18n import retranslate as _i18n_retranslate
from ui.i18n import translate as _i18n_translate
from ui.node_dialog import NodeEditDialog
from ui.qr_dialog import QrShareDialog
from ui.rule_subscription_dialog import RuleSubscriptionManagerDialog
from ui.styles import build_stylesheet, is_dark_theme
from ui.subscription_dialog import SubscriptionManagerDialog
from ui.widgets import (
    AppleToggleSwitch,
    BreathingStatusOrb,
    GlassBadge,
    LiquidGlassCard,
    MetricCard,
    TrafficSummaryCard,
    create_app_icon,
)


def _format_duration(seconds: int) -> str:
    sec = max(0, int(seconds))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


class _WinHotkeyEventFilter(QAbstractNativeEventFilter):
    def __init__(self, hotkey_id: int, callback) -> None:
        super().__init__()
        self._hotkey_id = hotkey_id
        self._callback = callback

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        if sys.platform == "win32" and event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                    self._callback()
                    return True, 0
            except Exception:
                pass
        return False, 0


class _BridgeSignals(QObject):
    log_added = Signal(object)
    latency_ready = Signal(object)
    batch_latency_done = Signal()
    xray_unexpected_exit = Signal(int)
    traffic_updated = Signal(object)
    exit_ip_ready = Signal(object)
    dns_leak_ready = Signal(object)
    camera_qr_ready = Signal(object, str)
    subscription_updated = Signal(str, object, int, str)
    rule_sub_updated = Signal(str, object, object, int, str)
    auto_switch_probe_done = Signal(object)


class MainWindow(QMainWindow):
    """Aviqo v4.0 液态玻璃旗舰主界面（作者：K总）。"""

    def __init__(
        self,
        paths: AppPaths,
        store: LocalConfigStore,
        proxy_manager: SystemProxyManager,
        kill_switch: KillSwitchManager,
        backup_manager: BackupManager,
        log_store: LogStore,
    ) -> None:
        super().__init__()
        self._paths = paths
        self._store = store
        self._proxy_manager = proxy_manager
        self._kill_switch = kill_switch
        self._backup_manager = backup_manager
        self._log_store = log_store

        self._autostart = AutostartManager(app_dir=self._paths.app_dir)
        self._shortcuts = ShortcutManager(app_dir=self._paths.app_dir, icon_ico=self._paths.icon_ico)
        self._hotkey = WindowsGlobalHotkey()
        self._hotkey_filter = _WinHotkeyEventFilter(self._hotkey.hotkey_id, self._on_global_hotkey_pressed)
        self._tun_runner = Tun2SocksRunner(log_store=self._log_store)

        self._signals = _BridgeSignals()
        self._signals.log_added.connect(self._on_log_entry_ui)
        self._signals.latency_ready.connect(self._on_latency_result_ui)
        self._signals.batch_latency_done.connect(self._on_batch_latency_done_ui)
        self._signals.xray_unexpected_exit.connect(self._on_xray_unexpected_exit_ui)
        self._signals.traffic_updated.connect(self._on_traffic_updated_ui)
        self._signals.exit_ip_ready.connect(self._on_exit_ip_ready_ui)
        self._signals.dns_leak_ready.connect(self._on_dns_leak_ready_ui)
        self._signals.camera_qr_ready.connect(self._on_camera_qr_ready_ui)
        self._signals.subscription_updated.connect(self._on_subscription_updated_ui)
        self._signals.rule_sub_updated.connect(self._on_rule_sub_updated_ui)
        self._signals.auto_switch_probe_done.connect(self._on_auto_switch_probe_done_ui)

        self._log_store.add_listener(lambda entry: self._signals.log_added.emit(entry))

        self._runner = XrayRunner(
            runtime_config_path=self._paths.config_dir / "core.runtime.json",
            log_store=self._log_store,
            on_unexpected_exit=lambda code: self._signals.xray_unexpected_exit.emit(code),
        )

        self._settings: AppSettings = self._store.load_settings()
        self._lang = "en" if getattr(self._settings, "language", "zh") == "en" else "zh"
        self._backup_manager.set_max_backups(self._settings.max_backups)
        self._nodes: list[ProxyNode] = self._store.load_nodes()
        self._subscriptions: list[SubscriptionItem] = self._store.load_subscriptions()
        self._rule_subs: list[RuleSubscriptionItem] = self._store.load_rule_subscriptions()
        self._backups_cache: list[BackupInfo] = []

        hist_up, hist_down = self._store.load_traffic_totals()
        self._stats_collector = TrafficStatsCollector(initial_total_up=hist_up, initial_total_down=hist_down)
        self._traffic_guard = TrafficGuard(
            quota_gb=self._settings.traffic_quota_gb,
            warn_percent=self._settings.traffic_warn_percent,
            action=self._settings.get_breaker_action(),
        )
        self._auto_switch = AutoSwitchPolicy(
            threshold_ms=self._settings.auto_switch_threshold_ms,
            consecutive_triggers=self._settings.auto_switch_consecutive,
            min_gain_ms=self._settings.auto_switch_min_gain_ms,
        )
        self._reconnect = ReconnectManager(
            enabled=self._settings.auto_reconnect_enabled,
            max_retries=self._settings.auto_reconnect_max_retries,
        )

        self._traffic_polling = False
        self._sub_auto_batch_remaining = 0  # 订阅自动更新批次未完成份数（0=无批次）
        self._sub_auto_batch_ok = 0
        self._sub_auto_batch_fail = 0
        self._auto_switch_probing = False
        self._reconnecting_state = False
        self._reconnect_generation = 0
        self._tun_active = False

        self._latencies: dict[str, LatencyResult] = {}
        self._visible_nodes: list[ProxyNode] = []
        self._connected_at: float | None = None
        self._last_exit_ip: ExitIpInfo | None = None
        self._log_filter = "ALL"
        self._force_quit = False
        self._shutdown_done = False
        self._page_fade_anim: QPropertyAnimation | None = None

        if not self._get_selected_node() and self._nodes:
            self._settings.selected_node_id = self._nodes[0].id
            self._store.save_settings(self._settings)

        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION} · 作者：{APP_AUTHOR}")
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(980, max(760, avail.width() - 40))
            h = min(640, max(540, avail.height() - 40))
            self.resize(w, h)
            self.setMinimumSize(min(900, w), min(600, h))
            self.move(max(avail.x(), min(avail.x() + (avail.width() - w) // 2, avail.x() + avail.width() - w)), max(avail.y(), min(avail.y() + (avail.height() - h) // 2, avail.y() + avail.height() - h)))
        else:
            self.resize(980, 640)
            self.setMinimumSize(900, 600)
        self.setWindowIcon(create_app_icon(connected=False, ico_path=self._paths.icon_ico))
        self._centered_once = False

        self._init_ui()
        self._init_tray()
        self._init_timers()
        self._apply_theme(self._settings.get_theme())
        self._refresh_all_views()
        self._apply_language()
        _app_for_lang = QApplication.instance()
        if _app_for_lang is not None:
            _app_for_lang.installEventFilter(self)
        self._lang_timer = QTimer(self)
        self._lang_timer.setInterval(800)
        self._lang_timer.timeout.connect(self._retranslate_dynamic)
        self._lang_timer.start()

        app = QApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self._hotkey_filter)
        self._apply_global_hotkey(self._settings.global_hotkey, silent=True)

        # 启动时脏退出恢复（系统代理 + Kill Switch 防火墙规则）
        rec_proxy = self._proxy_manager.recover_from_dirty_exit()
        if rec_proxy:
            self._log_store.append(rec_proxy, source="CLIENT", level="WARN")
        rec_ks = self._kill_switch.recover_from_dirty_exit()
        if rec_ks:
            self._log_store.append(rec_ks, source="CLIENT", level="WARN")

        self._log_store.append(
            f"{APP_NAME} v{APP_VERSION}（作者：{APP_AUTHOR}）已就绪 · 多协议 · 零联网上报。",
            source="CLIENT",
            level="INFO",
        )
        # 订阅自动更新：启动后延迟检查（距上次超过间隔立即更新），之后每分钟巡检到期
        QTimer.singleShot(3000, self._check_subscription_auto_update)

    # ------------------------------------------------------------------
    # UI 构建（6 大液态玻璃导航页）
    # ------------------------------------------------------------------
    def _init_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar())

        self._pages = QStackedWidget()
        self._pages.addWidget(self._build_dashboard_page())
        self._pages.addWidget(self._build_nodes_page())
        self._pages.addWidget(self._build_routing_page())
        self._pages.addWidget(self._build_security_page())
        self._pages.addWidget(self._build_logs_page())
        self._pages.addWidget(self._build_settings_page())
        root.addWidget(self._pages, 1)

        self._switch_page(0, animate=False)

    def _init_timers(self) -> None:
        self._uptime_timer = QTimer(self)
        self._uptime_timer.setInterval(1000)
        self._uptime_timer.timeout.connect(self._tick_uptime)

        self._traffic_timer = QTimer(self)
        self._traffic_timer.setInterval(2000)
        self._traffic_timer.timeout.connect(self._poll_traffic_async)

        self._auto_switch_timer = QTimer(self)
        self._auto_switch_timer.setInterval(max(15, self._settings.auto_switch_interval_sec) * 1000)
        self._auto_switch_timer.timeout.connect(self._run_auto_switch_probe)

        self._sub_auto_timer = QTimer(self)
        self._sub_auto_timer.setInterval(60 * 1000)
        self._sub_auto_timer.timeout.connect(self._check_subscription_auto_update)
        self._sub_auto_timer.start()

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(232)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(14, 22, 14, 16)
        layout.setSpacing(5)

        brand_box = QVBoxLayout()
        brand_box.setSpacing(2)
        title = QLabel(f"{APP_NAME}  v{APP_VERSION}")
        title.setObjectName("BrandTitle")
        subtitle = QLabel(f"Liquid Glass · 作者：{APP_AUTHOR}")
        subtitle.setObjectName("BrandSubtitle")
        brand_box.addWidget(title)
        brand_box.addWidget(subtitle)
        layout.addLayout(brand_box)
        layout.addSpacing(12)

        self._nav_buttons: list[QPushButton] = []
        nav_items = [
            ("◉  控制中心", 0),
            ("◈  节点与订阅", 1),
            ("❖  分流与均衡", 2),
            ("🛡  安全与备份", 3),
            ("▤  实时日志", 4),
            ("⚙  偏好设置", 5),
        ]
        for label, idx in nav_items:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, page_idx=idx: self._switch_page(page_idx))
            self._nav_buttons.append(btn)
            layout.addWidget(btn)

        layout.addSpacing(10)
        self._lang_btn = QPushButton("🌐 中文 · EN")
        self._lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lang_btn.setToolTip("切换界面语言 / Switch language")
        self._lang_btn.clicked.connect(self._toggle_language)
        layout.addWidget(self._lang_btn)

        layout.addStretch(1)

        status_card = LiquidGlassCard()
        sc_layout = QVBoxLayout(status_card)
        sc_layout.setContentsMargins(12, 10, 12, 10)
        sc_layout.setSpacing(4)

        self._sidebar_core_lbl = QLabel("双核心：检测中")
        self._sidebar_core_lbl.setObjectName("SecondaryText")
        self._sidebar_geo_lbl = QLabel("Geo / TUN：检测中")
        self._sidebar_geo_lbl.setObjectName("MutedText")
        privacy_lbl = QLabel("✓ 零联网上报 · 可审计")
        privacy_lbl.setObjectName("MutedText")
        sc_layout.addWidget(self._sidebar_core_lbl)
        sc_layout.addWidget(self._sidebar_geo_lbl)
        sc_layout.addWidget(privacy_lbl)
        layout.addWidget(status_card)

        self._theme_btn = QPushButton("切换液态玻璃配色")
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.clicked.connect(self._cycle_theme)
        layout.addWidget(self._theme_btn)

        return sidebar

    def _build_dashboard_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 20, 26, 22)
        layout.setSpacing(12)

        header_row = QHBoxLayout()
        header = QLabel("控制中心")
        header.setObjectName("PageTitle")
        self._badge_proxy = GlassBadge("SYS PROXY", "neutral")
        self._badge_tun = GlassBadge("TUN", "neutral")
        self._badge_ks = GlassBadge("KILL SWITCH", "neutral")
        self._badge_dns = GlassBadge("DNS SHIELD", "neutral")
        self._badge_lan = GlassBadge("LAN", "neutral")
        self._badge_pool = GlassBadge("SINGLE", "neutral")
        self._uptime_pill = GlassBadge("⏱ 00:00:00", "neutral")

        header_row.addWidget(header)
        header_row.addSpacing(6)
        for b in (self._badge_proxy, self._badge_tun, self._badge_ks, self._badge_dns, self._badge_lan, self._badge_pool):
            header_row.addWidget(b)
        header_row.addStretch(1)
        header_row.addWidget(self._uptime_pill)
        layout.addLayout(header_row)

        # 1. Hero 液态玻璃主控卡
        hero = LiquidGlassCard()
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(22, 18, 22, 18)
        hero_layout.setSpacing(16)

        self._status_orb = BreathingStatusOrb()
        hero_layout.addWidget(self._status_orb, 0, Qt.AlignmentFlag.AlignTop)

        info_col = QVBoxLayout()
        info_col.setSpacing(4)
        self._hero_status_lbl = QLabel("未连接")
        self._hero_status_lbl.setObjectName("HeroTitle")
        self._hero_node_lbl = QLabel("未选择节点")
        self._hero_node_lbl.setObjectName("SecondaryText")
        self._hero_proto_lbl = QLabel("多协议引擎：VLESS / VMess / Trojan / SS / Hy2 / TUIC")
        self._hero_proto_lbl.setObjectName("MutedText")
        info_col.addWidget(self._hero_status_lbl)
        info_col.addWidget(self._hero_node_lbl)
        info_col.addWidget(self._hero_proto_lbl)
        hero_layout.addLayout(info_col, 1)

        btn_col = QVBoxLayout()
        btn_col.setSpacing(8)
        self._connect_btn = QPushButton("连接")
        self._connect_btn.setObjectName("ConnectButton")
        self._connect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._connect_btn.clicked.connect(self._toggle_connection)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(6)
        self._quick_ping_btn = QPushButton("测延迟")
        self._quick_ping_btn.clicked.connect(self._test_selected_node_latency)
        self._hero_ip_btn = QPushButton("一键测出口 IP")
        self._hero_ip_btn.clicked.connect(self._check_exit_ip)
        quick_row.addWidget(self._quick_ping_btn)
        quick_row.addWidget(self._hero_ip_btn)

        btn_col.addWidget(self._connect_btn)
        btn_col.addLayout(quick_row)
        hero_layout.addLayout(btn_col)
        layout.addWidget(hero)

        # 2. 双模并排玻璃控制卡：Windows 系统代理 + TUN 全局虚拟网卡模式
        mode_row = QHBoxLayout()
        mode_row.setSpacing(12)

        proxy_card = LiquidGlassCard()
        p_layout = QHBoxLayout(proxy_card)
        p_layout.setContentsMargins(18, 14, 18, 14)
        p_txt = QVBoxLayout()
        p_txt.setSpacing(3)
        p_title = QLabel("Windows 系统代理")
        p_title.setObjectName("SectionTitle")
        self._proxy_desc_lbl = QLabel("已关闭 · 退出自动关闭系统代理")
        self._proxy_desc_lbl.setObjectName("SecondaryText")
        self._proxy_desc_lbl.setWordWrap(True)
        p_txt.addWidget(p_title)
        p_txt.addWidget(self._proxy_desc_lbl)
        self._sys_proxy_switch = AppleToggleSwitch()
        self._sys_proxy_switch.toggled.connect(self._on_system_proxy_toggled)
        p_layout.addLayout(p_txt, 1)
        p_layout.addWidget(self._sys_proxy_switch)

        tun_card = LiquidGlassCard()
        t_layout = QHBoxLayout(tun_card)
        t_layout.setContentsMargins(18, 14, 18, 14)
        t_txt = QVBoxLayout()
        t_txt.setSpacing(3)
        t_head = QHBoxLayout()
        t_title = QLabel("TUN 全局虚拟网卡模式")
        t_title.setObjectName("SectionTitle")
        self._tun_admin_btn = QPushButton("管理员重启")
        self._tun_admin_btn.clicked.connect(self._request_admin_relaunch)
        t_head.addWidget(t_title)
        t_head.addStretch(1)
        t_head.addWidget(self._tun_admin_btn)
        self._tun_desc_lbl = QLabel("接管全部终端/游戏/UDP 流量（需管理员权限与 wintun.dll）")
        self._tun_desc_lbl.setObjectName("SecondaryText")
        self._tun_desc_lbl.setWordWrap(True)
        t_txt.addLayout(t_head)
        t_txt.addWidget(self._tun_desc_lbl)
        self._tun_switch = AppleToggleSwitch()
        self._tun_switch.toggled.connect(self._on_tun_toggled)
        t_layout.addLayout(t_txt, 1)
        t_layout.addWidget(self._tun_switch)

        mode_row.addWidget(proxy_card, 1)
        mode_row.addWidget(tun_card, 1)
        layout.addLayout(mode_row)

        # 3. 流量统计与熔断守护卡
        self._traffic_card = TrafficSummaryCard(on_reset=self._reset_traffic_stats)
        layout.addWidget(self._traffic_card)

        # 4. 一键测出口 IP 玻璃卡
        ip_card = LiquidGlassCard()
        ip_layout = QHBoxLayout(ip_card)
        ip_layout.setContentsMargins(20, 14, 20, 14)
        ip_layout.setSpacing(10)

        ip_text = QVBoxLayout()
        ip_text.setSpacing(3)
        ip_title = QLabel("出口 IP 与归属地")
        ip_title.setObjectName("SectionTitle")
        self._exit_ip_lbl = QLabel("未检测 · 仅在手动点击时经代理查询，零后台静默上报")
        self._exit_ip_lbl.setObjectName("SecondaryText")
        ip_text.addWidget(ip_title)
        ip_text.addWidget(self._exit_ip_lbl)

        self._copy_ip_btn = QPushButton("复制 IP")
        self._copy_ip_btn.setEnabled(False)
        self._copy_ip_btn.clicked.connect(self._copy_exit_ip)

        self._check_ip_btn = QPushButton("一键测出口 IP")
        self._check_ip_btn.setObjectName("PrimaryButton")
        self._check_ip_btn.clicked.connect(self._check_exit_ip)

        ip_layout.addLayout(ip_text, 1)
        ip_layout.addWidget(self._copy_ip_btn)
        ip_layout.addWidget(self._check_ip_btn)
        layout.addWidget(ip_card)

        # 5. 分流策略 + 出站调度池（单节点 / 负载均衡 / 故障转移）+ 智能守护
        route_card = LiquidGlassCard()
        route_root = QVBoxLayout(route_card)
        route_root.setContentsMargins(20, 14, 20, 14)
        route_root.setSpacing(10)

        route_top = QHBoxLayout()
        route_text = QVBoxLayout()
        route_text.setSpacing(2)
        route_title = QLabel("分流策略与出站调度")
        route_title.setObjectName("SectionTitle")
        self._route_desc_lbl = QLabel("国内直连分流 · 单节点 / 负载均衡 / 故障转移")
        self._route_desc_lbl.setObjectName("SecondaryText")
        route_text.addWidget(route_title)
        route_text.addWidget(self._route_desc_lbl)

        seg_container = QFrame()
        seg_container.setObjectName("SegmentContainer")
        seg_layout = QHBoxLayout(seg_container)
        seg_layout.setContentsMargins(2, 2, 2, 2)
        seg_layout.setSpacing(2)

        self._route_seg_buttons: dict[RoutingMode, QPushButton] = {}
        for mode, label in (
            (RoutingMode.BYPASS_CN, "国内直连"),
            (RoutingMode.GLOBAL, "全局代理"),
            (RoutingMode.DIRECT, "全部直连"),
        ):
            b = QPushButton(label)
            b.setObjectName("SegmentButton")
            b.clicked.connect(lambda _c=False, m=mode: self._set_routing_mode(m))
            self._route_seg_buttons[mode] = b
            seg_layout.addWidget(b)

        route_top.addLayout(route_text, 1)
        route_top.addWidget(seg_container)
        route_root.addLayout(route_top)

        guard_row = QHBoxLayout()
        self._dash_autoswitch_chk = QCheckBox("延迟高自动切换节点")
        self._dash_autoswitch_chk.toggled.connect(self._on_quick_autoswitch_toggled)
        self._dash_reconnect_chk = QCheckBox("断线自动重连")
        self._dash_reconnect_chk.toggled.connect(self._on_quick_reconnect_toggled)

        pool_lbl = QLabel("出站池：")
        pool_lbl.setObjectName("SecondaryText")
        self._dash_pool_combo = QComboBox()
        for ps in PoolStrategy:
            self._dash_pool_combo.addItem(ps.label, ps.value)
        self._dash_pool_combo.currentIndexChanged.connect(self._on_quick_pool_changed)

        guard_row.addWidget(self._dash_autoswitch_chk)
        guard_row.addSpacing(12)
        guard_row.addWidget(self._dash_reconnect_chk)
        guard_row.addStretch(1)
        guard_row.addWidget(pool_lbl)
        guard_row.addWidget(self._dash_pool_combo)
        route_root.addLayout(guard_row)
        layout.addWidget(route_card)

        # 6. 四宫格 Bento 指标卡
        grid = QGridLayout()
        grid.setSpacing(12)
        self._http_metric = MetricCard("HTTP 代理入口", "127.0.0.1:10809", "仅限本机回环")
        self._socks_metric = MetricCard("SOCKS5 代理入口", "127.0.0.1:10808", "UDP + 流量嗅探")
        self._latency_metric = MetricCard("当前节点延迟", "未测试", "点击测速查看")
        self._core_metric = MetricCard("内核运行状态", "未运行", "Job Object 托管")

        grid.addWidget(self._http_metric, 0, 0)
        grid.addWidget(self._socks_metric, 0, 1)
        grid.addWidget(self._latency_metric, 1, 0)
        grid.addWidget(self._core_metric, 1, 1)
        layout.addLayout(grid)

        footer = QLabel(f"{APP_NAME} v{APP_VERSION} · 作者：{APP_AUTHOR} · 开源双核心（Xray / sing-box）· 零联网上报")
        footer.setObjectName("MutedText")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(footer)

        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def _build_nodes_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 20, 26, 22)
        layout.setSpacing(11)

        top = QHBoxLayout()
        title = QLabel("节点与多协议导入")
        title.setObjectName("PageTitle")
        top.addWidget(title)
        top.addStretch(1)

        self._node_search = QLineEdit()
        self._node_search.setPlaceholderText("搜索名称 / 协议 / 服务器...")
        self._node_search.setFixedWidth(230)
        self._node_search.textChanged.connect(self._refresh_nodes_table)
        top.addWidget(self._node_search)
        layout.addLayout(top)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(7)

        clip_btn = QPushButton("📋 剪贴板导入")
        clip_btn.setObjectName("PrimaryButton")
        clip_btn.clicked.connect(self._import_from_clipboard)

        scan_btn = QPushButton("📷 扫一扫导入 ▾")
        scan_menu = QMenu(scan_btn)
        act_screen = QAction("扫描当前屏幕二维码（离线截屏）", scan_menu)
        act_screen.triggered.connect(self._scan_qr_from_screen)
        act_file = QAction("从二维码图片文件导入（PNG/JPG）", scan_menu)
        act_file.triggered.connect(self._scan_qr_from_image_file)
        act_cam = QAction("调用本机摄像头扫一扫", scan_menu)
        act_cam.triggered.connect(self._scan_qr_from_camera)
        scan_menu.addAction(act_screen)
        scan_menu.addAction(act_file)
        scan_menu.addAction(act_cam)
        scan_btn.setMenu(scan_menu)

        sub_mgr_btn = QPushButton("节点订阅")
        sub_mgr_btn.clicked.connect(self._open_subscription_manager)
        self._sub_update_btn = QPushButton("更新订阅")
        self._sub_update_btn.clicked.connect(self._update_all_subscriptions)
        self._test_all_btn = QPushButton("批量测速")
        self._test_all_btn.clicked.connect(self._test_all_nodes_latency)
        sort_btn = QPushButton("按延迟排序")
        sort_btn.clicked.connect(self._sort_nodes_by_latency)
        fastest_btn = QPushButton("选中最快")
        fastest_btn.clicked.connect(self._select_fastest_node)
        add_btn = QPushButton("+ 新增节点")
        add_btn.clicked.connect(self._add_node)

        for w in (clip_btn, scan_btn, sub_mgr_btn, self._sub_update_btn, self._test_all_btn, sort_btn, fastest_btn):
            toolbar.addWidget(w)
        toolbar.addStretch(1)
        toolbar.addWidget(add_btn)
        layout.addLayout(toolbar)

        self._placeholder_banner = QFrame()
        self._placeholder_banner.setObjectName("SubtleCard")
        b_layout = QHBoxLayout(self._placeholder_banner)
        b_layout.setContentsMargins(14, 9, 14, 9)
        b_lbl = QLabel(
            "提示：支持 VLESS / VMess / Trojan / Shadowsocks / Hysteria2 / TUIC 六大协议；请点击「剪贴板导入」「扫一扫导入」或「编辑」替换示例占位符。"
        )
        b_lbl.setObjectName("SecondaryText")
        b_lbl.setWordWrap(True)
        b_layout.addWidget(b_lbl)
        layout.addWidget(self._placeholder_banner)

        self._nodes_table = QTableWidget(0, 6)
        self._nodes_table.setHorizontalHeaderLabels(["状态", "协议", "节点名称", "服务器", "来源 / 均衡池", "延迟"])
        self._nodes_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._nodes_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._nodes_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._nodes_table.verticalHeader().setVisible(False)
        self._nodes_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._nodes_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._nodes_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._nodes_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self._nodes_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._nodes_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self._nodes_table.cellDoubleClicked.connect(self._on_node_double_clicked)
        layout.addWidget(self._nodes_table, 1)

        actions = QHBoxLayout()
        select_btn = QPushButton("设为当前")
        select_btn.clicked.connect(self._select_highlighted_node)
        pool_toggle_btn = QPushButton("★ 加入/移出均衡池")
        pool_toggle_btn.clicked.connect(self._toggle_highlighted_pool_member)
        edit_btn = QPushButton("编辑")
        edit_btn.clicked.connect(self._edit_highlighted_node)
        ping_btn = QPushButton("测速")
        ping_btn.clicked.connect(self._ping_highlighted_node)
        qr_btn = QPushButton("二维码分享")
        qr_btn.clicked.connect(self._share_highlighted_qr)
        copy_btn = QPushButton("复制链接")
        copy_btn.clicked.connect(self._copy_highlighted_uri)
        del_btn = QPushButton("删除")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self._delete_highlighted_node)

        for w in (select_btn, pool_toggle_btn, edit_btn, ping_btn, qr_btn, copy_btn):
            actions.addWidget(w)
        actions.addStretch(1)
        actions.addWidget(del_btn)
        layout.addLayout(actions)
        return page

    def _build_routing_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 20, 26, 22)
        layout.setSpacing(11)

        title = QLabel("分流、负载均衡、规则订阅与配置审计")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # 1. 双核心与组件检测卡
        asset_card = LiquidGlassCard()
        asset_layout = QHBoxLayout(asset_card)
        asset_layout.setContentsMargins(18, 12, 18, 12)
        self._asset_status_lbl = QLabel()
        self._asset_status_lbl.setWordWrap(True)
        asset_layout.addWidget(self._asset_status_lbl, 1)
        recheck_btn = QPushButton("重新检测")
        recheck_btn.clicked.connect(self._refresh_asset_status)
        open_bin_btn = QPushButton("打开 bin 目录")
        open_bin_btn.clicked.connect(self._open_bin_directory)
        asset_layout.addWidget(recheck_btn)
        asset_layout.addWidget(open_bin_btn)
        layout.addWidget(asset_card)

        # 2. 负载均衡与故障转移节点池配置卡
        pool_card = LiquidGlassCard()
        pool_layout = QHBoxLayout(pool_card)
        pool_layout.setContentsMargins(18, 12, 18, 12)
        pool_layout.setSpacing(10)

        pool_txt = QVBoxLayout()
        pool_txt.setSpacing(2)
        pool_title = QLabel("负载均衡 & 故障转移节点池")
        pool_title.setObjectName("SectionTitle")
        self._pool_summary_lbl = QLabel("当前池成员：0 个节点")
        self._pool_summary_lbl.setObjectName("SecondaryText")
        pool_txt.addWidget(pool_title)
        pool_txt.addWidget(self._pool_summary_lbl)

        self._pool_strategy_combo = QComboBox()
        for ps in PoolStrategy:
            self._pool_strategy_combo.addItem(ps.label, ps.value)

        self._balancer_mode_combo = QComboBox()
        for bm in BalancerMode:
            self._balancer_mode_combo.addItem(bm.label, bm.value)

        add_all_pool_btn = QPushButton("全选有效节点入池")
        add_all_pool_btn.clicked.connect(self._add_all_valid_nodes_to_pool)
        apply_pool_btn = QPushButton("应用调度策略")
        apply_pool_btn.setObjectName("PrimaryButton")
        apply_pool_btn.clicked.connect(self._apply_pool_settings)

        pool_layout.addLayout(pool_txt, 1)
        pool_layout.addWidget(self._pool_strategy_combo)
        pool_layout.addWidget(self._balancer_mode_combo)
        pool_layout.addWidget(add_all_pool_btn)
        pool_layout.addWidget(apply_pool_btn)
        layout.addWidget(pool_card)

        # 3. 规则订阅卡
        rsub_card = LiquidGlassCard()
        rsub_layout = QHBoxLayout(rsub_card)
        rsub_layout.setContentsMargins(18, 12, 18, 12)
        rsub_txt = QVBoxLayout()
        rsub_txt.setSpacing(2)
        rsub_title = QLabel("外部规则订阅 (Rule-Providers)")
        rsub_title.setObjectName("SectionTitle")
        self._rule_sub_summary_lbl = QLabel("尚未添加规则订阅")
        self._rule_sub_summary_lbl.setObjectName("SecondaryText")
        rsub_txt.addWidget(rsub_title)
        rsub_txt.addWidget(self._rule_sub_summary_lbl)
        self._rule_sub_update_btn = QPushButton("更新全部规则")
        self._rule_sub_update_btn.clicked.connect(self._update_all_rule_subscriptions)
        rsub_mgr_btn = QPushButton("管理规则订阅")
        rsub_mgr_btn.clicked.connect(self._open_rule_subscription_manager)
        rsub_layout.addLayout(rsub_txt, 1)
        rsub_layout.addWidget(self._rule_sub_update_btn)
        rsub_layout.addWidget(rsub_mgr_btn)
        layout.addWidget(rsub_card)

        # 4. 自定义域名规则
        custom_card = LiquidGlassCard()
        custom_layout = QVBoxLayout(custom_card)
        custom_layout.setContentsMargins(18, 12, 18, 12)
        custom_layout.setSpacing(8)
        top_row = QHBoxLayout()
        sec_title = QLabel("自定义直连与代理域名")
        sec_title.setObjectName("SectionTitle")
        self._block_ads_chk = QCheckBox("屏蔽广告（geosite:category-ads-all）")
        save_rules_btn = QPushButton("保存规则")
        save_rules_btn.clicked.connect(self._save_routing_rules)
        top_row.addWidget(sec_title, 1)
        top_row.addWidget(self._block_ads_chk)
        top_row.addWidget(save_rules_btn)
        custom_layout.addLayout(top_row)

        editors = QHBoxLayout()
        self._direct_domains_edit = QPlainTextEdit()
        self._direct_domains_edit.setMaximumHeight(68)
        self._direct_domains_edit.setPlaceholderText("强制直连域名（每行一个）...")
        self._proxy_domains_edit = QPlainTextEdit()
        self._proxy_domains_edit.setMaximumHeight(68)
        self._proxy_domains_edit.setPlaceholderText("强制代理域名（每行一个）...")
        editors.addWidget(self._direct_domains_edit, 1)
        editors.addWidget(self._proxy_domains_edit, 1)
        custom_layout.addLayout(editors)
        layout.addWidget(custom_card)

        # 5. 双核心实时配置审计预览
        audit_header = QHBoxLayout()
        self._audit_title_lbl = QLabel("运行时核心配置 JSON（实时可审计预览）")
        self._audit_title_lbl.setObjectName("SectionTitle")
        copy_json_btn = QPushButton("复制配置 JSON")
        copy_json_btn.clicked.connect(self._copy_audit_json)
        audit_header.addWidget(self._audit_title_lbl, 1)
        audit_header.addWidget(copy_json_btn)
        layout.addLayout(audit_header)

        self._audit_json_view = QPlainTextEdit()
        self._audit_json_view.setObjectName("CodeView")
        self._audit_json_view.setReadOnly(True)
        layout.addWidget(self._audit_json_view, 1)
        return page

    def _build_security_page(self) -> QWidget:
        """Aviqo v4 专属：安全、隐私、防泄漏、局域网共享、加密与自动备份恢复中心。"""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 20, 26, 22)
        layout.setSpacing(13)

        title = QLabel("安全、隐私防泄漏与自动备份")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # 1. Kill Switch 防火墙断线防泄漏卡
        ks_card = LiquidGlassCard()
        ks_layout = QHBoxLayout(ks_card)
        ks_layout.setContentsMargins(20, 14, 20, 14)
        ks_txt = QVBoxLayout()
        ks_txt.setSpacing(3)
        ks_head = QHBoxLayout()
        ks_title = QLabel("Kill Switch（防火墙断线锁死保护）")
        ks_title.setObjectName("SectionTitle")
        self._ks_status_badge = GlassBadge("未激活", "neutral")
        ks_head.addWidget(ks_title)
        ks_head.addWidget(self._ks_status_badge)
        ks_head.addStretch(1)
        self._ks_desc_lbl = QLabel(
            "启用后仅放行核心进程、本机回环与局域网，阻止断线时明文出网泄漏；退出或崩溃时必定自动清除规则恢复网络（需管理员权限）。"
        )
        self._ks_desc_lbl.setObjectName("SecondaryText")
        self._ks_desc_lbl.setWordWrap(True)
        ks_txt.addLayout(ks_head)
        ks_txt.addWidget(self._ks_desc_lbl)
        self._ks_switch = AppleToggleSwitch()
        self._ks_switch.toggled.connect(self._on_kill_switch_toggled)
        ks_layout.addLayout(ks_txt, 1)
        ks_layout.addWidget(self._ks_switch)
        layout.addWidget(ks_card)

        # 2. DNS 防泄漏加固与一键检测卡
        dns_card = LiquidGlassCard()
        dns_root = QVBoxLayout(dns_card)
        dns_root.setContentsMargins(20, 14, 20, 14)
        dns_root.setSpacing(10)

        dns_head = QHBoxLayout()
        dns_title = QLabel("DNS 防泄漏加固与检测")
        dns_title.setObjectName("SectionTitle")
        self._dns_badge = GlassBadge("未检测", "neutral")
        self._dns_test_btn = QPushButton("一键 DNS 防泄漏检测")
        self._dns_test_btn.setObjectName("PrimaryButton")
        self._dns_test_btn.clicked.connect(self._run_dns_leak_check)
        dns_head.addWidget(dns_title)
        dns_head.addWidget(self._dns_badge)
        dns_head.addStretch(1)
        dns_head.addWidget(self._dns_test_btn)
        dns_root.addLayout(dns_head)

        dns_form = QFormLayout()
        dns_form.setSpacing(8)
        self._dns_antileak_chk = QCheckBox("启用核心内置加密 DoH 远端解析（非国内域名绝不走本地明文 DNS）")
        self._block_ipv6_chk = QCheckBox("抑制 IPv6 DNS 泄漏（强制 UseIPv4 解析）")
        self._remote_dns_edit = QLineEdit()
        self._direct_dns_edit = QLineEdit()
        dns_form.addRow("加密解析策略", self._dns_antileak_chk)
        dns_form.addRow("IPv6 防泄漏", self._block_ipv6_chk)
        dns_form.addRow("远端加密 DoH", self._remote_dns_edit)
        dns_form.addRow("国内直连 DNS", self._direct_dns_edit)
        dns_root.addLayout(dns_form)

        dns_save_row = QHBoxLayout()
        self._dns_report_lbl = QLabel("点击右侧「一键 DNS 防泄漏检测」可验证当前隧道的 DoH 加密解析与风险项。")
        self._dns_report_lbl.setObjectName("SecondaryText")
        self._dns_report_lbl.setWordWrap(True)
        dns_save_btn = QPushButton("保存 DNS 防泄漏设置")
        dns_save_btn.clicked.connect(self._save_security_network_settings)
        dns_save_row.addWidget(self._dns_report_lbl, 1)
        dns_save_row.addWidget(dns_save_btn)
        dns_root.addLayout(dns_save_row)
        layout.addWidget(dns_card)

        # 3. 局域网共享与鉴权保护卡
        lan_card = LiquidGlassCard()
        lan_root = QVBoxLayout(lan_card)
        lan_root.setContentsMargins(20, 14, 20, 14)
        lan_root.setSpacing(10)

        lan_head = QHBoxLayout()
        lan_txt = QVBoxLayout()
        lan_txt.setSpacing(2)
        lan_title = QLabel("局域网共享（LAN Sharing）")
        lan_title.setObjectName("SectionTitle")
        self._lan_addr_lbl = QLabel("未开启 · 仅本机 127.0.0.1 可访问")
        self._lan_addr_lbl.setObjectName("SecondaryText")
        lan_txt.addWidget(lan_title)
        lan_txt.addWidget(self._lan_addr_lbl)
        self._lan_switch = AppleToggleSwitch()
        self._lan_switch.toggled.connect(self._on_lan_share_toggled)
        lan_head.addLayout(lan_txt, 1)
        lan_head.addWidget(self._lan_switch)
        lan_root.addLayout(lan_head)

        lan_auth_row = QHBoxLayout()
        self._lan_user_edit = QLineEdit()
        self._lan_user_edit.setPlaceholderText("可选：局域网认证用户名（留空则免密）")
        self._lan_pass_edit = QLineEdit()
        self._lan_pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._lan_pass_edit.setPlaceholderText("可选：局域网认证密码")
        lan_save_btn = QPushButton("保存局域网设置")
        lan_save_btn.clicked.connect(self._save_security_network_settings)
        lan_auth_row.addWidget(self._lan_user_edit, 1)
        lan_auth_row.addWidget(self._lan_pass_edit, 1)
        lan_auth_row.addWidget(lan_save_btn)
        lan_root.addLayout(lan_auth_row)
        layout.addWidget(lan_card)

        # 4. 本地配置加密存储卡（DPAPI / AES-256-GCM）
        enc_card = LiquidGlassCard()
        enc_root = QVBoxLayout(enc_card)
        enc_root.setContentsMargins(20, 14, 20, 14)
        enc_root.setSpacing(10)

        enc_head = QHBoxLayout()
        enc_title = QLabel("配置加密存储（节点与订阅密文落盘）")
        enc_title.setObjectName("SectionTitle")
        self._enc_badge = GlassBadge("明文 JSON", "neutral")
        enc_head.addWidget(enc_title)
        enc_head.addWidget(self._enc_badge)
        enc_head.addStretch(1)
        enc_root.addLayout(enc_head)

        enc_row = QHBoxLayout()
        self._enc_mode_combo = QComboBox()
        self._enc_mode_combo.addItem("关闭加密（明文 JSON，便于直接文本审计）", "plain")
        if is_dpapi_supported():
            self._enc_mode_combo.addItem("Windows DPAPI 加密（绑定本机当前用户账户，免输主密码）", "dpapi")
        self._enc_mode_combo.addItem("主密码 AES-256-GCM 加密（PBKDF2-HMAC-SHA256 60万次迭代）", "password")
        apply_enc_btn = QPushButton("应用加密策略")
        apply_enc_btn.setObjectName("PrimaryButton")
        apply_enc_btn.clicked.connect(self._apply_encryption_mode)
        enc_row.addWidget(self._enc_mode_combo, 1)
        enc_row.addWidget(apply_enc_btn)
        enc_root.addLayout(enc_row)
        layout.addWidget(enc_card)

        # 5. 自动备份与 SHA-256 校验恢复卡
        bak_card = LiquidGlassCard()
        bak_root = QVBoxLayout(bak_card)
        bak_root.setContentsMargins(20, 14, 20, 14)
        bak_root.setSpacing(10)

        bak_head = QHBoxLayout()
        bak_title = QLabel("自动备份与一键恢复（含 SHA-256 完整性清单）")
        bak_title.setObjectName("SectionTitle")
        self._auto_backup_chk = QCheckBox("订阅更新/恢复前自动备份")
        self._auto_backup_chk.toggled.connect(self._on_auto_backup_toggled)
        bak_now_btn = QPushButton("立即创建备份")
        bak_now_btn.setObjectName("PrimaryButton")
        bak_now_btn.clicked.connect(self._create_manual_backup)
        bak_head.addWidget(bak_title)
        bak_head.addStretch(1)
        bak_head.addWidget(self._auto_backup_chk)
        bak_head.addWidget(bak_now_btn)
        bak_root.addLayout(bak_head)

        self._backup_table = QTableWidget(0, 5)
        self._backup_table.setMaximumHeight(180)
        self._backup_table.setHorizontalHeaderLabels(["备份文件名", "创建时间", "文件数", "大小", "备注"])
        self._backup_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._backup_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._backup_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._backup_table.verticalHeader().setVisible(False)
        self._backup_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._backup_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._backup_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._backup_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._backup_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        bak_root.addWidget(self._backup_table)

        bak_actions = QHBoxLayout()
        verify_bak_btn = QPushButton("校验 SHA-256 完整性")
        verify_bak_btn.clicked.connect(self._verify_selected_backup)
        restore_bak_btn = QPushButton("一键恢复选中备份")
        restore_bak_btn.clicked.connect(self._restore_selected_backup)
        del_bak_btn = QPushButton("删除备份")
        del_bak_btn.setObjectName("DangerButton")
        del_bak_btn.clicked.connect(self._delete_selected_backup)
        bak_actions.addWidget(verify_bak_btn)
        bak_actions.addWidget(restore_bak_btn)
        bak_actions.addStretch(1)
        bak_actions.addWidget(del_bak_btn)
        bak_root.addLayout(bak_actions)
        layout.addWidget(bak_card)

        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def _build_logs_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 20, 26, 22)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("实时日志")
        title.setObjectName("PageTitle")
        header.addWidget(title)
        header.addStretch(1)
        self._log_search = QLineEdit()
        self._log_search.setPlaceholderText("按关键字筛选日志...")
        self._log_search.setFixedWidth(220)
        self._log_search.textChanged.connect(self._rebuild_log_view)
        header.addWidget(self._log_search)
        layout.addLayout(header)

        bar = QHBoxLayout()
        seg = QFrame()
        seg.setObjectName("SegmentContainer")
        seg_layout = QHBoxLayout(seg)
        seg_layout.setContentsMargins(2, 2, 2, 2)
        seg_layout.setSpacing(2)

        self._log_filter_buttons: dict[str, QPushButton] = {}
        for key, label in (("ALL", "全部"), ("XRAY", "内核日志"), ("CLIENT", "客户端"), ("WARN_ERR", "警告 / 错误")):
            btn = QPushButton(label)
            btn.setObjectName("SegmentButton")
            btn.clicked.connect(lambda _c=False, k=key: self._set_log_filter(k))
            self._log_filter_buttons[key] = btn
            seg_layout.addWidget(btn)

        bar.addWidget(seg)
        bar.addStretch(1)
        self._autoscroll_chk = QCheckBox("自动滚动")
        self._autoscroll_chk.setChecked(True)
        export_btn = QPushButton("导出日志")
        export_btn.clicked.connect(self._export_logs)
        clear_btn = QPushButton("清空")
        clear_btn.clicked.connect(self._clear_logs)
        bar.addWidget(self._autoscroll_chk)
        bar.addWidget(export_btn)
        bar.addWidget(clear_btn)
        layout.addLayout(bar)

        self._log_view = QPlainTextEdit()
        self._log_view.setObjectName("CodeView")
        self._log_view.setReadOnly(True)
        self._log_view.setMaximumBlockCount(2000)
        layout.addWidget(self._log_view, 1)

        self._set_log_filter("ALL")
        return page

    def _build_settings_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 20, 26, 22)
        layout.setSpacing(13)

        title = QLabel("偏好设置与关于")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        # 1. 外观与系统集成
        sys_card = LiquidGlassCard()
        sys_layout = QVBoxLayout(sys_card)
        sys_layout.setContentsMargins(20, 16, 20, 16)
        sys_layout.setSpacing(11)
        sys_title = QLabel("外观与 Windows 系统集成")
        sys_title.setObjectName("SectionTitle")
        sys_layout.addWidget(sys_title)

        theme_row = QHBoxLayout()
        theme_lbl = QLabel("液态玻璃配色方案")
        self._theme_combo = QComboBox()
        for t in ThemeName:
            self._theme_combo.addItem(t.label, t.value)
        self._theme_combo.currentIndexChanged.connect(self._on_theme_combo_changed)
        theme_row.addWidget(theme_lbl, 1)
        theme_row.addWidget(self._theme_combo)
        sys_layout.addLayout(theme_row)

        auto_row = QHBoxLayout()
        auto_lbl = QLabel("开机自动启动（静默最小化到系统托盘）")
        self._autostart_switch = AppleToggleSwitch()
        self._autostart_switch.toggled.connect(self._on_autostart_toggled)
        auto_row.addWidget(auto_lbl, 1)
        auto_row.addWidget(self._autostart_switch)
        sys_layout.addLayout(auto_row)

        desk_row = QHBoxLayout()
        self._desktop_sc_lbl = QLabel("桌面快捷方式：检测中")
        self._desktop_sc_btn = QPushButton("创建桌面快捷方式")
        self._desktop_sc_btn.clicked.connect(self._toggle_desktop_shortcut)
        desk_row.addWidget(self._desktop_sc_lbl, 1)
        desk_row.addWidget(self._desktop_sc_btn)
        sys_layout.addLayout(desk_row)

        menu_row = QHBoxLayout()
        self._startmenu_sc_lbl = QLabel("开始菜单快捷方式：检测中")
        self._startmenu_sc_btn = QPushButton("创建开始菜单快捷方式")
        self._startmenu_sc_btn.clicked.connect(self._toggle_start_menu_shortcut)
        menu_row.addWidget(self._startmenu_sc_lbl, 1)
        menu_row.addWidget(self._startmenu_sc_btn)
        sys_layout.addLayout(menu_row)

        hk_row = QHBoxLayout()
        hk_lbl = QLabel("全局快捷键（一键开关系统代理，原生 RegisterHotKey）")
        self._hotkey_combo = QComboBox()
        for combo in PRESET_HOTKEYS:
            self._hotkey_combo.addItem(combo if combo else "禁用全局快捷键", combo)
        hk_row.addWidget(hk_lbl, 1)
        hk_row.addWidget(self._hotkey_combo)
        sys_layout.addLayout(hk_row)
        layout.addWidget(sys_card)

        # 2. TUN / 自动切换 / 重连 / 熔断
        pro_card = LiquidGlassCard()
        pro_form = QFormLayout(pro_card)
        pro_form.setContentsMargins(20, 16, 20, 16)
        pro_form.setSpacing(10)

        self._tun_engine_combo = QComboBox()
        for eng in TunEngine:
            self._tun_engine_combo.addItem(eng.label, eng.value)
        self._tun_iface_edit = QLineEdit()
        self._tun_mtu_spin = QSpinBox()
        self._tun_mtu_spin.setRange(1280, 9000)

        self._autoswitch_chk = QCheckBox("开启节点高延迟自动切换")
        self._autoswitch_threshold_spin = QSpinBox()
        self._autoswitch_threshold_spin.setRange(50, 3000)
        self._autoswitch_threshold_spin.setSuffix(" ms")
        self._autoswitch_interval_spin = QSpinBox()
        self._autoswitch_interval_spin.setRange(15, 3600)
        self._autoswitch_interval_spin.setSuffix(" 秒")
        self._autoswitch_streak_spin = QSpinBox()
        self._autoswitch_streak_spin.setRange(1, 5)
        self._autoswitch_streak_spin.setSuffix(" 次连续超标")

        self._reconnect_chk = QCheckBox("开启断线指数退避自动重连")
        self._reconnect_retries_spin = QSpinBox()
        self._reconnect_retries_spin.setRange(1, 10)
        self._reconnect_retries_spin.setSuffix(" 次")

        self._sub_auto_chk = QCheckBox("开启订阅自动更新（后台定时拉取全部订阅）")
        self._sub_auto_interval_combo = QComboBox()
        for _hrs in (6, 12, 24):
            self._sub_auto_interval_combo.addItem(f"每 {_hrs} 小时", _hrs)
        self._sub_auto_last_lbl = QLabel("从未")
        self._sub_auto_last_lbl.setObjectName("SecondaryText")

        self._quota_gb_spin = QDoubleSpinBox()
        self._quota_gb_spin.setRange(0.0, 100000.0)
        self._quota_gb_spin.setDecimals(1)
        self._quota_gb_spin.setSingleStep(10.0)
        self._quota_gb_spin.setSuffix(" GB（0=关闭）")

        self._quota_warn_spin = QSpinBox()
        self._quota_warn_spin.setRange(50, 99)
        self._quota_warn_spin.setSuffix(" % 预警")

        self._breaker_action_combo = QComboBox()
        for act in BreakerAction:
            self._breaker_action_combo.addItem(act.label, act.value)

        pro_form.addRow("TUN 底层引擎", self._tun_engine_combo)
        pro_form.addRow("TUN 虚拟网卡名", self._tun_iface_edit)
        pro_form.addRow("TUN MTU", self._tun_mtu_spin)
        pro_form.addRow("节点自动切换", self._autoswitch_chk)
        pro_form.addRow("高延迟阈值", self._autoswitch_threshold_spin)
        pro_form.addRow("巡检间隔", self._autoswitch_interval_spin)
        pro_form.addRow("防抖次数", self._autoswitch_streak_spin)
        pro_form.addRow("断线自动重连", self._reconnect_chk)
        pro_form.addRow("最大重试次数", self._reconnect_retries_spin)
        pro_form.addRow("订阅自动更新", self._sub_auto_chk)
        pro_form.addRow("自动更新间隔", self._sub_auto_interval_combo)
        pro_form.addRow("上次自动更新", self._sub_auto_last_lbl)
        pro_form.addRow("流量熔断限额", self._quota_gb_spin)
        pro_form.addRow("提前预警", self._quota_warn_spin)
        pro_form.addRow("熔断动作", self._breaker_action_combo)
        layout.addWidget(pro_card)

        # 3. 端口与双核心路径
        net_card = LiquidGlassCard()
        form = QFormLayout(net_card)
        form.setContentsMargins(20, 16, 20, 16)
        form.setSpacing(10)

        self._http_port_spin = QSpinBox()
        self._http_port_spin.setRange(1024, 65535)
        self._socks_port_spin = QSpinBox()
        self._socks_port_spin.setRange(1024, 65535)
        self._api_port_spin = QSpinBox()
        self._api_port_spin.setRange(1024, 65535)

        xray_row = QHBoxLayout()
        self._xray_path_edit = QLineEdit()
        self._xray_path_edit.setPlaceholderText("留空默认 ./bin/xray.exe")
        b1 = QPushButton("浏览...")
        b1.clicked.connect(lambda: self._browse_core_binary(self._xray_path_edit, "选择 xray.exe"))
        xray_row.addWidget(self._xray_path_edit, 1)
        xray_row.addWidget(b1)

        sb_row = QHBoxLayout()
        self._singbox_path_edit = QLineEdit()
        self._singbox_path_edit.setPlaceholderText("留空默认 ./bin/sing-box.exe（Hysteria2 / TUIC 所需）")
        b2 = QPushButton("浏览...")
        b2.clicked.connect(lambda: self._browse_core_binary(self._singbox_path_edit, "选择 sing-box.exe"))
        sb_row.addWidget(self._singbox_path_edit, 1)
        sb_row.addWidget(b2)

        self._log_level_combo = QComboBox()
        self._log_level_combo.addItems(["warning", "info", "error", "debug", "none"])
        self._latency_mode_combo = QComboBox()
        self._latency_mode_combo.addItem("TCP 握手测速（默认）", LatencyMode.TCP_PING.value)
        self._latency_mode_combo.addItem("代理 HTTP 204 测速", LatencyMode.PROXY_HTTP.value)
        self._latency_url_edit = QLineEdit()
        self._auto_sort_chk = QCheckBox("批量测速后自动按延迟升序排序")

        ip_row = QHBoxLayout()
        self._exit_ip_url_edit = QLineEdit()
        self._exit_ip_preset_combo = QComboBox()
        self._exit_ip_preset_combo.addItem("选择预设...", "")
        for label, url in PRESET_EXIT_IP_URLS:
            self._exit_ip_preset_combo.addItem(label, url)
        self._exit_ip_preset_combo.currentIndexChanged.connect(self._on_exit_ip_preset_picked)
        ip_row.addWidget(self._exit_ip_url_edit, 1)
        ip_row.addWidget(self._exit_ip_preset_combo)

        self._auto_proxy_chk = QCheckBox("连接时自动开启 Windows 系统代理")
        self._tray_minimize_chk = QCheckBox("点击窗口关闭按钮最小化到系统托盘（托盘退出必关代理与 Kill Switch）")

        form.addRow("HTTP 代理端口", self._http_port_spin)
        form.addRow("SOCKS5 代理端口", self._socks_port_spin)
        form.addRow("Stats API 端口 (127.0.0.1)", self._api_port_spin)
        form.addRow("Xray 核心路径", xray_row)
        form.addRow("sing-box 核心路径", sb_row)
        form.addRow("核心日志级别", self._log_level_combo)
        form.addRow("延迟测试方式", self._latency_mode_combo)
        form.addRow("HTTP 204 URL", self._latency_url_edit)
        form.addRow("自动排序", self._auto_sort_chk)
        form.addRow("出口 IP 检测接口", ip_row)
        form.addRow("系统代理联动", self._auto_proxy_chk)
        form.addRow("关闭窗口行为", self._tray_minimize_chk)
        layout.addWidget(net_card)

        save_row = QHBoxLayout()
        save_row.addStretch(1)
        reset_btn = QPushButton("恢复默认设置")
        reset_btn.clicked.connect(self._restore_default_settings)
        save_row.addWidget(reset_btn)
        save_btn = QPushButton("保存并应用全部设置")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._save_settings_from_ui)
        save_row.addWidget(save_btn)
        layout.addLayout(save_row)

        # 4. 关于与作者声明卡
        about_card = QFrame()
        about_card.setObjectName("SubtleCard")
        ac = QVBoxLayout(about_card)
        ac.setContentsMargins(18, 14, 18, 14)
        ac.setSpacing(4)
        ac_title = QLabel(f"关于 {APP_NAME} v{APP_VERSION} · 作者：{APP_AUTHOR}")
        ac_title.setObjectName("SectionTitle")
        ac_body = QLabel(
            "K总 · Aviqo 作者。致敬马斯克——代码开放，连接自由。我们的征途是星辰大海。\n"
            "K · Author of Aviqo. In tribute to Elon Musk — open code, free connection. Our journey is to the stars and the sea.\n"
            "• 零联网上报：无遥测、无崩溃上传、无静默后台检查更新。\n"
            "• 多协议零自创加密：完整委托开源 Xray-core（VLESS/VMess/Trojan/SS）与开源 sing-box（Hysteria2/TUIC）。\n"
            "• 全方位隐私防护：Kill Switch 防断线泄漏 + DNS DoH 防泄漏检测 + DPAPI / AES-256-GCM 加密存储 + 自动备份恢复。\n"
            "• 跨平台移植指南：随附 docs/PORTING_MACOS_ANDROID.md（macOS SwiftUI 与 Android Jetpack Compose 完整架构方案）。"
        )
        ac_body.setObjectName("SecondaryText")
        ac_body.setWordWrap(True)
        ac.addWidget(ac_title)
        ac.addWidget(ac_body)
        layout.addWidget(about_card)

        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def _init_tray(self) -> None:
        self._tray: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(create_app_icon(connected=False, ico_path=self._paths.icon_ico), self)
        tray.setToolTip(f"{APP_NAME} v{APP_VERSION} · 作者：{APP_AUTHOR}")

        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background-color: #141B2D; color: #F3F6FC; "
            "border: 1px solid rgba(255,255,255,0.16); border-radius: 10px; padding: 6px; } "
            "QMenu::item { background-color: transparent; color: #F3F6FC; "
            "padding: 7px 28px 7px 14px; border-radius: 6px; } "
            "QMenu::item:selected { background-color: rgba(10,132,255,0.35); color: #FFFFFF; } "
            "QMenu::item:disabled { color: #6E7B94; } "
            "QMenu::separator { height: 1px; background-color: rgba(255,255,255,0.14); margin: 5px 10px; }"
        )
        show_act = QAction(f"打开 {APP_NAME}", self)
        show_act.triggered.connect(self._restore_from_tray)
        self._tray_connect_action = QAction("连接", self)
        self._tray_connect_action.triggered.connect(self._toggle_connection)
        self._tray_proxy_action = QAction("开启系统代理", self)
        self._tray_proxy_action.triggered.connect(self._toggle_proxy_from_tray)
        ip_act = QAction("一键测出口 IP", self)
        ip_act.triggered.connect(self._check_exit_ip)
        clip_act = QAction("从剪贴板导入节点", self)
        clip_act.triggered.connect(self._import_from_clipboard)
        quit_act = QAction("退出并关闭系统代理与 Kill Switch", self)
        quit_act.triggered.connect(self.request_safe_quit)

        for a in (show_act,):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(self._tray_connect_action)
        menu.addAction(self._tray_proxy_action)
        menu.addAction(ip_act)
        menu.addAction(clip_act)
        menu.addSeparator()
        menu.addAction(quit_act)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray

    # ------------------------------------------------------------------
    # 主题切换与页面平滑淡入
    # ------------------------------------------------------------------
    def _switch_page(self, index: int, animate: bool = True) -> None:
        self._pages.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", i == index)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        if animate:
            current = self._pages.currentWidget()
            if current is not None:
                effect = QGraphicsOpacityEffect(current)
                current.setGraphicsEffect(effect)
                anim = QPropertyAnimation(effect, b"opacity", self)
                anim.setDuration(190)
                anim.setStartValue(0.35)
                anim.setEndValue(1.0)
                anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                anim.finished.connect(lambda w=current: w.setGraphicsEffect(None))
                self._page_fade_anim = anim
                anim.start()

        if index == 2:
            self._refresh_asset_status()
            self._refresh_pool_summary()
            self._refresh_rule_sub_summary()
            self._refresh_audit_json()
        elif index == 3:
            self._refresh_security_page()
        elif index == 5:
            self._refresh_shortcut_status()

        # 切页刷新会动态 setText 中文，EN 模式下立即重译，避免残留闪烁
        if getattr(self, "_lang", "zh") == "en":
            _i18n_retranslate(self, "en")
            if hasattr(self, "_lang_btn"):
                self._lang_btn.setText("🌐 EN · 中文")

    def _apply_theme(self, theme: ThemeName) -> None:
        self._settings.theme = theme.value
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(theme))
        apply_windows_liquid_glass(int(self.winId()), dark=is_dark_theme(theme))
        self._theme_btn.setText(f"配色：{theme.name.title()}")

    def _toggle_language(self) -> None:
        """中/EN 界面语言切换（默认中文，选择持久化到本地配置）。"""
        self._lang = "en" if self._lang == "zh" else "zh"
        self._settings.language = self._lang
        self._store.save_settings(self._settings)
        self._apply_language()

    def _apply_language(self) -> None:
        _i18n_retranslate(self, self._lang)
        tray = getattr(self, "_tray", None)
        if tray is not None:
            menu = tray.contextMenu()
            if menu is not None:
                _i18n_retranslate(menu, self._lang)
            tray.setToolTip(
                f"{APP_NAME} v{APP_VERSION} · Author: {APP_AUTHOR}"
                if self._lang == "en"
                else f"{APP_NAME} v{APP_VERSION} · 作者：{APP_AUTHOR}"
            )
        if hasattr(self, "_lang_btn"):
            self._lang_btn.setText("🌐 EN · 中文" if self._lang == "en" else "🌐 中文 · EN")
        if hasattr(self, "_log_view"):
            self._rebuild_log_view()

    def _retranslate_dynamic(self) -> None:
        # EN 模式下周期性重刷，覆盖连接状态/流量等动态 setText 的标签（幂等）
        if self._lang == "en":
            _i18n_retranslate(self, "en")
            if hasattr(self, "_lang_btn"):
                self._lang_btn.setText("🌐 EN · 中文")

    def eventFilter(self, watched, event):  # noqa: N802
        # 对话框/菜单每次显示时按当前语言翻译（覆盖节点编辑、订阅管理、托盘菜单等）
        if (
            event.type() == QEvent.Type.Show
            and isinstance(watched, QWidget)
            and watched is not self
        ):
            _i18n_retranslate(watched, self._lang)
        return super().eventFilter(watched, event)

    def _cycle_theme(self) -> None:
        order = [ThemeName.OBSIDIAN, ThemeName.PORCELAIN, ThemeName.MIDNIGHT]
        cur = self._settings.get_theme()
        nxt = order[(order.index(cur) + 1) % len(order)]
        self._apply_theme(nxt)
        self._store.save_settings(self._settings)
        self._refresh_settings_inputs()

    def _on_theme_combo_changed(self, index: int) -> None:
        val = self._theme_combo.itemData(index)
        if not val:
            return
        try:
            theme = ThemeName(str(val))
        except ValueError:
            return
        if theme != self._settings.get_theme():
            self._apply_theme(theme)
            self._store.save_settings(self._settings)

    def _get_selected_node(self) -> ProxyNode | None:
        for n in self._nodes:
            if n.id == self._settings.selected_node_id:
                return n
        return None

    def _get_pool_nodes(self) -> list[ProxyNode]:
        id_set = set(self._settings.pool_node_ids)
        return [n for n in self._nodes if n.id in id_set and not n.is_placeholder()]

    # ------------------------------------------------------------------
    # 状态刷新
    # ------------------------------------------------------------------
    def _refresh_all_views(self) -> None:
        self._refresh_dashboard()
        self._refresh_nodes_table()
        self._refresh_asset_status()
        self._refresh_pool_summary()
        self._refresh_rule_sub_summary()
        self._refresh_routing_inputs()
        self._refresh_audit_json()
        self._refresh_security_page()
        self._refresh_settings_inputs()
        self._refresh_shortcut_status()
        if getattr(self, "_lang", "zh") == "en":
            _i18n_retranslate(self, "en")
            if hasattr(self, "_lang_btn"):
                self._lang_btn.setText("🌐 EN · 中文")

    def _refresh_dashboard(self) -> None:
        running = self._runner.is_running
        node = self._get_selected_node()

        if self._reconnecting_state:
            self._status_orb.set_state("reconnecting")
            self._hero_status_lbl.setText(
                f"断线重连中 ({self._reconnect.attempts}/{self._settings.auto_reconnect_max_retries})..."
            )
        elif running:
            self._status_orb.set_state("connected")
            self._hero_status_lbl.setText(f"已连接 · {self._runner.active_core_name}")
        else:
            self._status_orb.set_state("disconnected")
            self._hero_status_lbl.setText("未连接")

        if node:
            warn = "（占位符，请替换）" if node.is_placeholder() else ""
            self._hero_node_lbl.setText(f"[{node.get_protocol().badge}] {node.name} · {node.address}:{node.port} {warn}".strip())
            self._hero_proto_lbl.setText(
                f"引擎：{node.required_core()} · 协议：{node.get_protocol().label} · 调度：{self._settings.get_pool_strategy().label}"
            )
        else:
            self._hero_node_lbl.setText("尚未配置节点，请先前往「节点与订阅」导入")
            self._hero_proto_lbl.setText("支持 VLESS / VMess / Trojan / SS / Hysteria2 / TUIC")

        self._connect_btn.setText("断开连接" if (running or self._reconnecting_state) else "连接")
        self._connect_btn.setProperty("connected", running or self._reconnecting_state)
        self._connect_btn.style().unpolish(self._connect_btn)
        self._connect_btn.style().polish(self._connect_btn)

        proxy_on = self._proxy_manager.is_enabled_by_app
        self._sys_proxy_switch.set_checked_silently(proxy_on)
        hk_hint = f" · 快捷键 {self._settings.global_hotkey}" if self._settings.global_hotkey else ""
        self._proxy_desc_lbl.setText(
            f"已开启 127.0.0.1:{self._settings.http_port}{hk_hint} · 退出必关"
            if proxy_on
            else f"已关闭{hk_hint} · 退出自动关闭防断网"
        )

        assets = inspect_assets(self._paths.app_dir, self._settings.xray_binary_path, self._settings.singbox_binary_path)
        tun_r = check_tun_readiness(self._settings, assets)
        self._tun_switch.set_checked_silently(self._settings.tun_enabled)
        self._tun_admin_btn.setVisible(sys.platform == "win32" and not tun_r.is_admin)
        if self._tun_active:
            self._tun_desc_lbl.setText(f"运行中（{self._settings.tun_interface_name}）")
        elif self._settings.tun_enabled:
            self._tun_desc_lbl.setText("已启用（连接时挂载虚拟网卡）" if tun_r.ready else tun_r.reason)
        else:
            self._tun_desc_lbl.setText("接管全系统终端/游戏/UDP 流量（需管理员权限与 wintun.dll）")

        # 顶部安全与模式胶囊徽章
        self._badge_proxy.set_tone("success" if proxy_on else "neutral")
        self._badge_tun.set_tone("active" if self._tun_active else ("warn" if self._settings.tun_enabled else "neutral"))
        self._badge_ks.set_tone("danger" if self._kill_switch.is_armed else ("warn" if self._settings.kill_switch_enabled else "neutral"))
        self._badge_dns.set_tone("success" if self._settings.dns_anti_leak else "warn")
        self._badge_lan.set_tone("active" if self._settings.lan_share_enabled else "neutral")

        ps = self._settings.get_pool_strategy()
        self._badge_pool.setText(
            "LB" if ps == PoolStrategy.LOAD_BALANCE else ("FAILOVER" if ps == PoolStrategy.FAILOVER else "SINGLE")
        )
        self._badge_pool.set_tone("active" if ps != PoolStrategy.SINGLE else "neutral")

        # 快捷控件同步
        self._dash_autoswitch_chk.blockSignals(True)
        self._dash_autoswitch_chk.setChecked(self._settings.auto_switch_enabled)
        self._dash_autoswitch_chk.setText(f"高延迟自动换节点 (>{self._settings.auto_switch_threshold_ms}ms)")
        self._dash_autoswitch_chk.blockSignals(False)

        self._dash_reconnect_chk.blockSignals(True)
        self._dash_reconnect_chk.setChecked(self._settings.auto_reconnect_enabled)
        self._dash_reconnect_chk.blockSignals(False)

        idx_ps = self._dash_pool_combo.findData(self._settings.pool_strategy)
        if idx_ps >= 0:
            self._dash_pool_combo.blockSignals(True)
            self._dash_pool_combo.setCurrentIndex(idx_ps)
            self._dash_pool_combo.blockSignals(False)

        cur_mode = self._settings.get_routing_mode()
        for mode, btn in self._route_seg_buttons.items():
            btn.setProperty("selected", mode == cur_mode)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        listen_host = "0.0.0.0" if self._settings.lan_share_enabled else "127.0.0.1"
        self._http_metric.set_value(f"{listen_host}:{self._settings.http_port}", "局域网共享开启" if self._settings.lan_share_enabled else "仅本机回环")
        self._socks_metric.set_value(f"{listen_host}:{self._settings.socks_port}", "UDP + 域名嗅探")

        if node and node.id in self._latencies:
            res = self._latencies[node.id]
            self._latency_metric.set_value(
                f"{res.latency_ms} ms" if (res.ok and res.latency_ms) else "超时/失败",
                f"{res.method} 测速" if res.ok else (res.error or "不可达"),
            )
        else:
            self._latency_metric.set_value("未测试", "点击测延迟查看")

        pid = self._runner.pid
        if running and pid:
            dur = _format_duration(int(time.monotonic() - self._connected_at)) if self._connected_at else "00:00:00"
            self._core_metric.set_value(f"{self._runner.active_core_name} (PID {pid})", f"已运行 {dur}")
            self._uptime_pill.setText(f"⏱ {dur}")
            self._uptime_pill.set_tone("success")
        else:
            self._core_metric.set_value("未运行", "等待连接")
            self._uptime_pill.setText("⏱ 00:00:00")
            self._uptime_pill.set_tone("neutral")

        up_t, down_t = self._stats_collector.get_persisted_totals()
        q_status = self._traffic_guard.evaluate(up_t + down_t)
        if not running:
            self._traffic_card.update_stats(
                TrafficSnapshot(session_up=0, session_down=0, total_up=up_t, total_down=down_t),
                quota=q_status,
            )

        icon = create_app_icon(connected=running, ico_path=self._paths.icon_ico)
        self.setWindowIcon(icon)
        if self._tray is not None:
            self._tray.setIcon(icon)
            state_txt = f"已连接（{node.name}）" if (running and node) else "未连接"
            self._tray.setToolTip(f"{APP_NAME} v{APP_VERSION} · {state_txt}")
            self._tray_connect_action.setText("断开连接" if (running or self._reconnecting_state) else "连接")
            self._tray_proxy_action.setText("关闭系统代理" if proxy_on else "开启系统代理")

    def _refresh_nodes_table(self) -> None:
        keyword = self._node_search.text().strip().lower() if hasattr(self, "_node_search") else ""
        sub_names = {s.id: s.name for s in self._subscriptions}
        pool_ids = set(self._settings.pool_node_ids)

        self._visible_nodes = [
            n
            for n in self._nodes
            if not keyword
            or keyword in n.name.lower()
            or keyword in n.address.lower()
            or keyword in n.protocol.lower()
            or keyword in sub_names.get(n.subscription_id, "").lower()
        ]

        self._nodes_table.setRowCount(len(self._visible_nodes))
        self._placeholder_banner.setVisible(any(n.is_placeholder() for n in self._nodes))

        for row, node in enumerate(self._visible_nodes):
            selected = node.id == self._settings.selected_node_id
            status_item = QTableWidgetItem("● 当前" if selected else "○")
            if selected:
                status_item.setForeground(QColor("#0A84FF"))

            proto_item = QTableWidgetItem(node.get_protocol().badge)
            proto_item.setForeground(QColor("#38BDF8"))

            name_text = f"{node.name} [占位符]" if node.is_placeholder() else node.name
            name_item = QTableWidgetItem(name_text)
            server_item = QTableWidgetItem(f"{node.address}:{node.port}")

            origin = sub_names.get(node.subscription_id, "手动")
            pool_tag = " · ★ 池" if node.id in pool_ids else ""
            meta_item = QTableWidgetItem(f"{origin}{pool_tag}")

            lat = self._latencies.get(node.id)
            if lat is None:
                lat_item = QTableWidgetItem("未测试")
                lat_item.setForeground(QColor("#8E8E93"))
            elif lat.ok and lat.latency_ms is not None:
                lat_item = QTableWidgetItem(f"{lat.latency_ms} ms")
                if lat.latency_ms < 120:
                    lat_item.setForeground(QColor("#30D158"))
                elif lat.latency_ms < 280:
                    lat_item.setForeground(QColor("#FF9F0A"))
                else:
                    lat_item.setForeground(QColor("#FF453A"))
            else:
                lat_item = QTableWidgetItem("失败")
                lat_item.setToolTip(lat.error)
                lat_item.setForeground(QColor("#FF453A"))

            self._nodes_table.setItem(row, 0, status_item)
            self._nodes_table.setItem(row, 1, proto_item)
            self._nodes_table.setItem(row, 2, name_item)
            self._nodes_table.setItem(row, 3, server_item)
            self._nodes_table.setItem(row, 4, meta_item)
            self._nodes_table.setItem(row, 5, lat_item)
            if selected:
                self._nodes_table.selectRow(row)

    def _refresh_asset_status(self) -> None:
        s = inspect_assets(self._paths.app_dir, self._settings.xray_binary_path, self._settings.singbox_binary_path)
        self._sidebar_core_lbl.setText(
            f"Xray:{'✓' if s.xray_exists else '✗'}  sing-box:{'✓' if s.singbox_exists else '—'}"
        )
        self._sidebar_geo_lbl.setText(
            f"{'Geo完整' if s.geo_ready else '缺Geo'} · {'Wintun✓' if s.wintun_exists else '无Wintun'}"
        )
        self._asset_status_lbl.setText(
            f"资源目录：{s.asset_dir}\n"
            f"• Xray ({s.xray_path.name})：{'✓' if s.xray_exists else '✗'}   "
            f"• sing-box ({s.singbox_path.name}，Hy2/TUIC)：{'✓' if s.singbox_exists else '未放置(可选)'}\n"
            f"• geoip.dat：{'✓' if s.geoip_exists else '✗'}   • geosite.dat：{'✓' if s.geosite_exists else '✗'}   "
            f"• wintun.dll：{'✓' if s.wintun_exists else '未放置'}   • 管理员：{'✓' if is_windows_admin() else '普通用户'}"
        )

    def _refresh_pool_summary(self) -> None:
        members = self._get_pool_nodes()
        idx_s = self._pool_strategy_combo.findData(self._settings.pool_strategy)
        if idx_s >= 0:
            self._pool_strategy_combo.setCurrentIndex(idx_s)
        idx_b = self._balancer_mode_combo.findData(self._settings.balancer_mode)
        if idx_b >= 0:
            self._balancer_mode_combo.setCurrentIndex(idx_b)
        self._pool_summary_lbl.setText(
            f"策略：{self._settings.get_pool_strategy().label} · 当前节点池成员：{len(members)} 个有效节点（可在节点页点击「★ 加入/移出均衡池」）"
        )

    def _refresh_rule_sub_summary(self) -> None:
        enabled = [r for r in self._rule_subs if r.enabled]
        tot_d = sum(r.domain_count for r in enabled)
        tot_ip = sum(r.ip_count for r in enabled)
        self._rule_sub_summary_lbl.setText(
            "尚未添加外部规则订阅 · 支持 Surge / Shadowrocket / Clash 规则集"
            if not self._rule_subs
            else f"共 {len(self._rule_subs)} 份规则订阅（启用 {len(enabled)} 份），已缓存 {tot_d} 条域名 + {tot_ip} 条 IP-CIDR"
        )

    def _refresh_routing_inputs(self) -> None:
        self._block_ads_chk.setChecked(self._settings.block_ads)
        self._direct_domains_edit.setPlainText("\n".join(self._settings.custom_direct_domains))
        self._proxy_domains_edit.setPlainText("\n".join(self._settings.custom_proxy_domains))

    def _refresh_audit_json(self) -> None:
        node = self._get_selected_node() or ProxyNode()
        assets = inspect_assets(self._paths.app_dir, self._settings.xray_binary_path, self._settings.singbox_binary_path)
        rule_sets = self._store.load_active_rule_sets(self._rule_subs)
        enable_native_tun = self._settings.tun_enabled and self._settings.get_tun_engine() == TunEngine.XRAY_TUN
        pool_nodes = self._get_pool_nodes()

        if node.required_core() == "sing-box":
            cfg, warnings = generate_singbox_config(
                node=node,
                settings=self._settings,
                rule_sets=rule_sets,
                enable_native_tun=enable_native_tun,
                pool_nodes=pool_nodes,
            )
            self._audit_title_lbl.setText("运行时 sing-box 配置 JSON（Hysteria2 / TUIC 实时可审计预览）")
        else:
            cfg, warnings = generate_xray_config(
                node=node,
                settings=self._settings,
                has_geoip=assets.geoip_exists,
                has_geosite=assets.geosite_exists,
                rule_sets=rule_sets,
                enable_native_tun=enable_native_tun,
                pool_nodes=pool_nodes,
            )
            self._audit_title_lbl.setText("运行时 Xray-core 配置 JSON（实时可审计预览）")

        prefix = "// 注意：\n" + "\n".join(f"// - {w}" for w in warnings) + "\n\n" if warnings else ""
        self._audit_json_view.setPlainText(prefix + json.dumps(cfg, ensure_ascii=False, indent=2))

    def _refresh_security_page(self) -> None:
        self._ks_switch.set_checked_silently(self._settings.kill_switch_enabled)
        if self._kill_switch.is_armed:
            self._ks_status_badge.setText("防火墙规则已激活")
            self._ks_status_badge.set_tone("danger")
        elif self._settings.kill_switch_enabled:
            self._ks_status_badge.setText("待连接后激活")
            self._ks_status_badge.set_tone("warn")
        else:
            self._ks_status_badge.setText("未激活")
            self._ks_status_badge.set_tone("neutral")

        self._dns_antileak_chk.setChecked(self._settings.dns_anti_leak)
        self._block_ipv6_chk.setChecked(self._settings.block_ipv6_leak)
        self._remote_dns_edit.setText(self._settings.remote_dns_url)
        self._direct_dns_edit.setText(self._settings.direct_dns_server)

        self._lan_switch.set_checked_silently(self._settings.lan_share_enabled)
        self._lan_user_edit.setText(self._settings.lan_auth_user)
        self._lan_pass_edit.setText(self._settings.lan_auth_pass)
        if self._settings.lan_share_enabled:
            ips = detect_lan_ipv4_addresses()
            ip_str = ", ".join(ips[:3]) if ips else "本机局域网IP"
            auth_note = "已开启密码鉴权" if (self._settings.lan_auth_user and self._settings.lan_auth_pass) else "免密接入"
            self._lan_addr_lbl.setText(
                f"已开启 ({auth_note}) · 手机/平板/主机可配置 HTTP {ip_str}:{self._settings.http_port} / SOCKS5 :{self._settings.socks_port}"
            )
        else:
            self._lan_addr_lbl.setText("未开启 · 代理端口严格绑定 127.0.0.1（仅限本机访问）")

        mode_val = self._settings.encrypt_mode if self._settings.encrypt_config_enabled else "plain"
        idx_enc = self._enc_mode_combo.findData(mode_val)
        if idx_enc >= 0:
            self._enc_mode_combo.setCurrentIndex(idx_enc)
        if self._settings.encrypt_config_enabled:
            self._enc_badge.setText(f"已加密 ({self._settings.encrypt_mode.upper()})")
            self._enc_badge.set_tone("success")
        else:
            self._enc_badge.setText("明文 JSON")
            self._enc_badge.set_tone("neutral")

        self._auto_backup_chk.blockSignals(True)
        self._auto_backup_chk.setChecked(self._settings.auto_backup_enabled)
        self._auto_backup_chk.blockSignals(False)
        self._refresh_backup_table()

    def _refresh_backup_table(self) -> None:
        self._backups_cache = self._backup_manager.list_backups()
        self._backup_table.setRowCount(len(self._backups_cache))
        for r, item in enumerate(self._backups_cache):
            self._backup_table.setItem(r, 0, QTableWidgetItem(item.filename))
            self._backup_table.setItem(r, 1, QTableWidgetItem(item.created_at))
            self._backup_table.setItem(r, 2, QTableWidgetItem(str(item.file_count)))
            self._backup_table.setItem(r, 3, QTableWidgetItem(format_bytes(item.size_bytes)))
            self._backup_table.setItem(r, 4, QTableWidgetItem(item.note))

    def _refresh_settings_inputs(self) -> None:
        idx_t = self._theme_combo.findData(self._settings.theme)
        if idx_t >= 0:
            self._theme_combo.blockSignals(True)
            self._theme_combo.setCurrentIndex(idx_t)
            self._theme_combo.blockSignals(False)

        self._autostart_switch.set_checked_silently(self._autostart.is_enabled())
        idx_hk = self._hotkey_combo.findData(self._settings.global_hotkey)
        if idx_hk >= 0:
            self._hotkey_combo.setCurrentIndex(idx_hk)

        idx_eng = self._tun_engine_combo.findData(self._settings.tun_engine)
        if idx_eng >= 0:
            self._tun_engine_combo.setCurrentIndex(idx_eng)
        self._tun_iface_edit.setText(self._settings.tun_interface_name)
        self._tun_mtu_spin.setValue(int(self._settings.tun_mtu))

        self._autoswitch_chk.setChecked(self._settings.auto_switch_enabled)
        self._autoswitch_threshold_spin.setValue(int(self._settings.auto_switch_threshold_ms))
        self._autoswitch_interval_spin.setValue(int(self._settings.auto_switch_interval_sec))
        self._autoswitch_streak_spin.setValue(int(self._settings.auto_switch_consecutive))

        self._reconnect_chk.setChecked(self._settings.auto_reconnect_enabled)
        self._reconnect_retries_spin.setValue(int(self._settings.auto_reconnect_max_retries))

        self._sub_auto_chk.setChecked(bool(getattr(self._settings, "subscription_auto_update_enabled", True)))
        idx_sub = self._sub_auto_interval_combo.findData(int(getattr(self._settings, "subscription_auto_update_interval_hours", 12) or 12))
        if idx_sub >= 0:
            self._sub_auto_interval_combo.setCurrentIndex(idx_sub)
        last_auto = str(getattr(self._settings, "subscription_last_auto_update_at", "") or "")
        self._sub_auto_last_lbl.setText(last_auto.replace("T", " ")[:16] if last_auto else "从未")

        self._quota_gb_spin.setValue(float(self._settings.traffic_quota_gb))
        self._quota_warn_spin.setValue(int(self._settings.traffic_warn_percent))
        idx_ba = self._breaker_action_combo.findData(self._settings.traffic_breaker_action)
        if idx_ba >= 0:
            self._breaker_action_combo.setCurrentIndex(idx_ba)

        self._http_port_spin.setValue(int(self._settings.http_port))
        self._socks_port_spin.setValue(int(self._settings.socks_port))
        self._api_port_spin.setValue(int(self._settings.api_port))
        self._xray_path_edit.setText(self._settings.xray_binary_path)
        self._singbox_path_edit.setText(self._settings.singbox_binary_path)
        idx_lvl = self._log_level_combo.findText(self._settings.xray_log_level)
        if idx_lvl >= 0:
            self._log_level_combo.setCurrentIndex(idx_lvl)
        idx_lat = self._latency_mode_combo.findData(self._settings.latency_mode)
        if idx_lat >= 0:
            self._latency_mode_combo.setCurrentIndex(idx_lat)
        self._latency_url_edit.setText(self._settings.latency_test_url)
        self._auto_sort_chk.setChecked(self._settings.auto_sort_after_ping)
        self._exit_ip_url_edit.setText(self._settings.exit_ip_url)
        self._auto_proxy_chk.setChecked(self._settings.auto_enable_system_proxy)
        self._tray_minimize_chk.setChecked(self._settings.minimize_to_tray)

    def _refresh_shortcut_status(self) -> None:
        desk_ok = self._shortcuts.desktop_exists()
        self._desktop_sc_lbl.setText(f"桌面快捷方式：{'✓ 已创建' if desk_ok else '未创建'}")
        self._desktop_sc_btn.setText("移除桌面快捷方式" if desk_ok else "创建桌面快捷方式")
        menu_ok = self._shortcuts.start_menu_exists()
        self._startmenu_sc_lbl.setText(f"开始菜单快捷方式：{'✓ 已创建' if menu_ok else '未创建'}")
        self._startmenu_sc_btn.setText("移除开始菜单快捷方式" if menu_ok else "创建开始菜单快捷方式")

    # ------------------------------------------------------------------
    # 双核心连接、端口冲突预检、TUN、Kill Switch、熔断、重连
    # ------------------------------------------------------------------
    def _tick_uptime(self) -> None:
        if not self._runner.is_running or self._connected_at is None:
            return
        elapsed = int(time.monotonic() - self._connected_at)
        if elapsed >= 15 and self._reconnect.attempts > 0:
            self._reconnect.mark_connection_healthy()
        dur = _format_duration(elapsed)
        self._uptime_pill.setText(f"⏱ {dur}")
        pid = self._runner.pid
        if pid:
            self._core_metric.set_value(f"{self._runner.active_core_name} (PID {pid})", f"已运行 {dur}")

    def _poll_traffic_async(self) -> None:
        if not self._runner.is_running or self._traffic_polling or self._runner.active_core_name != "xray":
            return
        assets = inspect_assets(self._paths.app_dir, self._settings.xray_binary_path, self._settings.singbox_binary_path)
        if not assets.xray_exists:
            return
        self._traffic_polling = True
        api_port = int(self._settings.api_port)

        def worker() -> None:
            try:
                snap = self._stats_collector.poll_xray(assets.xray_path, api_port)
                if snap is not None:
                    self._signals.traffic_updated.emit(snap)
            finally:
                self._traffic_polling = False

        threading.Thread(target=worker, daemon=True, name="stats-poll").start()

    def _on_traffic_updated_ui(self, snap: TrafficSnapshot) -> None:
        q_status: QuotaStatus = self._traffic_guard.evaluate(snap.grand_total)
        self._traffic_card.update_stats(snap, quota=q_status)
        if q_status.newly_warned:
            self._log_store.append(q_status.message, source="CLIENT", level="WARN")
            if self._tray is not None:
                self._tray.showMessage("Aviqo 流量预警", q_status.message, QSystemTrayIcon.MessageIcon.Warning, 4000)
        if q_status.newly_tripped:
            self._log_store.append(q_status.message, source="CLIENT", level="ERROR")
            if self._tray is not None:
                self._tray.showMessage("Aviqo 流量熔断提醒", q_status.message, QSystemTrayIcon.MessageIcon.Critical, 5000)
            if q_status.should_disconnect:
                self._disconnect_vpn(user_initiated=True)
                QMessageBox.warning(self, "已触发流量熔断", q_status.message)

    def _reset_traffic_stats(self) -> None:
        snap = self._stats_collector.reset_all()
        self._traffic_guard.reset()
        self._store.save_traffic_totals(0, 0)
        self._traffic_card.update_stats(snap, quota=self._traffic_guard.evaluate(0))
        self._log_store.append("已清零本地累计流量并复位熔断保护。", source="CLIENT", level="INFO")

    def _toggle_connection(self) -> None:
        if self._runner.is_running or self._reconnecting_state:
            self._disconnect_vpn(user_initiated=True)
        else:
            self._connect_vpn(is_retry=False)

    def _connect_vpn(self, is_retry: bool = False) -> None:
        node = self._get_selected_node()
        if node is None:
            if not is_retry:
                QMessageBox.warning(self, "未选择节点", "请先在「节点与订阅」中添加或导入节点。")
            return
        if node.is_placeholder():
            if not is_retry:
                QMessageBox.warning(self, "当前为占位符节点", "当前节点仍为示例占位符，请先导入或编辑真实节点。")
            return

        errors = node.validate()
        if errors:
            if not is_retry:
                QMessageBox.warning(self, "节点配置无效", "\n".join(f"• {e}" for e in errors))
            return

        assets = inspect_assets(self._paths.app_dir, self._settings.xray_binary_path, self._settings.singbox_binary_path)
        need_core = node.required_core()
        binary_path = assets.singbox_path if need_core == "sing-box" else assets.xray_path
        if not binary_path.is_file():
            if not is_retry:
                QMessageBox.critical(
                    self,
                    f"未找到 {need_core} 核心",
                    f"协议 {node.get_protocol().badge} 需要 {need_core} 核心，但未找到：\n{binary_path}\n\n请参考 bin/README.md 放置官方开源核心。",
                )
            return

        # 停止旧实例后再进行端口占用预检
        self._tun_runner.stop()
        self._tun_active = False
        self._runner.stop()

        listen_bind = "0.0.0.0" if self._settings.lan_share_enabled else "127.0.0.1"
        for pname, pnum in (("HTTP", self._settings.http_port), ("SOCKS5", self._settings.socks_port)):
            if not check_port_available(listen_bind, pnum):
                msg = f"本地 {pname} 端口 {pnum} 已被其他程序占用，请在「偏好设置」更换端口。"
                self._log_store.append(msg, source="CLIENT", level="ERROR")
                if not is_retry:
                    QMessageBox.warning(self, "端口冲突", msg)
                return

        self._stats_collector.reset_session()
        up_t, down_t = self._stats_collector.get_persisted_totals()
        self._store.save_traffic_totals(up_t, down_t)

        q_pre = self._traffic_guard.evaluate(up_t + down_t)
        if q_pre.level.value == "tripped" and self._settings.get_breaker_action() == BreakerAction.DISCONNECT:
            if not is_retry:
                QMessageBox.warning(self, "流量熔断生效中", "已达到流量上限，请先清零统计或提高限额。")
            return

        use_native_tun = False
        use_tun2socks = False
        if self._settings.tun_enabled:
            readiness = check_tun_readiness(self._settings, assets)
            if readiness.ready:
                use_native_tun = readiness.engine == TunEngine.XRAY_TUN
                use_tun2socks = readiness.engine == TunEngine.TUN2SOCKS
            else:
                self._log_store.append(f"TUN 模式未就绪，已回退普通代理：{readiness.reason}", source="CLIENT", level="WARN")

        rule_sets = self._store.load_active_rule_sets(self._rule_subs)
        pool_nodes = self._get_pool_nodes()

        if need_core == "sing-box":
            config, warnings = generate_singbox_config(
                node=node,
                settings=self._settings,
                rule_sets=rule_sets,
                enable_native_tun=use_native_tun,
                pool_nodes=pool_nodes,
            )
        else:
            config, warnings = generate_xray_config(
                node=node,
                settings=self._settings,
                has_geoip=assets.geoip_exists,
                has_geosite=assets.geosite_exists,
                rule_sets=rule_sets,
                enable_native_tun=use_native_tun,
                pool_nodes=pool_nodes,
            )

        for w in warnings:
            self._log_store.append(w, source="CLIENT", level="WARN")

        try:
            self._runner.start(binary_path, assets.asset_dir, config, core_name=need_core)
            if use_tun2socks:
                self._tun_runner.start(
                    assets.tun2socks_path,
                    self._settings.tun_interface_name,
                    self._settings.socks_port,
                    self._settings.tun_mtu,
                )
                self._tun_active = True
            elif use_native_tun:
                self._tun_active = True
        except Exception as exc:
            self._tun_runner.stop()
            self._tun_active = False
            self._log_store.append(f"启动 {need_core} 失败：{exc}", source="CLIENT", level="ERROR")
            if not is_retry:
                QMessageBox.critical(self, "启动失败", str(exc))
            return

        self._reconnecting_state = False
        self._reconnect.mark_user_connected()
        self._auto_switch.reset()
        self._connected_at = time.monotonic()
        self._uptime_timer.start()
        self._traffic_timer.start()
        if self._settings.auto_switch_enabled:
            self._auto_switch_timer.setInterval(max(15, self._settings.auto_switch_interval_sec) * 1000)
            self._auto_switch_timer.start()

        if self._settings.auto_enable_system_proxy:
            self._log_store.append(self._proxy_manager.enable("127.0.0.1", self._settings.http_port), source="CLIENT", level="INFO")

        if self._settings.kill_switch_enabled:
            ok_ks, ks_msg = self._kill_switch.arm(binary_path)
            self._log_store.append(ks_msg, source="CLIENT", level="INFO" if ok_ks else "WARN")

        self._log_store.append(
            f"已通过 {need_core} 连接 [{node.get_protocol().badge}] {node.name} ({node.address}:{node.port}) · "
            f"调度：{self._settings.get_pool_strategy().label}",
            source="CLIENT",
            level="INFO",
        )
        self._refresh_dashboard()
        self._refresh_security_page()
        self._refresh_audit_json()

    def _disconnect_vpn(self, user_initiated: bool = True) -> None:
        if user_initiated:
            self._reconnect.mark_user_disconnected()
            self._reconnect_generation += 1
            self._reconnecting_state = False

        self._uptime_timer.stop()
        self._traffic_timer.stop()
        self._auto_switch_timer.stop()
        self._connected_at = None

        self._stats_collector.reset_session()
        up_t, down_t = self._stats_collector.get_persisted_totals()
        self._store.save_traffic_totals(up_t, down_t)

        if self._kill_switch.is_armed and user_initiated:
            self._log_store.append(self._kill_switch.disarm(), source="CLIENT", level="INFO")
        if self._proxy_manager.is_enabled_by_app:
            self._log_store.append(self._proxy_manager.disable(), source="CLIENT", level="INFO")

        self._tun_runner.stop()
        self._tun_active = False
        self._runner.stop()
        self._refresh_dashboard()
        self._refresh_security_page()

    def _on_xray_unexpected_exit_ui(self, returncode: int) -> None:
        self._uptime_timer.stop()
        self._traffic_timer.stop()
        self._auto_switch_timer.stop()
        self._connected_at = None
        self._tun_runner.stop()
        self._tun_active = False

        if self._proxy_manager.is_enabled_by_app:
            self._log_store.append(self._proxy_manager.disable(), source="CLIENT", level="WARN")

        plan = self._reconnect.on_unexpected_disconnect()
        if plan.should_retry:
            self._reconnecting_state = True
            self._reconnect_generation += 1
            gen = self._reconnect_generation
            self._log_store.append(
                f"断线自动重连：第 {plan.attempt}/{plan.max_retries} 次，{plan.delay_seconds} 秒后重试...",
                source="CLIENT",
                level="WARN",
            )
            self._refresh_dashboard()
            QTimer.singleShot(plan.delay_seconds * 1000, lambda g=gen: self._execute_scheduled_reconnect(g))
            return

        self._reconnecting_state = False
        # 若所有重连均耗尽且未处于用户手动保持 Kill Switch 锁定，提醒用户
        self._refresh_dashboard()
        self._refresh_security_page()
        QMessageBox.warning(
            self,
            "核心已停止",
            f"核心意外退出（退出码 {returncode}）。系统代理已自动关闭；"
            + ("Kill Switch 防火墙保护仍处于激活状态，防止明文泄漏。" if self._kill_switch.is_armed else "请查看实时日志排查。"),
        )

    def _execute_scheduled_reconnect(self, generation: int) -> None:
        if generation != self._reconnect_generation or not self._reconnecting_state:
            return
        self._connect_vpn(is_retry=True)

    # ------------------------------------------------------------------
    # 安全中心操作：Kill Switch / DNS 防泄漏检测 / 局域网共享 / 加密存储 / 备份恢复
    # ------------------------------------------------------------------
    def _on_kill_switch_toggled(self, checked: bool) -> None:
        self._settings.kill_switch_enabled = checked
        self._store.save_settings(self._settings)
        if checked:
            if self._runner.is_running and self._runner.active_binary_path is not None:
                ok, msg = self._kill_switch.arm(self._runner.active_binary_path)
                self._log_store.append(msg, source="CLIENT", level="INFO" if ok else "WARN")
                if not ok:
                    self._settings.kill_switch_enabled = False
                    self._store.save_settings(self._settings)
                    QMessageBox.warning(self, "Kill Switch 提示", msg)
            else:
                self._log_store.append("已预约 Kill Switch：连接节点后自动激活防火墙规则。", source="CLIENT", level="INFO")
        else:
            self._log_store.append(self._kill_switch.disarm(), source="CLIENT", level="INFO")
        self._refresh_dashboard()
        self._refresh_security_page()

    def _run_dns_leak_check(self) -> None:
        self._dns_test_btn.setEnabled(False)
        self._dns_test_btn.setText("检测中...")
        self._dns_report_lbl.setText("正在验证代理加密 DoH 解析与本地 DNS 状态...")

        anti_leak = self._dns_antileak_chk.isChecked()
        running = self._runner.is_running
        http_port = int(self._settings.http_port)
        tun_on = self._tun_active
        blk_v6 = self._block_ipv6_chk.isChecked()

        def worker() -> None:
            rep = run_dns_leak_test(
                dns_anti_leak_enabled=anti_leak,
                proxy_running=running,
                proxy_host="127.0.0.1",
                proxy_port=http_port,
                tun_active=tun_on,
                block_ipv6_leak=blk_v6,
            )
            self._signals.dns_leak_ready.emit(rep)

        threading.Thread(target=worker, daemon=True, name="dns-leak-test").start()

    def _on_dns_leak_ready_ui(self, report: DnsLeakReport) -> None:
        self._dns_test_btn.setEnabled(True)
        self._dns_test_btn.setText("一键 DNS 防泄漏检测")

        tone_map = {"SAFE": ("安全无泄漏", "success"), "WARNING": ("需注意", "warn"), "LEAK_RISK": ("存在风险", "danger")}
        lbl, tone = tone_map.get(report.status, ("已完成", "neutral"))
        self._dns_badge.setText(lbl)
        self._dns_badge.set_tone(tone)

        lines = [report.summary]
        for rec in report.recommendations[:3]:
            lines.append(f"• {rec}")
        self._dns_report_lbl.setText("\n".join(lines))
        self._log_store.append(f"[DNS检测] {report.summary}", source="CLIENT", level="INFO" if report.status == "SAFE" else "WARN")

    def _on_lan_share_toggled(self, checked: bool) -> None:
        self._settings.lan_share_enabled = checked
        self._store.save_settings(self._settings)
        self._log_store.append(
            f"局域网共享已{'开启（绑定 0.0.0.0）' if checked else '关闭（仅 127.0.0.1）'}。",
            source="CLIENT",
            level="INFO",
        )
        self._refresh_security_page()
        self._refresh_dashboard()
        self._refresh_audit_json()
        if self._runner.is_running:
            self._connect_vpn()

    def _save_security_network_settings(self) -> None:
        self._settings.dns_anti_leak = self._dns_antileak_chk.isChecked()
        self._settings.block_ipv6_leak = self._block_ipv6_chk.isChecked()
        self._settings.remote_dns_url = self._remote_dns_edit.text().strip() or "https+local://1.1.1.1/dns-query"
        self._settings.direct_dns_server = self._direct_dns_edit.text().strip() or "223.5.5.5"
        self._settings.lan_auth_user = self._lan_user_edit.text().strip()
        self._settings.lan_auth_pass = self._lan_pass_edit.text().strip()
        self._store.save_settings(self._settings)
        self._log_store.append("已保存 DNS 防泄漏与局域网认证设置。", source="CLIENT", level="INFO")
        self._refresh_all_views()
        if self._runner.is_running:
            self._connect_vpn()

    def _apply_encryption_mode(self) -> None:
        mode = str(self._enc_mode_combo.currentData() or "plain")
        master_pwd = ""
        if mode == "password":
            pwd, ok = QInputDialog.getText(
                self,
                "设置配置加密主密码",
                "请输入至少 6 位主密码（采用 PBKDF2-HMAC-SHA256 + AES-256-GCM 加密，请牢记）：",
                QLineEdit.EchoMode.Password,
            )
            if not ok or len(pwd) < 6:
                QMessageBox.warning(self, "提示", "主密码至少需要 6 位字符，已取消变更。")
                return
            master_pwd = pwd

        if self._settings.auto_backup_enabled:
            self._backup_manager.create_backup(note="切换配置加密前自动备份")

        try:
            if mode == "plain":
                self._store.configure_encryption(enabled=False)
                self._settings.encrypt_config_enabled = False
            else:
                self._store.configure_encryption(enabled=True, mode=mode, master_password=master_pwd)
                self._settings.encrypt_config_enabled = True
                self._settings.encrypt_mode = mode

            # 立即用新加密策略重落盘节点与订阅文件
            self._store.save_nodes(self._nodes)
            self._store.save_subscriptions(self._subscriptions)
            self._store.save_settings(self._settings)
        except CryptoStorageError as exc:
            QMessageBox.critical(self, "加密失败", str(exc))
            return

        self._log_store.append(f"本地配置加密策略已更新：{mode.upper()}", source="CLIENT", level="INFO")
        self._refresh_security_page()
        QMessageBox.information(self, "加密策略已生效", f"节点与订阅文件已按 {mode.upper()} 模式保存。")

    def _on_auto_backup_toggled(self, checked: bool) -> None:
        self._settings.auto_backup_enabled = checked
        self._store.save_settings(self._settings)

    def _create_manual_backup(self) -> None:
        info = self._backup_manager.create_backup(note="用户手动备份")
        self._log_store.append(f"已创建配置备份：{info.filename}（{info.file_count} 个文件）", source="CLIENT", level="INFO")
        self._refresh_backup_table()
        QMessageBox.information(self, "备份成功", f"已创建完整配置备份：\n{info.path}")

    def _selected_backup(self) -> BackupInfo | None:
        r = self._backup_table.currentRow()
        return self._backups_cache[r] if 0 <= r < len(self._backups_cache) else None

    def _verify_selected_backup(self) -> None:
        item = self._selected_backup()
        if item is None:
            QMessageBox.information(self, "提示", "请先选中一条备份记录。")
            return
        ok, msg = self._backup_manager.verify_backup(item.path)
        if ok:
            QMessageBox.information(self, "完整性校验通过", msg)
        else:
            QMessageBox.warning(self, "校验失败", msg)

    def _restore_selected_backup(self) -> None:
        item = self._selected_backup()
        if item is None:
            QMessageBox.information(self, "提示", "请先选中一条备份记录。")
            return
        if QMessageBox.question(self, "确认恢复", f"确定从 {item.filename} 恢复全部配置吗？（恢复前会自动创建安全快照）") != QMessageBox.StandardButton.Yes:
            return
        try:
            msg = self._backup_manager.restore_backup(item.path, create_safety_snapshot=True)
            self._settings = self._store.load_settings()
            self._nodes = self._store.load_nodes()
            self._subscriptions = self._store.load_subscriptions()
            self._rule_subs = self._store.load_rule_subscriptions()
            self._log_store.append(msg, source="CLIENT", level="INFO")
            self._refresh_all_views()
            QMessageBox.information(self, "恢复成功", msg)
        except Exception as exc:
            QMessageBox.critical(self, "恢复失败", str(exc))

    def _delete_selected_backup(self) -> None:
        item = self._selected_backup()
        if item is None:
            return
        self._backup_manager.delete_backup(item.path)
        self._refresh_backup_table()

    # ------------------------------------------------------------------
    # 剪贴板导入 & 扫一扫导入节点二维码（屏幕 / 图片 / 摄像头）
    # ------------------------------------------------------------------
    def _import_parsed_nodes(self, new_nodes: list[ProxyNode], skipped: int, source_label: str) -> None:
        if not new_nodes:
            QMessageBox.warning(self, "未识别到有效节点", f"从{source_label}未解析到支持的协议链接（跳过 {skipped} 项）。")
            return
        if self._settings.auto_backup_enabled:
            self._backup_manager.create_backup(note=f"{source_label}前自动备份")
        had_only_placeholder = len(self._nodes) == 1 and self._nodes[0].is_placeholder()
        self._nodes.extend(new_nodes)
        if had_only_placeholder or not self._get_selected_node():
            self._settings.selected_node_id = new_nodes[0].id
            self._store.save_settings(self._settings)
        self._store.save_nodes(self._nodes)
        self._log_store.append(
            f"从{source_label}成功导入 {len(new_nodes)} 个节点（跳过 {skipped} 项）。",
            source="CLIENT",
            level="INFO",
        )
        self._refresh_all_views()
        QMessageBox.information(self, "导入成功", f"从{source_label}成功导入 {len(new_nodes)} 个节点！")

    def _import_from_clipboard(self) -> None:
        clip_text = QApplication.clipboard().text() or ""
        if not clip_text.strip():
            QMessageBox.information(self, "剪贴板为空", "请先复制 vless:// / vmess:// / trojan:// / ss:// / hy2:// / tuic:// 节点链接或订阅内容。")
            return
        nodes, skipped = parse_clipboard_nodes(clip_text)
        self._import_parsed_nodes(nodes, skipped, "剪贴板")

    def _scan_qr_from_screen(self) -> None:
        """截取当前主屏幕画面，在本地内存/临时文件离线解码二维码，用完立即销毁截图。"""
        screen = QApplication.primaryScreen()
        if screen is None:
            QMessageBox.warning(self, "截屏失败", "未检测到可用屏幕。")
            return

        # 截屏前短暂隐藏本窗口，避免遮挡桌面上的节点二维码
        was_visible = self.isVisible()
        if was_visible:
            self.hide()
            QApplication.processEvents()
            time.sleep(0.18)

        tmp_path: Path | None = None
        try:
            pixmap = screen.grabWindow(0)
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                tmp_path = Path(tf.name)
            pixmap.save(str(tmp_path), "PNG")
            decoded_texts = decode_qr_from_image_file(tmp_path)
        except QrScanError as exc:
            QMessageBox.warning(self, "屏幕扫码失败", str(exc))
            return
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            if was_visible:
                self.showNormal()
                self.raise_()

        if not decoded_texts:
            QMessageBox.information(self, "未检测到二维码", "当前屏幕画面中未识别到清晰的节点二维码，请将二维码放大后重试。")
            return
        nodes, skipped = parse_clipboard_nodes("\n".join(decoded_texts))
        self._import_parsed_nodes(nodes, skipped, "屏幕扫一扫")

    def _scan_qr_from_image_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择节点二维码图片", "", "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp)")
        if not path:
            return
        try:
            decoded_texts = decode_qr_from_image_file(Path(path))
        except QrScanError as exc:
            QMessageBox.warning(self, "图片扫码失败", str(exc))
            return
        if not decoded_texts:
            QMessageBox.information(self, "未检测到二维码", "图片中未识别到有效二维码。")
            return
        nodes, skipped = parse_clipboard_nodes("\n".join(decoded_texts))
        self._import_parsed_nodes(nodes, skipped, "二维码图片")

    def _scan_qr_from_camera(self) -> None:
        self._log_store.append("正在开启本机摄像头扫描节点二维码（最长 12 秒，纯离线本地识别）...", source="CLIENT", level="INFO")

        def worker() -> None:
            try:
                texts = decode_qr_from_camera(timeout_seconds=12.0)
                self._signals.camera_qr_ready.emit(texts, "")
            except QrScanError as exc:
                self._signals.camera_qr_ready.emit([], str(exc))

        threading.Thread(target=worker, daemon=True, name="camera-qr-scan").start()

    def _on_camera_qr_ready_ui(self, texts: list[str], error: str) -> None:
        if error:
            QMessageBox.warning(self, "摄像头扫码提示", error)
            return
        if not texts:
            QMessageBox.information(self, "摄像头扫码超时", "12 秒内未识别到节点二维码，摄像头已自动关闭。")
            return
        nodes, skipped = parse_clipboard_nodes("\n".join(texts))
        self._import_parsed_nodes(nodes, skipped, "摄像头扫一扫")

    # ------------------------------------------------------------------
    # 负载均衡 / 故障转移节点池管理
    # ------------------------------------------------------------------
    def _on_quick_pool_changed(self, index: int) -> None:
        val = str(self._dash_pool_combo.itemData(index) or PoolStrategy.SINGLE.value)
        if val == self._settings.pool_strategy:
            return
        self._settings.pool_strategy = val
        if val != PoolStrategy.SINGLE.value and len(self._get_pool_nodes()) < 2:
            self._settings.pool_node_ids = [n.id for n in self._nodes if not n.is_placeholder()]
        self._store.save_settings(self._settings)
        self._log_store.append(f"出站调度已切换为：{self._settings.get_pool_strategy().label}", source="CLIENT", level="INFO")
        self._refresh_all_views()
        if self._runner.is_running:
            self._connect_vpn()

    def _toggle_highlighted_pool_member(self) -> None:
        node = self._get_highlighted_node()
        if node is None:
            return
        if node.is_placeholder():
            QMessageBox.warning(self, "提示", "占位符节点不能加入均衡池。")
            return
        ids = list(self._settings.pool_node_ids)
        if node.id in ids:
            ids.remove(node.id)
            self._log_store.append(f"已将「{node.name}」移出均衡/故障转移池。", source="CLIENT", level="INFO")
        else:
            ids.append(node.id)
            self._log_store.append(f"已将「{node.name}」加入均衡/故障转移池。", source="CLIENT", level="INFO")
        self._settings.pool_node_ids = ids
        self._store.save_settings(self._settings)
        self._refresh_nodes_table()
        self._refresh_pool_summary()
        self._refresh_audit_json()

    def _add_all_valid_nodes_to_pool(self) -> None:
        self._settings.pool_node_ids = [n.id for n in self._nodes if not n.is_placeholder()]
        self._store.save_settings(self._settings)
        self._log_store.append(f"已将全部 {len(self._settings.pool_node_ids)} 个有效节点加入调度池。", source="CLIENT", level="INFO")
        self._refresh_all_views()

    def _apply_pool_settings(self) -> None:
        self._settings.pool_strategy = str(self._pool_strategy_combo.currentData() or PoolStrategy.SINGLE.value)
        self._settings.balancer_mode = str(self._balancer_mode_combo.currentData() or BalancerMode.LEAST_PING.value)
        self._store.save_settings(self._settings)
        self._log_store.append(
            f"已应用节点池调度：{self._settings.get_pool_strategy().label} / {self._settings.get_balancer_mode().label}",
            source="CLIENT",
            level="INFO",
        )
        self._refresh_all_views()
        if self._runner.is_running:
            self._connect_vpn()

    # ------------------------------------------------------------------
    # TUN、系统代理、快捷键、自动切换、出口 IP、订阅与基础操作
    # ------------------------------------------------------------------
    def _on_tun_toggled(self, checked: bool) -> None:
        if checked:
            assets = inspect_assets(self._paths.app_dir, self._settings.xray_binary_path, self._settings.singbox_binary_path)
            r = check_tun_readiness(self._settings, assets)
            if not r.is_admin and sys.platform == "win32":
                self._tun_switch.set_checked_silently(False)
                if QMessageBox.question(self, "需要管理员权限", "启用 TUN 虚拟网卡需要管理员权限，是否立即以管理员身份重启？") == QMessageBox.StandardButton.Yes:
                    self._settings.tun_enabled = True
                    self._store.save_settings(self._settings)
                    self._request_admin_relaunch()
                return
            if not r.ready:
                self._tun_switch.set_checked_silently(False)
                QMessageBox.warning(self, "TUN 组件未就绪", r.reason)
                return

        self._settings.tun_enabled = checked
        self._store.save_settings(self._settings)
        if self._runner.is_running:
            self._connect_vpn()
        else:
            self._refresh_dashboard()
            self._refresh_audit_json()

    def _request_admin_relaunch(self) -> None:
        if sys.platform != "win32":
            QMessageBox.information(self, "提示", "仅 Windows 支持管理员 UAC 提权重启。")
            return
        self.shutdown()
        if relaunch_as_admin(self._paths.app_dir):
            app = QApplication.instance()
            if app is not None:
                app.quit()

    def _on_system_proxy_toggled(self, checked: bool) -> None:
        if checked:
            if not self._runner.is_running:
                self._sys_proxy_switch.set_checked_silently(False)
                QMessageBox.information(self, "请先连接核心", "核心尚未运行，请先点击「连接」。")
                return
            self._log_store.append(self._proxy_manager.enable("127.0.0.1", self._settings.http_port), source="CLIENT", level="INFO")
        else:
            self._log_store.append(self._proxy_manager.disable(), source="CLIENT", level="INFO")
        self._refresh_dashboard()

    def _toggle_proxy_from_tray(self) -> None:
        self._on_system_proxy_toggled(not self._proxy_manager.is_enabled_by_app)

    def _on_global_hotkey_pressed(self) -> None:
        if self._proxy_manager.is_enabled_by_app:
            self._log_store.append(f"[快捷键] {self._proxy_manager.disable()}", source="CLIENT", level="INFO")
            self._refresh_dashboard()
            if self._tray is not None:
                self._tray.showMessage("Aviqo 快捷键", "已关闭系统代理", QSystemTrayIcon.MessageIcon.Information, 1800)
            return

        if not self._runner.is_running:
            node = self._get_selected_node()
            if node is None or node.is_placeholder():
                return
            self._connect_vpn()
        elif not self._proxy_manager.is_enabled_by_app:
            self._proxy_manager.enable("127.0.0.1", self._settings.http_port)
            self._refresh_dashboard()

        if self._tray is not None and self._proxy_manager.is_enabled_by_app:
            self._tray.showMessage("Aviqo 快捷键", f"已开启系统代理 (:{self._settings.http_port})", QSystemTrayIcon.MessageIcon.Information, 1800)

    def _on_quick_autoswitch_toggled(self, checked: bool) -> None:
        self._settings.auto_switch_enabled = checked
        self._store.save_settings(self._settings)
        if checked and self._runner.is_running:
            self._auto_switch_timer.setInterval(max(15, self._settings.auto_switch_interval_sec) * 1000)
            self._auto_switch_timer.start()
        else:
            self._auto_switch_timer.stop()
        self._refresh_dashboard()
        self._refresh_settings_inputs()

    def _on_quick_reconnect_toggled(self, checked: bool) -> None:
        self._settings.auto_reconnect_enabled = checked
        self._reconnect.configure(checked, self._settings.auto_reconnect_max_retries)
        self._store.save_settings(self._settings)
        self._refresh_dashboard()
        self._refresh_settings_inputs()

    def _run_auto_switch_probe(self) -> None:
        if not self._runner.is_running or not self._settings.auto_switch_enabled or self._auto_switch_probing:
            return
        candidates = [n for n in self._nodes if not n.is_placeholder()]
        if len(candidates) < 2:
            return
        self._auto_switch_probing = True

        def worker() -> None:
            try:
                self._signals.auto_switch_probe_done.emit(measure_nodes_tcp_batch(candidates, timeout=2.5))
            finally:
                self._auto_switch_probing = False

        threading.Thread(target=worker, daemon=True, name="auto-switch-probe").start()

    def _on_auto_switch_probe_done_ui(self, results: list[LatencyResult]) -> None:
        for r in results:
            self._latencies[r.node_id] = r
        self._refresh_nodes_table()
        if not self._runner.is_running or not self._settings.auto_switch_enabled:
            return
        decision = self._auto_switch.evaluate(self._settings.selected_node_id, self._nodes, self._latencies)
        if decision.should_switch and decision.target_node is not None:
            self._log_store.append(f"[自动切换] {decision.reason}", source="CLIENT", level="WARN")
            if self._tray is not None:
                self._tray.showMessage("Aviqo 节点自动切换", decision.reason, QSystemTrayIcon.MessageIcon.Information, 3200)
            self._select_node(decision.target_node)

    def _set_routing_mode(self, mode: RoutingMode) -> None:
        if self._settings.get_routing_mode() == mode:
            return
        self._settings.routing_mode = mode.value
        self._store.save_settings(self._settings)
        if self._runner.is_running:
            self._connect_vpn()
        else:
            self._refresh_dashboard()
            self._refresh_audit_json()

    def _check_exit_ip(self) -> None:
        endpoint = self._settings.exit_ip_url.strip() or "http://ip-api.com/json/?fields=status,country,city,isp,query"
        via_proxy = self._runner.is_running
        self._check_ip_btn.setEnabled(False)
        self._hero_ip_btn.setEnabled(False)
        self._check_ip_btn.setText("检测中...")
        self._exit_ip_lbl.setText(f"正在经{'本地代理' if via_proxy else '直连'}查询出口 IP...")

        proxy_host = "127.0.0.1" if via_proxy else None
        proxy_port = int(self._settings.http_port) if via_proxy else None

        def worker() -> None:
            self._signals.exit_ip_ready.emit(query_exit_ip(endpoint, proxy_host=proxy_host, proxy_port=proxy_port))

        threading.Thread(target=worker, daemon=True, name="exit-ip-check").start()

    def _on_exit_ip_ready_ui(self, info: ExitIpInfo) -> None:
        self._check_ip_btn.setEnabled(True)
        self._hero_ip_btn.setEnabled(True)
        self._check_ip_btn.setText("一键测出口 IP")
        self._last_exit_ip = info
        mode_tag = "经代理出口" if info.via_proxy else "本机直连"
        if info.ok:
            parts = [f"{info.ip}（{mode_tag}）"]
            if info.location:
                parts.append(info.location)
            if info.isp:
                parts.append(info.isp)
            if info.latency_ms is not None:
                parts.append(f"{info.latency_ms} ms")
            text = " · ".join(parts)
            self._exit_ip_lbl.setText(text)
            self._copy_ip_btn.setEnabled(True)
            self._log_store.append(f"出口 IP：{text}", source="CLIENT", level="INFO")
        else:
            self._exit_ip_lbl.setText(f"检测失败（{mode_tag}）：{info.error}")
            self._copy_ip_btn.setEnabled(False)

    def _copy_exit_ip(self) -> None:
        if self._last_exit_ip and self._last_exit_ip.ip:
            QApplication.clipboard().setText(self._last_exit_ip.ip)

    def _get_highlighted_node(self) -> ProxyNode | None:
        row = self._nodes_table.currentRow()
        return self._visible_nodes[row] if 0 <= row < len(self._visible_nodes) else None

    def _open_subscription_manager(self) -> None:
        dlg = SubscriptionManagerDialog(self._subscriptions, self._start_subscription_updates, parent=self)
        if dlg.exec() == SubscriptionManagerDialog.DialogCode.Accepted:
            self._subscriptions = dlg.get_subscriptions()
            self._store.save_subscriptions(self._subscriptions)
            self._refresh_nodes_table()

    def _update_all_subscriptions(self) -> None:
        if not self._subscriptions:
            QMessageBox.information(self, "暂无订阅", "请先点击「节点订阅」添加订阅链接。")
            return
        self._start_subscription_updates(self._subscriptions, [s.id for s in self._subscriptions])

    def _check_subscription_auto_update(self) -> None:
        """订阅自动更新到期检查：启动时与每分钟巡检调用，失败静默等下个周期。"""
        if not bool(getattr(self._settings, "subscription_auto_update_enabled", True)):
            return
        if self._sub_auto_batch_remaining > 0:
            return
        targets = [s for s in self._subscriptions if not s.is_placeholder()]
        if not targets:
            return
        interval_sec = int(getattr(self._settings, "subscription_auto_update_interval_hours", 12) or 12) * 3600
        last_raw = str(getattr(self._settings, "subscription_last_auto_update_at", "") or "")
        if last_raw:
            try:
                last_dt = datetime.fromisoformat(last_raw)
                if (datetime.now() - last_dt).total_seconds() < interval_sec:
                    return
            except ValueError:
                pass
        self._log_store.append("订阅自动更新：开始拉取全部订阅。", source="CLIENT", level="INFO")
        self._start_subscription_updates(self._subscriptions, [s.id for s in targets], auto=True)

    def _start_subscription_updates(
        self, updated_list: list[SubscriptionItem], target_ids: list[str], auto: bool = False
    ) -> None:
        if self._settings.auto_backup_enabled:
            self._backup_manager.create_backup(note="更新节点订阅前自动备份")
        self._subscriptions = updated_list
        self._store.save_subscriptions(self._subscriptions)
        targets = [s for s in self._subscriptions if s.id in target_ids]
        if not targets:
            return
        if auto:
            self._sub_auto_batch_remaining = len(targets)
            self._sub_auto_batch_ok = 0
            self._sub_auto_batch_fail = 0
        self._sub_update_btn.setEnabled(False)
        self._sub_update_btn.setText("更新中...")
        running = self._runner.is_running
        http_port = int(self._settings.http_port)

        def worker() -> None:
            for sub in targets:
                if sub.is_placeholder():
                    self._signals.subscription_updated.emit(sub.id, None, 0, "订阅地址仍为占位符")
                    continue
                use_proxy = sub.use_proxy and running
                try:
                    raw = fetch_subscription_text(
                        sub.url,
                        proxy_host="127.0.0.1" if use_proxy else None,
                        proxy_port=http_port if use_proxy else None,
                    )
                    parsed = parse_subscription_content(raw, subscription_id=sub.id)
                    self._signals.subscription_updated.emit(sub.id, parsed.nodes, parsed.skipped_count, "")
                except SubscriptionError as exc:
                    self._signals.subscription_updated.emit(sub.id, None, 0, str(exc))

        threading.Thread(target=worker, daemon=True, name="node-sub-update").start()

    def _on_subscription_updated_ui(self, sub_id: str, new_nodes: object, skipped: int, error: str) -> None:
        self._sub_update_btn.setEnabled(True)
        self._sub_update_btn.setText("更新订阅")
        sub = next((s for s in self._subscriptions if s.id == sub_id), None)
        name = sub.name if sub else sub_id
        in_auto_batch = self._sub_auto_batch_remaining > 0
        if error:
            self._log_store.append(f"订阅「{name}」失败：{error}", source="CLIENT", level="ERROR")
            if not in_auto_batch:
                QMessageBox.warning(self, "订阅更新失败", f"{name}：{error}")
            self._finish_sub_auto_item(ok=False)
            return
        nodes_list: list[ProxyNode] = list(new_nodes) if isinstance(new_nodes, list) else []
        # 保留当前选中节点：新节点 ID 随机生成，按连接身份匹配回选中
        prev_selected = self._get_selected_node()
        kept = [n for n in self._nodes if n.subscription_id != sub_id]
        had_only_placeholder = len(kept) == 1 and kept[0].is_placeholder()
        self._nodes = kept + nodes_list
        if sub is not None:
            sub.node_count = len(nodes_list)
            sub.last_updated = datetime.now().strftime("%Y-%m-%d %H:%M")
        if prev_selected is not None and prev_selected.subscription_id == sub_id and nodes_list:
            def _identity(n: ProxyNode) -> tuple:
                return (n.protocol, n.address.lower(), n.port, n.uuid, n.password)

            match = next((n for n in nodes_list if _identity(n) == _identity(prev_selected)), None)
            if match is None:
                match = next((n for n in nodes_list if n.name == prev_selected.name), None)
            self._settings.selected_node_id = (match or nodes_list[0]).id
            self._store.save_settings(self._settings)
        elif nodes_list and (had_only_placeholder or not self._get_selected_node()):
            self._settings.selected_node_id = nodes_list[0].id
            self._store.save_settings(self._settings)
        self._store.save_nodes(self._nodes)
        self._store.save_subscriptions(self._subscriptions)
        self._log_store.append(f"订阅「{name}」导入 {len(nodes_list)} 个节点，跳过 {skipped} 项。", source="CLIENT", level="INFO")
        self._refresh_all_views()
        self._finish_sub_auto_item(ok=True)

    def _finish_sub_auto_item(self, ok: bool) -> None:
        """自动更新批次计数：全部完成时落盘上次更新时间并汇总日志（失败下个周期重试）。"""
        if self._sub_auto_batch_remaining <= 0:
            return
        if ok:
            self._sub_auto_batch_ok += 1
        else:
            self._sub_auto_batch_fail += 1
        self._sub_auto_batch_remaining -= 1
        if self._sub_auto_batch_remaining > 0:
            return
        self._settings.subscription_last_auto_update_at = datetime.now().isoformat(timespec="seconds")
        self._store.save_settings(self._settings)
        self._log_store.append(
            f"订阅自动更新完成：成功 {self._sub_auto_batch_ok} 份，失败 {self._sub_auto_batch_fail} 份（失败将在下个周期重试）。",
            source="CLIENT",
            level="INFO" if self._sub_auto_batch_fail == 0 else "WARN",
        )
        self._refresh_settings_inputs()

    def _open_rule_subscription_manager(self) -> None:
        dlg = RuleSubscriptionManagerDialog(self._rule_subs, self._start_rule_sub_updates, parent=self)
        if dlg.exec() == RuleSubscriptionManagerDialog.DialogCode.Accepted:
            self._rule_subs = dlg.get_rule_subscriptions()
            for d in dlg.get_deleted_ids():
                self._store.delete_rule_cache(d)
            self._store.save_rule_subscriptions(self._rule_subs)
            self._refresh_rule_sub_summary()
            self._refresh_audit_json()
            if self._runner.is_running:
                self._connect_vpn()

    def _update_all_rule_subscriptions(self) -> None:
        if not self._rule_subs:
            QMessageBox.information(self, "暂无规则订阅", "请先点击「管理规则订阅」添加规则链接。")
            return
        self._start_rule_sub_updates(self._rule_subs, [], [r.id for r in self._rule_subs])

    def _start_rule_sub_updates(self, updated_list: list[RuleSubscriptionItem], deleted_ids: list[str], target_ids: list[str]) -> None:
        self._rule_subs = updated_list
        for d in deleted_ids:
            self._store.delete_rule_cache(d)
        self._store.save_rule_subscriptions(self._rule_subs)
        targets = [r for r in self._rule_subs if r.id in target_ids]
        if not targets:
            return
        self._rule_sub_update_btn.setEnabled(False)
        self._rule_sub_update_btn.setText("规则更新中...")
        running = self._runner.is_running
        http_port = int(self._settings.http_port)

        def worker() -> None:
            for rsub in targets:
                if rsub.is_placeholder():
                    self._signals.rule_sub_updated.emit(rsub.id, None, None, 0, "规则地址仍为占位符")
                    continue
                use_proxy = rsub.use_proxy and running
                try:
                    raw = fetch_rule_subscription_text(
                        rsub.url,
                        proxy_host="127.0.0.1" if use_proxy else None,
                        proxy_port=http_port if use_proxy else None,
                    )
                    parsed = parse_rule_list_content(raw)
                    self._signals.rule_sub_updated.emit(rsub.id, parsed.domains, parsed.ips, parsed.skipped_lines, "")
                except RuleSubscriptionError as exc:
                    self._signals.rule_sub_updated.emit(rsub.id, None, None, 0, str(exc))

        threading.Thread(target=worker, daemon=True, name="rule-sub-update").start()

    def _on_rule_sub_updated_ui(self, sub_id: str, domains: object, ips: object, skipped: int, error: str) -> None:
        self._rule_sub_update_btn.setEnabled(True)
        self._rule_sub_update_btn.setText("更新全部规则")
        sub = next((r for r in self._rule_subs if r.id == sub_id), None)
        name = sub.name if sub else sub_id
        if error:
            QMessageBox.warning(self, "规则更新失败", f"{name}：{error}")
            return
        dom_list = list(domains) if isinstance(domains, list) else []
        ip_list = list(ips) if isinstance(ips, list) else []
        self._store.save_rule_cache(sub_id, dom_list, ip_list)
        if sub is not None:
            sub.domain_count = len(dom_list)
            sub.ip_count = len(ip_list)
            sub.last_updated = datetime.now().strftime("%Y-%m-%d %H:%M")
        self._store.save_rule_subscriptions(self._rule_subs)
        self._refresh_rule_sub_summary()
        self._refresh_audit_json()
        if self._runner.is_running:
            self._connect_vpn()

    def _add_node(self) -> None:
        dlg = NodeEditDialog(parent=self)
        if dlg.exec() == NodeEditDialog.DialogCode.Accepted:
            node = dlg.get_node()
            if node is not None:
                self._nodes.append(node)
                if not self._settings.selected_node_id or (len(self._nodes) == 2 and self._nodes[0].is_placeholder()):
                    self._settings.selected_node_id = node.id
                    self._store.save_settings(self._settings)
                self._store.save_nodes(self._nodes)
                self._refresh_all_views()

    def _edit_highlighted_node(self) -> None:
        node = self._get_highlighted_node()
        if node is None:
            return
        dlg = NodeEditDialog(node=node, parent=self)
        if dlg.exec() == NodeEditDialog.DialogCode.Accepted:
            updated = dlg.get_node()
            if updated is not None:
                updated.subscription_id = node.subscription_id
                for i, item in enumerate(self._nodes):
                    if item.id == updated.id:
                        self._nodes[i] = updated
                        break
                self._store.save_nodes(self._nodes)
                self._refresh_all_views()

    def _on_node_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._visible_nodes):
            self._select_node(self._visible_nodes[row])

    def _select_highlighted_node(self) -> None:
        node = self._get_highlighted_node()
        if node is not None:
            self._select_node(node)

    def _select_node(self, node: ProxyNode) -> None:
        self._settings.selected_node_id = node.id
        self._store.save_settings(self._settings)
        if self._runner.is_running:
            self._connect_vpn()
        else:
            self._refresh_all_views()

    def _share_highlighted_qr(self) -> None:
        node = self._get_highlighted_node()
        if node is None:
            QMessageBox.information(self, "提示", "请先选中一个节点。")
            return
        QrShareDialog(node=node, parent=self).exec()

    def _copy_highlighted_uri(self) -> None:
        node = self._get_highlighted_node()
        if node is None:
            return
        try:
            QApplication.clipboard().setText(build_proxy_uri(node))
            self._log_store.append(f"已复制节点「{node.name}」的分享链接。", source="CLIENT", level="INFO")
        except ProxyUriError as exc:
            QMessageBox.warning(self, "复制失败", str(exc))

    def _delete_highlighted_node(self) -> None:
        node = self._get_highlighted_node()
        if node is None:
            return
        if QMessageBox.question(self, "删除节点", f"确定删除节点「{node.name}」吗？") != QMessageBox.StandardButton.Yes:
            return
        self._nodes = [n for n in self._nodes if n.id != node.id]
        self._settings.pool_node_ids = [x for x in self._settings.pool_node_ids if x != node.id]
        if self._settings.selected_node_id == node.id:
            self._settings.selected_node_id = self._nodes[0].id if self._nodes else ""
            if self._runner.is_running:
                self._disconnect_vpn(user_initiated=True)
        self._store.save_nodes(self._nodes)
        self._store.save_settings(self._settings)
        self._refresh_all_views()

    def _test_selected_node_latency(self) -> None:
        node = self._get_selected_node()
        if node is not None:
            self._run_single_latency_test(node)

    def _ping_highlighted_node(self) -> None:
        node = self._get_highlighted_node()
        if node is not None:
            self._run_single_latency_test(node)

    def _run_single_latency_test(self, node: ProxyNode) -> None:
        use_http = (
            self._settings.latency_mode == LatencyMode.PROXY_HTTP.value
            and self._runner.is_running
            and node.id == self._settings.selected_node_id
        )

        def worker() -> None:
            res = (
                measure_proxy_http_latency(node.id, "127.0.0.1", self._settings.http_port, self._settings.latency_test_url)
                if use_http
                else measure_tcp_latency(node)
            )
            self._signals.latency_ready.emit(res)

        threading.Thread(target=worker, daemon=True, name="latency-single").start()

    def _test_all_nodes_latency(self) -> None:
        if not self._nodes:
            return
        self._test_all_btn.setEnabled(False)
        self._test_all_btn.setText("测速中...")
        snapshot = list(self._nodes)

        def worker() -> None:
            for r in measure_nodes_tcp_batch(snapshot):
                self._signals.latency_ready.emit(r)
            self._signals.batch_latency_done.emit()

        threading.Thread(target=worker, daemon=True, name="latency-batch").start()

    def _on_latency_result_ui(self, result: LatencyResult) -> None:
        self._latencies[result.node_id] = result
        self._refresh_nodes_table()
        self._refresh_dashboard()

    def _on_batch_latency_done_ui(self) -> None:
        self._test_all_btn.setEnabled(True)
        self._test_all_btn.setText("批量测速")
        if self._settings.auto_sort_after_ping:
            self._sort_nodes_by_latency()

    def _sort_nodes_by_latency(self) -> None:
        self._nodes = sort_nodes_by_latency(self._nodes, self._latencies)
        self._store.save_nodes(self._nodes)
        self._refresh_nodes_table()

    def _select_fastest_node(self) -> None:
        fastest = find_fastest_node(self._nodes, self._latencies)
        if fastest is None:
            QMessageBox.information(self, "提示", "暂无可用测速结果，请先点击「批量测速」。")
            return
        self._select_node(fastest)

    def _open_bin_directory(self) -> None:
        self._paths.bin_dir.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(self._paths.bin_dir))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(self._paths.bin_dir)])
        else:
            subprocess.Popen(["xdg-open", str(self._paths.bin_dir)])

    def _save_routing_rules(self) -> None:
        self._settings.block_ads = self._block_ads_chk.isChecked()
        self._settings.custom_direct_domains = [l.strip() for l in self._direct_domains_edit.toPlainText().splitlines() if l.strip()]
        self._settings.custom_proxy_domains = [l.strip() for l in self._proxy_domains_edit.toPlainText().splitlines() if l.strip()]
        self._store.save_settings(self._settings)
        self._refresh_audit_json()
        if self._runner.is_running:
            self._connect_vpn()

    def _copy_audit_json(self) -> None:
        QApplication.clipboard().setText(self._audit_json_view.toPlainText())

    def _set_log_filter(self, key: str) -> None:
        self._log_filter = key
        for k, btn in self._log_filter_buttons.items():
            btn.setProperty("selected", k == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._rebuild_log_view()

    def _matches_log_filter(self, entry: LogEntry) -> bool:
        if self._log_filter == "XRAY" and entry.source != "XRAY":
            return False
        if self._log_filter == "CLIENT" and entry.source != "CLIENT":
            return False
        if self._log_filter == "WARN_ERR" and entry.level not in {"WARN", "ERROR"}:
            return False
        kw = self._log_search.text().strip().lower()
        return not kw or kw in entry.format_line().lower()

    def _format_log_line(self, entry: LogEntry) -> str:
        # EN 模式下日志正文也翻译（原文保留在 LogStore，切回中文精确还原）
        msg = _i18n_translate(entry.message, self._lang)
        return f"[{entry.timestamp}] [{entry.source}] [{entry.level}] {msg}"

    def _on_log_entry_ui(self, entry: LogEntry) -> None:
        if self._matches_log_filter(entry):
            self._log_view.appendPlainText(self._format_log_line(entry))
            if self._autoscroll_chk.isChecked():
                sb = self._log_view.verticalScrollBar()
                sb.setValue(sb.maximum())

    def _rebuild_log_view(self) -> None:
        lines = [self._format_log_line(e) for e in self._log_store.get_all() if self._matches_log_filter(e)]
        self._log_view.setPlainText("\n".join(lines))

    def _clear_logs(self) -> None:
        self._log_store.clear()
        self._log_view.clear()

    def _export_logs(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出日志", "aviqo.log", "日志文件 (*.log *.txt)")
        if path:
            Path(path).write_text(self._log_store.export_text(), encoding="utf-8")

    def _on_autostart_toggled(self, checked: bool) -> None:
        self._log_store.append(self._autostart.set_enabled(checked), source="CLIENT", level="INFO")

    def _toggle_desktop_shortcut(self) -> None:
        try:
            if self._shortcuts.desktop_exists():
                self._shortcuts.remove_desktop_shortcut()
            else:
                path = self._shortcuts.create_desktop_shortcut()
                QMessageBox.information(self, "创建成功", f"已创建桌面快捷方式：\n{path}")
        except Exception as exc:
            QMessageBox.warning(self, "操作失败", str(exc))
        self._refresh_shortcut_status()

    def _toggle_start_menu_shortcut(self) -> None:
        try:
            if self._shortcuts.start_menu_exists():
                self._shortcuts.remove_start_menu_shortcut()
            else:
                path = self._shortcuts.create_start_menu_shortcut()
                QMessageBox.information(self, "创建成功", f"已创建开始菜单快捷方式：\n{path}")
        except Exception as exc:
            QMessageBox.warning(self, "操作失败", str(exc))
        self._refresh_shortcut_status()

    def _apply_global_hotkey(self, combo: str, silent: bool = False) -> None:
        ok, msg = self._hotkey.register(int(self.winId()), combo)
        self._log_store.append(msg, source="CLIENT", level="INFO" if ok else "WARN")
        if not ok and not silent:
            QMessageBox.warning(self, "全局快捷键提示", msg)

    def _on_exit_ip_preset_picked(self, index: int) -> None:
        url = self._exit_ip_preset_combo.itemData(index)
        if url:
            self._exit_ip_url_edit.setText(str(url))

    def _browse_core_binary(self, target_edit: QLineEdit, title: str) -> None:
        ff = "可执行文件 (*.exe);;所有文件 (*)" if sys.platform == "win32" else "所有文件 (*)"
        path, _ = QFileDialog.getOpenFileName(self, title, str(self._paths.bin_dir), ff)
        if path:
            target_edit.setText(path)

    def _save_settings_from_ui(self) -> None:
        http_p, socks_p, api_p = self._http_port_spin.value(), self._socks_port_spin.value(), self._api_port_spin.value()
        if len({http_p, socks_p, api_p}) < 3:
            QMessageBox.warning(self, "端口冲突", "HTTP、SOCKS5 与 Stats API 三个端口不能重复。")
            return

        self._settings.theme = str(self._theme_combo.currentData() or ThemeName.OBSIDIAN.value)
        self._settings.tun_engine = str(self._tun_engine_combo.currentData() or TunEngine.XRAY_TUN.value)
        self._settings.tun_interface_name = self._tun_iface_edit.text().strip() or "AviqoTun"
        self._settings.tun_mtu = self._tun_mtu_spin.value()

        self._settings.auto_switch_enabled = self._autoswitch_chk.isChecked()
        self._settings.auto_switch_threshold_ms = self._autoswitch_threshold_spin.value()
        self._settings.auto_switch_interval_sec = self._autoswitch_interval_spin.value()
        self._settings.auto_switch_consecutive = self._autoswitch_streak_spin.value()
        self._auto_switch.configure(self._settings.auto_switch_threshold_ms, self._settings.auto_switch_consecutive, self._settings.auto_switch_min_gain_ms)

        self._settings.auto_reconnect_enabled = self._reconnect_chk.isChecked()
        self._settings.auto_reconnect_max_retries = self._reconnect_retries_spin.value()
        self._reconnect.configure(self._settings.auto_reconnect_enabled, self._settings.auto_reconnect_max_retries)

        self._settings.subscription_auto_update_enabled = self._sub_auto_chk.isChecked()
        self._settings.subscription_auto_update_interval_hours = int(self._sub_auto_interval_combo.currentData() or 12)

        self._settings.traffic_quota_gb = float(self._quota_gb_spin.value())
        self._settings.traffic_warn_percent = self._quota_warn_spin.value()
        self._settings.traffic_breaker_action = str(self._breaker_action_combo.currentData() or BreakerAction.WARN_ONLY.value)
        self._traffic_guard.configure(self._settings.traffic_quota_gb, self._settings.traffic_warn_percent, self._settings.get_breaker_action())

        self._settings.http_port = http_p
        self._settings.socks_port = socks_p
        self._settings.api_port = api_p
        self._settings.xray_binary_path = self._xray_path_edit.text().strip()
        self._settings.singbox_binary_path = self._singbox_path_edit.text().strip()
        self._settings.xray_log_level = self._log_level_combo.currentText()
        self._settings.latency_mode = str(self._latency_mode_combo.currentData())
        self._settings.latency_test_url = self._latency_url_edit.text().strip() or "http://www.gstatic.com/generate_204"
        self._settings.auto_sort_after_ping = self._auto_sort_chk.isChecked()
        self._settings.exit_ip_url = self._exit_ip_url_edit.text().strip() or "http://ip-api.com/json/?fields=status,country,city,isp,query"
        self._settings.auto_enable_system_proxy = self._auto_proxy_chk.isChecked()
        self._settings.minimize_to_tray = self._tray_minimize_chk.isChecked()

        new_hk = str(self._hotkey_combo.currentData() or "")
        self._settings.global_hotkey = new_hk
        self._apply_global_hotkey(new_hk, silent=False)

        self._store.save_settings(self._settings)
        self._apply_theme(self._settings.get_theme())
        self._log_store.append("全部偏好设置已保存到本地。", source="CLIENT", level="INFO")
        self._refresh_all_views()
        self._check_subscription_auto_update()
        if self._runner.is_running:
            self._connect_vpn()

    def _restore_default_settings(self) -> None:
        """一键恢复出厂默认设置：保留节点、订阅、当前节点与加密存储方式。"""
        answer = QMessageBox.question(
            self,
            "恢复默认设置？",
            "将把语言、主题、端口、分流、TUN、快捷键等全部设置恢复为出厂默认。\n"
            "节点与订阅不会被删除，加密存储方式保持不变。\n"
            "确定恢复吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        old = self._settings
        self._settings = AppSettings(
            selected_node_id=old.selected_node_id,
            pool_node_ids=list(old.pool_node_ids),
            encrypt_config_enabled=old.encrypt_config_enabled,
            encrypt_mode=old.encrypt_mode,
            subscription_last_auto_update_at=str(getattr(old, "subscription_last_auto_update_at", "") or ""),
        )
        self._lang = "zh"
        self._store.save_settings(self._settings)
        self._auto_switch.configure(
            self._settings.auto_switch_threshold_ms,
            self._settings.auto_switch_consecutive,
            self._settings.auto_switch_min_gain_ms,
        )
        self._reconnect.configure(self._settings.auto_reconnect_enabled, self._settings.auto_reconnect_max_retries)
        self._traffic_guard.configure(
            self._settings.traffic_quota_gb, self._settings.traffic_warn_percent, self._settings.get_breaker_action()
        )
        self._apply_global_hotkey(self._settings.global_hotkey, silent=True)
        self._apply_theme(self._settings.get_theme())
        self._refresh_all_views()
        self._apply_language()
        self._log_store.append("已恢复默认设置（节点与订阅已保留）。", source="CLIENT", level="INFO")
        QMessageBox.information(self, "默认设置已恢复", "已恢复默认设置（节点与订阅已保留）。")

    # ------------------------------------------------------------------
    # 托盘与退出必清安全保障
    # ------------------------------------------------------------------
    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in {QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick}:
            self._restore_from_tray()

    def request_safe_quit(self) -> None:
        self._force_quit = True
        self.shutdown()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        w = min(self.width(), max(760, avail.width() - 40))
        h = min(self.height(), max(540, avail.height() - 40))
        if w != self.width() or h != self.height():
            self.resize(w, h)
        self.move(max(avail.x(), min(avail.x() + (avail.width() - w) // 2, avail.x() + avail.width() - w)), max(avail.y(), min(avail.y() + (avail.height() - h) // 2, avail.y() + avail.height() - h)))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not getattr(self, "_centered_once", False):
            self._centered_once = True
            QTimer.singleShot(0, self._center_on_screen)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._settings.minimize_to_tray and self._tray is not None and not self._force_quit:
            self.hide()
            self._tray.showMessage(f"{APP_NAME} 仍在后台运行", "右键托盘图标「退出」将自动关闭系统代理与 Kill Switch。", QSystemTrayIcon.MessageIcon.Information, 2500)
            event.ignore()
            return
        self.shutdown()
        event.accept()

    def shutdown(self) -> None:
        """幂等退出清理：释放快捷键、保存流量、解除 Kill Switch、关闭系统代理、停止 TUN 与双核心。"""
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._reconnect_generation += 1
        self._reconnecting_state = False

        for t in (self._uptime_timer, self._traffic_timer, self._auto_switch_timer, self._sub_auto_timer):
            try:
                t.stop()
            except Exception:
                pass
        try:
            self._hotkey.unregister()
        except Exception:
            pass
        try:
            up_t, down_t = self._stats_collector.get_persisted_totals()
            self._store.save_traffic_totals(up_t, down_t)
        except Exception:
            pass
        try:
            self._kill_switch.disarm()
        except Exception:
            pass
        try:
            self._proxy_manager.disable()
        except Exception:
            pass
        try:
            self._tun_runner.stop()
            self._tun_active = False
        except Exception:
            pass
        try:
            self._runner.stop()
        except Exception:
            pass
        try:
            if self._tray is not None:
                self._tray.hide()
        except Exception:
            pass
