"""JOVQO VPN v4.0 数据模型定义（作者：JOVQO）。

支持多协议（VLESS+REALITY+Vision / VMess / Trojan / Shadowsocks / Hysteria2 / TUIC）、
负载均衡、故障转移、TUN 模式、DNS 防泄漏、Kill Switch、配置加密存储、局域网共享与自动备份。
所有示例默认值均为明显占位符，不包含任何真实节点或密钥。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any
import uuid


APP_NAME = "JOVQO VPN"
# 版本号唯一来源：关于页显示、OTA 检查、打包版本信息都以此为准；
# 发版先改这里再打 GitHub tag（vX.Y.Z 与之对应）。
APP_VERSION = "4.3.2"
APP_AUTHOR = "JOVQO"

PLACEHOLDER_UUID = "00000000-0000-0000-0000-000000000000"
PLACEHOLDER_SERVER = "node.example.com"
PLACEHOLDER_PUBLIC_KEY = "REPLACE_WITH_REALITY_PUBLIC_KEY"
PLACEHOLDER_SHORT_ID = "REPLACE_WITH_SHORT_ID"
PLACEHOLDER_SNI = "www.example-sni.com"
PLACEHOLDER_PASSWORD = "REPLACE_WITH_PASSWORD"
PLACEHOLDER_SUB_URL = "https://sub.example.com/jovqo-placeholder"
PLACEHOLDER_RULE_URL = "https://rules.example.com/cn-direct.list"

SUPPORTED_FINGERPRINTS = (
    "chrome",
    "firefox",
    "safari",
    "ios",
    "edge",
    "qq",
    "360",
    "random",
    "randomized",
)

SUPPORTED_FLOWS = (
    "xtls-rprx-vision",
    "xtls-rprx-vision-udp443",
    "",
)

SUPPORTED_SS_METHODS = (
    "2022-blake3-aes-128-gcm",
    "2022-blake3-aes-256-gcm",
    "2022-blake3-chacha20-poly1305",
    "aes-256-gcm",
    "aes-128-gcm",
    "chacha20-ietf-poly1305",
)

SUPPORTED_NETWORKS = ("tcp", "raw", "ws", "grpc", "h2")

PRESET_HOTKEYS = (
    "Ctrl+Alt+P",
    "Ctrl+Shift+P",
    "Ctrl+Alt+X",
    "Alt+Shift+P",
    "",
)

PRESET_EXIT_IP_URLS = (
    ("ip-api (出口 IP + 国家/城市/ISP)", "http://ip-api.com/json/?fields=status,country,city,isp,query"),
    ("ipify (仅返回出口 IP，HTTPS)", "https://api.ipify.org?format=json"),
    ("ipinfo (出口 IP + 地区 + ASN)", "https://ipinfo.io/json"),
)


class ProtocolType(str, Enum):
    """支持的开源标准代理协议（零自创协议）。"""

    VLESS = "vless"
    VMESS = "vmess"
    TROJAN = "trojan"
    SHADOWSOCKS = "shadowsocks"
    HYSTERIA2 = "hysteria2"
    TUIC = "tuic"

    @property
    def label(self) -> str:
        return {
            ProtocolType.VLESS: "VLESS (REALITY/TLS)",
            ProtocolType.VMESS: "VMess",
            ProtocolType.TROJAN: "Trojan",
            ProtocolType.SHADOWSOCKS: "Shadowsocks",
            ProtocolType.HYSTERIA2: "Hysteria2 (sing-box)",
            ProtocolType.TUIC: "TUIC v5 (sing-box)",
        }[self]

    @property
    def badge(self) -> str:
        return {
            ProtocolType.VLESS: "VLESS",
            ProtocolType.VMESS: "VMess",
            ProtocolType.TROJAN: "Trojan",
            ProtocolType.SHADOWSOCKS: "SS",
            ProtocolType.HYSTERIA2: "Hy2",
            ProtocolType.TUIC: "TUIC",
        }[self]


class PoolStrategy(str, Enum):
    """出站节点池调度策略。"""

    SINGLE = "single"
    LOAD_BALANCE = "load_balance"
    FAILOVER = "failover"

    @property
    def label(self) -> str:
        return {
            PoolStrategy.SINGLE: "单节点模式",
            PoolStrategy.LOAD_BALANCE: "负载均衡（多节点并发）",
            PoolStrategy.FAILOVER: "故障转移（主备高可用）",
        }[self]


class BalancerMode(str, Enum):
    """负载均衡算法（映射至 Xray 原生 Balancer 策略）。"""

    LEAST_PING = "leastPing"
    ROUND_ROBIN = "roundRobin"
    RANDOM = "random"

    @property
    def label(self) -> str:
        return {
            BalancerMode.LEAST_PING: "最低延迟优先 (leastPing)",
            BalancerMode.ROUND_ROBIN: "轮询分发 (roundRobin)",
            BalancerMode.RANDOM: "随机分发 (random)",
        }[self]


class ThemeName(str, Enum):
    PORCELAIN = "porcelain"  # 浅色高级（默认）
    MIDNIGHT = "midnight"    # 石板灰 · 紫点缀
    OBSIDIAN = "obsidian"    # 深色高级

    @property
    def label(self) -> str:
        return {
            ThemeName.PORCELAIN: "浅色高级（默认）",
            ThemeName.MIDNIGHT: "石板灰 · 紫点缀",
            ThemeName.OBSIDIAN: "深色高级",
        }[self]


class RoutingMode(str, Enum):
    BYPASS_CN = "bypass_cn"
    GLOBAL = "global"
    DIRECT = "direct"

    @property
    def label(self) -> str:
        return {
            RoutingMode.BYPASS_CN: "智能分流（国内直连）",
            RoutingMode.GLOBAL: "全局代理",
            RoutingMode.DIRECT: "全部直连",
        }[self]


class LatencyMode(str, Enum):
    TCP_PING = "tcp"
    PROXY_HTTP = "proxy_http"


class TunEngine(str, Enum):
    XRAY_TUN = "xray_tun"
    TUN2SOCKS = "tun2socks"

    @property
    def label(self) -> str:
        return {
            TunEngine.XRAY_TUN: "核心原生 TUN（Xray v25+ / sing-box + wintun.dll）",
            TunEngine.TUN2SOCKS: "tun2socks 引擎（bin/tun2socks.exe + wintun.dll）",
        }[self]


class BreakerAction(str, Enum):
    WARN_ONLY = "warn_only"
    DISCONNECT = "disconnect"

    @property
    def label(self) -> str:
        return {
            BreakerAction.WARN_ONLY: "仅弹窗与托盘警告提醒",
            BreakerAction.DISCONNECT: "自动断开连接并关闭系统代理",
        }[self]


@dataclass
class ProxyNode:
    """统一多协议节点模型（兼容 VLESS+REALITY+Vision / VMess / Trojan / SS / Hy2 / TUIC）。"""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = "示例节点（请替换为真实配置）"
    protocol: str = ProtocolType.VLESS.value
    address: str = PLACEHOLDER_SERVER
    port: int = 443

    # 认证字段
    uuid: str = PLACEHOLDER_UUID
    password: str = ""
    method: str = "2022-blake3-aes-128-gcm"  # Shadowsocks 加密方式
    alter_id: int = 0                        # VMess alterId
    vmess_security: str = "auto"             # VMess security

    # 传输与安全层
    flow: str = "xtls-rprx-vision"
    encryption: str = "none"
    network: str = "tcp"
    security: str = "reality"                # reality | tls | none
    server_name: str = PLACEHOLDER_SNI
    fingerprint: str = "chrome"
    public_key: str = PLACEHOLDER_PUBLIC_KEY
    short_id: str = PLACEHOLDER_SHORT_ID
    spider_x: str = "/"
    alpn: str = ""                           # 例如 h2,http/1.1 或 h3
    ws_path: str = "/"
    ws_host: str = ""
    grpc_service_name: str = ""
    allow_insecure: bool = False

    # Hysteria2 / TUIC 专属字段
    obfs: str = ""                           # Hysteria2 salamander 等
    obfs_password: str = ""
    congestion_control: str = "bbr"          # TUIC: bbr / cubic / new_reno
    udp_relay_mode: str = "native"           # TUIC: native / quic
    up_mbps: int = 100
    down_mbps: int = 100

    subscription_id: str = ""

    def get_protocol(self) -> ProtocolType:
        try:
            return ProtocolType(self.protocol.lower())
        except ValueError:
            return ProtocolType.VLESS

    def required_core(self) -> str:
        """VLESS/VMess/Trojan/SS 默认走 Xray-core；Hysteria2/TUIC 走 sing-box。"""
        if self.get_protocol() in {ProtocolType.HYSTERIA2, ProtocolType.TUIC}:
            return "sing-box"
        return "xray"

    def is_placeholder(self) -> bool:
        addr = self.address.strip().lower()
        if addr in {"", PLACEHOLDER_SERVER, "example.com", "your-server.example.com"}:
            return True
        proto = self.get_protocol()
        if proto in {ProtocolType.VLESS, ProtocolType.VMESS, ProtocolType.TUIC}:
            if self.uuid.strip().lower() in {"", PLACEHOLDER_UUID}:
                return True
        if proto == ProtocolType.VLESS and self.security == "reality":
            if self.public_key.strip() in {"", PLACEHOLDER_PUBLIC_KEY}:
                return True
        if proto in {ProtocolType.TROJAN, ProtocolType.SHADOWSOCKS, ProtocolType.HYSTERIA2}:
            if self.password.strip() in {"", PLACEHOLDER_PASSWORD}:
                return True
        return False

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.name.strip():
            errors.append("节点名称不能为空")
        if not self.address.strip():
            errors.append("服务器地址不能为空")
        if not (1 <= int(self.port) <= 65535):
            errors.append("端口必须在 1 ~ 65535 之间")

        proto = self.get_protocol()
        if proto in {ProtocolType.VLESS, ProtocolType.VMESS, ProtocolType.TUIC}:
            try:
                uuid.UUID(self.uuid.strip())
            except ValueError:
                errors.append(f"{proto.badge} 协议需要标准 36 位 UUID")

        if proto == ProtocolType.VLESS:
            enc = (self.encryption or "none").strip()
            if enc != "none" and not enc.startswith("mlkem768x25519plus."):
                errors.append("VLESS encryption 仅支持 none 或 mlkem768x25519plus.*（VLESS Encryption）")
            if self.flow and self.network not in {"tcp", "raw"}:
                errors.append("xtls-rprx-vision 仅支持 tcp/raw 传输层，ws/grpc 请清空 flow")
            if self.security == "reality":
                if self.network not in {"tcp", "raw", "grpc", "h2"}:
                    errors.append("VLESS+REALITY 传输层需为 tcp/raw/grpc/h2")
                if not self.server_name.strip():
                    errors.append("REALITY SNI (serverName) 不能为空")
                if not self.public_key.strip():
                    errors.append("REALITY PublicKey (pbk) 不能为空")
                if self.short_id and self.short_id.strip() != PLACEHOLDER_SHORT_ID:
                    sid = self.short_id.strip()
                    if len(sid) > 16 or any(c not in "0123456789abcdefABCDEF" for c in sid):
                        errors.append("shortId 需为最多 16 位十六进制字符（或留空）")
            if self.flow and self.flow not in SUPPORTED_FLOWS:
                errors.append(f"不支持的 flow 值：{self.flow}")
        elif proto == ProtocolType.TROJAN:
            if not self.password.strip():
                errors.append("Trojan 密码不能为空")
        elif proto == ProtocolType.SHADOWSOCKS:
            if not self.password.strip():
                errors.append("Shadowsocks 密码不能为空")
            if not self.method.strip():
                errors.append("Shadowsocks 加密方式不能为空")
        elif proto == ProtocolType.HYSTERIA2:
            if not self.password.strip():
                errors.append("Hysteria2 认证密码不能为空")
        elif proto == ProtocolType.TUIC:
            if not self.password.strip():
                errors.append("TUIC v5 密码不能为空")

        return errors

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProxyNode":
        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            name=str(data.get("name") or "未命名节点"),
            protocol=str(data.get("protocol") or ProtocolType.VLESS.value).lower(),
            address=str(data.get("address") or ""),
            port=int(data.get("port") or 443),
            uuid=str(data.get("uuid") or ""),
            password=str(data.get("password") or ""),
            method=str(data.get("method") or "2022-blake3-aes-128-gcm"),
            alter_id=int(data.get("alter_id") or 0),
            vmess_security=str(data.get("vmess_security") or "auto"),
            flow=str(data.get("flow", "xtls-rprx-vision")),
            encryption=str(data.get("encryption") or "none"),
            network=str(data.get("network") or "tcp"),
            security=str(data.get("security") or "reality"),
            server_name=str(data.get("server_name") or ""),
            fingerprint=str(data.get("fingerprint") or "chrome"),
            public_key=str(data.get("public_key") or ""),
            short_id=str(data.get("short_id") or ""),
            spider_x=str(data.get("spider_x") or "/"),
            alpn=str(data.get("alpn") or ""),
            ws_path=str(data.get("ws_path") or "/"),
            ws_host=str(data.get("ws_host") or ""),
            grpc_service_name=str(data.get("grpc_service_name") or ""),
            allow_insecure=bool(data.get("allow_insecure", False)),
            obfs=str(data.get("obfs") or ""),
            obfs_password=str(data.get("obfs_password") or ""),
            congestion_control=str(data.get("congestion_control") or "bbr"),
            udp_relay_mode=str(data.get("udp_relay_mode") or "native"),
            up_mbps=int(data.get("up_mbps") or 100),
            down_mbps=int(data.get("down_mbps") or 100),
            subscription_id=str(data.get("subscription_id") or ""),
        )


# 兼容旧代码与测试中的类型名称
VlessRealityNode = ProxyNode


@dataclass
class SubscriptionItem:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = "示例节点订阅（请替换）"
    url: str = PLACEHOLDER_SUB_URL
    use_proxy: bool = False
    last_updated: str = ""
    node_count: int = 0

    def is_placeholder(self) -> bool:
        u = self.url.strip().lower()
        return u in {"", PLACEHOLDER_SUB_URL} or "example.com" in u

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SubscriptionItem":
        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            name=str(data.get("name") or "未命名订阅"),
            url=str(data.get("url") or ""),
            use_proxy=bool(data.get("use_proxy", False)),
            last_updated=str(data.get("last_updated") or ""),
            node_count=int(data.get("node_count") or 0),
        )


@dataclass
class RuleSubscriptionItem:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = "示例直连规则集（请替换）"
    url: str = PLACEHOLDER_RULE_URL
    target_outbound: str = "direct"
    enabled: bool = True
    use_proxy: bool = False
    last_updated: str = ""
    domain_count: int = 0
    ip_count: int = 0

    def is_placeholder(self) -> bool:
        u = self.url.strip().lower()
        return u in {"", PLACEHOLDER_RULE_URL} or "example.com" in u

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RuleSubscriptionItem":
        outbound = str(data.get("target_outbound") or "direct").lower()
        if outbound not in {"direct", "proxy", "block"}:
            outbound = "direct"
        return cls(
            id=str(data.get("id") or uuid.uuid4()),
            name=str(data.get("name") or "未命名规则集"),
            url=str(data.get("url") or ""),
            target_outbound=outbound,
            enabled=bool(data.get("enabled", True)),
            use_proxy=bool(data.get("use_proxy", False)),
            last_updated=str(data.get("last_updated") or ""),
            domain_count=int(data.get("domain_count") or 0),
            ip_count=int(data.get("ip_count") or 0),
        )


@dataclass
class CachedRuleSet:
    subscription_id: str
    target_outbound: str
    domains: list[str] = field(default_factory=list)
    ips: list[str] = field(default_factory=list)


@dataclass
class AppSettings:
    """JOVQO VPN v4.0 完整本地配置（纯本地存储，支持 DPAPI / AES-256-GCM 加密）。"""

    selected_node_id: str = ""
    routing_mode: str = RoutingMode.BYPASS_CN.value
    theme: str = ThemeName.PORCELAIN.value
    font_scale: float = 1.0  # 大字模式 1.0 / 1.15 / 1.3
    language: str = "zh"  # 界面语言 zh | en（默认中文）
    http_port: int = 10809
    socks_port: int = 10808
    api_port: int = 10810
    xray_binary_path: str = ""
    singbox_binary_path: str = ""
    xray_log_level: str = "warning"
    auto_enable_system_proxy: bool = True
    minimize_to_tray: bool = True
    block_ads: bool = False

    # 局域网共享与访问认证（默认严格仅限 127.0.0.1）
    lan_share_enabled: bool = False
    lan_auth_user: str = ""
    lan_auth_pass: str = ""

    # DNS 防泄漏与 IPv6 泄漏抑制
    dns_anti_leak: bool = True
    remote_dns_url: str = "https+local://1.1.1.1/dns-query"
    direct_dns_server: str = "223.5.5.5"
    block_ipv6_leak: bool = False

    # Kill Switch 与配置加密存储、自动备份
    kill_switch_enabled: bool = False
    encrypt_config_enabled: bool = False
    encrypt_mode: str = "dpapi"  # dpapi | password
    auto_backup_enabled: bool = True
    max_backups: int = 10

    # 负载均衡与故障转移出站池
    pool_strategy: str = PoolStrategy.SINGLE.value
    balancer_mode: str = BalancerMode.LEAST_PING.value
    pool_node_ids: list[str] = field(default_factory=list)
    observatory_probe_url: str = "https://www.gstatic.com/generate_204"

    # TUN 模式
    tun_enabled: bool = False
    tun_engine: str = TunEngine.XRAY_TUN.value
    tun_interface_name: str = "JOVQO VPN Tun"
    tun_mtu: int = 1500

    # 测速与节点自动切换
    latency_mode: str = LatencyMode.TCP_PING.value
    latency_test_url: str = "http://www.gstatic.com/generate_204"
    auto_sort_after_ping: bool = True
    auto_switch_enabled: bool = False
    auto_switch_threshold_ms: int = 350
    auto_switch_interval_sec: int = 60
    auto_switch_consecutive: int = 2
    auto_switch_min_gain_ms: int = 50

    # 断线自动重连
    auto_reconnect_enabled: bool = True
    auto_reconnect_max_retries: int = 5

    # 内核内存看门狗（超阈值自动重启内核恢复连接）
    memory_watchdog_enabled: bool = True
    memory_watchdog_threshold_mb: int = 300

    # 订阅自动更新（后台定时拉取全部节点订阅）
    subscription_auto_update_enabled: bool = True
    subscription_auto_update_interval_hours: int = 12  # 6 | 12 | 24
    subscription_last_auto_update_at: str = ""  # ISO 时间，上次自动更新尝试时刻

    # 流量熔断提醒
    traffic_quota_gb: float = 0.0
    traffic_warn_percent: int = 80
    traffic_breaker_action: str = BreakerAction.WARN_ONLY.value

    # 全局快捷键与出口 IP 接口
    global_hotkey: str = "Ctrl+Alt+P"
    exit_ip_url: str = "http://ip-api.com/json/?fields=status,country,city,isp,query"

    custom_direct_domains: list[str] = field(default_factory=list)
    custom_proxy_domains: list[str] = field(default_factory=list)

    def get_routing_mode(self) -> RoutingMode:
        try:
            return RoutingMode(self.routing_mode)
        except ValueError:
            return RoutingMode.BYPASS_CN

    def get_theme(self) -> ThemeName:
        try:
            return ThemeName(self.theme)
        except ValueError:
            return ThemeName.PORCELAIN

    def get_tun_engine(self) -> TunEngine:
        try:
            return TunEngine(self.tun_engine)
        except ValueError:
            return TunEngine.XRAY_TUN

    def get_breaker_action(self) -> BreakerAction:
        try:
            return BreakerAction(self.traffic_breaker_action)
        except ValueError:
            return BreakerAction.WARN_ONLY

    def get_pool_strategy(self) -> PoolStrategy:
        try:
            return PoolStrategy(self.pool_strategy)
        except ValueError:
            return PoolStrategy.SINGLE

    def get_balancer_mode(self) -> BalancerMode:
        try:
            return BalancerMode(self.balancer_mode)
        except ValueError:
            return BalancerMode.LEAST_PING

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppSettings":
        return cls(
            selected_node_id=str(data.get("selected_node_id") or ""),
            routing_mode=str(data.get("routing_mode") or RoutingMode.BYPASS_CN.value),
            theme=str(data.get("theme") or ThemeName.PORCELAIN.value),
            font_scale=min(1.3, max(1.0, float(data.get("font_scale") or 1.0))),
            language="en" if data.get("language") == "en" else "zh",
            http_port=int(data.get("http_port") or 10809),
            socks_port=int(data.get("socks_port") or 10808),
            api_port=int(data.get("api_port") or 10810),
            xray_binary_path=str(data.get("xray_binary_path") or ""),
            singbox_binary_path=str(data.get("singbox_binary_path") or ""),
            xray_log_level=str(data.get("xray_log_level") or "warning"),
            auto_enable_system_proxy=bool(data.get("auto_enable_system_proxy", True)),
            minimize_to_tray=bool(data.get("minimize_to_tray", True)),
            block_ads=bool(data.get("block_ads", False)),
            lan_share_enabled=bool(data.get("lan_share_enabled", False)),
            lan_auth_user=str(data.get("lan_auth_user") or ""),
            lan_auth_pass=str(data.get("lan_auth_pass") or ""),
            dns_anti_leak=bool(data.get("dns_anti_leak", True)),
            remote_dns_url=str(data.get("remote_dns_url") or "https+local://1.1.1.1/dns-query"),
            direct_dns_server=str(data.get("direct_dns_server") or "223.5.5.5"),
            block_ipv6_leak=bool(data.get("block_ipv6_leak", False)),
            kill_switch_enabled=bool(data.get("kill_switch_enabled", False)),
            encrypt_config_enabled=bool(data.get("encrypt_config_enabled", False)),
            encrypt_mode=str(data.get("encrypt_mode") or "dpapi"),
            auto_backup_enabled=bool(data.get("auto_backup_enabled", True)),
            max_backups=max(1, min(50, int(data.get("max_backups") or 10))),
            pool_strategy=str(data.get("pool_strategy") or PoolStrategy.SINGLE.value),
            balancer_mode=str(data.get("balancer_mode") or BalancerMode.LEAST_PING.value),
            pool_node_ids=[str(x) for x in data.get("pool_node_ids", []) if str(x).strip()],
            observatory_probe_url=str(data.get("observatory_probe_url") or "https://www.gstatic.com/generate_204"),
            tun_enabled=bool(data.get("tun_enabled", False)),
            tun_engine=str(data.get("tun_engine") or TunEngine.XRAY_TUN.value),
            tun_interface_name=("JOVQO VPN Tun" if str(data.get("tun_interface_name") or "") in ("", "AviqoTun") else str(data.get("tun_interface_name"))),
            tun_mtu=int(data.get("tun_mtu") or 1500),
            latency_mode=str(data.get("latency_mode") or LatencyMode.TCP_PING.value),
            latency_test_url=str(data.get("latency_test_url") or "http://www.gstatic.com/generate_204"),
            auto_sort_after_ping=bool(data.get("auto_sort_after_ping", True)),
            auto_switch_enabled=bool(data.get("auto_switch_enabled", False)),
            auto_switch_threshold_ms=max(50, int(data.get("auto_switch_threshold_ms") or 350)),
            auto_switch_interval_sec=max(15, int(data.get("auto_switch_interval_sec") or 60)),
            auto_switch_consecutive=max(1, int(data.get("auto_switch_consecutive") or 2)),
            auto_switch_min_gain_ms=max(10, int(data.get("auto_switch_min_gain_ms") or 50)),
            auto_reconnect_enabled=bool(data.get("auto_reconnect_enabled", True)),
            auto_reconnect_max_retries=max(1, int(data.get("auto_reconnect_max_retries") or 5)),
            memory_watchdog_enabled=bool(data.get("memory_watchdog_enabled", True)),
            memory_watchdog_threshold_mb=max(100, int(data.get("memory_watchdog_threshold_mb") or 300)),
            subscription_auto_update_enabled=bool(data.get("subscription_auto_update_enabled", True)),
            subscription_auto_update_interval_hours=(
                int(data.get("subscription_auto_update_interval_hours") or 12)
                if int(data.get("subscription_auto_update_interval_hours") or 12) in (6, 12, 24)
                else 12
            ),
            subscription_last_auto_update_at=str(data.get("subscription_last_auto_update_at") or ""),
            traffic_quota_gb=max(0.0, float(data.get("traffic_quota_gb") or 0.0)),
            traffic_warn_percent=min(99, max(50, int(data.get("traffic_warn_percent") or 80))),
            traffic_breaker_action=str(data.get("traffic_breaker_action") or BreakerAction.WARN_ONLY.value),
            global_hotkey=str(data.get("global_hotkey", "Ctrl+Alt+P")),
            exit_ip_url=str(data.get("exit_ip_url") or "http://ip-api.com/json/?fields=status,country,city,isp,query"),
            custom_direct_domains=[str(x).strip() for x in data.get("custom_direct_domains", []) if str(x).strip()],
            custom_proxy_domains=[str(x).strip() for x in data.get("custom_proxy_domains", []) if str(x).strip()],
        )


@dataclass
class LatencyResult:
    node_id: str
    ok: bool
    latency_ms: int | None
    method: str
    error: str = ""


@dataclass
class TrafficSnapshot:
    session_up: int = 0
    session_down: int = 0
    total_up: int = 0
    total_down: int = 0
    up_speed_bps: float = 0.0
    down_speed_bps: float = 0.0

    @property
    def session_total(self) -> int:
        return self.session_up + self.session_down

    @property
    def grand_total(self) -> int:
        return self.total_up + self.total_down


@dataclass
class ExitIpInfo:
    ok: bool
    ip: str = ""
    location: str = ""
    isp: str = ""
    latency_ms: int | None = None
    via_proxy: bool = True
    error: str = ""


def format_bytes(num_bytes: float) -> str:
    val = max(0.0, float(num_bytes))
    units = ("B", "KB", "MB", "GB", "TB")
    idx = 0
    while val >= 1024.0 and idx < len(units) - 1:
        val /= 1024.0
        idx += 1
    if idx == 0:
        return f"{int(val)} B"
    return f"{val:.2f} {units[idx]}"


def format_speed(bytes_per_sec: float) -> str:
    return f"{format_bytes(bytes_per_sec)}/s"
