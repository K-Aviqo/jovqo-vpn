"""JOVQO VPN v4.0 sing-box 标准 JSON 配置生成器（支持 Hysteria2 / TUIC v5 及全协议故障转移池）。

说明：
- 严格遵循开源 sing-box 官方 JSON 配置规范，绝不自创任何加密协议。
- 当用户选择 Hysteria2 或 TUIC v5 节点时，JOVQO VPN 自动切换至 bin/sing-box.exe 运行。
"""

from __future__ import annotations

import ipaddress
from typing import Any

from core.models import (
    AppSettings,
    CachedRuleSet,
    PoolStrategy,
    ProtocolType,
    ProxyNode,
    RoutingMode,
)


def build_singbox_outbound(node: ProxyNode, tag: str = "proxy") -> dict[str, Any]:
    proto = node.get_protocol()
    alpn_list = [x.strip() for x in node.alpn.split(",") if x.strip()]

    if proto == ProtocolType.HYSTERIA2:
        out: dict[str, Any] = {
            "type": "hysteria2",
            "tag": tag,
            "server": node.address.strip(),
            "server_port": int(node.port),
            "up_mbps": max(1, int(node.up_mbps or 100)),
            "down_mbps": max(1, int(node.down_mbps or 100)),
            "password": node.password.strip(),
            "tls": {
                "enabled": True,
                "server_name": node.server_name.strip() or node.address.strip(),
                "insecure": bool(node.allow_insecure),
            },
        }
        if node.obfs.strip():
            out["obfs"] = {
                "type": node.obfs.strip(),
                "password": node.obfs_password.strip(),
            }
        return out

    if proto == ProtocolType.TUIC:
        tls_cfg: dict[str, Any] = {
            "enabled": True,
            "server_name": node.server_name.strip() or node.address.strip(),
            "insecure": bool(node.allow_insecure),
            "alpn": alpn_list or ["h3"],
        }
        return {
            "type": "tuic",
            "tag": tag,
            "server": node.address.strip(),
            "server_port": int(node.port),
            "uuid": node.uuid.strip(),
            "password": node.password.strip(),
            "congestion_control": node.congestion_control or "bbr",
            "udp_relay_mode": node.udp_relay_mode or "native",
            "tls": tls_cfg,
        }

    if proto == ProtocolType.VLESS:
        tls_cfg = {
            "enabled": node.security in {"tls", "reality"},
            "server_name": node.server_name.strip() or node.address.strip(),
            "utls": {"enabled": True, "fingerprint": node.fingerprint or "chrome"},
        }
        if node.security == "reality":
            tls_cfg["reality"] = {
                "enabled": True,
                "public_key": node.public_key.strip(),
                "short_id": node.short_id.strip(),
            }
        out = {
            "type": "vless",
            "tag": tag,
            "server": node.address.strip(),
            "server_port": int(node.port),
            "uuid": node.uuid.strip(),
            "tls": tls_cfg,
        }
        if node.flow.strip():
            out["flow"] = node.flow.strip()
        return out

    if proto == ProtocolType.TROJAN:
        return {
            "type": "trojan",
            "tag": tag,
            "server": node.address.strip(),
            "server_port": int(node.port),
            "password": node.password.strip(),
            "tls": {
                "enabled": True,
                "server_name": node.server_name.strip() or node.address.strip(),
                "insecure": bool(node.allow_insecure),
            },
        }

    if proto == ProtocolType.SHADOWSOCKS:
        return {
            "type": "shadowsocks",
            "tag": tag,
            "server": node.address.strip(),
            "server_port": int(node.port),
            "method": node.method.strip() or "2022-blake3-aes-128-gcm",
            "password": node.password.strip(),
        }

    if proto == ProtocolType.VMESS:
        return {
            "type": "vmess",
            "tag": tag,
            "server": node.address.strip(),
            "server_port": int(node.port),
            "uuid": node.uuid.strip(),
            "security": node.vmess_security or "auto",
            "alter_id": int(node.alter_id or 0),
        }

    raise ValueError(f"sing-box 不支持的协议：{proto}")


def generate_singbox_config(
    node: ProxyNode,
    settings: AppSettings,
    rule_sets: list[CachedRuleSet] | None = None,
    enable_native_tun: bool = False,
    pool_nodes: list[ProxyNode] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """生成完整 sing-box JSON 配置（支持 Hysteria2 / TUIC / URLTest 故障转移 / DNS 防泄漏 / TUN）。"""
    warnings: list[str] = []
    mode = settings.get_routing_mode()
    pool_strategy = settings.get_pool_strategy()

    candidates: list[ProxyNode] = [node]
    if pool_strategy in {PoolStrategy.LOAD_BALANCE, PoolStrategy.FAILOVER} and pool_nodes:
        seen = {node.id}
        for pn in pool_nodes:
            if pn.id not in seen and not pn.is_placeholder():
                seen.add(pn.id)
                candidates.append(pn)

    outbounds: list[dict[str, Any]] = []
    if len(candidates) >= 2 and mode != RoutingMode.DIRECT:
        member_tags: list[str] = []
        for idx, c in enumerate(candidates):
            t = f"proxy-{idx}"
            outbounds.append(build_singbox_outbound(c, tag=t))
            member_tags.append(t)
        outbounds.insert(0, {
            "type": "urltest",
            "tag": "proxy",
            "outbounds": member_tags,
            "url": settings.observatory_probe_url or "https://www.gstatic.com/generate_204",
            "interval": "30s",
            "tolerance": 50,
        })
    else:
        outbounds.append(build_singbox_outbound(node, tag="proxy"))

    outbounds.extend([
        {"type": "direct", "tag": "direct"},
        {"type": "block", "tag": "block"},
    ])

    listen_addr = "0.0.0.0" if settings.lan_share_enabled else "127.0.0.1"
    users_cfg: list[dict[str, str]] = []
    if settings.lan_share_enabled and settings.lan_auth_user.strip() and settings.lan_auth_pass.strip():
        users_cfg = [{"username": settings.lan_auth_user.strip(), "password": settings.lan_auth_pass.strip()}]

    socks_in: dict[str, Any] = {
        "type": "socks",
        "tag": "socks-in",
        "listen": listen_addr,
        "listen_port": int(settings.socks_port),
    }
    http_in: dict[str, Any] = {
        "type": "http",
        "tag": "http-in",
        "listen": listen_addr,
        "listen_port": int(settings.http_port),
    }
    if users_cfg:
        socks_in["users"] = users_cfg
        http_in["users"] = users_cfg

    inbounds: list[dict[str, Any]] = [socks_in, http_in]
    if enable_native_tun:
        # IPv6 TUN must not capture the core's own connection to the node
        # server (the node may be IPv6-only), otherwise it loops into TUN.
        route_exclude = ["127.0.0.0/8", "100.64.0.0/10", "::1/128", "fd7a:115c:a1e0::/48"]
        for c in candidates:
            try:
                ip = ipaddress.ip_address(c.address.strip())
            except ValueError:
                continue
            route_exclude.append(f"{ip}/{32 if ip.version == 4 else 128}")
        inbounds.append({
            "type": "tun",
            "tag": "tun-in",
            "interface_name": settings.tun_interface_name.strip() or "JOVQO VPN Tun",
            "address": ["172.19.0.1/30", "fdfe:dcba:9876::1/126"],
            "mtu": max(1280, min(9000, int(settings.tun_mtu or 1500))),
            "auto_route": True,
            "strict_route": True,
            "stack": "gvisor",
            "route_exclude_address": route_exclude,
        })

    route_rules: list[dict[str, Any]] = [
        {"action": "sniff"},
        {"protocol": "dns", "action": "hijack-dns"},
        {"process_name": ["jovqo-vpn-core.exe", "sing-box.exe", "tailscaled.exe"], "outbound": "direct"},
        {"ip_is_private": True, "outbound": "direct"},
    ]

    if rule_sets:
        for rset in rule_sets:
            tag = rset.target_outbound if rset.target_outbound in {"direct", "proxy", "block"} else "direct"
            doms = [d.split(":", 1)[1] if ":" in d else d for d in rset.domains]
            if doms:
                route_rules.append({"domain_suffix": doms, "outbound": tag})
            if rset.ips:
                route_rules.append({"ip_cidr": list(rset.ips), "outbound": tag})

    if settings.custom_direct_domains:
        route_rules.append({
            "domain_suffix": [d.split(":", 1)[-1] for d in settings.custom_direct_domains if d.strip()],
            "outbound": "direct",
        })
    if mode == RoutingMode.BYPASS_CN:
        route_rules.append({"domain_suffix": ["cn"], "outbound": "direct"})

    final_outbound = "direct" if mode == RoutingMode.DIRECT else "proxy"
    config: dict[str, Any] = {
        "log": {"level": {"warning": "warn", "none": "error"}.get(settings.xray_log_level, settings.xray_log_level or "warn")},
        "inbounds": inbounds,
        "outbounds": outbounds,
        "route": {
            "rules": route_rules,
            "final": final_outbound,
            "auto_detect_interface": True,
            "find_process": True,
            "default_domain_resolver": "local-cn",
        },
    }

    if True:  # DNS 配置常驻：default_domain_resolver 需要 local-cn 存在
        remote_dns = settings.remote_dns_url.strip().replace("https+local://", "https://") or "https://1.1.1.1/dns-query"
        from urllib.parse import urlparse
        _host = urlparse(remote_dns).hostname or "1.1.1.1"
        config["dns"] = {
            "servers": [
                {"type": "https", "tag": "remote-doh", "server": _host, "detour": "proxy"},
                {"type": "udp", "tag": "local-cn", "server": settings.direct_dns_server.strip() or "223.5.5.5"},
            ],
            "rules": [
                {"domain_suffix": ["cn"], "server": "local-cn"},
            ] if mode == RoutingMode.BYPASS_CN else [],
            "final": "remote-doh",
            "strategy": "ipv4_only" if settings.block_ipv6_leak else "prefer_ipv4",
        }

    return config, warnings
