"""JOVQO VPN v4.0 Xray-core JSON 配置生成器。

支持：
- 多协议出站：VLESS (REALITY+Vision / TLS)、VMess、Trojan、Shadowsocks
- 负载均衡（Xray 原生 balancers: roundRobin / random / leastPing + observatory）
- 故障转移（主备节点池 + observatory 健康探测 + leastPing/fallbackTag）
- DNS 防泄漏（远端加密 DoH + 国内直连 DNS 拆分 + 可选 UseIPv4 防 IPv6 泄漏）
- 局域网共享（仅在用户开启时绑定 0.0.0.0，支持 HTTP/SOCKS5 账户密码认证）
- 原生 TUN 入站 + 规则订阅注入 + 本机 Stats API
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.models import (
    AppSettings,
    BalancerMode,
    CachedRuleSet,
    PoolStrategy,
    ProtocolType,
    ProxyNode,
    RoutingMode,
    TunEngine,
)


PRIVATE_CIDRS = [
    "127.0.0.0/8",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "::1/128",
    "fc00::/7",
    "fe80::/10",
]


@dataclass
class AssetStatus:
    xray_path: Path
    xray_exists: bool
    singbox_path: Path
    singbox_exists: bool
    asset_dir: Path
    geoip_exists: bool
    geosite_exists: bool
    wintun_exists: bool
    tun2socks_path: Path
    tun2socks_exists: bool

    @property
    def geo_ready(self) -> bool:
        return self.geoip_exists and self.geosite_exists


def inspect_assets(
    base_dir: Path,
    custom_xray_path: str = "",
    custom_singbox_path: str = "",
) -> AssetStatus:
    if custom_xray_path.strip():
        xray_path = Path(custom_xray_path.strip()).expanduser()
        asset_dir = xray_path.parent
    else:
        asset_dir = base_dir / "bin"
        if (asset_dir / "jovqo-vpn-core.exe").is_file():
            exe_name = "jovqo-vpn-core.exe"
        elif (asset_dir / "jovqo-vpn-core").is_file():
            exe_name = "jovqo-vpn-core"
        elif (asset_dir / "xray.exe").is_file():
            exe_name = "xray.exe"
        else:
            exe_name = "xray"
        xray_path = asset_dir / exe_name

    if custom_singbox_path.strip():
        sb_path = Path(custom_singbox_path.strip()).expanduser()
    else:
        sb_name = "sing-box.exe" if (asset_dir / "sing-box.exe").exists() or not (asset_dir / "sing-box").exists() else "sing-box"
        sb_path = asset_dir / sb_name

    t2s_name = "tun2socks.exe" if (asset_dir / "tun2socks.exe").exists() or not (asset_dir / "tun2socks").exists() else "tun2socks"
    t2s_path = asset_dir / t2s_name

    return AssetStatus(
        xray_path=xray_path,
        xray_exists=xray_path.is_file(),
        singbox_path=sb_path,
        singbox_exists=sb_path.is_file(),
        asset_dir=asset_dir,
        geoip_exists=(asset_dir / "geoip.dat").is_file(),
        geosite_exists=(asset_dir / "geosite.dat").is_file(),
        wintun_exists=(asset_dir / "wintun.dll").is_file(),
        tun2socks_path=t2s_path,
        tun2socks_exists=t2s_path.is_file(),
    )


def _normalize_domain_rule(raw: str) -> str:
    item = raw.strip()
    prefixes = ("domain:", "full:", "regexp:", "keyword:", "geosite:")
    return item if item.startswith(prefixes) else f"domain:{item}"


def _build_stream_settings(node: ProxyNode) -> dict[str, Any]:
    net = node.network or "tcp"
    stream: dict[str, Any] = {
        "network": net,
        "security": node.security or "none",
    }

    if node.security == "reality":
        stream["realitySettings"] = {
            "show": False,
            "fingerprint": node.fingerprint or "chrome",
            "serverName": node.server_name.strip(),
            "publicKey": node.public_key.strip(),
            "shortId": node.short_id.strip(),
            "spiderX": node.spider_x.strip() or "/",
        }
    elif node.security == "tls":
        tls_cfg: dict[str, Any] = {
            "serverName": node.server_name.strip() or node.address.strip(),
            "fingerprint": node.fingerprint or "chrome",
            "allowInsecure": bool(node.allow_insecure),
        }
        if node.alpn.strip():
            tls_cfg["alpn"] = [x.strip() for x in node.alpn.split(",") if x.strip()]
        stream["tlsSettings"] = tls_cfg

    if net == "ws":
        ws_cfg: dict[str, Any] = {"path": node.ws_path or "/"}
        if node.ws_host.strip():
            ws_cfg["headers"] = {"Host": node.ws_host.strip()}
        stream["wsSettings"] = ws_cfg
    elif net == "grpc":
        stream["grpcSettings"] = {"serviceName": node.grpc_service_name.strip()}

    return stream


def build_xray_outbound(node: ProxyNode, tag: str = "proxy") -> dict[str, Any]:
    """为 VLESS / VMess / Trojan / Shadowsocks 生成标准 Xray outbound 配置。"""
    proto = node.get_protocol()

    if proto == ProtocolType.VLESS:
        user: dict[str, Any] = {"id": node.uuid.strip(), "encryption": (node.encryption or "none").strip() or "none"}
        if node.flow.strip() and (node.network or "tcp") in {"tcp", "raw"}:
            user["flow"] = node.flow.strip()
        return {
            "tag": tag,
            "protocol": "vless",
            "settings": {"address": node.address.strip(), "port": int(node.port), **user},
            "streamSettings": _build_stream_settings(node),
        }

    if proto == ProtocolType.VMESS:
        return {
            "tag": tag,
            "protocol": "vmess",
            "settings": {
                "address": node.address.strip(),
                "port": int(node.port),
                "id": node.uuid.strip(),
                "alterId": int(node.alter_id or 0),
                "security": node.vmess_security or "auto",
            },
            "streamSettings": _build_stream_settings(node),
        }

    if proto == ProtocolType.TROJAN:
        return {
            "tag": tag,
            "protocol": "trojan",
            "settings": {
                "address": node.address.strip(),
                "port": int(node.port),
                "password": node.password.strip(),
            },
            "streamSettings": _build_stream_settings(node),
        }

    if proto == ProtocolType.SHADOWSOCKS:
        return {
            "tag": tag,
            "protocol": "shadowsocks",
            "settings": {
                "address": node.address.strip(),
                "port": int(node.port),
                "method": node.method.strip() or "2022-blake3-aes-128-gcm",
                "password": node.password.strip(),
            },
        }

    raise ValueError(f"Xray-core 不直接支持 {proto.badge}，请使用 sing-box 引擎")


def generate_xray_config(
    node: ProxyNode,
    settings: AppSettings,
    has_geoip: bool = True,
    has_geosite: bool = True,
    geosite_categories: tuple[str, ...] | None = None,
    rule_sets: list[CachedRuleSet] | None = None,
    enable_native_tun: bool = False,
    pool_nodes: list[ProxyNode] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """生成完整 Xray v4 JSON 配置并返回 (config_dict, warnings)。"""
    warnings: list[str] = []
    mode = settings.get_routing_mode()
    pool_strategy = settings.get_pool_strategy()

    # 仅保留 Xray 支持且非占位符的池节点
    xray_pool: list[ProxyNode] = []
    if pool_strategy in {PoolStrategy.LOAD_BALANCE, PoolStrategy.FAILOVER} and pool_nodes:
        seen_ids: set[str] = set()
        for candidate in [node] + list(pool_nodes):
            if candidate.id in seen_ids or candidate.required_core() != "xray" or candidate.is_placeholder():
                continue
            seen_ids.add(candidate.id)
            xray_pool.append(candidate)

    use_balancer = len(xray_pool) >= 2 and mode != RoutingMode.DIRECT
    proxy_outbounds: list[dict[str, Any]] = []
    pool_tags: list[str] = []

    if use_balancer:
        for idx, pn in enumerate(xray_pool):
            tag = f"proxy-{idx}"
            proxy_outbounds.append(build_xray_outbound(pn, tag=tag))
            pool_tags.append(tag)
        proxy_target_field: dict[str, Any] = {"balancerTag": "proxy-pool"}
    else:
        proxy_outbounds.append(build_xray_outbound(node, tag="proxy"))
        proxy_target_field = {"outboundTag": "proxy"}

    direct_outbound: dict[str, Any] = {
        "tag": "direct",
        "protocol": "freedom",
        "settings": {
            "domainStrategy": "UseIPv4" if settings.block_ipv6_leak else "UseIP",
        },
    }

    block_outbound: dict[str, Any] = {
        "tag": "block",
        "protocol": "blackhole",
        "settings": {"response": {"type": "http"}},
    }

    # DNS 出站：UDP 53 交给内核内置 DNS 模块解析，避免每个查询建代理 UDP 会话堆积
    dns_outbound: dict[str, Any] = {"tag": "dns-out", "protocol": "dns"}
    if mode == RoutingMode.DIRECT:
        outbounds = [direct_outbound] + proxy_outbounds + [block_outbound, dns_outbound]
    else:
        outbounds = proxy_outbounds + [direct_outbound, block_outbound, dns_outbound]

    rules: list[dict[str, Any]] = [
        {"type": "field", "inboundTag": ["api-in"], "outboundTag": "api"}
    ]

    # 0. UDP 53 走内置 DNS 出站（防泄漏 DNS 已配置时），不建代理会话防 UDP 堆积
    if settings.dns_anti_leak:
        rules.append({"type": "field", "port": "53", "network": "udp", "outboundTag": "dns-out"})

    # 1. 可选去广告（精简 Geo 小包不含广告分类时跳过并引导下载全球规则包）
    if settings.block_ads:
        if has_geosite and (geosite_categories is None or "CATEGORY-ADS-ALL" in geosite_categories):
            rules.append({"type": "field", "domain": ["geosite:category-ads-all"], "outboundTag": "block"})
        elif has_geosite:
            warnings.append("当前为精简 Geo 小包，不含广告分类，已跳过广告拦截；可在「偏好设置 · 可选组件」下载全球规则包。")
        else:
            warnings.append("未找到 geosite.dat，已跳过广告拦截规则。")

    # 2. 局域网 / 私网始终直连
    private_domains = ["domain:localhost"]
    if has_geosite:
        private_domains.append("geosite:private")
    rules.append({"type": "field", "domain": private_domains, "outboundTag": "direct"})
    rules.append({
        "type": "field",
        "ip": ["geoip:private"] if has_geoip else list(PRIVATE_CIDRS),
        "outboundTag": "direct",
    })

    # 3. TUN 模式下为所有节点服务器注入防自回环直连规则
    if enable_native_tun or (settings.tun_enabled and settings.get_tun_engine() == TunEngine.TUN2SOCKS):
        for target_node in (xray_pool if use_balancer else [node]):
            addr = target_node.address.strip()
            if not addr:
                continue
            is_ip = ":" in addr or all(p.isdigit() for p in addr.split(".") if p)
            if is_ip:
                rules.append({"type": "field", "ip": [addr], "outboundTag": "direct"})
            else:
                rules.append({"type": "field", "domain": [f"full:{addr}"], "outboundTag": "direct"})

    # 4. 规则订阅注入
    if rule_sets:
        for rset in rule_sets:
            tag = rset.target_outbound if rset.target_outbound in {"direct", "proxy", "block"} else "direct"
            if mode == RoutingMode.DIRECT and tag == "proxy":
                continue
            target_kw = proxy_target_field if tag == "proxy" else {"outboundTag": tag}
            if rset.domains:
                domains = list(rset.domains)
                if geosite_categories is not None:
                    kept = []
                    for d in domains:
                        if d.startswith("geosite:") and d.split(":", 1)[1].upper() not in geosite_categories:
                            warnings.append(f"精简 Geo 小包不含 {d}，已跳过该规则；可在「偏好设置 · 可选组件」下载全球规则包。")
                        else:
                            kept.append(d)
                    domains = kept
                if domains:
                    rules.append({"type": "field", "domain": domains, **target_kw})
            if rset.ips:
                rules.append({"type": "field", "ip": list(rset.ips), **target_kw})

    # 5. 自定义强制代理域名
    custom_proxy = [
        _normalize_domain_rule(d)
        for d in settings.custom_proxy_domains
        if d.strip() and (has_geosite or not d.strip().startswith("geosite:"))
    ]
    if custom_proxy and mode != RoutingMode.DIRECT:
        rules.append({"type": "field", "domain": custom_proxy, **proxy_target_field})

    # 6. 自定义直连域名
    custom_direct = [
        _normalize_domain_rule(d)
        for d in settings.custom_direct_domains
        if d.strip() and (has_geosite or not d.strip().startswith("geosite:"))
    ]
    if custom_direct:
        rules.append({"type": "field", "domain": custom_direct, "outboundTag": "direct"})

    # 7. 国内流量直连分流
    if mode == RoutingMode.BYPASS_CN:
        if has_geosite:
            rules.append({"type": "field", "domain": ["geosite:cn"], "outboundTag": "direct"})
        else:
            warnings.append("未检测到 bin/geosite.dat，国内域名分流已降级为 .cn 规则。")
            rules.append({"type": "field", "domain": ["domain:cn"], "outboundTag": "direct"})
        if has_geoip:
            rules.append({"type": "field", "ip": ["geoip:cn"], "outboundTag": "direct"})
        else:
            warnings.append("未检测到 bin/geoip.dat，暂无法按国内 IP 段分流。")

    # 8. 负载均衡 / 故障转移最终默认分派规则
    if use_balancer:
        rules.append({
            "type": "field",
            "network": "tcp,udp",
            "balancerTag": "proxy-pool",
        })

    # 本地入站监听地址：默认严格 127.0.0.1；仅用户主动开启局域网共享时绑定 0.0.0.0
    listen_addr = "0.0.0.0" if settings.lan_share_enabled else "127.0.0.1"
    has_lan_auth = bool(settings.lan_share_enabled and settings.lan_auth_user.strip() and settings.lan_auth_pass.strip())

    socks_settings: dict[str, Any] = {"auth": "password" if has_lan_auth else "noauth", "udp": True}
    http_settings: dict[str, Any] = {"allowTransparent": False}
    if has_lan_auth:
        acct = [{"user": settings.lan_auth_user.strip(), "pass": settings.lan_auth_pass.strip()}]
        socks_settings["accounts"] = acct
        http_settings["accounts"] = acct

    inbounds: list[dict[str, Any]] = [
        {
            "tag": "socks-in",
            "listen": listen_addr,
            "port": int(settings.socks_port),
            "protocol": "socks",
            "settings": socks_settings,
            "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"], "routeOnly": True},
        },
        {
            "tag": "http-in",
            "listen": listen_addr,
            "port": int(settings.http_port),
            "protocol": "http",
            "settings": http_settings,
            "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"], "routeOnly": True},
        },
        # Stats API 无论是否开启局域网共享，永远严格绑定 127.0.0.1！
        {
            "tag": "api-in",
            "listen": "127.0.0.1",
            "port": int(settings.api_port),
            "protocol": "dokodemo-door",
            "settings": {"address": "127.0.0.1"},
        },
    ]

    if enable_native_tun:
        inbounds.append({
            "tag": "tun-in",
            "protocol": "tun",
            "settings": {
                "name": settings.tun_interface_name.strip() or "JOVQO VPN Tun",
                "MTU": max(1280, min(9000, int(settings.tun_mtu or 1500))),
                "userLevel": 0,
            },
            "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"], "routeOnly": True},
        })

    routing: dict[str, Any] = {
        "domainStrategy": "IPIfNonMatch",
        "rules": rules,
    }

    config: dict[str, Any] = {
        "log": {"loglevel": settings.xray_log_level or "warning"},
        "stats": {},
        "api": {"tag": "api", "services": ["StatsService"]},
        "policy": {
            # 会话超时回收：TUN 全系统 UDP 会话空闲 60 秒回收，防 socket 堆积涨内存
            "levels": {
                "0": {
                    "handshake": 4,
                    "connIdle": 60,
                    "uplinkOnly": 1,
                    "downlinkOnly": 1,
                }
            },
            "system": {
                "statsOutboundUplink": True,
                "statsOutboundDownlink": True,
            },
        },
        "inbounds": inbounds,
        "outbounds": outbounds,
        "routing": routing,
    }

    # 负载均衡 / 故障转移配置（Balancer + Observatory 主动健康检测）
    if use_balancer:
        strategy_type = (
            BalancerMode.LEAST_PING.value
            if pool_strategy == PoolStrategy.FAILOVER
            else settings.get_balancer_mode().value
        )
        routing["balancers"] = [{
            "tag": "proxy-pool",
            "selector": ["proxy-"],
            "fallbackTag": pool_tags[0],
            "strategy": {"type": strategy_type},
        }]
        if strategy_type == BalancerMode.LEAST_PING.value or pool_strategy == PoolStrategy.FAILOVER:
            config["observatory"] = {
                "subjectSelector": ["proxy-"],
                "probeURL": settings.observatory_probe_url or "https://www.gstatic.com/generate_204",
                "probeInterval": "30s",
                "enableConcurrency": True,
            }

    # DNS 防泄漏加密解析配置（远端 DoH + 国内直连 DNS 拆分）
    if settings.dns_anti_leak:
        dns_servers: list[Any] = [settings.remote_dns_url.strip() or "https+local://1.1.1.1/dns-query"]
        if mode == RoutingMode.BYPASS_CN and has_geosite:
            cn_dns: dict[str, Any] = {
                "address": settings.direct_dns_server.strip() or "223.5.5.5",
                "port": 53,
                "domains": ["geosite:cn", "geosite:private"],
            }
            if has_geoip:
                cn_dns["expectIPs"] = ["geoip:cn"]
            dns_servers.append(cn_dns)
        config["dns"] = {
            "servers": dns_servers,
            "queryStrategy": "UseIPv4" if settings.block_ipv6_leak else "UseIP",
            "disableFallback": False,
        }

    return config, warnings
