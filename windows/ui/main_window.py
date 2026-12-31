"""JOVQO VPN 主窗口（作者：JOVQO）。

全量功能：
- 3 主题 + Windows 11 DWM 原生毛玻璃 + 页面淡入过渡动画
- 双核心引擎（Xray-core + sing-box）支持 6 大协议：VLESS+REALITY+Vision / VMess / Trojan / Shadowsocks / Hysteria2 / TUIC
- 负载均衡（leastPing/roundRobin/random）+ 故障转移（主备高可用）+ 节点延迟高自动切换 + 断线指数退避自动重连
- 扫一扫导入节点二维码（屏幕截屏 / 图片文件 / 本地摄像头三合一离线扫码）+ 剪贴板智能批量导入 + 离线二维码分享
- TUN 虚拟网卡模式 + Windows 系统代理 + 局域网共享（含可选账户认证）
- Kill Switch 防火墙断线锁死保护 + DNS 防泄漏 DoH 加固与一键检测 + 配置加密存储（DPAPI / AES-256-GCM）+ 自动备份与 SHA-256 校验恢复
- 流量统计（上传/下载/总计）+ 流量熔断提醒 + 连接时长 + 检测出口 IP + 节点订阅 + 规则订阅 + 开机自启 + 全局快捷键 + 快捷方式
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

from PySide6.QtCore import QAbstractNativeEventFilter, QEasingCurve, QEvent, QObject, QPropertyAnimation, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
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
    QProgressBar,
    QPushButton,
    QRadioButton,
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
    wait_local_port,
    measure_nodes_tcp_batch,
    measure_proxy_http_latency,
    measure_tcp_latency,
    sort_nodes_by_latency,
)
from core.log_store import LogEntry, LogStore
from core.ota_update import UpdateInfo, apply_update, check_latest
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
from core.components import ComponentError, component_status, download_geo_full, download_singbox
from core.connection_state import (
    ConnectionState,
    ConnectionStateMachine,
    InvalidStateTransitionError,
    humanize_failure,
)
from core.diagnostics import build_diagnostic_text, run_diagnostics
from core.reconnect import ReconnectManager
from core.redact import redact_obj, redact_text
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
from core.tun_stats import TunCounterTracker, read_adapter_counters
from core.tun_mode import check_tun_readiness, is_windows_admin, relaunch_as_admin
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
from ui.styles import build_stylesheet, get_palette, is_dark_theme
from ui.subscription_dialog import SubscriptionManagerDialog
from ui.widgets import (
    CapsuleToggleSwitch,
    NoWheelComboBox,
    NoWheelDoubleSpinBox,
    NoWheelSpinBox,
    BreathingStatusOrb,
    GlassBadge,
    LiquidGlassCard,
    MetricCard,
    TrafficSummaryCard,
    create_app_icon,
    make_sidebar_icon,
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
    ota_check_done = Signal(object, bool)
    ota_apply_done = Signal(object)
    ota_progress = Signal(object)  # OTA 进度事件 dict（core/ota_update.py）
    connect_done = Signal(object)
    disconnect_done = Signal(object)
    watchdog_updated = Signal(object)
    ui_call = Signal(object)  # 后台线程 → 界面线程回调


def _smooth_scroll(area) -> None:
    """像素级滚动：滚轮跟手、不整行跳；只调滚动手感，不改任何控件值。"""
    try:
        bar = area.verticalScrollBar()
        bar.setSingleStep(24)
        bar.setPageStep(320)
    except Exception:
        pass


def _reduced_motion() -> bool:
    """Respect Windows animation setting (SPI_GETANIMATION)."""
    try:
        import ctypes

        class _AnimInfo(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("iMinAnimate", ctypes.c_int)]

        info = _AnimInfo()
        info.cbSize = ctypes.sizeof(info)
        ok = ctypes.windll.user32.SystemParametersInfoW(0x0048, info.cbSize, ctypes.byref(info), 0)
        return bool(ok) and info.iMinAnimate == 0
    except Exception:
        return False



_OTA_STAGE_ORDER = ("checking", "downloading", "verifying", "backup",
                    "installing", "done")
_OTA_STAGE_ZH = {"checking": "检查", "downloading": "下载", "verifying": "校验",
                 "backup": "备份", "installing": "安装", "done": "完成",
                 "failed": "失败", "cancelled": "已取消"}


class _OtaProgressDialog(QDialog):
    """OTA 更新进度弹窗：阶段指示 + 百分比大字 + 蓝紫渐变进度条 +
    已下载/总大小 + 速度 + 剩余时间 + 取消/后台下载；保留温馨提示（仅 VPN）。
    点窗口关闭 = 转后台下载，不中断更新；真正结束由主窗口 allow_close 后关闭。"""

    def __init__(self, parent, tr, version: str, on_cancel, on_background,
                 on_confirm=None, notes: str = ""):
        super().__init__(parent)
        self._allow_close = False
        self._confirm_mode = on_confirm is not None
        self.setWindowTitle(tr("软件更新"))
        # 非阻塞 + 强引用（主窗口 self._ota_dialog 持有）+ 置顶，避免弹窗
        # 被主窗口盖住/局部变量回收导致「看不到进度条」（Gemini 建议）
        self.setModal(False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        title = QLabel(tr(f"发现新版本 v{version}" if self._confirm_mode
                          else f"正在更新到 v{version}"))
        self.title_lbl = title
        title.setStyleSheet("font-size:16px;font-weight:700;")
        lay.addWidget(title)
        self.notes_lbl = QLabel(notes)
        self.notes_lbl.setObjectName("SecondaryText")
        self.notes_lbl.setWordWrap(True)
        self.notes_lbl.setVisible(bool(notes))
        lay.addWidget(self.notes_lbl)
        self.steps_lbl = QLabel("")
        self.steps_lbl.setObjectName("SecondaryText")
        self.steps_lbl.setWordWrap(True)
        lay.addWidget(self.steps_lbl)
        self.percent_lbl = QLabel("0%")
        self.percent_lbl.setStyleSheet("font-size:34px;font-weight:800;")
        lay.addWidget(self.percent_lbl)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(12)
        self.bar.setStyleSheet(
            "QProgressBar{border:none;border-radius:6px;background:rgba(127,127,160,0.25);}"
            "QProgressBar::chunk{border-radius:6px;"
            "background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #4f6bff,stop:1 #8b5cf6);}")
        lay.addWidget(self.bar)
        self.stage_lbl = QLabel("")
        lay.addWidget(self.stage_lbl)
        self.detail_lbl = QLabel("")
        self.detail_lbl.setObjectName("SecondaryText")
        self.detail_lbl.setWordWrap(True)
        lay.addWidget(self.detail_lbl)
        tip = QLabel(tr(
            "⚠ 温馨提示：JOVQO VPN 是一款纯净的网络工具，不附带任何服务器资源。"
            "请根据您的需要自行配置代理服务，并请遵守当地法律法规。"))
        tip.setWordWrap(True)
        tip.setObjectName("SecondaryText")
        lay.addWidget(tip)
        row = QHBoxLayout()
        row.addStretch(1)
        self.confirm_btn = QPushButton(tr("立即更新"))
        self.confirm_btn.setDefault(True)
        self.confirm_btn.setAutoDefault(True)
        if on_confirm is not None:
            self.confirm_btn.clicked.connect(on_confirm)
        self.confirm_btn.setVisible(self._confirm_mode)
        row.addWidget(self.confirm_btn)
        self.background_btn = QPushButton(tr("后台下载"))
        self.background_btn.clicked.connect(on_background)
        self.background_btn.setVisible(not self._confirm_mode)
        row.addWidget(self.background_btn)
        self.cancel_btn = QPushButton(tr("取消更新"))
        self.cancel_btn.clicked.connect(on_cancel)
        row.addWidget(self.cancel_btn)
        lay.addLayout(row)

    def start_downloading(self, tr, version: str) -> None:
        """同一弹窗从确认态切到下载态：进度条从 0% 立即可见，不新建窗口。"""
        self._confirm_mode = False
        self.title_lbl.setText(tr(f"正在更新到 v{version}"))
        self.notes_lbl.setVisible(False)
        self.confirm_btn.setVisible(False)
        self.background_btn.setVisible(True)
        self.cancel_btn.setEnabled(True)
        self.percent_lbl.setText("0%")
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.show_front()

    def show_front(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        if self._confirm_mode:
            self.confirm_btn.setFocus()

    def closeEvent(self, event):  # noqa: N802
        if self._allow_close or self._confirm_mode:
            event.accept()
        else:
            self.hide()  # 关闭窗口只转后台，下载继续；状态栏仍报进度
            event.ignore()


class MainWindow(QMainWindow):
    """JOVQO VPN v4.0 玻璃旗舰主界面（作者：JOVQO）。"""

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
        self._signals.ota_check_done.connect(self._on_ota_check_done_ui)
        self._signals.ota_apply_done.connect(self._on_ota_apply_done_ui)
        self._signals.ota_progress.connect(self._on_ota_progress_ui)
        self._signals.connect_done.connect(self._on_connect_done)
        self._signals.disconnect_done.connect(self._on_disconnect_done)
        self._signals.watchdog_updated.connect(self._on_watchdog_decision_ui)
        self._signals.ui_call.connect(lambda fn: fn())

        self._log_store.add_listener(lambda entry: self._signals.log_added.emit(entry))

        self._runner = XrayRunner(
            runtime_config_path=self._paths.config_dir / "core.runtime.json",
            log_store=self._log_store,
            on_unexpected_exit=lambda code: self._signals.xray_unexpected_exit.emit(code),
        )
        self._runner.on_watchdog_decision = lambda dec: self._signals.watchdog_updated.emit(dec)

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
        self._sub_update_remaining = 0      # 节点订阅拉取进行中计数（全部完成才恢复按钮）
        self._rule_sub_remaining = 0        # 规则订阅拉取进行中计数（全部完成才恢复按钮与重连）
        self._single_ping_busy = False      # 单节点测速互斥
        self._batch_ping_busy = False       # 批量测速互斥
        self._batch_ping_done = 0
        self._batch_ping_total = 0
        self._qr_scan_busy = False          # 扫码识别互斥
        self._component_downloading: set[str] = set()
        self._assets_cache = None           # 资产探测缓存（避免高频刷新反复磁盘 stat）
        self._admin_cached: bool | None = None
        self._last_watchdog_status = ""
        self._auto_switch_probing = False
        self._reconnecting_state = False
        self._reconnect_generation = 0
        # 连接/断开后台操作状态（单一来源，防重复点击）
        self._conn_op_busy = False
        self._conn_op_kind = ""
        self._conn_thread: threading.Thread | None = None
        self._pending_connect = False
        self._pending_disconnect = False
        self._tun_active = False
        self._tun_tracker = TunCounterTracker()
        self._ota_busy = False
        self._ota_dialog = None        # OTA 弹窗强引用（确认+进度同一窗，防 GC）
        self._ota_thread = None        # OTA 工作线程强引用
        self._ota_pending_info = None  # 待确认的 UpdateInfo 强引用
        self._ota_last_progress_ts = 0.0  # 进度 UI 节流时间戳
        self._ota_cancel_event = None  # 置位即取消下载（threading.Event）
        self._ota_last_event = None    # 最近一帧进度事件，后台时状态栏用

        self._latencies: dict[str, LatencyResult] = {}
        self._visible_nodes: list[ProxyNode] = []
        self._connected_at: float | None = None
        self._last_exit_ip: ExitIpInfo | None = None
        self._log_filter = "ALL"
        self._force_quit = False
        self._shutdown_done = False
        self._page_fade_anim: QPropertyAnimation | None = None
        self._state_machine = ConnectionStateMachine()
        self._conn_state = ConnectionState.DISCONNECTED
        self._last_failure = ""
        self._last_leak_report = None

        if not self._get_selected_node() and self._nodes:
            self._settings.selected_node_id = self._nodes[0].id
            self._store.save_settings(self._settings)

        self.setWindowTitle(APP_NAME)
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(1160, max(760, avail.width() - 40))
            h = min(740, max(540, avail.height() - 40))
            self.resize(w, h)
            self.setMinimumSize(min(1000, w), min(640, h))
            self.move(max(avail.x(), min(avail.x() + (avail.width() - w) // 2, avail.x() + avail.width() - w)), max(avail.y(), min(avail.y() + (avail.height() - h) // 2, avail.y() + avail.height() - h)))
        else:
            self.resize(1160, 740)
            self.setMinimumSize(1000, 640)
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

        self._log_store.append(
            f"{APP_NAME} v{APP_VERSION} 已就绪。",
            source="CLIENT",
            level="INFO",
        )
        # 启动时脏退出恢复（含 PowerShell 防火墙残留探测）走后台，首屏 0 阻塞
        QTimer.singleShot(50, self._recover_dirty_exit_async)
        # 订阅自动更新：启动后延迟检查（距上次超过间隔立即更新），之后每分钟巡检到期
        QTimer.singleShot(3000, self._check_subscription_auto_update)
        # OTA 静默检查：启动后查一次，有新版才弹窗，其余结果不打扰
        QTimer.singleShot(6000, lambda: self._check_update(manual=False))

    # ------------------------------------------------------------------
    # UI 构建（6 大玻璃导航页）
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

        brand_box = QHBoxLayout()
        brand_box.setSpacing(8)
        title = QLabel(APP_NAME)
        title.setObjectName("BrandTitle")
        badge = QLabel(f"v{APP_VERSION}")
        badge.setObjectName("VersionBadge")
        brand_box.addWidget(title)
        brand_box.addWidget(badge)
        brand_box.addStretch(1)
        layout.addLayout(brand_box)
        layout.addSpacing(12)

        self._nav_buttons: list[QPushButton] = []
        # 侧边栏图标：统一蓝紫线条图标（LIU 批准效果图），不再用字符/表情混排
        nav_items = [
            ("dashboard", "  控制中心", 0),
            ("nodes", "  节点与订阅", 1),
            ("split", "  分流与均衡", 2),
            ("shield", "  安全与备份", 3),
            ("log", "  实时日志", 4),
            ("settings", "  偏好设置", 5),
        ]
        self._nav_icon_kinds = [kind for kind, _label, _idx in nav_items]
        for kind, label, idx in nav_items:
            btn = QPushButton(label)
            btn.setObjectName("NavButton")
            btn.setIcon(make_sidebar_icon(kind, active=(idx == 0)))
            btn.setIconSize(QSize(20, 20))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, page_idx=idx: self._switch_page(page_idx))
            self._nav_buttons.append(btn)
            layout.addWidget(btn)

        layout.addStretch(1)

        status_card = LiquidGlassCard()
        sc_layout = QVBoxLayout(status_card)
        sc_layout.setContentsMargins(12, 10, 12, 10)
        sc_layout.setSpacing(4)

        self._sidebar_core_lbl = QLabel("双核心：检测中")
        self._sidebar_core_lbl.setObjectName("SecondaryText")
        self._sidebar_core_lbl.setWordWrap(True)
        self._sidebar_geo_lbl = QLabel("Geo / TUN：检测中")
        self._sidebar_geo_lbl.setObjectName("MutedText")
        self._sidebar_geo_lbl.setWordWrap(True)
        privacy_lbl = QLabel("无遥测")
        privacy_lbl.setObjectName("MutedText")
        privacy_lbl.setWordWrap(True)
        sc_layout.addWidget(self._sidebar_core_lbl)
        sc_layout.addWidget(self._sidebar_geo_lbl)
        sc_layout.addWidget(privacy_lbl)
        layout.addWidget(status_card)

        divider = QFrame()
        divider.setObjectName("SidebarDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(divider)
        self._lang_btn = QPushButton("  中文 · EN")
        self._lang_btn.setObjectName("LangButton")
        self._lang_btn.setIcon(make_sidebar_icon("globe", active=False))
        self._lang_btn.setIconSize(QSize(16, 16))
        self._lang_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._lang_btn.setToolTip("切换界面语言 / Switch language")
        self._lang_btn.clicked.connect(self._toggle_language)
        layout.addWidget(self._lang_btn)
        self._theme_btn = QPushButton("  切换主题")
        self._theme_btn.setObjectName("ThemeButton")
        self._theme_btn.setIcon(make_sidebar_icon("theme", active=False))
        self._theme_btn.setIconSize(QSize(16, 16))
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.clicked.connect(self._cycle_theme)
        layout.addWidget(self._theme_btn)

        return sidebar

    def _build_dashboard_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        _smooth_scroll(scroll)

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
        self._badge_guard = GlassBadge(f"GUARD {self._settings.memory_watchdog_threshold_mb}MB", "neutral")
        self._uptime_pill = GlassBadge("00:00:00", "neutral")

        header_row.addWidget(header)
        header_row.addStretch(1)
        header_row.addWidget(self._uptime_pill)
        layout.addLayout(header_row)
        # 状态徽章单独一行：EN 长标签/大字模式下不挤压标题、不横向溢出
        badge_row = QHBoxLayout()
        badge_row.setSpacing(6)
        for b in (self._badge_proxy, self._badge_tun, self._badge_ks, self._badge_dns, self._badge_lan, self._badge_pool, self._badge_guard):
            badge_row.addWidget(b)
        badge_row.addStretch(1)
        layout.addLayout(badge_row)

        # 1. Hero 玻璃主控卡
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
        self._hero_node_lbl.setWordWrap(True)
        self._hero_proto_lbl = QLabel("多协议引擎：VLESS / VMess / Trojan / SS / Hy2 / TUIC")
        self._hero_proto_lbl.setObjectName("MutedText")
        self._hero_proto_lbl.setWordWrap(True)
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
        self._hero_ip_btn = QPushButton("检测出口 IP")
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
        self._sys_proxy_switch = CapsuleToggleSwitch()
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
        self._tun_desc_lbl = QLabel("接管全部终端/游戏/UDP 流量（需管理员权限与 sing-box 核心）")
        self._tun_desc_lbl.setObjectName("SecondaryText")
        self._tun_desc_lbl.setWordWrap(True)
        t_txt.addLayout(t_head)
        t_txt.addWidget(self._tun_desc_lbl)
        self._tun_switch = CapsuleToggleSwitch()
        self._tun_switch.toggled.connect(self._on_tun_toggled)
        t_layout.addLayout(t_txt, 1)
        t_layout.addWidget(self._tun_switch)

        mode_row.addWidget(proxy_card, 1)
        mode_row.addWidget(tun_card, 1)
        layout.addLayout(mode_row)

        # 3. 流量统计卡
        self._traffic_card = TrafficSummaryCard(on_reset=self._reset_traffic_stats)
        layout.addWidget(self._traffic_card)

        # 4. 检测出口 IP 玻璃卡
        ip_card = LiquidGlassCard()
        ip_layout = QHBoxLayout(ip_card)
        ip_layout.setContentsMargins(20, 14, 20, 14)
        ip_layout.setSpacing(10)

        ip_text = QVBoxLayout()
        ip_text.setSpacing(3)
        ip_title = QLabel("出口 IP 与归属地")
        ip_title.setObjectName("SectionTitle")
        self._exit_ip_lbl = QLabel("未检测 · 仅在手动点击时经代理查询，不收集使用数据")
        self._exit_ip_lbl.setObjectName("SecondaryText")
        self._exit_ip_lbl.setWordWrap(True)
        ip_text.addWidget(ip_title)
        ip_text.addWidget(self._exit_ip_lbl)

        self._copy_ip_btn = QPushButton("复制 IP")
        self._copy_ip_btn.setEnabled(False)
        self._copy_ip_btn.clicked.connect(self._copy_exit_ip)

        self._check_ip_btn = QPushButton("检测出口 IP")
        self._check_ip_btn.setObjectName("PrimaryButton")
        self._check_ip_btn.clicked.connect(self._check_exit_ip)

        ip_layout.addLayout(ip_text, 1)
        ip_layout.addWidget(self._copy_ip_btn)
        ip_layout.addWidget(self._check_ip_btn)
        layout.addWidget(ip_card)

        # 5. 分流策略 + 出站调度池（单节点 / 负载均衡 / 故障转移）+ 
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
        self._route_desc_lbl.setWordWrap(True)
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
        self._dash_pool_combo = NoWheelComboBox()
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

        footer = QLabel(f"{APP_NAME} v{APP_VERSION} · © 2026 {APP_AUTHOR}")
        footer.setObjectName("MutedText")
        footer.setWordWrap(True)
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
        title_box = QVBoxLayout(); title_box.setSpacing(2)
        title = QLabel("节点与订阅")
        title.setObjectName("PageTitle")
        subtitle = QLabel("管理代理节点和订阅来源")
        subtitle.setObjectName("PageSubtitle")
        title_box.addWidget(title); title_box.addWidget(subtitle)
        top.addLayout(title_box)
        top.addStretch(1)
        self._node_status_pill = QLabel("")
        self._node_status_pill.setObjectName("StatusPill")
        top.addWidget(self._node_status_pill)
        layout.addLayout(top)

        toolbar = QVBoxLayout()
        toolbar.setSpacing(7)

        clip_btn = QPushButton("剪贴板导入")
        clip_btn.setObjectName("PrimaryButton")
        clip_btn.clicked.connect(self._import_from_clipboard)
        self._clip_btn = clip_btn

        scan_btn = QPushButton("扫一扫导入")
        self._scan_btn = scan_btn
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

        for _btn, _kind in ((clip_btn, "plus"), (scan_btn, "scan"), (sub_mgr_btn, "list"),
                            (self._sub_update_btn, "refresh"), (self._test_all_btn, "bolt"),
                            (sort_btn, "sort"), (fastest_btn, "target")):
            _btn.setIcon(make_sidebar_icon(_kind, active=False))
            _btn.setIconSize(QSize(16, 16))
        self._node_search = QLineEdit()
        self._node_search.setPlaceholderText("搜索名称 / 协议 / 服务器...")
        self._node_search.setFixedWidth(240)
        self._node_search.textChanged.connect(self._refresh_nodes_table)
        toolbar_row1 = QHBoxLayout(); toolbar_row1.setSpacing(8)
        for w in (clip_btn, scan_btn, sub_mgr_btn, self._sub_update_btn):
            toolbar_row1.addWidget(w)
        toolbar_row1.addStretch(1)
        toolbar_row2 = QHBoxLayout(); toolbar_row2.setSpacing(8)
        toolbar_row2.addWidget(self._node_search)
        for w in (self._test_all_btn, sort_btn, fastest_btn):
            toolbar_row2.addWidget(w)
        toolbar_row2.addStretch(1)
        toolbar_row2.addWidget(add_btn)
        toolbar.addLayout(toolbar_row1)
        toolbar.addLayout(toolbar_row2)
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

        self._nodes_table = QTableWidget(0, 5)
        self._nodes_table.setHorizontalHeaderLabels(["状态", "节点名称", "协议", "延迟", "来源 / 均衡池"])
        self._nodes_table.setShowGrid(False)
        self._nodes_table.verticalHeader().setDefaultSectionSize(56)
        self._nodes_table.setColumnWidth(0, 96)
        self._nodes_table.setColumnWidth(2, 112)
        self._nodes_table.setColumnWidth(3, 104)
        self._nodes_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._nodes_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._nodes_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._nodes_table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._nodes_table.verticalScrollBar().setSingleStep(24)
        self._nodes_table.verticalHeader().setVisible(False)
        self._nodes_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self._nodes_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._nodes_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._nodes_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self._nodes_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self._nodes_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._nodes_table.cellDoubleClicked.connect(self._on_node_double_clicked)
        layout.addWidget(self._nodes_table, 1)
        footer_row = QHBoxLayout()
        self._node_footer_lbl = QLabel("")
        self._node_footer_lbl.setObjectName("NodeFooter")
        footer_row.addWidget(self._node_footer_lbl)
        footer_row.addStretch(1)
        hint = QLabel("双击节点快速切换")
        hint.setObjectName("NodeFooter")
        footer_row.addWidget(hint)
        layout.addLayout(footer_row)

        actions = QHBoxLayout()
        select_btn = QPushButton("设为当前")
        select_btn.clicked.connect(self._select_highlighted_node)
        pool_toggle_btn = QPushButton("★ 加入/移出均衡池")
        pool_toggle_btn.clicked.connect(self._toggle_highlighted_pool_member)
        edit_btn = QPushButton("编辑")
        edit_btn.clicked.connect(self._edit_highlighted_node)
        ping_btn = QPushButton("测速")
        ping_btn.clicked.connect(self._ping_highlighted_node)
        self._node_ping_btn = ping_btn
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
        pool_layout = QVBoxLayout(pool_card)
        pool_layout.setContentsMargins(18, 12, 18, 12)
        pool_layout.setSpacing(10)

        pool_txt = QVBoxLayout()
        pool_txt.setSpacing(2)
        pool_title = QLabel("负载均衡 & 故障转移节点池")
        pool_title.setObjectName("SectionTitle")
        self._pool_summary_lbl = QLabel("当前池成员：0 个节点")
        self._pool_summary_lbl.setObjectName("SecondaryText")
        self._pool_summary_lbl.setWordWrap(True)
        pool_txt.addWidget(pool_title)
        pool_txt.addWidget(self._pool_summary_lbl)

        self._pool_strategy_combo = NoWheelComboBox()
        for ps in PoolStrategy:
            self._pool_strategy_combo.addItem(ps.label, ps.value)

        self._balancer_mode_combo = NoWheelComboBox()
        for bm in BalancerMode:
            self._balancer_mode_combo.addItem(bm.label, bm.value)

        add_all_pool_btn = QPushButton("全选有效节点入池")
        add_all_pool_btn.clicked.connect(self._add_all_valid_nodes_to_pool)
        apply_pool_btn = QPushButton("应用调度策略")
        apply_pool_btn.setObjectName("PrimaryButton")
        apply_pool_btn.clicked.connect(self._apply_pool_settings)

        pool_layout.addLayout(pool_txt)
        pool_controls = QHBoxLayout()
        pool_controls.setSpacing(10)
        pool_controls.addWidget(self._pool_strategy_combo)
        pool_controls.addWidget(self._balancer_mode_combo)
        pool_controls.addStretch(1)
        pool_layout.addLayout(pool_controls)
        pool_btns = QHBoxLayout()
        pool_btns.setSpacing(10)
        pool_btns.addStretch(1)
        pool_btns.addWidget(add_all_pool_btn)
        pool_btns.addWidget(apply_pool_btn)
        pool_layout.addLayout(pool_btns)
        layout.addWidget(pool_card)

        # 3. 规则订阅卡
        rsub_card = LiquidGlassCard()
        rsub_layout = QVBoxLayout(rsub_card)
        rsub_layout.setContentsMargins(18, 12, 18, 12)
        rsub_layout.setSpacing(10)
        rsub_txt = QVBoxLayout()
        rsub_txt.setSpacing(2)
        rsub_title = QLabel("外部规则订阅 (Rule-Providers)")
        rsub_title.setObjectName("SectionTitle")
        self._rule_sub_summary_lbl = QLabel("尚未添加规则订阅")
        self._rule_sub_summary_lbl.setObjectName("SecondaryText")
        self._rule_sub_summary_lbl.setWordWrap(True)
        rsub_txt.addWidget(rsub_title)
        rsub_txt.addWidget(self._rule_sub_summary_lbl)
        self._rule_sub_update_btn = QPushButton("更新全部规则")
        self._rule_sub_update_btn.clicked.connect(self._update_all_rule_subscriptions)
        rsub_mgr_btn = QPushButton("管理规则订阅")
        rsub_mgr_btn.clicked.connect(self._open_rule_subscription_manager)
        rsub_layout.addLayout(rsub_txt)
        rsub_btns = QHBoxLayout()
        rsub_btns.setSpacing(10)
        rsub_btns.addStretch(1)
        rsub_btns.addWidget(self._rule_sub_update_btn)
        rsub_btns.addWidget(rsub_mgr_btn)
        rsub_layout.addLayout(rsub_btns)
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
        """JOVQO VPN v4 专属：安全、隐私、防泄漏、局域网共享、加密与自动备份恢复中心。"""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        _smooth_scroll(scroll)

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
        self._ks_switch = CapsuleToggleSwitch()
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
        self._lan_switch = CapsuleToggleSwitch()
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
        self._enc_mode_combo = NoWheelComboBox()
        self._enc_mode_combo.addItem("关闭加密（明文 JSON，便于直接文本审计）", "plain")
        if is_dpapi_supported():
            self._enc_mode_combo.addItem("Windows DPAPI 加密（绑定本机当前用户账户，免输主密码）", "dpapi")
        self._enc_mode_combo.addItem("主密码 AES-256-GCM 加密（PBKDF2-HMAC-SHA256 60万次迭代）", "password")
        apply_enc_btn = QPushButton("应用加密策略")
        apply_enc_btn.setObjectName("PrimaryButton")
        apply_enc_btn.clicked.connect(self._apply_encryption_mode)
        self._apply_enc_btn = apply_enc_btn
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
        self._bak_now_btn = bak_now_btn
        bak_head.addWidget(bak_title)
        bak_head.addStretch(1)
        bak_root.addLayout(bak_head)
        bak_opts = QHBoxLayout()
        bak_opts.addWidget(self._auto_backup_chk)
        bak_opts.addStretch(1)
        bak_opts.addWidget(bak_now_btn)
        bak_root.addLayout(bak_opts)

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
        self._verify_bak_btn = verify_bak_btn
        restore_bak_btn = QPushButton("一键恢复选中备份")
        restore_bak_btn.clicked.connect(self._restore_selected_backup)
        self._restore_bak_btn = restore_bak_btn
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
        diag_btn = QPushButton("一键诊断（打码复制）")
        diag_btn.clicked.connect(self._copy_diagnostics)
        export_btn = QPushButton("导出日志")
        export_btn.clicked.connect(self._export_logs)
        clear_btn = QPushButton("清空")
        clear_btn.clicked.connect(self._clear_logs)
        bar.addWidget(self._autoscroll_chk)
        bar.addWidget(diag_btn)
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
        _smooth_scroll(scroll)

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
        theme_lbl = QLabel("主题")
        self._theme_combo = NoWheelComboBox()
        for t in ThemeName:
            self._theme_combo.addItem(t.label, t.value)
        self._theme_combo.currentIndexChanged.connect(self._on_theme_combo_changed)
        theme_row.addWidget(theme_lbl, 1)
        theme_row.addWidget(self._theme_combo)
        sys_layout.addLayout(theme_row)

        font_row = QHBoxLayout()
        font_lbl = QLabel("字体大小（大字模式）")
        self._font_scale_combo = NoWheelComboBox()
        for _lbl, _val in (("标准", 1.0), ("大字", 1.15), ("特大", 1.3)):
            self._font_scale_combo.addItem(_lbl, _val)
        self._font_scale_combo.currentIndexChanged.connect(self._on_font_scale_changed)
        font_row.addWidget(font_lbl, 1)
        font_row.addWidget(self._font_scale_combo)
        sys_layout.addLayout(font_row)

        auto_row = QHBoxLayout()
        auto_lbl = QLabel("开机自动启动（静默最小化到系统托盘）")
        self._autostart_switch = CapsuleToggleSwitch()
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
        self._hotkey_combo = NoWheelComboBox()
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

        self._tun_iface_edit = QLineEdit()
        self._tun_mtu_spin = NoWheelSpinBox()
        self._tun_mtu_spin.setRange(1280, 9000)

        self._autoswitch_chk = QCheckBox("开启节点高延迟自动切换")
        self._autoswitch_threshold_spin = NoWheelSpinBox()
        self._autoswitch_threshold_spin.setRange(50, 3000)
        self._autoswitch_threshold_spin.setSuffix(" ms")
        self._autoswitch_interval_spin = NoWheelSpinBox()
        self._autoswitch_interval_spin.setRange(15, 3600)
        self._autoswitch_interval_spin.setSuffix(" 秒")
        self._autoswitch_streak_spin = NoWheelSpinBox()
        self._autoswitch_streak_spin.setRange(1, 5)
        self._autoswitch_streak_spin.setSuffix(" 次连续超标")

        self._reconnect_chk = QCheckBox("开启断线指数退避自动重连")
        self._reconnect_retries_spin = NoWheelSpinBox()
        self._reconnect_retries_spin.setRange(1, 10)
        self._reconnect_retries_spin.setSuffix(" 次")

        self._sub_auto_chk = QCheckBox("开启订阅自动更新（后台定时拉取全部订阅）")
        self._sub_auto_interval_combo = NoWheelComboBox()
        for _hrs in (6, 12, 24):
            self._sub_auto_interval_combo.addItem(f"每 {_hrs} 小时", _hrs)
        self._sub_auto_last_lbl = QLabel("从未")
        self._sub_auto_last_lbl.setObjectName("SecondaryText")

        self._quota_gb_spin = NoWheelDoubleSpinBox()
        self._quota_gb_spin.setRange(0.0, 100000.0)
        self._quota_gb_spin.setDecimals(1)
        self._quota_gb_spin.setSingleStep(10.0)
        self._quota_gb_spin.setSuffix(" GB（0=关闭）")

        self._quota_warn_spin = NoWheelSpinBox()
        self._quota_warn_spin.setRange(50, 99)
        self._quota_warn_spin.setSuffix(" % 预警")

        self._breaker_action_combo = NoWheelComboBox()
        for act in BreakerAction:
            self._breaker_action_combo.addItem(act.label, act.value)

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
        pro_form.addRow("流量限额", self._quota_gb_spin)
        pro_form.addRow("提前预警", self._quota_warn_spin)
        pro_form.addRow("达到限额时", self._breaker_action_combo)
        layout.addWidget(pro_card)

        # 3. 端口与双核心路径
        net_card = LiquidGlassCard()
        form = QFormLayout(net_card)
        form.setContentsMargins(20, 16, 20, 16)
        form.setSpacing(10)

        self._http_port_spin = NoWheelSpinBox()
        self._http_port_spin.setRange(1024, 65535)
        self._socks_port_spin = NoWheelSpinBox()
        self._socks_port_spin.setRange(1024, 65535)
        self._api_port_spin = NoWheelSpinBox()
        self._api_port_spin.setRange(1024, 65535)

        xray_row = QHBoxLayout()
        self._xray_path_edit = QLineEdit()
        self._xray_path_edit.setPlaceholderText("留空默认 ./bin/jovqo-vpn-core.exe")
        b1 = QPushButton("浏览...")
        b1.clicked.connect(lambda: self._browse_core_binary(self._xray_path_edit, "选择 jovqo-vpn-core.exe"))
        xray_row.addWidget(self._xray_path_edit, 1)
        xray_row.addWidget(b1)

        sb_row = QHBoxLayout()
        self._singbox_path_edit = QLineEdit()
        self._singbox_path_edit.setPlaceholderText("留空默认 ./bin/sing-box.exe（Hy2 / TUIC / TUN 所需）")
        b2 = QPushButton("浏览...")
        b2.clicked.connect(lambda: self._browse_core_binary(self._singbox_path_edit, "选择 sing-box.exe"))
        sb_row.addWidget(self._singbox_path_edit, 1)
        sb_row.addWidget(b2)

        self._log_level_combo = NoWheelComboBox()
        self._log_level_combo.addItems(["warning", "info", "error", "debug", "none"])
        self._latency_mode_combo = NoWheelComboBox()
        self._latency_mode_combo.addItem("TCP 握手测速（默认）", LatencyMode.TCP_PING.value)
        self._latency_mode_combo.addItem("代理 HTTP 204 测速", LatencyMode.PROXY_HTTP.value)
        self._latency_url_edit = QLineEdit()
        self._auto_sort_chk = QCheckBox("批量测速后自动按延迟升序排序")

        ip_row = QHBoxLayout()
        self._exit_ip_url_edit = QLineEdit()
        self._exit_ip_preset_combo = NoWheelComboBox()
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

        # 3.5 可选组件（按需下载，默认轻）
        comp_card = LiquidGlassCard()
        comp_layout = QVBoxLayout(comp_card)
        comp_layout.setContentsMargins(20, 16, 20, 16)
        comp_layout.setSpacing(12)
        comp_title = QLabel("可选组件（按需下载）")
        comp_title.setObjectName("SectionTitle")
        comp_layout.addWidget(comp_title)
        comp_hint = QLabel("默认只带 Xray 主力核心与中国分流小包。sing-box 与全球规则包需要时一键下载，下载后自动校验 SHA-256。")
        comp_hint.setObjectName("SecondaryText")
        comp_hint.setWordWrap(True)
        comp_layout.addWidget(comp_hint)

        sb_comp_row = QHBoxLayout()
        self._singbox_status_lbl = QLabel("sing-box 核心（Hysteria2 / TUIC / TUN）：检测中")
        self._singbox_dl_btn = QPushButton("下载 sing-box")
        self._singbox_dl_btn.clicked.connect(lambda: self._download_component("singbox"))
        sb_comp_row.addWidget(self._singbox_status_lbl, 1)
        sb_comp_row.addWidget(self._singbox_dl_btn)
        comp_layout.addLayout(sb_comp_row)

        geo_comp_row = QHBoxLayout()
        self._geo_status_lbl = QLabel("Geo 规则包：检测中")
        self._geo_dl_btn = QPushButton("下载全球规则包")
        self._geo_dl_btn.clicked.connect(lambda: self._download_component("geo"))
        geo_comp_row.addWidget(self._geo_status_lbl, 1)
        geo_comp_row.addWidget(self._geo_dl_btn)
        comp_layout.addLayout(geo_comp_row)
        layout.addWidget(comp_card)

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
        ac_title = QLabel(f"关于 {APP_NAME}")
        ac_title.setObjectName("SectionTitle")
        ac_body = QLabel(
            f"版本 {APP_VERSION}\n"
            "© 2026 JOVQO\n"
            "• 无遥测：不收集使用数据，不上传崩溃报告。\n"
            "• 开源内核：JOVQO VPN Core (based on XTLS/Xray-core, MPL-2.0) 与 sing-box (GPL-3.0-or-later)。\n"
            "• 隐私保护：断线保护（Kill Switch）、DNS 防泄漏、配置加密存储。"
        )
        ac_body.setObjectName("SecondaryText")
        ac_body.setWordWrap(True)
        ac.addWidget(ac_title)
        ac.addWidget(ac_body)
        ac_notice = QLabel(
            "⚠ 温馨提示：JOVQO VPN 是一款纯净的网络工具，不附带任何服务器资源。"
            "请根据您的需要自行配置代理服务，并请遵守当地法律法规。"
        )
        ac_notice.setObjectName("SecondaryText")
        ac_notice.setWordWrap(True)
        ac.addWidget(ac_notice)
        ota_row = QHBoxLayout()
        self._ota_status_lbl = QLabel("软件更新：点击检查更新")
        self._ota_status_lbl.setObjectName("SecondaryText")
        self._ota_status_lbl.setWordWrap(True)
        self._ota_check_btn = QPushButton("检查更新")
        self._ota_check_btn.clicked.connect(lambda: self._check_update(manual=True))
        ota_row.addWidget(self._ota_status_lbl, 1)
        ota_row.addWidget(self._ota_check_btn)
        ac.addLayout(ota_row)
        # 关于页内嵌进度条：弹窗被盖住/转后台时，这里也看得见进度（双保险）
        self._ota_inline_bar = QProgressBar()
        self._ota_inline_bar.setRange(0, 1000)
        self._ota_inline_bar.setValue(0)
        self._ota_inline_bar.setTextVisible(True)
        self._ota_inline_bar.setFormat("%p%")
        self._ota_inline_bar.setFixedHeight(14)
        self._ota_inline_bar.setVisible(False)
        ac.addWidget(self._ota_inline_bar)
        layout.addWidget(about_card)

        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def _init_tray(self) -> None:
        self._tray: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(create_app_icon(connected=False, ico_path=self._paths.icon_ico), self)
        tray.setToolTip(APP_NAME)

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
        ip_act = QAction("检测出口 IP", self)
        ip_act.triggered.connect(self._check_exit_ip)
        clip_act = QAction("从剪贴板导入节点", self)
        clip_act.triggered.connect(self._import_from_clipboard)
        self._tray_node_menu = QMenu("切换节点", self)
        self._tray_node_menu.aboutToShow.connect(self._rebuild_tray_node_menu)
        self._tray_route_menu = QMenu("路由模式", self)
        self._tray_route_actions: dict[RoutingMode, QAction] = {}
        for _mode, _lbl in ((RoutingMode.BYPASS_CN, "国内直连"), (RoutingMode.GLOBAL, "全局代理"), (RoutingMode.DIRECT, "全部直连")):
            _act = QAction(_lbl, self)
            _act.setCheckable(True)
            _act.triggered.connect(lambda _c=False, m=_mode: self._set_routing_mode(m))
            self._tray_route_actions[_mode] = _act
            self._tray_route_menu.addAction(_act)
        self._tray_route_menu.aboutToShow.connect(self._sync_tray_route_menu)
        diag_act = QAction("一键诊断（打码复制）", self)
        diag_act.triggered.connect(self._copy_diagnostics)
        quit_act = QAction("退出并关闭系统代理与 Kill Switch", self)
        quit_act.triggered.connect(self.request_safe_quit)

        for a in (show_act,):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(self._tray_connect_action)
        menu.addMenu(self._tray_node_menu)
        menu.addMenu(self._tray_route_menu)
        menu.addAction(self._tray_proxy_action)
        menu.addAction(diag_act)
        menu.addAction(ip_act)
        menu.addAction(clip_act)
        menu.addSeparator()
        menu.addAction(quit_act)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray

    # ------------------------------------------------------------------
    # 连接状态机 / 失败清理 / 托盘 / 诊断 / 大字
    # ------------------------------------------------------------------
    def _is_admin_fast(self) -> bool:
        if self._admin_cached is None:
            self._admin_cached = is_windows_admin()
        return self._admin_cached

    def _get_assets(self, force: bool = False):
        if force or self._assets_cache is None:
            self._assets_cache = inspect_assets(
                self._paths.app_dir, self._settings.xray_binary_path, self._settings.singbox_binary_path
            )
        return self._assets_cache

    def _recover_dirty_exit_async(self) -> None:
        def work():
            p_msg = self._proxy_manager.recover_from_dirty_exit()
            k_msg = self._kill_switch.recover_from_dirty_exit()
            return p_msg, k_msg

        def done(res, err):
            if err is not None:
                self._log_store.append(f"启动残留检测异常：{err}", source="CLIENT", level="WARN")
                return
            p_msg, k_msg = res
            if p_msg:
                self._log_store.append(p_msg, source="CLIENT", level="WARN")
            if k_msg:
                self._log_store.append(k_msg, source="CLIENT", level="WARN")
            if p_msg or k_msg:
                self._refresh_dashboard()
                self._refresh_security_page()

        self._run_bg(work, done, name="dirty-exit-recover")

    def _on_watchdog_decision_ui(self, decision) -> None:
        if decision is None:
            return
        self._last_watchdog_status = str(getattr(decision, "status_text", "") or "")
        if hasattr(self, "_badge_guard"):
            self._badge_guard.setText(str(getattr(decision, "ui_badge_text", "GUARD") or "GUARD"))
            self._badge_guard.set_tone(str(getattr(decision, "ui_badge_tone", "neutral") or "neutral"))
        pid = self._runner.pid
        if self._runner.is_running and pid and self._last_watchdog_status:
            self._core_metric.set_value(f"{self._runner.active_core_name} (PID {pid})", self._last_watchdog_status)

    def _set_conn_state(self, state: ConnectionState, failure: str = "") -> None:
        try:
            self._state_machine.transition_to(state, event="ui", reason=failure)
        except InvalidStateTransitionError as exc:
            self._log_store.append(f"[状态机守卫] 拒绝非法状态转移: {exc}", source="CLIENT", level="WARN")
            return
        self._conn_state = self._state_machine.state
        if failure:
            self._last_failure = failure
        tray = getattr(self, "_tray", None)
        if tray is not None:
            tray.setToolTip(f"{APP_NAME} · {self._conn_state.label}")

    def _cleanup_failed_connection(self, raw_reason: str) -> tuple[str, str, str]:
        """失败自动清理：停核心/TUN、系统代理指回原状不留死端口、KS 状态明说。"""
        code, title, advice = humanize_failure(raw_reason)
        self._tun_active = False
        try:
            self._runner.stop()
        except Exception:
            pass
        if self._proxy_manager.is_enabled_by_app:
            self._log_store.append(self._proxy_manager.disable(), source="CLIENT", level="WARN")
        ks_note = "Kill Switch 仍激活（防泄漏锁定中）" if self._kill_switch.is_armed else "Kill Switch 未激活"
        self._set_conn_state(ConnectionState.FAILED, f"{code} {title}")
        self._log_store.append(
            f"连接失败[{code}] {title}。{advice}（{ks_note}；系统代理已恢复原状）",
            source="CLIENT", level="ERROR",
        )
        self._refresh_dashboard()
        self._refresh_security_page()
        return code, title, advice

    def _wait_core_ready(self, timeout_sec: float = 5.0) -> bool:
        """核心起来才算已连接：进程存活 + 本地代理端口可连，上限 5 秒不无限转圈。"""
        return wait_local_port(int(self._settings.http_port), timeout_sec,
                               is_alive=lambda: self._runner.is_running)

    def _rebuild_tray_node_menu(self) -> None:
        menu = self._tray_node_menu
        menu.clear()
        nodes = [n for n in self._nodes if not n.is_placeholder()]
        if not nodes:
            act = QAction("暂无节点", self); act.setEnabled(False); menu.addAction(act); return
        for node in nodes[:30]:
            act = QAction(node.name, self)
            act.setCheckable(True)
            act.setChecked(node.id == self._settings.selected_node_id)
            act.triggered.connect(lambda _c=False, n=node: self._select_node(n))
            menu.addAction(act)

    def _sync_tray_route_menu(self) -> None:
        cur = self._settings.get_routing_mode()
        for mode, act in self._tray_route_actions.items():
            act.setChecked(mode == cur)

    def _copy_diagnostics(self) -> None:
        node = self._get_selected_node()
        info = {
            "版本": f"{APP_NAME} v{APP_VERSION}",
            "系统": f"{sys.platform}",
            "连接状态": self._conn_state.label,
            "最近失败": self._last_failure or "无",
            "核心运行": "是" if self._runner.is_running else "否",
            "核心": self._runner.active_core_name if self._runner.is_running else "-",
            "系统代理(本应用)": "开" if self._proxy_manager.is_enabled_by_app else "关",
            "TUN": "运行中" if self._tun_active else ("已启用待连接" if self._settings.tun_enabled else "关"),
            "Kill Switch": "已激活" if self._kill_switch.is_armed else ("待连接激活" if self._settings.kill_switch_enabled else "关"),
            "路由模式": self._settings.get_routing_mode().label,
            "DNS防泄漏": "开" if self._settings.dns_anti_leak else "关",
            "当前节点": node.name if node else "无",
            "节点协议": node.get_protocol().label if node else "-",
            "本地端口": f"HTTP {self._settings.http_port} / SOCKS {self._settings.socks_port}",
        }
        wd = getattr(self, "_watchdog", None)
        wd_summary = (
            {"total_restarts": wd.total_restarts, "peak_rss_mb": wd.peak_rss_bytes / (1024 * 1024)}
            if wd is not None else None
        )
        leak_rep = getattr(self, "_last_leak_report", None)
        leak_summary = {"status": leak_rep.status, "summary": leak_rep.summary} if leak_rep is not None else None
        report = run_diagnostics(
            info,
            [e.format_line() for e in self._log_store.get_all()],
            http_port=int(self._settings.http_port),
            socks_port=int(self._settings.socks_port),
            proxy_running=self._runner.is_running,
            state_snapshot=self._state_machine.snapshot(),
            leak_summary=leak_summary,
            watchdog_summary=wd_summary,
        )
        text = report.format_text()
        QApplication.clipboard().setText(text)
        self._log_store.append("一键诊断已复制到剪贴板（已打码并脱敏自验，可直接粘贴发送）", source="CLIENT", level="INFO")
        tray = getattr(self, "_tray", None)
        if tray is not None:
            tray.showMessage(APP_NAME, "诊断已复制（已打码）", QSystemTrayIcon.MessageIcon.Information, 2500)

    def _on_font_scale_changed(self, index: int) -> None:
        val = self._font_scale_combo.itemData(index)
        if val is None:
            return
        self._settings.font_scale = float(val)
        self._store.save_settings(self._settings)
        self._apply_theme(self._settings.get_theme())

    # ------------------------------------------------------------------
    # 主题切换与页面平滑淡入
    # ------------------------------------------------------------------
    def _switch_page(self, index: int, animate: bool = True) -> None:
        _same_page = self._pages.currentIndex() == index
        self._pages.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.setProperty("active", i == index)
            # 选中态图标全亮，未选中只降亮度（与批准效果图一致）
            kinds = getattr(self, "_nav_icon_kinds", [])
            if i < len(kinds):
                pal = get_palette(self._settings.get_theme())
                btn.setIcon(make_sidebar_icon(
                    kinds[i], active=(i == index),
                    color=pal["sidebar_accent"] if i == index else pal["sidebar_muted"]))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        if animate and not _same_page and not _reduced_motion():
            current = self._pages.currentWidget()
            if current is not None:
                # 先停掉上一段淡入，避免快速切页叠加特效造成卡顿/残影
                _old = getattr(self, "_page_fade_anim", None)
                if _old is not None:
                    _old.stop()
                effect = QGraphicsOpacityEffect(current)
                current.setGraphicsEffect(effect)
                anim = QPropertyAnimation(effect, b"opacity", self)
                anim.setDuration(180)
                # 从 0.72 起淡入：有过渡感但小字全程可读，不再被洗白
                anim.setStartValue(0.72)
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
            self._refresh_component_status()

        # 切页刷新会动态 setText 中文，EN 模式下立即重译，避免残留闪烁
        if getattr(self, "_lang", "zh") == "en":
            _i18n_retranslate(self, "en")
            if hasattr(self, "_lang_btn"):
                self._lang_btn.setText("  EN · 中文")

    def _apply_theme(self, theme: ThemeName) -> None:
        self._settings.theme = theme.value
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_stylesheet(theme, getattr(self._settings, 'font_scale', 1.0)))
        apply_windows_liquid_glass(int(self.winId()), dark=is_dark_theme(theme))
        if hasattr(self, "_theme_btn"):
            self._theme_btn.setText(f"  {theme.label}")
        # 图标随主题重绘：选中=强调色，未选中=次级灰
        pal = get_palette(theme)
        kinds = getattr(self, "_nav_icon_kinds", [])
        cur = self._pages.currentIndex() if hasattr(self, "_pages") else 0
        for i, btn in enumerate(getattr(self, "_nav_buttons", [])):
            if i < len(kinds):
                btn.setIcon(make_sidebar_icon(
                    kinds[i], active=(i == cur),
                    color=pal["sidebar_accent"] if i == cur else pal["sidebar_muted"]))
        if hasattr(self, "_lang_btn"):
            self._lang_btn.setIcon(make_sidebar_icon("globe", active=False, color=pal["sidebar_muted"]))
        if hasattr(self, "_theme_btn"):
            self._theme_btn.setIcon(make_sidebar_icon("theme", active=False, color=pal["sidebar_muted"]))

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
            tray.setToolTip(APP_NAME)
        if hasattr(self, "_lang_btn"):
            self._lang_btn.setText("  EN · 中文" if self._lang == "en" else "  中文 · EN")
        if hasattr(self, "_log_view"):
            self._rebuild_log_view()

    def _retranslate_dynamic(self) -> None:
        # EN 模式下周期性重刷，覆盖连接状态/流量等动态 setText 的标签（幂等）
        if self._lang == "en":
            _i18n_retranslate(self, "en")
            if hasattr(self, "_lang_btn"):
                self._lang_btn.setText("  EN · 中文")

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
        order = [ThemeName.PORCELAIN, ThemeName.MIDNIGHT, ThemeName.OBSIDIAN]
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
                self._lang_btn.setText("  EN · 中文")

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
            eff_core = self._runner.active_core_name if running else ("sing-box" if self._settings.tun_enabled else node.required_core())
            self._hero_proto_lbl.setText(
                f"引擎：{eff_core} · 协议：{node.get_protocol().label} · 调度：{self._settings.get_pool_strategy().label}"
            )
        else:
            self._hero_node_lbl.setText("尚未配置节点，请先前往「节点与订阅」导入")
            self._hero_proto_lbl.setText("支持 VLESS / VMess / Trojan / SS / Hysteria2 / TUIC")

        if self._conn_op_busy:
            self._connect_btn.setText(self._conn_button_busy_text())
        else:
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

        assets = self._get_assets()
        tun_r = check_tun_readiness(self._settings, assets, admin_override=self._is_admin_fast())
        self._tun_switch.set_checked_silently(self._settings.tun_enabled)
        self._tun_admin_btn.setVisible(sys.platform == "win32" and not tun_r.is_admin)
        if self._tun_active:
            self._tun_desc_lbl.setText(f"运行中（{self._settings.tun_interface_name}）")
        elif self._settings.tun_enabled:
            self._tun_desc_lbl.setText("已启用（连接时挂载虚拟网卡）" if tun_r.ready else tun_r.reason)
        else:
            self._tun_desc_lbl.setText("接管全系统终端/游戏/UDP 流量（需管理员权限与 sing-box 核心）")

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
            sub_txt = self._last_watchdog_status or f"已运行 {dur}"
            self._core_metric.set_value(f"{self._runner.active_core_name} (PID {pid})", sub_txt)
            self._uptime_pill.setText(dur)
            self._uptime_pill.set_tone("success")
            if not self._last_watchdog_status and hasattr(self, "_badge_guard"):
                self._badge_guard.setText(f"GUARD {self._settings.memory_watchdog_threshold_mb}MB")
                self._badge_guard.set_tone("success" if self._settings.memory_watchdog_enabled else "neutral")
        else:
            self._core_metric.set_value("未运行", "等待连接")
            self._uptime_pill.setText("00:00:00")
            self._uptime_pill.set_tone("neutral")
            if hasattr(self, "_badge_guard"):
                self._badge_guard.setText(f"GUARD {self._settings.memory_watchdog_threshold_mb}MB")
                self._badge_guard.set_tone("neutral")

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

    def _select_node_by_id(self, node_id: str) -> None:
        for node in self._nodes:
            if node.id == node_id:
                self._select_node(node)
                return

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

        # 先清掉旧的单元格控件，否则刷新/改列宽后旧胶囊、旧延迟标签会残影叠加
        for _r in range(self._nodes_table.rowCount()):
            for _c in (0, 2, 3):
                _w = self._nodes_table.cellWidget(_r, _c)
                if _w is not None:
                    self._nodes_table.removeCellWidget(_r, _c)
                    _w.hide()
                    _w.setParent(None)
                    _w.deleteLater()
        self._nodes_table.setRowCount(len(self._visible_nodes))
        self._placeholder_banner.setVisible(any(n.is_placeholder() for n in self._nodes))

        pal = get_palette(self._settings.get_theme())
        current_name = ""
        for row, node in enumerate(self._visible_nodes):
            selected = node.id == self._settings.selected_node_id
            if selected:
                current_name = node.name
            # 状态：radio（点击设为当前）
            radio = QRadioButton("当前" if selected else "")
            radio.setChecked(selected)
            radio.clicked.connect(
                lambda _c=False, nid=node.id: self._select_node_by_id(nid))
            self._nodes_table.setItem(row, 0, QTableWidgetItem(""))
            self._nodes_table.setCellWidget(row, 0, radio)
            # 节点名称双行：名称 + 灰字服务器地址
            name_text = f"{node.name} [占位符]" if node.is_placeholder() else node.name
            name_item = QTableWidgetItem(f"{name_text}\n{node.address}:{node.port}")
            name_item.setForeground(QColor(pal["text_primary"]))
            name_item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self._nodes_table.setItem(row, 1, name_item)
            # 协议胶囊
            capsule = QLabel(node.get_protocol().badge)
            capsule.setObjectName("ProtocolCapsule")
            capsule.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._nodes_table.setItem(row, 2, QTableWidgetItem(""))
            self._nodes_table.setCellWidget(row, 2, capsule)
            # 延迟彩点（用标签富文本，选中行也不会被 selection-color 覆盖成黑/白）
            lat = self._latencies.get(node.id)
            lat_lbl = QLabel()
            lat_lbl.setObjectName("LatencyLabel")
            if lat is None:
                lat_lbl.setText(f'<span style="color:{pal["text_muted"]}">○</span> 未测试')
            elif lat.ok and lat.latency_ms is not None:
                dot = (pal["green"] if lat.latency_ms < 120
                       else pal["amber"] if lat.latency_ms < 280 else pal["red"])
                lat_lbl.setText(f'<span style="color:{dot}">●</span> {lat.latency_ms} ms')
            else:
                lat_lbl.setText(f'<span style="color:{pal["red"]}">●</span> 失败')
                lat_lbl.setToolTip(lat.error)
            self._nodes_table.setItem(row, 3, QTableWidgetItem(""))
            self._nodes_table.setCellWidget(row, 3, lat_lbl)
            # 来源
            origin = sub_names.get(node.subscription_id, "手动")
            pool_tag = " · ★ 池" if node.id in pool_ids else ""
            meta_item = QTableWidgetItem(f"{origin}{pool_tag}")
            meta_item.setForeground(QColor(pal["text_secondary"]))
            self._nodes_table.setItem(row, 4, meta_item)
            if selected:
                self._nodes_table.selectRow(row)
        if hasattr(self, "_node_status_pill"):
            self._node_status_pill.setText(
                f"● 当前：{current_name}" if current_name else "○ 未选择节点")
        if hasattr(self, "_node_footer_lbl"):
            self._node_footer_lbl.setText(f"共 {len(self._visible_nodes)} 个节点")

    def _refresh_component_status(self) -> None:
        try:
            st = component_status(self._paths.app_dir / "bin")
        except Exception:
            return
        if hasattr(self, "_singbox_status_lbl"):
            self._singbox_status_lbl.setText(
                "sing-box 核心（Hysteria2 / TUIC / TUN）：已安装" if st.singbox_installed
                else "sing-box 核心（Hysteria2 / TUIC / TUN）：未安装（可选）"
            )
            if "singbox" not in self._component_downloading:
                self._singbox_dl_btn.setEnabled(True)
                self._singbox_dl_btn.setText("重新下载 sing-box" if st.singbox_installed else "下载 sing-box")
        if hasattr(self, "_geo_status_lbl"):
            pack = {"slim": "中国分流小包（默认）", "full": "全球规则包", "missing": "缺失"}.get(st.geo_pack, st.geo_pack)
            self._geo_status_lbl.setText(f"Geo 规则包：{pack}")

    def _download_component(self, kind: str) -> None:
        if kind in self._component_downloading:
            return
        self._component_downloading.add(kind)
        btn = self._singbox_dl_btn if kind == "singbox" else self._geo_dl_btn
        btn.setEnabled(False)
        btn.setText("下载中...")
        bin_dir = self._paths.app_dir / "bin"

        def work() -> None:
            try:
                if kind == "singbox":
                    download_singbox(bin_dir)
                    msg = "sing-box 已下载并通过 SHA-256 校验。"
                else:
                    download_geo_full(bin_dir)
                    msg = "全球规则包已下载并通过 SHA-256 校验，重新连接后生效。"
                err = ""
            except ComponentError as exc:
                msg, err = "", str(exc)
            except Exception as exc:  # noqa: BLE001
                msg, err = "", str(exc)
            self._signals.ui_call.emit(lambda k=kind, m=msg, e=err: self._on_component_downloaded(k, m, e))

        threading.Thread(target=work, daemon=True, name=f"dl-{kind}").start()

    def _on_component_downloaded(self, kind: str, msg: str, err: str) -> None:
        self._component_downloading.discard(kind)
        btn = self._singbox_dl_btn if kind == "singbox" else self._geo_dl_btn
        btn.setEnabled(True)
        if kind == "geo":
            btn.setText("下载全球规则包")
        self._get_assets(force=True)
        self._refresh_component_status()
        self._refresh_asset_status()
        self._refresh_dashboard()
        if getattr(self, "_lang", "zh") == "en":
            _i18n_retranslate(self, "en")
        if err:
            QMessageBox.warning(self, "下载失败", f"可选组件下载失败，可重试。\n{err}")
        else:
            QMessageBox.information(self, "下载完成", msg)

    def _refresh_asset_status(self) -> None:
        s = self._get_assets(force=True)
        if s.xray_exists and s.singbox_exists:
            self._sidebar_core_lbl.setText("双核心就绪")
        elif s.xray_exists:
            self._sidebar_core_lbl.setText("主力核心就绪")
        else:
            self._sidebar_core_lbl.setText("主力核心缺失")
        self._sidebar_geo_lbl.setText(
            f"{'Geo 小包' if s.geo_ready else 'Geo 缺失'} · {'sing-box TUN 就绪' if s.singbox_exists else '无 sing-box'}"
        )
        self._asset_status_lbl.setText(
            f"资源目录：{s.asset_dir}\n"
            f"• Xray ({s.xray_path.name})：{'就绪' if s.xray_exists else '缺失'}   "
            f"• sing-box ({s.singbox_path.name}，Hy2/TUIC/TUN)：{'就绪' if s.singbox_exists else '未放置(可选)'}\n"
            f"• geoip.dat：{'就绪' if s.geoip_exists else '缺失'}   • geosite.dat：{'就绪' if s.geosite_exists else '缺失'}   "
            f"• 管理员：{'是' if self._is_admin_fast() else '普通用户'}"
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
        assets = self._get_assets()
        rule_sets = self._store.load_active_rule_sets(self._rule_subs)
        enable_native_tun = bool(self._settings.tun_enabled)
        pool_nodes = self._get_pool_nodes()

        if node.required_core() == "sing-box" or enable_native_tun:
            cfg, warnings = generate_singbox_config(
                node=node,
                settings=self._settings,
                rule_sets=rule_sets,
                enable_native_tun=enable_native_tun,
                pool_nodes=pool_nodes,
            )
            self._audit_title_lbl.setText("运行时 sing-box 配置 JSON（TUN / 多协议实时可审计预览）")
        else:
            cfg, warnings = generate_xray_config(
                node=node,
                settings=self._settings,
                has_geoip=assets.geoip_exists,
                has_geosite=assets.geosite_exists,
                geosite_categories=component_status(assets.asset_dir).geosite_categories,
                rule_sets=rule_sets,
                enable_native_tun=enable_native_tun,
                pool_nodes=pool_nodes,
            )
            self._audit_title_lbl.setText("运行时 Xray-core 配置 JSON（实时可审计预览）")

        prefix = "// 注意：\n" + "\n".join(f"// - {w}" for w in warnings) + "\n\n" if warnings else ""
        # 审计预览也打码：结构可审计，密钥/服务器永不出现在截图里
        self._audit_json_view.setPlainText(prefix + json.dumps(redact_obj(cfg), ensure_ascii=False, indent=2))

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
        if hasattr(self, "_font_scale_combo"):
            idx_f = self._font_scale_combo.findData(getattr(self._settings, "font_scale", 1.0))
            if idx_f >= 0:
                self._font_scale_combo.blockSignals(True)
                self._font_scale_combo.setCurrentIndex(idx_f)
                self._font_scale_combo.blockSignals(False)

        self._autostart_switch.set_checked_silently(self._autostart.is_enabled())
        idx_hk = self._hotkey_combo.findData(self._settings.global_hotkey)
        if idx_hk >= 0:
            self._hotkey_combo.setCurrentIndex(idx_hk)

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
        self._exit_ip_url_edit.setCursorPosition(0)
        self._auto_proxy_chk.setChecked(self._settings.auto_enable_system_proxy)
        self._tray_minimize_chk.setChecked(self._settings.minimize_to_tray)

    def _refresh_shortcut_status(self) -> None:
        desk_ok = self._shortcuts.desktop_exists()
        self._desktop_sc_lbl.setText(f"桌面快捷方式：{'已创建' if desk_ok else '未创建'}")
        self._desktop_sc_btn.setText("移除桌面快捷方式" if desk_ok else "创建桌面快捷方式")
        menu_ok = self._shortcuts.start_menu_exists()
        self._startmenu_sc_lbl.setText(f"开始菜单快捷方式：{'已创建' if menu_ok else '未创建'}")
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
        self._uptime_pill.setText(dur)
        pid = self._runner.pid
        if pid:
            sub_txt = f"{self._last_watchdog_status} · {dur}" if self._last_watchdog_status else f"已运行 {dur}"
            self._core_metric.set_value(f"{self._runner.active_core_name} (PID {pid})", sub_txt)

    def _poll_traffic_async(self) -> None:
        if not self._runner.is_running or self._traffic_polling:
            return
        if self._runner.active_core_name == "xray":
            assets = self._get_assets()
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
        elif self._tun_active:
            # TUN 模式核心是 sing-box，无 Xray stats API：读 TUN 网卡计数器，
            # Sent=上传、Received=下载，增量喂给同一统计收集器。
            self._traffic_polling = True
            iface = self._settings.tun_interface_name

            def tun_worker() -> None:
                try:
                    counters = read_adapter_counters(iface)
                    if counters is not None:
                        up, down = self._tun_tracker.update(*counters)
                        snap = self._stats_collector.update_from_counters(up, down)
                        self._signals.traffic_updated.emit(snap)
                finally:
                    self._traffic_polling = False

            threading.Thread(target=tun_worker, daemon=True, name="tun-stats-poll").start()

    def _on_traffic_updated_ui(self, snap: TrafficSnapshot) -> None:
        q_status: QuotaStatus = self._traffic_guard.evaluate(snap.grand_total)
        self._traffic_card.update_stats(snap, quota=q_status)
        if q_status.newly_warned:
            self._log_store.append(q_status.message, source="CLIENT", level="WARN")
            if self._tray is not None:
                self._tray.showMessage("JOVQO VPN 流量预警", q_status.message, QSystemTrayIcon.MessageIcon.Warning, 4000)
        if q_status.newly_tripped:
            self._log_store.append(q_status.message, source="CLIENT", level="ERROR")
            if self._tray is not None:
                self._tray.showMessage("JOVQO VPN 流量限额提醒", q_status.message, QSystemTrayIcon.MessageIcon.Critical, 5000)
            if q_status.should_disconnect:
                self._disconnect_vpn(user_initiated=True)
                QMessageBox.warning(self, "流量限额", q_status.message)

    def _reset_traffic_stats(self) -> None:
        self._tun_tracker.reset()
        snap = self._stats_collector.reset_all()
        self._traffic_guard.reset()
        self._store.save_traffic_totals(0, 0)
        self._traffic_card.update_stats(snap, quota=self._traffic_guard.evaluate(0))
        self._log_store.append("已清零本地累计流量。", source="CLIENT", level="INFO")

    # ------------------------------------------------------------------
    # OTA 软件更新：GitHub Releases 检查 → 弹窗确认 → 下载 SHA-256 校验 →
    # 备份 → 脚本替换 → 失败回滚；无同名 .sha256 拒绝（core/ota_update.py）
    # ------------------------------------------------------------------
    def _ota_api_override(self) -> str | None:
        # 本地 dummy 演练注入点：环境变量指向本地模拟 Releases API；
        # 未设置时走官方仓库。只影响检查地址，确认门/校验/备份/回滚不变。
        url = os.environ.get("JOVQO_OTA_API", "").strip()
        return url or None

    def _check_update(self, manual: bool) -> None:
        if self._ota_busy:
            dlg = getattr(self, "_ota_dialog", None)
            if dlg is not None and not dlg.isVisible():
                dlg.show_front()
            return
        self._ota_busy = True
        if manual and hasattr(self, "_ota_check_btn"):
            self._ota_check_btn.setEnabled(False)
            self._ota_status_lbl.setText("软件更新：检查中…")
            if self._lang == "en":
                _i18n_retranslate(self, "en")

        def worker() -> None:
            try:
                result = check_latest(APP_VERSION, releases_api=self._ota_api_override())
            except Exception as exc:  # check_latest 本身已兜底，这里防万一
                result = {"status": "error", "detail": type(exc).__name__}
            self._signals.ota_check_done.emit(result, manual)

        self._ota_thread = threading.Thread(
            target=worker, daemon=True, name="ota-check")
        self._ota_thread.start()

    def _on_ota_check_done_ui(self, result: dict, manual: bool) -> None:
        self._ota_busy = False
        if hasattr(self, "_ota_check_btn"):
            self._ota_check_btn.setEnabled(True)
        status = str(result.get("status") or "error")
        if status == "update":
            info = UpdateInfo(**result["update"])
            self._ota_status_lbl.setText(f"软件更新：发现新版本 v{info.version}，请点「检查更新」升级")
            self._log_store.append(f"OTA：发现新版本 v{info.version}，等待用户确认。", source="CLIENT", level="INFO")
            if not manual:
                # 自动检查不弹模态框，避免顺手关掉被误判为取消；只在关于页提示
                if self._lang == "en":
                    _i18n_retranslate(self, "en")
                return
            # 非阻塞确认：与进度条同一弹窗、强引用持有，不用 exec() 模态框。
            # 点「立即更新」后同一窗口切到下载态，进度条 0% 立即可见。
            notes = (info.notes or "").strip()
            detail = (
                f"当前 v{APP_VERSION}。\n"
                + (f"更新说明：{notes}\n" if notes else "")
                + "确认后下载并校验 SHA-256，通过才备份替换，失败自动回滚。\n"
                  "更新前请确认已阅读下方温馨提示。")
            self._ota_pending_info = info
            dlg = _OtaProgressDialog(
                self, self._ota_tr, info.version,
                on_cancel=self._on_ota_confirm_cancelled,
                on_background=lambda: dlg.hide(),
                on_confirm=self._on_ota_confirm_clicked,
                notes=detail)
            self._ota_dialog = dlg  # 强引用，防局部变量回收
            self._center_ota_dialog(dlg)
            dlg.show_front()
            if self._lang == "en":
                _i18n_retranslate(self, "en")
            return
        if status == "latest":
            msg = "软件更新：已是最新版本"
        elif status == "no_release":
            msg = "软件更新：暂无发布版本"
        elif status == "refused":
            reason = str(result.get("reason") or "")
            if reason == "missing_sha256":
                msg = "软件更新：新版本缺少校验文件，已拒绝更新"
            elif reason == "missing_asset":
                msg = "软件更新：新版本缺少 Windows 安装包，已拒绝更新"
            else:
                msg = "软件更新：新版本资产不合格，已拒绝更新"
        else:
            msg = "软件更新：检查失败，请稍后重试"
        self._ota_status_lbl.setText(msg)
        self._log_store.append(f"OTA 检查结果：{msg}（{status}）", source="CLIENT", level="INFO")
        if self._lang == "en":
            _i18n_retranslate(self, "en")
        if manual:
            QMessageBox.information(self, "软件更新", msg.replace("软件更新：", ""))

    def _ota_tr(self, text: str) -> str:
        return _i18n_translate(text, getattr(self, "_lang", "zh"))

    def _center_ota_dialog(self, dlg) -> None:
        try:
            geo = self.frameGeometry()
            dlg.adjustSize()
            dlg.move(geo.center().x() - dlg.width() // 2,
                     geo.center().y() - dlg.height() // 2)
        except Exception:
            pass

    def _on_ota_confirm_cancelled(self) -> None:
        self._ota_pending_info = None
        self._close_ota_dialog()
        self._log_store.append("OTA：用户取消更新，未下载。", source="CLIENT", level="INFO")
        self._ota_status_lbl.setText("软件更新：已取消，未下载")
        if self._lang == "en":
            _i18n_retranslate(self, "en")

    def _on_ota_confirm_clicked(self) -> None:
        info = self._ota_pending_info
        if info is None:
            return
        self._ota_pending_info = None
        self._apply_update(info)

    def _apply_update(self, info: UpdateInfo) -> None:
        if not getattr(sys, "frozen", False):
            self._close_ota_dialog()
            QMessageBox.warning(self, "软件更新", "开发模式下不执行 OTA 替换，请使用打包版。")
            return
        current_exe = Path(sys.executable)
        if not os.access(current_exe.parent, os.W_OK):
            self._close_ota_dialog()
            QMessageBox.warning(self, "软件更新", "软件目录不可写，无法备份与替换。请以管理员身份运行或手动下载新版。")
            return
        dest_dir = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "JOVQO" / "update"
        self._ota_busy = True
        self._ota_cancel_event = threading.Event()
        self._ota_last_event = None
        self._ota_check_btn.setEnabled(False)
        self._ota_status_lbl.setText(f"软件更新：正在下载 v{info.version} 并校验 SHA-256…")
        if self._lang == "en":
            _i18n_retranslate(self, "en")
        dlg = getattr(self, "_ota_dialog", None)
        if dlg is None:
            dlg = _OtaProgressDialog(
                self, self._ota_tr, info.version,
                on_cancel=self._on_ota_cancel_clicked,
                on_background=lambda: dlg.hide())
            self._ota_dialog = dlg  # 强引用
            self._center_ota_dialog(dlg)
        else:
            # 确认态弹窗的取消按钮改绑下载取消
            try:
                dlg.cancel_btn.clicked.disconnect()
            except Exception:
                pass
            dlg.cancel_btn.clicked.connect(self._on_ota_cancel_clicked)
        dlg.start_downloading(self._ota_tr, info.version)
        if hasattr(self, "_ota_inline_bar"):
            self._ota_inline_bar.setRange(0, 1000)
            self._ota_inline_bar.setValue(0)
            self._ota_inline_bar.setVisible(True)
        cancel_event = self._ota_cancel_event

        def worker() -> None:
            try:
                result = apply_update(
                    info, current_exe, APP_VERSION, confirmed=True,
                    dest_dir=dest_dir, cancel_event=cancel_event,
                    progress=lambda ev: self._signals.ota_progress.emit(ev))
            except Exception as exc:
                result = {"status": "refused", "reason": "download_failed",
                          "detail": type(exc).__name__}
            self._signals.ota_apply_done.emit(result)

        self._ota_thread = threading.Thread(
            target=worker, daemon=True, name="ota-apply")
        self._ota_thread.start()

    def _on_ota_cancel_clicked(self) -> None:
        ev = getattr(self, "_ota_cancel_event", None)
        if ev is not None:
            ev.set()
        dlg = getattr(self, "_ota_dialog", None)
        if dlg is not None:
            dlg.cancel_btn.setEnabled(False)
            dlg.cancel_btn.setText(self._ota_tr("取消中…"))

    def _on_ota_progress_ui(self, event: dict) -> None:
        """进度事件（工作线程经信号转主线程）：弹窗 + 状态栏同步刷新。"""
        if not isinstance(event, dict):
            return
        self._ota_last_event = event
        stage = str(event.get("stage") or "")
        # 节流：下载中最多每 100ms 刷一次 UI，阶段变化/终态不丢帧，
        # 避免每 chunk 信号+重译把 GUI 线程堵住导致进度窗像没反应
        now = time.monotonic()
        if stage == "downloading" and now - self._ota_last_progress_ts < 0.1:
            return
        self._ota_last_progress_ts = now
        percent = event.get("percent")
        downloaded = int(event.get("downloaded") or 0)
        total = int(event.get("total") or 0)
        speed = float(event.get("speed_bps") or 0.0)
        eta = event.get("eta_sec")
        stage_zh = _OTA_STAGE_ZH.get(stage, stage)
        pct_txt = f"{percent:.1f}%" if isinstance(percent, (int, float)) else "…"
        if hasattr(self, "_ota_status_lbl"):
            self._ota_status_lbl.setText(f"软件更新：{stage_zh} {pct_txt}")
            if self._lang == "en":
                _i18n_retranslate(self, "en")
        if hasattr(self, "_ota_inline_bar"):
            self._ota_inline_bar.setVisible(True)
            if isinstance(percent, (int, float)):
                self._ota_inline_bar.setRange(0, 1000)
                self._ota_inline_bar.setValue(int(percent * 10))
            else:
                self._ota_inline_bar.setRange(0, 0)
        dlg = getattr(self, "_ota_dialog", None)
        if dlg is None:
            return
        steps = " → ".join(
            f"【{_OTA_STAGE_ZH[k]}】" if k == stage else _OTA_STAGE_ZH[k]
            for k in _OTA_STAGE_ORDER)
        if stage in ("failed", "cancelled"):
            steps += f" → 【{stage_zh}】"
        dlg.steps_lbl.setText(self._ota_tr(steps))
        dlg.percent_lbl.setText(pct_txt)
        if isinstance(percent, (int, float)):
            dlg.bar.setRange(0, 1000)
            dlg.bar.setValue(int(percent * 10))
        else:
            dlg.bar.setRange(0, 0)  # 总大小未知：不定进度，不编造百分比
        dlg.stage_lbl.setText(self._ota_tr(f"阶段：{stage_zh}"))
        eta_txt = "—" if eta is None else _format_duration(int(eta))
        total_txt = format_bytes(total) if total else "—"
        dlg.detail_lbl.setText(self._ota_tr(
            f"已下载 {format_bytes(downloaded)} / {total_txt}"
            f" · 速度 {format_bytes(speed)}/s · 剩余 {eta_txt}"))
        # 备份/安装开始后不可取消（替换脚本已接管），禁用取消按钮防误点
        if stage in ("backup", "installing", "done", "failed", "cancelled"):
            dlg.cancel_btn.setEnabled(False)

    def _close_ota_dialog(self) -> None:
        dlg = getattr(self, "_ota_dialog", None)
        self._ota_dialog = None
        self._ota_cancel_event = None
        if dlg is not None:
            dlg._allow_close = True
            dlg.close()
            dlg.deleteLater()

    def _on_ota_apply_done_ui(self, result: dict) -> None:
        self._ota_busy = False
        if hasattr(self, "_ota_check_btn"):
            self._ota_check_btn.setEnabled(True)
        status = str(result.get("status") or "")
        if status == "scheduled":
            # 替换脚本已在后台等待本进程退出：先正常断开、停核心、
            # 解除 Kill Switch 与系统代理，再退出，脚本备份→替换→启动新版。
            self._log_store.append(
                f"OTA：更新包校验通过，备份 {result.get('backup', '')}，正在退出以完成替换。",
                source="CLIENT", level="INFO")
            self._ota_status_lbl.setText("软件更新：校验通过，正在重启完成更新…")
            if self._lang == "en":
                _i18n_retranslate(self, "en")
            QTimer.singleShot(600, self._force_exit_for_ota)
            return
        self._close_ota_dialog()
        if status == "cancelled":
            msg = "软件更新：已取消更新，未替换，当前版本不受影响"
            self._ota_status_lbl.setText(msg)
            self._log_store.append("OTA：用户取消下载，未替换。", source="CLIENT", level="INFO")
            if self._lang == "en":
                _i18n_retranslate(self, "en")
            return
        if status == "updated":
            msg = f"软件更新：已更新到 v{result.get('version', '')}，重启后生效"
            self._ota_status_lbl.setText(msg)
            self._log_store.append(f"OTA：{msg}", source="CLIENT", level="INFO")
            if self._lang == "en":
                _i18n_retranslate(self, "en")
            QMessageBox.information(self, "软件更新", msg.replace("软件更新：", ""))
            return
        reason = str(result.get("reason") or status)
        if reason == "checksum_failed":
            msg = "软件更新：SHA-256 校验失败，已拒绝替换，当前版本不受影响"
        elif reason in ("signature_failed", "missing_signature", "bad_signature_file",
                        "unknown_key", "revoked_key"):
            msg = "软件更新：Ed25519 签名验证失败，更新包可能被篡改或来源不可信，已拒绝替换"
        elif reason in ("download_failed", "bad_checksum_file", "launcher_failed"):
            msg = "软件更新：下载失败，已拒绝替换，当前版本不受影响"
        elif reason == "missing_sha256":
            msg = "软件更新：缺少校验文件，已拒绝更新"
        elif reason == "not_newer":
            msg = "软件更新：已是最新版本"
        elif status == "rolled_back":
            msg = "软件更新：替换失败，已自动回滚到当前版本"
        else:
            msg = "软件更新：更新未执行，当前版本不受影响"
        detail = str(result.get("detail") or "")
        self._ota_status_lbl.setText(msg)
        self._log_store.append(
            f"OTA 更新结果：{msg}（{status}/{reason}"
            + (f"/{detail}" if detail else "") + "）",
            source="CLIENT", level="WARN")
        if self._lang == "en":
            _i18n_retranslate(self, "en")
        QMessageBox.warning(self, "软件更新", msg.replace("软件更新：", ""))

    # ------------------------------------------------------------------
    # 连接 / 断开：全部耗时动作（停核心、端口预检、启动核心、等端口、netsh 防火墙、
    # 系统代理注册表写入）都在后台线程执行，界面线程只做校验、状态与弹窗，永不阻塞。
    # ------------------------------------------------------------------
    def _run_bg(self, work, done=None, name: str = "bg-task") -> None:
        """后台执行 work()；结果经信号回到界面线程调用 done(result, error)。"""
        def _t() -> None:
            res, err = None, None
            try:
                res = work()
            except Exception as exc:  # noqa: BLE001
                err = exc
            if done is not None:
                self._signals.ui_call.emit(lambda: done(res, err))

        threading.Thread(target=_t, daemon=True, name=name).start()

    def _conn_button_busy_text(self) -> str:
        return "断开中…" if self._conn_op_kind == "disconnect" else "连接中…"

    def _toggle_connection(self) -> None:
        # 点击立刻反馈：按钮置为「连接中…/断开中…」并禁用防连点；真正的工作在后台线程。
        if self._conn_op_busy:
            return
        disconnecting = (self._runner.is_running or self._reconnecting_state
                         or self._kill_switch.is_armed)
        started = (self._disconnect_vpn(user_initiated=True) if disconnecting
                   else self._connect_vpn(is_retry=False))
        if not started:
            self._after_conn_op()

    def _set_conn_button_busy(self, busy: bool) -> None:
        btn = getattr(self, "_connect_btn", None)
        if btn is None:
            return
        btn.setEnabled(not busy)
        if busy:
            btn.setText(self._conn_button_busy_text())
        if getattr(self, "_lang", "zh") == "en":
            _i18n_retranslate(self, "en")

    def _begin_conn_op(self, kind: str) -> None:
        self._conn_op_busy = True
        self._conn_op_kind = kind
        self._set_conn_button_busy(True)

    def _after_conn_op(self) -> None:
        """一次连接/断开操作收尾：解除按钮禁用、刷新状态、执行排队的重连/断开请求。"""
        self._conn_op_busy = False
        self._conn_op_kind = ""
        self._set_conn_button_busy(False)
        self._refresh_dashboard()
        if getattr(self, "_lang", "zh") == "en":
            _i18n_retranslate(self, "en")
        if self._shutdown_done:
            return
        if self._pending_disconnect:
            self._pending_disconnect = False
            self._pending_connect = False
            QTimer.singleShot(0, lambda: self._disconnect_vpn(user_initiated=True))
        elif self._pending_connect:
            self._pending_connect = False
            QTimer.singleShot(0, lambda: self._connect_vpn(is_retry=False))

    def _connect_vpn(self, is_retry: bool = False) -> bool:
        """界面线程：校验 + 生成配置，然后交给后台线程执行。返回是否已启动后台连接。"""
        if self._conn_op_busy:
            # 正在连接/断开：排队，操作结束后以最新设置重连一次
            self._pending_connect = True
            return False
        node = self._get_selected_node()
        if node is None:
            if not is_retry:
                QMessageBox.warning(self, "未选择节点", "请先在「节点与订阅」中添加或导入节点。")
            return False
        if node.is_placeholder():
            if not is_retry:
                QMessageBox.warning(self, "示例节点", "当前节点为示例节点，请先导入或编辑节点。")
            return False

        errors = node.validate()
        if errors:
            if not is_retry:
                QMessageBox.warning(self, "节点配置无效", "\n".join(f"• {e}" for e in errors))
            return False

        assets = self._get_assets(force=True)
        # TUN 模式统一走 sing-box 核心：Xray 原生 TUN 在 Windows 上会绑定全部临时
        # UDP 端口导致内存 ~1GB；sing-box TUN 实测 <100MB 且真正接管路由。
        need_core = node.required_core()
        if self._settings.tun_enabled:
            need_core = "sing-box"
        binary_path = assets.singbox_path if need_core == "sing-box" else assets.xray_path
        if not binary_path.is_file():
            if not is_retry:
                if need_core == "sing-box":
                    box = QMessageBox(self)
                    box.setIcon(QMessageBox.Icon.Information)
                    box.setWindowTitle("需要可选组件 sing-box")
                    box.setText(
                        f"协议 {node.get_protocol().badge} 需要 sing-box 核心。\n"
                        "默认安装只带 Xray 主力核心，sing-box 可一键下载（自动校验 SHA-256）。"
                    )
                    dl_btn = box.addButton("立即下载 sing-box", QMessageBox.ButtonRole.AcceptRole)
                    box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
                    box.exec()
                    if box.clickedButton() is dl_btn:
                        self._switch_page(5)
                        self._download_component("singbox")
                else:
                    QMessageBox.critical(
                        self,
                        f"未找到 {need_core} 核心",
                        f"协议 {node.get_protocol().badge} 需要 {need_core} 核心，但未找到：\n{binary_path}",
                    )
            return False

        self._stats_collector.reset_session()
        up_t, down_t = self._stats_collector.get_persisted_totals()
        self._store.save_traffic_totals(up_t, down_t)

        q_pre = self._traffic_guard.evaluate(up_t + down_t)
        if q_pre.level.value == "tripped" and self._settings.get_breaker_action() == BreakerAction.DISCONNECT:
            if not is_retry:
                QMessageBox.warning(self, "流量限额", "已达到流量上限，请清零统计或提高限额。")
            return False

        if not is_retry:
            self._runner.reset_watchdog_session()
            self._last_watchdog_status = ""

        use_native_tun = False
        if self._settings.tun_enabled:
            readiness = check_tun_readiness(self._settings, assets, admin_override=self._is_admin_fast())
            if readiness.ready:
                use_native_tun = True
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

        ctx = {
            "is_retry": is_retry,
            "node": node,
            "need_core": need_core,
            "binary_path": binary_path,
            "asset_dir": assets.asset_dir,
            "config": config,
            "use_native_tun": use_native_tun,
            "listen_bind": "0.0.0.0" if self._settings.lan_share_enabled else "127.0.0.1",
            "ports": (("HTTP", self._settings.http_port), ("SOCKS5", self._settings.socks_port)),
            "http_port": int(self._settings.http_port),
            "wd_enabled": bool(self._settings.memory_watchdog_enabled),
            "wd_mb": int(self._settings.memory_watchdog_threshold_mb),
            "ks_enabled": bool(self._settings.kill_switch_enabled),
            "ks_iface": self._settings.tun_interface_name if use_native_tun else "",
            "node_addr": str(getattr(node, "address", "") or ""),
            "auto_proxy": bool(self._settings.auto_enable_system_proxy),
        }
        self._tun_active = False
        self._begin_conn_op("connect")
        self._set_conn_state(ConnectionState.RECONNECTING if (is_retry or self._reconnecting_state)
                             else ConnectionState.CONNECTING)
        self._conn_thread = threading.Thread(
            target=self._connect_worker, args=(ctx,), daemon=True, name="vpn-connect")
        self._conn_thread.start()
        return True

    def _connect_worker(self, c: dict) -> None:
        """后台线程：停旧核心、端口预检、启核心、等端口、武装 Kill Switch、开系统代理。"""
        res: dict = {"ok": False, "ctx": c, "stage": "", "reason": ""}
        try:
            if self._shutdown_done:
                res["stage"] = "aborted"
            else:
                self._runner.stop()
                res = self._connect_steps(c, res)
        except Exception as exc:  # noqa: BLE001
            res.update(ok=False, stage="start", reason=f"启动 {c['need_core']} 失败：{exc}")
            try:
                self._runner.stop()
            except Exception:  # noqa: BLE001
                pass
        self._signals.connect_done.emit(res)

    def _connect_steps(self, c: dict, res: dict) -> dict:
        for pname, pnum in c["ports"]:
            if not check_port_available(c["listen_bind"], pnum):
                res.update(stage="port",
                           reason=f"本地 {pname} 端口 {pnum} 已被其他程序占用，请在「偏好设置」更换端口。")
                return res
        self._runner.memory_watchdog_enabled = c["wd_enabled"]
        self._runner.memory_watchdog_threshold_mb = c["wd_mb"]
        try:
            self._runner.start(c["binary_path"], c["asset_dir"], c["config"], core_name=c["need_core"])
        except Exception as exc:  # noqa: BLE001
            self._runner.stop()
            res.update(stage="start", reason=f"启动 {c['need_core']} 失败：{exc}")
            return res
        # 核心真起来才算已连接，起不来立刻清理+人话原因，禁止假装已连接
        if not wait_local_port(c["http_port"], 5.0, is_alive=lambda: self._runner.is_running):
            self._runner.stop()
            res.update(stage="ready", reason="核心进程启动后立即退出或本地端口未监听（超时）")
            return res
        if c["ks_enabled"]:
            ok_ks, ks_msg = self._kill_switch.arm(
                c["binary_path"], node_address=c["node_addr"], tun_interface_name=c["ks_iface"])
            res["ks_msg"], res["ks_ok"] = ks_msg, ok_ks
            if not ok_ks:
                # Kill Switch 开着却武装失败：中止连接，绝不假装受保护。
                self._runner.stop()
                res.update(stage="ks", reason=f"Kill Switch 武装失败，已中止连接防泄漏：{ks_msg}")
                return res
        if c["auto_proxy"]:
            res["proxy_msg"] = self._proxy_manager.enable("127.0.0.1", c["http_port"])
        res.update(ok=True, stage="done")
        return res

    def _on_connect_done(self, res: dict) -> None:
        """界面线程：根据后台结果更新状态、弹窗、安排重连。"""
        c = res["ctx"]
        node = c["node"]
        is_retry = c["is_retry"]
        try:
            stage = res.get("stage", "")
            if stage == "aborted":
                return
            if "ks_msg" in res:
                self._log_store.append(res["ks_msg"], source="CLIENT",
                                       level="INFO" if res.get("ks_ok") else "ERROR")
            if res.get("ok"):
                if res.get("proxy_msg"):
                    self._log_store.append(res["proxy_msg"], source="CLIENT", level="INFO")
                self._tun_active = bool(c["use_native_tun"])
                self._reconnecting_state = False
                self._reconnect.mark_user_connected()
                self._auto_switch.reset()
                self._connected_at = time.monotonic()
                self._uptime_timer.start()
                self._traffic_timer.start()
                if self._settings.auto_switch_enabled:
                    self._auto_switch_timer.setInterval(max(15, self._settings.auto_switch_interval_sec) * 1000)
                    self._auto_switch_timer.start()
                self._log_store.append(
                    f"已通过 {c['need_core']} 连接 [{node.get_protocol().badge}] {node.name} ({node.address}:{node.port}) · "
                    f"调度：{self._settings.get_pool_strategy().label}",
                    source="CLIENT", level="INFO",
                )
                self._tun_tracker.reset()
                self._set_conn_state(ConnectionState.CONNECTED)
                self._refresh_dashboard()
                self._refresh_security_page()
                self._refresh_audit_json()
                return

            reason = res.get("reason", "")
            self._uptime_timer.stop()
            self._traffic_timer.stop()
            self._auto_switch_timer.stop()
            self._connected_at = None
            if stage == "ks":
                self._cleanup_failed_connection(reason)
                if is_retry:
                    self._reconnecting_state = True
                    self._handle_retry_failure(res.get("ks_msg", reason))
                else:
                    QMessageBox.critical(
                        self,
                        "Kill Switch 武装失败",
                        res.get("ks_msg", reason) + "\n\n已中止本次连接，避免在无断线保护状态下明文泄漏。"
                        "请以管理员身份运行，或在「安全与备份」关闭 Kill Switch 后再连接。",
                    )
                self._refresh_dashboard()
                self._refresh_security_page()
                return
            code, title, advice = self._cleanup_failed_connection(reason)
            if is_retry:
                self._handle_retry_failure(reason if stage == "port" else f"[{code}] {title}")
            elif stage == "port":
                QMessageBox.warning(self, "端口冲突", reason)
            elif stage == "start":
                QMessageBox.critical(self, "启动失败", f"[{code}] {title}\n{advice}")
            else:
                QMessageBox.critical(self, "连接失败", f"[{code}] {title}\n{advice}")
        finally:
            self._after_conn_op()

    def _disconnect_vpn(self, user_initiated: bool = True) -> bool:
        """界面线程：立即更新状态；停核心/解除防火墙/关系统代理放到后台线程。"""
        if user_initiated:
            self._reconnect.mark_user_disconnected()
            self._reconnect_generation += 1
            self._reconnecting_state = False
            self._pending_connect = False
            self._runner.reset_watchdog_session()
            self._last_watchdog_status = ""

        self._uptime_timer.stop()
        self._traffic_timer.stop()
        self._auto_switch_timer.stop()
        self._connected_at = None

        self._tun_tracker.reset()
        self._stats_collector.reset_session()
        up_t, down_t = self._stats_collector.get_persisted_totals()
        self._store.save_traffic_totals(up_t, down_t)

        if self._conn_op_busy:
            # 连接中被要求断开：排队，连接线程结束后立刻断开（不丢请求、不并发动系统状态）
            if user_initiated:
                self._pending_disconnect = True
            return False
        self._begin_conn_op("disconnect")
        self._conn_thread = threading.Thread(
            target=self._disconnect_worker, args=(user_initiated,), daemon=True, name="vpn-disconnect")
        self._conn_thread.start()
        return True

    def _disconnect_worker(self, user_initiated: bool) -> None:
        res: dict = {"msgs": []}
        try:
            if user_initiated:
                # 手动断开必须放行：即使 is_armed 标记丢了也要探测残留并解除，
                # 否则浏览器/其他 VPN 全被防火墙挡住（2026-12-23 实机事故）。
                res["msgs"].append(self._kill_switch.disarm())
            if self._proxy_manager.is_enabled_by_app:
                res["msgs"].append(self._proxy_manager.disable())
        except Exception as exc:  # noqa: BLE001
            res["msgs"].append(f"断开清理异常：{exc}（失败）")
        try:
            self._runner.stop()
        except Exception as exc:  # noqa: BLE001
            res["msgs"].append(f"停止核心异常：{exc}（失败）")
        self._signals.disconnect_done.emit(res)

    def _on_disconnect_done(self, res: dict) -> None:
        try:
            for msg in res.get("msgs", []):
                self._log_store.append(msg, source="CLIENT", level="ERROR" if "失败" in msg else "INFO")
            self._tun_active = False
            self._set_conn_state(ConnectionState.DISCONNECTED)
            self._refresh_security_page()
        finally:
            self._after_conn_op()

    def _on_xray_unexpected_exit_ui(self, returncode: int) -> None:
        if self._shutdown_done:
            return
        if self._conn_op_busy and self._conn_op_kind in ("connect", "disconnect"):
            # 连接/断开进行中：核心退出由该操作自己上报并清理（避免首次连接失败又触发自动重连循环）。
            return
        if self._conn_state == ConnectionState.FAILED:
            return
        self._uptime_timer.stop()
        self._traffic_timer.stop()
        self._auto_switch_timer.stop()
        self._connected_at = None
        self._tun_active = False

        if self._proxy_manager.is_enabled_by_app:
            self._run_bg(self._proxy_manager.disable,
                         lambda m, e: self._log_store.append(str(m if e is None else f"系统代理恢复失败：{e}"),
                                                             source="CLIENT", level="WARN"),
                         name="proxy-disable")

        if self._schedule_reconnect():
            return

        self._reconnecting_state = False
        self._refresh_dashboard()
        self._refresh_security_page()
        QMessageBox.warning(
            self,
            "核心已停止",
            f"核心意外退出（退出码 {returncode}），自动重连已耗尽。系统代理已自动关闭；"
            + ("Kill Switch 防火墙保护仍处于激活状态，防止明文泄漏。手动断开可解除。" if self._kill_switch.is_armed else "请查看实时日志排查。"),
        )

    def _schedule_reconnect(self) -> bool:
        """按退避计划排下一次重连；返回是否已排。"""
        plan = self._reconnect.on_unexpected_disconnect()
        if not plan.should_retry:
            return False
        self._set_conn_state(ConnectionState.RECONNECTING)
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
        return True

    def _handle_retry_failure(self, reason: str) -> None:
        """重连尝试本身失败（端口占用/核心起不来/KS 武装失败）时继续退避，
        不再一次失败就放弃。耗尽后弹窗明示，KS 武装状态保持防泄漏。"""
        self._log_store.append(f"自动重连尝试失败：{reason}", source="CLIENT", level="ERROR")
        if self._schedule_reconnect():
            return
        self._reconnecting_state = False
        self._refresh_dashboard()
        self._refresh_security_page()
        QMessageBox.warning(
            self,
            "自动重连失败",
            f"核心意外退出后自动重连已耗尽：{reason}\n"
            + ("Kill Switch 防火墙保护仍处于激活状态，防止明文泄漏。手动断开可解除。" if self._kill_switch.is_armed else "请查看实时日志排查后手动连接。"),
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
                _node = self._get_selected_node()
                bin_path = self._runner.active_binary_path
                node_addr = str(getattr(_node, "address", "") or "") if _node else ""
                iface = self._settings.tun_interface_name if self._tun_active else ""

                def work():
                    return self._kill_switch.arm(bin_path, node_address=node_addr, tun_interface_name=iface)

                def done(res, err):
                    ok, msg = (False, f"Kill Switch 武装异常：{err}") if err else res
                    self._log_store.append(msg, source="CLIENT", level="INFO" if ok else "WARN")
                    if not ok:
                        self._settings.kill_switch_enabled = False
                        self._store.save_settings(self._settings)
                        QMessageBox.warning(self, "断线保护", msg)
                    self._refresh_dashboard()
                    self._refresh_security_page()

                self._ks_switch.setEnabled(False)

                def done_arm(res, err):
                    self._ks_switch.setEnabled(True)
                    done(res, err)

                self._run_bg(work, done_arm, name="killswitch-arm")
                return
            self._log_store.append("已预约 Kill Switch：连接节点后自动激活防火墙规则。", source="CLIENT", level="INFO")
        else:
            self._ks_switch.setEnabled(False)

            def done_off(res, err):
                self._ks_switch.setEnabled(True)
                self._log_store.append(res if err is None else f"解除 Kill Switch 异常：{err}（失败）",
                                       source="CLIENT", level="INFO" if err is None else "ERROR")
                self._refresh_dashboard()
                self._refresh_security_page()

            self._run_bg(self._kill_switch.disarm, done_off, name="killswitch-disarm")
            return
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
            try:
                rep = run_dns_leak_test(
                    dns_anti_leak_enabled=anti_leak,
                    proxy_running=running,
                    proxy_host="127.0.0.1",
                    proxy_port=http_port,
                    tun_active=tun_on,
                    block_ipv6_leak=blk_v6,
                )
            except Exception as exc:  # noqa: BLE001
                rep = DnsLeakReport(status="LEAK_RISK", summary=f"检测异常：{exc}", proxy_doh_ok=False)
            self._signals.dns_leak_ready.emit(rep)

        threading.Thread(target=worker, daemon=True, name="dns-leak-test").start()

    def _on_dns_leak_ready_ui(self, report: DnsLeakReport) -> None:
        self._last_leak_report = report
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

        btn = getattr(self, "_apply_enc_btn", None)
        if btn is not None:
            btn.setEnabled(False)
            btn.setText("加密中…")
        do_backup = bool(self._settings.auto_backup_enabled)
        nodes_snap = list(self._nodes)
        subs_snap = list(self._subscriptions)

        def work():
            if do_backup:
                self._backup_manager.create_backup(note="切换配置加密前自动备份")
            if mode == "plain":
                self._store.configure_encryption(enabled=False)
                self._settings.encrypt_config_enabled = False
            else:
                self._store.configure_encryption(enabled=True, mode=mode, master_password=master_pwd)
                self._settings.encrypt_config_enabled = True
                self._settings.encrypt_mode = mode
            self._store.save_nodes(nodes_snap)
            self._store.save_subscriptions(subs_snap)
            self._store.save_settings(self._settings)

        def done(_res, err):
            if btn is not None:
                btn.setEnabled(True)
                btn.setText("应用加密策略")
            if err is not None:
                QMessageBox.critical(self, "加密失败", str(err))
                return
            self._log_store.append(f"本地配置加密策略已更新：{mode.upper()}", source="CLIENT", level="INFO")
            self._refresh_security_page()
            QMessageBox.information(self, "加密策略已生效", f"节点与订阅文件已按 {mode.upper()} 模式保存。")

        self._run_bg(work, done, name="apply-encryption")

    def _on_auto_backup_toggled(self, checked: bool) -> None:
        self._settings.auto_backup_enabled = checked
        self._store.save_settings(self._settings)

    def _create_manual_backup(self) -> None:
        btn = getattr(self, "_bak_now_btn", None)
        if btn is not None:
            btn.setEnabled(False)
            btn.setText("备份中…")

        def done(info, err):
            if btn is not None:
                btn.setEnabled(True)
                btn.setText("立即创建备份")
            if err is not None:
                QMessageBox.warning(self, "备份失败", str(err))
                return
            self._log_store.append(f"已创建配置备份：{info.filename}（{info.file_count} 个文件）", source="CLIENT", level="INFO")
            self._refresh_backup_table()
            QMessageBox.information(self, "备份成功", f"已创建完整配置备份：\n{info.path}")

        self._run_bg(lambda: self._backup_manager.create_backup(note="用户手动备份"), done, name="manual-backup")

    def _selected_backup(self) -> BackupInfo | None:
        r = self._backup_table.currentRow()
        return self._backups_cache[r] if 0 <= r < len(self._backups_cache) else None

    def _verify_selected_backup(self) -> None:
        item = self._selected_backup()
        if item is None:
            QMessageBox.information(self, "提示", "请先选中一条备份记录。")
            return
        btn = getattr(self, "_verify_bak_btn", None)
        if btn is not None:
            btn.setEnabled(False)
            btn.setText("校验中…")

        def done(res, err):
            if btn is not None:
                btn.setEnabled(True)
                btn.setText("校验 SHA-256 完整性")
            if err is not None:
                QMessageBox.warning(self, "校验失败", str(err))
                return
            ok, msg = res
            if ok:
                QMessageBox.information(self, "完整性校验通过", msg)
            else:
                QMessageBox.warning(self, "校验失败", msg)

        self._run_bg(lambda p=item.path: self._backup_manager.verify_backup(p), done, name="verify-backup")

    def _restore_selected_backup(self) -> None:
        item = self._selected_backup()
        if item is None:
            QMessageBox.information(self, "提示", "请先选中一条备份记录。")
            return
        if QMessageBox.question(self, "确认恢复", f"确定从 {item.filename} 恢复全部配置吗？（恢复前会自动创建安全快照）") != QMessageBox.StandardButton.Yes:
            return
        btn = getattr(self, "_restore_bak_btn", None)
        if btn is not None:
            btn.setEnabled(False)
            btn.setText("恢复中…")

        def done(msg, err):
            if btn is not None:
                btn.setEnabled(True)
                btn.setText("一键恢复选中备份")
            if err is not None:
                QMessageBox.critical(self, "恢复失败", str(err))
                return
            self._settings = self._store.load_settings()
            self._nodes = self._store.load_nodes()
            self._subscriptions = self._store.load_subscriptions()
            self._rule_subs = self._store.load_rule_subscriptions()
            self._log_store.append(str(msg), source="CLIENT", level="INFO")
            self._refresh_all_views()
            QMessageBox.information(self, "恢复成功", str(msg))

        self._run_bg(lambda p=item.path: self._backup_manager.restore_backup(p, create_safety_snapshot=True), done, name="restore-backup")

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
            self._run_bg(
                lambda lbl=source_label: self._backup_manager.create_backup(note=f"{lbl}前自动备份"),
                lambda _r, _e: self._refresh_backup_table(),
                name="import-auto-backup",
            )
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
        QMessageBox.information(self, "导入成功", f"从{source_label}成功导入 {len(new_nodes)} 个节点。")

    def _import_from_clipboard(self) -> None:
        clip_text = QApplication.clipboard().text() or ""
        if not clip_text.strip():
            QMessageBox.information(self, "剪贴板为空", "请先复制 vless:// / vmess:// / trojan:// / ss:// / hy2:// / tuic:// 节点链接或订阅内容。")
            return
        nodes, skipped = parse_clipboard_nodes(clip_text)
        self._import_parsed_nodes(nodes, skipped, "剪贴板")

    def _set_qr_scan_busy(self, busy: bool) -> None:
        self._qr_scan_busy = busy
        btn = getattr(self, "_scan_btn", None)
        if btn is not None:
            btn.setEnabled(not busy)
            btn.setText("扫码识别中…" if busy else "扫一扫导入")

    def _scan_qr_from_screen(self) -> None:
        """截取当前主屏幕画面，后台离线解码二维码，用完立即销毁临时截图，绝不阻塞 UI。"""
        if self._qr_scan_busy:
            return
        screen = QApplication.primaryScreen()
        if screen is None:
            QMessageBox.warning(self, "截屏失败", "未检测到可用屏幕。")
            return

        self._set_qr_scan_busy(True)
        was_visible = self.isVisible()
        if was_visible:
            self.hide()

        def _grab_and_decode() -> None:
            tmp_path: Path | None = None
            try:
                pixmap = screen.grabWindow(0)
                with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                    tmp_path = Path(tf.name)
                pixmap.save(str(tmp_path), "PNG")
            except Exception as exc:  # noqa: BLE001
                if was_visible:
                    self.showNormal()
                    self.raise_()
                self._set_qr_scan_busy(False)
                QMessageBox.warning(self, "屏幕扫码失败", str(exc))
                return
            if was_visible:
                self.showNormal()
                self.raise_()

            def work(p: Path = tmp_path):
                try:
                    return decode_qr_from_image_file(p)
                finally:
                    try:
                        p.unlink(missing_ok=True)
                    except OSError:
                        pass

            def done(decoded_texts, err):
                self._set_qr_scan_busy(False)
                if err is not None:
                    QMessageBox.warning(self, "屏幕扫码失败", str(err))
                    return
                if not decoded_texts:
                    QMessageBox.information(self, "未检测到二维码", "当前屏幕画面中未识别到清晰的节点二维码，请将二维码放大后重试。")
                    return
                nodes, skipped = parse_clipboard_nodes("\n".join(decoded_texts))
                self._import_parsed_nodes(nodes, skipped, "屏幕扫一扫")

            self._run_bg(work, done, name="screen-qr-decode")

        QTimer.singleShot(180 if was_visible else 0, _grab_and_decode)

    def _scan_qr_from_image_file(self) -> None:
        if self._qr_scan_busy:
            return
        path, _ = QFileDialog.getOpenFileName(self, "选择节点二维码图片", "", "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp)")
        if not path:
            return
        self._set_qr_scan_busy(True)

        def done(decoded_texts, err):
            self._set_qr_scan_busy(False)
            if err is not None:
                QMessageBox.warning(self, "图片扫码失败", str(err))
                return
            if not decoded_texts:
                QMessageBox.information(self, "未检测到二维码", "图片中未识别到有效二维码。")
                return
            nodes, skipped = parse_clipboard_nodes("\n".join(decoded_texts))
            self._import_parsed_nodes(nodes, skipped, "二维码图片")

        self._run_bg(lambda p=Path(path): decode_qr_from_image_file(p), done, name="file-qr-decode")

    def _scan_qr_from_camera(self) -> None:
        if self._qr_scan_busy:
            return
        self._set_qr_scan_busy(True)
        self._log_store.append("正在开启本机摄像头扫描节点二维码（最长 12 秒，纯离线本地识别）...", source="CLIENT", level="INFO")

        def worker() -> None:
            try:
                texts = decode_qr_from_camera(timeout_seconds=12.0)
                self._signals.camera_qr_ready.emit(texts, "")
            except Exception as exc:  # noqa: BLE001
                self._signals.camera_qr_ready.emit([], str(exc))

        threading.Thread(target=worker, daemon=True, name="camera-qr-scan").start()

    def _on_camera_qr_ready_ui(self, texts: list[str], error: str) -> None:
        self._set_qr_scan_busy(False)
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
            assets = self._get_assets(force=True)
            r = check_tun_readiness(self._settings, assets, admin_override=self._is_admin_fast())
            if not r.is_admin and sys.platform == "win32":
                self._tun_switch.set_checked_silently(False)
                if QMessageBox.question(self, "需要管理员权限", "启用 TUN 虚拟网卡需要管理员权限，是否立即以管理员身份重启？") == QMessageBox.StandardButton.Yes:
                    self._settings.tun_enabled = True
                    self._store.save_settings(self._settings)
                    self._request_admin_relaunch()
                return
            if not r.ready:
                self._tun_switch.set_checked_silently(False)
                if not assets.singbox_exists:
                    box = QMessageBox(self)
                    box.setIcon(QMessageBox.Icon.Information)
                    box.setWindowTitle("需要可选组件 sing-box")
                    box.setText("TUN 虚拟网卡统一由 sing-box 核心承载（内置 Wintun）。\n是否立即一键下载 sing-box（自动校验 SHA-256）？")
                    dl_btn = box.addButton("立即下载 sing-box", QMessageBox.ButtonRole.AcceptRole)
                    box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
                    box.exec()
                    if box.clickedButton() is dl_btn:
                        self._switch_page(5)
                        self._download_component("singbox")
                else:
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
            self._sys_proxy_switch.setEnabled(False)
            port = int(self._settings.http_port)
            self._run_bg(lambda: self._proxy_manager.enable("127.0.0.1", port), self._on_proxy_op_done, name="proxy-enable")
        else:
            self._sys_proxy_switch.setEnabled(False)
            self._run_bg(self._proxy_manager.disable, self._on_proxy_op_done, name="proxy-disable")

    def _on_proxy_op_done(self, msg, err) -> None:
        # 注册表写入 + InternetSetOption 可能卡数秒，已放后台；这里只更新日志与界面。
        self._sys_proxy_switch.setEnabled(True)
        if err is not None:
            self._log_store.append(f"系统代理操作失败：{err}", source="CLIENT", level="ERROR")
        else:
            self._log_store.append(str(msg), source="CLIENT", level="INFO")
        self._refresh_dashboard()

    def _toggle_proxy_from_tray(self) -> None:
        self._on_system_proxy_toggled(not self._proxy_manager.is_enabled_by_app)

    def _on_global_hotkey_pressed(self) -> None:
        if self._proxy_manager.is_enabled_by_app:
            self._run_bg(self._proxy_manager.disable, self._on_proxy_op_done, name="proxy-disable")
            if self._tray is not None:
                self._tray.showMessage("JOVQO VPN 快捷键", "已关闭系统代理", QSystemTrayIcon.MessageIcon.Information, 1800)
            return

        if not self._runner.is_running:
            node = self._get_selected_node()
            if node is None or node.is_placeholder():
                return
            self._connect_vpn()
        elif not self._proxy_manager.is_enabled_by_app:
            port = int(self._settings.http_port)
            self._run_bg(lambda: self._proxy_manager.enable("127.0.0.1", port), self._on_proxy_op_done, name="proxy-enable")

        if self._tray is not None and self._proxy_manager.is_enabled_by_app:
            self._tray.showMessage("JOVQO VPN 快捷键", f"已开启系统代理 (:{self._settings.http_port})", QSystemTrayIcon.MessageIcon.Information, 1800)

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
                self._tray.showMessage("JOVQO VPN 节点自动切换", decision.reason, QSystemTrayIcon.MessageIcon.Information, 3200)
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
            try:
                info = query_exit_ip(endpoint, proxy_host=proxy_host, proxy_port=proxy_port)
            except Exception as exc:  # noqa: BLE001
                info = ExitIpInfo(ok=False, via_proxy=via_proxy, error=str(exc))
            self._signals.exit_ip_ready.emit(info)

        threading.Thread(target=worker, daemon=True, name="exit-ip-check").start()

    def _on_exit_ip_ready_ui(self, info: ExitIpInfo) -> None:
        self._check_ip_btn.setEnabled(True)
        self._hero_ip_btn.setEnabled(True)
        self._check_ip_btn.setText("检测出口 IP")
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
        self._subscriptions = updated_list
        self._store.save_subscriptions(self._subscriptions)
        if self._sub_update_remaining > 0:
            return
        targets = [s for s in self._subscriptions if s.id in target_ids]
        if not targets:
            return
        self._sub_update_remaining = len(targets)
        if auto:
            self._sub_auto_batch_remaining = len(targets)
            self._sub_auto_batch_ok = 0
            self._sub_auto_batch_fail = 0
        self._sub_update_btn.setEnabled(False)
        self._sub_update_btn.setText("更新中...")
        running = self._runner.is_running
        http_port = int(self._settings.http_port)
        do_backup = bool(self._settings.auto_backup_enabled)

        def worker() -> None:
            if do_backup:
                try:
                    self._backup_manager.create_backup(note="更新节点订阅前自动备份")
                except Exception:
                    pass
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
                except Exception as exc:  # 解析异常也不能让 worker 静默死亡卡死按钮
                    self._signals.subscription_updated.emit(sub.id, None, 0, str(exc))

        threading.Thread(target=worker, daemon=True, name="node-sub-update").start()

    def _on_subscription_updated_ui(self, sub_id: str, new_nodes: object, skipped: int, error: str) -> None:
        self._sub_update_remaining = max(0, self._sub_update_remaining - 1)
        if self._sub_update_remaining == 0:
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
        if not nodes_list and any(n.subscription_id == sub_id for n in self._nodes):
            # 拉到 0 节点多半是格式变化/被墙返回 HTML，绝不清空原有节点
            self._log_store.append(f"订阅「{name}」返回 0 个节点，已保留原有节点未清空。", source="CLIENT", level="WARN")
            if not in_auto_batch:
                QMessageBox.warning(self, "订阅更新失败", f"{name}：返回 0 个节点，已保留原有节点。")
            self._finish_sub_auto_item(ok=False)
            return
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
        if self._rule_sub_remaining > 0:
            return
        targets = [r for r in self._rule_subs if r.id in target_ids]
        if not targets:
            return
        self._rule_sub_remaining = len(targets)
        self._rule_sub_any_ok = False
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
                except Exception as exc:  # noqa: BLE001
                    self._signals.rule_sub_updated.emit(rsub.id, None, None, 0, str(exc))

        threading.Thread(target=worker, daemon=True, name="rule-sub-update").start()

    def _on_rule_sub_updated_ui(self, sub_id: str, domains: object, ips: object, skipped: int, error: str) -> None:
        self._rule_sub_remaining = max(0, self._rule_sub_remaining - 1)
        batch_done = self._rule_sub_remaining == 0
        if batch_done:
            self._rule_sub_update_btn.setEnabled(True)
            self._rule_sub_update_btn.setText("更新全部规则")
        sub = next((r for r in self._rule_subs if r.id == sub_id), None)
        name = sub.name if sub else sub_id
        if error:
            QMessageBox.warning(self, "规则更新失败", f"{name}：{error}")
            if batch_done and getattr(self, "_rule_sub_any_ok", False) and self._runner.is_running:
                self._connect_vpn()
            return
        self._rule_sub_any_ok = True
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
        if batch_done and self._runner.is_running:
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

    def _set_single_ping_busy(self, busy: bool) -> None:
        self._single_ping_busy = busy
        if hasattr(self, "_quick_ping_btn"):
            self._quick_ping_btn.setEnabled(not busy)
            self._quick_ping_btn.setText("测速中…" if busy else "测延迟")
        if hasattr(self, "_node_ping_btn"):
            self._node_ping_btn.setEnabled(not busy)
            self._node_ping_btn.setText("测速中…" if busy else "测速")

    def _run_single_latency_test(self, node: ProxyNode) -> None:
        if self._single_ping_busy:
            return
        self._set_single_ping_busy(True)
        if node.id == self._settings.selected_node_id:
            self._latency_metric.set_value("测速中…", node.name)
        use_http = (
            self._settings.latency_mode == LatencyMode.PROXY_HTTP.value
            and self._runner.is_running
            and node.id == self._settings.selected_node_id
        )
        http_port = int(self._settings.http_port)
        test_url = self._settings.latency_test_url

        def work():
            return (
                measure_proxy_http_latency(node.id, "127.0.0.1", http_port, test_url)
                if use_http
                else measure_tcp_latency(node)
            )

        def done(res, err):
            self._set_single_ping_busy(False)
            if err is not None:
                res = LatencyResult(node_id=node.id, ok=False, latency_ms=None, method="TCP", error=str(err))
            self._on_latency_result_ui(res)

        self._run_bg(work, done, name="latency-single")

    def _test_all_nodes_latency(self) -> None:
        if not self._nodes or self._batch_ping_busy:
            return
        self._batch_ping_busy = True
        snapshot = list(self._nodes)
        self._batch_ping_done = 0
        self._batch_ping_total = len(snapshot)
        self._test_all_btn.setEnabled(False)
        self._test_all_btn.setText(f"测速中 (0/{self._batch_ping_total})...")

        def worker() -> None:
            try:
                measure_nodes_tcp_batch(snapshot, on_each=lambda r: self._signals.latency_ready.emit(r))
            finally:
                self._signals.batch_latency_done.emit()

        threading.Thread(target=worker, daemon=True, name="latency-batch").start()

    def _update_row_latency_cell(self, node_id: str, lat: LatencyResult) -> bool:
        """O(1) 原地更新单行延迟标签，避免批量测速期间 N 次重建整张节点表阻塞界面。"""
        for row, node in enumerate(self._visible_nodes):
            if node.id != node_id:
                continue
            w = self._nodes_table.cellWidget(row, 3)
            if not isinstance(w, QLabel):
                return False
            pal = get_palette(self._settings.get_theme())
            if lat.ok and lat.latency_ms is not None:
                dot = pal["green"] if lat.latency_ms < 120 else pal["amber"] if lat.latency_ms < 280 else pal["red"]
                w.setText(f'<span style="color:{dot}">●</span> {lat.latency_ms} ms')
                w.setToolTip("")
            else:
                w.setText(f'<span style="color:{pal["red"]}">●</span> 失败')
                w.setToolTip(lat.error)
            if getattr(self, "_lang", "zh") == "en":
                _i18n_retranslate(w, "en")
            return True
        return False

    def _on_latency_result_ui(self, result: LatencyResult) -> None:
        self._latencies[result.node_id] = result
        if self._batch_ping_busy:
            self._batch_ping_done += 1
            self._test_all_btn.setText(f"测速中 ({self._batch_ping_done}/{self._batch_ping_total})...")
            self._update_row_latency_cell(result.node_id, result)
            if result.node_id == self._settings.selected_node_id:
                self._refresh_dashboard()
            return
        if not self._update_row_latency_cell(result.node_id, result):
            self._refresh_nodes_table()
        self._refresh_dashboard()

    def _on_batch_latency_done_ui(self) -> None:
        self._batch_ping_busy = False
        self._test_all_btn.setEnabled(True)
        self._test_all_btn.setText("批量测速")
        if self._settings.auto_sort_after_ping:
            self._sort_nodes_by_latency()
        else:
            self._refresh_nodes_table()
        self._refresh_dashboard()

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
        return not kw or kw in entry.format_line().lower() or kw in self._format_log_line(entry).lower()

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
        path, _ = QFileDialog.getSaveFileName(self, "导出日志", "jovqo.log", "日志文件 (*.log *.txt)")
        if path:
            Path(path).write_text(self._log_store.export_text(), encoding="utf-8")

    def _on_autostart_toggled(self, checked: bool) -> None:
        self._autostart_switch.setEnabled(False)

        def done(msg, err):
            self._autostart_switch.setEnabled(True)
            if err is not None:
                self._log_store.append(f"开机自启操作失败：{err}", source="CLIENT", level="ERROR")
            else:
                self._log_store.append(str(msg), source="CLIENT", level="INFO")

        self._run_bg(lambda c=checked: self._autostart.set_enabled(c), done, name="autostart-toggle")

    def _toggle_desktop_shortcut(self) -> None:
        existed = self._shortcuts.desktop_exists()
        self._desktop_sc_btn.setEnabled(False)
        self._desktop_sc_btn.setText("处理中…")

        def work():
            if existed:
                self._shortcuts.remove_desktop_shortcut()
                return None
            return self._shortcuts.create_desktop_shortcut()

        def done(path, err):
            self._desktop_sc_btn.setEnabled(True)
            self._refresh_shortcut_status()
            if err is not None:
                QMessageBox.warning(self, "操作失败", str(err))
            elif path is not None:
                QMessageBox.information(self, "创建成功", f"已创建桌面快捷方式：\n{path}")

        self._run_bg(work, done, name="desktop-shortcut")

    def _toggle_start_menu_shortcut(self) -> None:
        existed = self._shortcuts.start_menu_exists()
        self._startmenu_sc_btn.setEnabled(False)
        self._startmenu_sc_btn.setText("处理中…")

        def work():
            if existed:
                self._shortcuts.remove_start_menu_shortcut()
                return None
            return self._shortcuts.create_start_menu_shortcut()

        def done(path, err):
            self._startmenu_sc_btn.setEnabled(True)
            self._refresh_shortcut_status()
            if err is not None:
                QMessageBox.warning(self, "操作失败", str(err))
            elif path is not None:
                QMessageBox.information(self, "创建成功", f"已创建开始菜单快捷方式：\n{path}")

        self._run_bg(work, done, name="startmenu-shortcut")

    def _apply_global_hotkey(self, combo: str, silent: bool = False) -> None:
        ok, msg = self._hotkey.register(int(self.winId()), combo)
        self._log_store.append(msg, source="CLIENT", level="INFO" if ok else "WARN")
        if not ok and not silent:
            QMessageBox.warning(self, "全局快捷键提示", msg)

    def _on_exit_ip_preset_picked(self, index: int) -> None:
        url = self._exit_ip_preset_combo.itemData(index)
        if url:
            self._exit_ip_url_edit.setText(str(url))
            self._exit_ip_url_edit.setCursorPosition(0)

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

        self._settings.theme = str(self._theme_combo.currentData() or ThemeName.PORCELAIN.value)
        self._settings.tun_interface_name = self._tun_iface_edit.text().strip() or "JOVQO VPN Tun"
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
        self._get_assets(force=True)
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

    def _force_exit_for_ota(self) -> None:
        """OTA 替换脚本已启动后强制退出：清理限时执行，超时也必须退出，
        否则 updater 等不到进程结束、更新永远完不成（4.2.6 实机卡死）。
        清理（停核心/解除 KillSwitch/关系统代理）在子线程跑、最多等 8 秒；
        随后 quit Qt，并用定时器 os._exit 兜底，模态弹窗/残留线程都拦不住。"""
        self._force_quit = True
        try:
            if self._tray is not None:
                self._tray.hide()
        except Exception:
            pass
        t = threading.Thread(target=self._ota_shutdown_quiet, daemon=True,
                             name="ota-shutdown")
        t.start()
        t.join(timeout=8)
        app = QApplication.instance()
        if app is not None:
            app.quit()
        threading.Timer(2.0, lambda: os._exit(0)).start()

    def _ota_shutdown_quiet(self) -> None:
        try:
            self.shutdown()
        except Exception:
            pass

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
        self._pending_connect = self._pending_disconnect = False
        t_conn = self._conn_thread
        if t_conn is not None and t_conn.is_alive() and t_conn is not threading.current_thread():
            t_conn.join(timeout=8)  # 等进行中的连接/断开线程收尾，避免退出后又拉起核心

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
        self._tun_active = False
        try:
            self._runner.stop()
        except Exception:
            pass
        try:
            if self._tray is not None:
                self._tray.hide()
        except Exception:
            pass
