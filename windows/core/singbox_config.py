"""JOVQO VPN sing-box 1.14 标准 JSON 配置生成器（统一 TUN 虚拟网卡 + 多协议 + 故障转移池）。

说明：
- 严格遵循开源 sing-box 1.14 官方 JSON 配置规范（rule action sniff/hijack-dns/reject，无已弃用字段）。
- TUN 模式统一走本模块，虚拟网卡名默认固定为 `JOVQO VPN Tun`；补齐 WS/gRPC 传输层与 VMess/Trojan/VLESS TLS。
"""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlparse

from core.models import (
    AppSettings,
    CachedRuleSet,
    PoolStrategy,
    ProtocolType,
    ProxyNode,
    RoutingMode,
)

_DEFAULT_AD_SUFFIXES = (
    "doubleclick.net",
    "googlesyndication.com",
    "googleadservices.com",
    "adservice.google.com",
    "adsrvr.org",
    "adnxs.com",
    "criteo.com",
    "taboola.com",
    "outbrain.com",
)


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip().strip("[]"))
        return True
    except ValueError:
        return False


def _build_singbox_transport(node: ProxyNode) -> dict[str, Any] | None:
    net = (node.network or "tcp").strip().lower()
    if net == "ws":
        tr: dict[str, Any] = {
            "type": "ws",
            "path": node.ws_path.strip() or "/",
        }
        host_hdr = node.ws_host.strip() or node.server_name.strip()
        if host_hdr:
            tr["headers"] = {"Host": host_hdr}
        return tr
    if net == "grpc":
        tr = {"type": "grpc"}
        if node.grpc_service_name.strip():
            tr["service_name"] = node.grpc_service_name.strip()
        return tr
    return None


def _build_tls_block(
    node: ProxyNode,
    *,
    force_enabled: bool = False,
    default_alpn: list[str] | None = None,
    with_utls: bool = True,
) -> dict[str, Any] | None:
    sec = (node.security or "none").strip().lower()
    if not force_enabled and sec not in {"tls", "reality"}:
        return None
    alpn_list = [x.strip() for x in node.alpn.split(",") if x.strip()] or (default_alpn or [])
    tls_cfg: dict[str, Any] = {
        "enabled": True,
        "server_name": node.server_name.strip() or node.address.strip(),
    }
    if sec != "reality" and node.allow_insecure:
        tls_cfg["insecure"] = True
    if alpn_list:
        tls_cfg["alpn"] = alpn_list
    if with_utls and (sec == "reality" or node.fingerprint.strip()):
        tls_cfg["utls"] = {"enabled": True, "fingerprint": node.fingerprint.strip() or "chrome"}
    if sec == "reality":
        tls_cfg["reality"] = {
            "enabled": True,
            "public_key": node.public_key.strip(),
            "short_id": node.short_id.strip(),
        }
    return tls_cfg


def _split_domain_entries(raw_items: list[str]) -> tuple[dict[str, list[str]], list[str]]:
    """把 Xray/Clash 风格域名条目转换为 sing-box 1.14 路由字段，跳过已移除的 geosite: 前缀。"""
    exact: list[str] = []
    suffix: list[str] = []
    keyword: list[str] = []
    regex: list[str] = []
    skipped_geosite: list[str] = []

    for raw in raw_items:
        item = raw.strip()
        if not item:
            continue
        if item.startswith("geosite:"):
            tag = item.split(":", 1)[1].strip().lower()
            if tag == "cn":
                suffix.append("cn")
            elif tag == "category-ads-all":
                suffix.extend(_DEFAULT_AD_SUFFIXES)
            else:
                skipped_geosite.append(item)
            continue
        if item.startswith("full:"):
            val = item[5:].strip().lstrip(".")
            if val:
                exact.append(val)
        elif item.startswith("keyword:"):
            val = item[8:].strip()
            if val:
                keyword.append(val)
        elif item.startswith("regexp:"):
            val = item[7:].strip()
            if val:
                regex.append(val)
        elif item.startswith("domain:"):
            val = item[7:].strip().lstrip(".")
            if val:
                suffix.append(val)
        else:
            val = item.lstrip(".")
            if val:
                suffix.append(val)

    rule: dict[str, list[str]] = {}
    if exact:
        rule["domain"] = list(dict.fromkeys(exact))
    if suffix:
        rule["domain_suffix"] = list(dict.fromkeys(suffix))
    if keyword:
        rule["domain_keyword"] = list(dict.fromkeys(keyword))
    if regex:
        rule["domain_regex"] = list(dict.fromkeys(regex))
    return rule, skipped_geosite


def build_singbox_outbound(node: ProxyNode, tag: str = "proxy") -> dict[str, Any]:
    proto = node.get_protocol()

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
        alpn_list = [x.strip() for x in node.alpn.split(",") if x.strip()]
        if alpn_list:
            out["tls"]["alpn"] = alpn_list
        if node.obfs.strip():
            out["obfs"] = {
                "type": node.obfs.strip(),
                "password": node.obfs_password.strip(),
            }
        return out

    if proto == ProtocolType.TUIC:
        alpn_list = [x.strip() for x in node.alpn.split(",") if x.strip()] or ["h3"]
        return {
            "type": "tuic",
            "tag": tag,
            "server": node.address.strip(),
            "server_port": int(node.port),
            "uuid": node.uuid.strip(),
            "password": node.password.strip(),
            "congestion_control": node.congestion_control or "bbr",
            "udp_relay_mode": node.udp_relay_mode or "native",
            "tls": {
                "enabled": True,
                "server_name": node.server_name.strip() or node.address.strip(),
                "insecure": bool(node.allow_insecure),
                "alpn": alpn_list,
            },
        }

    if proto == ProtocolType.VLESS:
        out = {
            "type": "vless",
            "tag": tag,
            "server": node.address.strip(),
            "server_port": int(node.port),
            "uuid": node.uuid.strip(),
            "packet_encoding": "xudp",
        }
        tls_cfg = _build_tls_block(node)
        if tls_cfg is not None:
            out["tls"] = tls_cfg
        net = (node.network or "tcp").strip().lower()
        sec = (node.security or "none").strip().lower()
        if node.flow.strip() and net in {"tcp", "raw", ""} and sec in {"tls", "reality"}:
            out["flow"] = node.flow.strip()
        tr = _build_singbox_transport(node)
        if tr is not None:
            out["transport"] = tr
        return out

    if proto == ProtocolType.TROJAN:
        out = {
            "type": "trojan",
            "tag": tag,
            "server": node.address.strip(),
            "server_port": int(node.port),
            "password": node.password.strip(),
        }
        tls_cfg = _build_tls_block(node, force_enabled=(node.security or "tls").lower() != "none")
        if tls_cfg is not None:
            out["tls"] = tls_cfg
        tr = _build_singbox_transport(node)
        if tr is not None:
            out["transport"] = tr
        return out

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
        out = {
            "type": "vmess",
            "tag": tag,
            "server": node.address.strip(),
            "server_port": int(node.port),
            "uuid": node.uuid.strip(),
            "security": node.vmess_security or "auto",
            "alter_id": int(node.alter_id or 0),
            "packet_encoding": "xudp",
        }
        tls_cfg = _build_tls_block(node)
        if tls_cfg is not None:
            out["tls"] = tls_cfg
        tr = _build_singbox_transport(node)
        if tr is not None:
            out["transport"] = tr
        return out

    raise ValueError(f"sing-box 不支持的协议：{proto}")


def generate_singbox_config(
    node: ProxyNode,
    settings: AppSettings,
    rule_sets: list[CachedRuleSet] | None = None,
    enable_native_tun: bool = False,
    pool_nodes: list[ProxyNode] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """生成完整 sing-box 1.14 JSON 配置（统一 TUN `JOVQO VPN Tun` / 多协议 / URLTest / DNS 防泄漏）。"""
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

    for cand in candidates:
        if cand.get_protocol() == ProtocolType.VLESS and cand.encryption.strip() not in {"", "none"}:
            warnings.append(
                f"节点「{cand.name}」启用了 Xray 专属 VLESS encryption 参数，sing-box 核心不支持该扩展；如无法握手请改用系统代理模式。"
            )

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

    outbounds.append({"type": "direct", "tag": "direct"})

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
    node_domains: list[str] = []
    node_cidrs: list[str] = []
    if enable_native_tun:
        route_exclude = ["127.0.0.0/8", "100.64.0.0/10", "::1/128", "fd7a:115c:a1e0::/48"]
        for c in candidates:
            addr = c.address.strip().strip("[]")
            if not addr:
                continue
            try:
                ip = ipaddress.ip_address(addr)
                cidr = f"{ip}/{32 if ip.version == 4 else 128}"
                route_exclude.append(cidr)
                node_cidrs.append(cidr)
            except ValueError:
                if addr not in node_domains:
                    node_domains.append(addr)
        inbounds.append({
            "type": "tun",
            "tag": "tun-in",
            "interface_name": settings.tun_interface_name.strip() or "JOVQO VPN Tun",
            "address": ["172.19.0.1/30", "fdfe:dcba:9876::1/126"],
            "mtu": max(1280, min(9000, int(settings.tun_mtu or 1500))),
            "auto_route": True,
            "strict_route": True,
            "stack": "gvisor",
            "route_exclude_address": list(dict.fromkeys(route_exclude)),
        })

    route_rules: list[dict[str, Any]] = [
        {"action": "sniff"},
        {"protocol": "dns", "action": "hijack-dns"},
        {"process_name": ["jovqo-vpn-core.exe", "sing-box.exe", "tailscaled.exe"], "outbound": "direct"},
        {"ip_is_private": True, "outbound": "direct"},
    ]
    if node_cidrs:
        route_rules.append({"ip_cidr": list(dict.fromkeys(node_cidrs)), "outbound": "direct"})
    if node_domains:
        route_rules.append({"domain": node_domains, "outbound": "direct"})

    if settings.block_ads:
        route_rules.append({"domain_suffix": list(_DEFAULT_AD_SUFFIXES), "action": "reject"})

    if rule_sets:
        for rset in rule_sets:
            is_reject = rset.target_outbound == "block"
            tag = "proxy" if rset.target_outbound == "proxy" else "direct"
            dom_rule, skipped = _split_domain_entries(list(rset.domains))
            if skipped:
                warnings.append(f"sing-box 1.14 不支持内置 geosite 标签，已跳过：{', '.join(skipped[:3])}")
            if dom_rule:
                route_rules.append({**dom_rule, **({"action": "reject"} if is_reject else {"outbound": tag})})
            if rset.ips:
                route_rules.append({
                    "ip_cidr": list(rset.ips),
                    **({"action": "reject"} if is_reject else {"outbound": tag}),
                })

    if settings.custom_direct_domains:
        dom_rule, _ = _split_domain_entries(settings.custom_direct_domains)
        if dom_rule:
            route_rules.append({**dom_rule, "outbound": "direct"})

    if settings.custom_proxy_domains and mode != RoutingMode.DIRECT:
        dom_rule, _ = _split_domain_entries(settings.custom_proxy_domains)
        if dom_rule:
            route_rules.append({**dom_rule, "outbound": "proxy"})

    if mode == RoutingMode.BYPASS_CN:
        route_rules.append({"domain_suffix": ["cn"], "outbound": "direct"})

    final_outbound = "direct" if mode == RoutingMode.DIRECT else "proxy"

    remote_dns = settings.remote_dns_url.strip().replace("https+local://", "https://") or "https://1.1.1.1/dns-query"
    if "://" not in remote_dns:
        remote_dns = f"https://{remote_dns}"
    parsed_dns = urlparse(remote_dns)
    doh_host = parsed_dns.hostname or "1.1.1.1"
    doh_server: dict[str, Any] = {
        "type": "https",
        "tag": "remote-doh",
        "server": doh_host,
        "server_port": int(parsed_dns.port or 443),
        "path": parsed_dns.path or "/dns-query",
        "detour": "direct" if mode == RoutingMode.DIRECT else "proxy",
    }
    if not _is_ip_literal(doh_host):
        doh_server["domain_resolver"] = "local-cn"

    direct_dns_host = settings.direct_dns_server.strip() or "223.5.5.5"
    local_server: dict[str, Any] = {
        "type": "udp",
        "tag": "local-cn",
        "server": direct_dns_host,
        "server_port": 53,
    }

    dns_rules: list[dict[str, Any]] = []
    if node_domains:
        dns_rules.append({"domain": node_domains, "server": "local-cn"})
    if mode == RoutingMode.BYPASS_CN:
        dns_rules.append({"domain_suffix": ["cn"], "server": "local-cn"})

    use_remote_doh = bool(settings.dns_anti_leak) and mode != RoutingMode.DIRECT
    config: dict[str, Any] = {
        "log": {
            "level": {"warning": "warn", "none": "error"}.get(
                settings.xray_log_level, settings.xray_log_level or "warn"
            )
        },
        "dns": {
            "servers": [doh_server, local_server],
            "rules": dns_rules,
            "final": "remote-doh" if use_remote_doh else "local-cn",
            "strategy": "ipv4_only" if settings.block_ipv6_leak else "prefer_ipv4",
        },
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

    return config, warnings
