"""综合防泄漏自检模块（DNS / 出口 IP / IPv6 / 代理一致性，仅用户主动点击时运行，零后台发包）。

检测维度：
1. DNS 防泄漏：校验核心配置是否已开启加密 DoH/DoT 远端解析，并经运行中的代理隧道向加密 DoH 端点验证解析，
   对比本机直连解析与代理 DoH 解析结果，提示潜在 DNS 劫持或明文泄漏风险。
2. 出口 IP 泄漏比对：对比直连出口 IP 与代理出口 IP；若一致则说明流量未走代理，存在真实 IP 泄漏。
3. IPv6 泄漏自检：检测本机是否存在可路由公网 IPv6 地址及是否已开启 IPv6 泄漏抑制 / TUN 全局接管。
4. 代理与安全配置一致性：校验本地监听端口、系统代理/TUN 模式、Kill Switch 与局域网共享认证配置。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import http.client
import ipaddress
import json
import socket
import ssl
import time
from typing import Any, Callable

from core.exit_ip import query_exit_ip
from core.models import ExitIpInfo
from core.redact import redact_obj, redact_text


DEFAULT_DOH_ENDPOINTS: tuple[tuple[str, str], ...] = (
    ("cloudflare-dns.com", "/dns-query"),
    ("dns.google", "/resolve"),
)


@dataclass
class DnsLeakReport:
    status: str  # "SAFE" | "WARNING" | "LEAK_RISK"
    summary: str
    proxy_doh_ok: bool
    proxy_doh_answers: list[str] = field(default_factory=list)
    local_answers: list[str] = field(default_factory=list)
    latency_ms: int | None = None
    recommendations: list[str] = field(default_factory=list)
    doh_endpoint: str = ""
    dns_mismatch: bool = False
    ipv6_leak_risk: bool = False


@dataclass(frozen=True)
class LeakCheckItem:
    name: str
    status: str  # "SAFE" | "WARNING" | "LEAK_RISK" | "SKIPPED"
    detail: str
    recommendation: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass
class LeakSelfCheckReport:
    status: str  # "SAFE" | "WARNING" | "LEAK_RISK"
    summary: str
    checks: list[LeakCheckItem] = field(default_factory=list)
    dns_report: DnsLeakReport | None = None
    exit_ip_direct: str = ""
    exit_ip_proxy: str = ""
    ip_leaked: bool = False
    dns_leaked: bool = False
    ipv6_leaked: bool = False
    proxy_consistent: bool = True
    recommendations: list[str] = field(default_factory=list)

    def to_redacted_dict(self) -> dict[str, Any]:
        raw = {
            "status": self.status,
            "summary": self.summary,
            "checks": [c.to_dict() for c in self.checks],
            "exit_ip_direct": self.exit_ip_direct,
            "exit_ip_proxy": self.exit_ip_proxy,
            "ip_leaked": self.ip_leaked,
            "dns_leaked": self.dns_leaked,
            "ipv6_leaked": self.ipv6_leaked,
            "proxy_consistent": self.proxy_consistent,
            "recommendations": list(self.recommendations),
        }
        return redact_obj(raw)

    def format_summary(self) -> str:
        lines = [f"[泄漏自检: {self.status}] {self.summary}"]
        for item in self.checks:
            lines.append(f"- [{item.status}] {item.name}: {item.detail}")
        if self.recommendations:
            lines.append("修复建议:")
            for rec in self.recommendations:
                lines.append(f"  * {rec}")
        return redact_text("\n".join(lines))


def _query_doh_via_proxy(
    proxy_host: str,
    proxy_port: int,
    test_domain: str = "example.com",
    doh_host: str = "cloudflare-dns.com",
    doh_path: str = "/dns-query",
    timeout: float = 6.0,
) -> tuple[bool, list[str], int | None, str]:
    start = time.perf_counter()
    conn: http.client.HTTPSConnection | None = None
    try:
        ctx = ssl.create_default_context()
        conn = http.client.HTTPSConnection(proxy_host, int(proxy_port), timeout=timeout, context=ctx)
        conn.set_tunnel(doh_host, 443)
        conn.request(
            "GET",
            f"{doh_path}?name={test_domain}&type=A",
            headers={
                "Host": doh_host,
                "Accept": "application/dns-json",
                "User-Agent": "JOVQO-VPN/4.3",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        body = resp.read(32768).decode("utf-8", errors="replace")
        elapsed = max(1, int(round((time.perf_counter() - start) * 1000)))
        if resp.status != 200:
            return False, [], elapsed, f"DoH HTTP {resp.status}"
        data = json.loads(body)
        answers = [
            str(a.get("data")).strip()
            for a in data.get("Answer", [])
            if isinstance(a, dict) and a.get("data")
        ]
        return True, answers, elapsed, ""
    except Exception as exc:
        return False, [], None, str(exc)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _detect_local_public_ipv6() -> list[str]:
    """仅检测本机已知接口是否存在全局可路由公网 IPv6（不发送外网数据包）。"""
    addrs: set[str] = set()
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET6)
        for item in infos:
            ip_text = str(item[4][0]).split("%")[0]
            try:
                ip = ipaddress.IPv6Address(ip_text)
            except ValueError:
                continue
            if ip.is_global and not (ip.is_loopback or ip.is_link_local or ip.is_private):
                addrs.add(str(ip))
    except OSError:
        pass
    return sorted(addrs)


def _check_tcp_port_open(host: str, port: int, timeout: float = 0.8) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _is_bogus_or_private_dns_answer(ips: list[str]) -> bool:
    """判断本机解析公网域名是否返回了私网/回环/保留地址（典型本地 DNS 劫持特征）。"""
    for raw in ips:
        try:
            ip = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_reserved:
            return True
    return False


def run_dns_leak_test(
    dns_anti_leak_enabled: bool,
    proxy_running: bool,
    proxy_host: str = "127.0.0.1",
    proxy_port: int = 10809,
    tun_active: bool = False,
    block_ipv6_leak: bool = False,
    *,
    doh_query_fn: Callable[..., tuple[bool, list[str], int | None, str]] | None = None,
    local_resolve_fn: Callable[[str], list[str]] | None = None,
    ipv6_detect_fn: Callable[[], list[str]] | None = None,
) -> DnsLeakReport:
    """执行一次完整的本地 + 代理 DoH 防泄漏体检（支持依赖注入以便离线单测）。"""
    recs: list[str] = []
    if not dns_anti_leak_enabled:
        recs.append("当前未开启核心内置「DNS 防泄漏 (DoH)」加固，建议立即开启。")
    if not tun_active:
        recs.append("系统代理模式下部分命令行/非代理软件可能直连系统 DNS；如需全系统防泄漏建议开启 TUN 模式。")

    public_v6 = (ipv6_detect_fn or _detect_local_public_ipv6)()
    ipv6_risk = bool(public_v6) and not block_ipv6_leak
    if ipv6_risk:
        recs.append("检测到本机存在公网 IPv6 地址且未开启「抑制 IPv6 DNS 泄漏」，建议勾选以避免 IPv6 旁路泄漏。")
    elif not block_ipv6_leak:
        recs.append("若本地宽带分配了公网 IPv6，建议勾选「抑制 IPv6 DNS 泄漏」以强制 UseIPv4。")

    local_ips: list[str] = []
    if local_resolve_fn is not None:
        local_ips = sorted({str(x).strip() for x in local_resolve_fn("example.com") if str(x).strip()})
    else:
        try:
            infos = socket.getaddrinfo("example.com", None, socket.AF_INET)
            local_ips = sorted({str(item[4][0]) for item in infos})
        except OSError:
            local_ips = []

    if not proxy_running:
        return DnsLeakReport(
            status="WARNING",
            summary="核心尚未连接，无法验证代理隧道 DoH 解析；请先连接节点后再运行检测。",
            proxy_doh_ok=False,
            local_answers=local_ips,
            recommendations=recs or ["请先连接节点后重新检测。"],
            ipv6_leak_risk=ipv6_risk,
        )

    query_fn = doh_query_fn or _query_doh_via_proxy
    doh_ok = False
    doh_ips: list[str] = []
    latency_ms: int | None = None
    last_err = ""
    used_endpoint = ""

    if doh_query_fn is not None:
        doh_ok, doh_ips, latency_ms, last_err = query_fn(proxy_host, proxy_port)
        used_endpoint = "custom-doh"
    else:
        for doh_host, doh_path in DEFAULT_DOH_ENDPOINTS:
            doh_ok, doh_ips, latency_ms, last_err = _query_doh_via_proxy(
                proxy_host, proxy_port, "example.com", doh_host=doh_host, doh_path=doh_path
            )
            if doh_ok:
                used_endpoint = doh_host
                break

    if not doh_ok:
        recs.insert(0, f"经代理访问加密 DoH 失败（{last_err}），请检查节点连通性或更换远端 DoH 地址。")
        return DnsLeakReport(
            status="LEAK_RISK",
            summary=f"代理 DoH 验证失败：{last_err}",
            proxy_doh_ok=False,
            local_answers=local_ips,
            latency_ms=latency_ms,
            recommendations=recs,
            doh_endpoint=used_endpoint,
            ipv6_leak_risk=ipv6_risk,
        )

    local_hijacked = _is_bogus_or_private_dns_answer(local_ips)
    dns_mismatch = bool(local_ips and doh_ips and not (set(local_ips) & set(doh_ips)))
    if local_hijacked:
        recs.insert(0, "本机直连 DNS 返回了私网/异常保留地址，存在本地 DNS 劫持或污染风险，请确保始终通过代理 DoH/TUN 解析。")

    if not dns_anti_leak_enabled:
        status = "WARNING"
        summary = f"代理 DoH 链路可用（{latency_ms} ms），但核心未启用 DNS 防泄漏策略，存在本地明文 DNS 泄漏风险。"
    elif local_hijacked and not tun_active:
        status = "WARNING"
        summary = f"代理 DoH 解析正常（{latency_ms} ms），但本机直连 DNS 疑似被污染，建议开启 TUN 全局接管。"
    elif ipv6_risk:
        status = "WARNING"
        summary = f"代理 DoH 解析正常（{latency_ms} ms），但检测到本机公网 IPv6 未启用防泄漏抑制。"
    else:
        status = "SAFE"
        summary = f"DNS 防泄漏正常：代理加密 DoH 解析成功（{latency_ms} ms），返回 {', '.join(doh_ips[:3]) or 'OK'}。"

    return DnsLeakReport(
        status=status,
        summary=summary,
        proxy_doh_ok=True,
        proxy_doh_answers=doh_ips,
        local_answers=local_ips,
        latency_ms=latency_ms,
        recommendations=recs,
        doh_endpoint=used_endpoint,
        dns_mismatch=dns_mismatch,
        ipv6_leak_risk=ipv6_risk,
    )


def _worst_status(*statuses: str) -> str:
    rank = {"SKIPPED": 0, "SAFE": 1, "WARNING": 2, "LEAK_RISK": 3}
    best = "SAFE"
    for s in statuses:
        if rank.get(s, 0) > rank.get(best, 0):
            best = s
    return best


def run_leak_self_check(
    *,
    dns_anti_leak_enabled: bool,
    proxy_running: bool,
    proxy_host: str = "127.0.0.1",
    proxy_port: int = 10809,
    tun_active: bool = False,
    block_ipv6_leak: bool = False,
    kill_switch_armed: bool = False,
    system_proxy_enabled: bool = False,
    lan_share_enabled: bool = False,
    lan_auth_configured: bool = False,
    exit_ip_url: str = "https://api.ipify.org?format=json",
    doh_query_fn: Callable[..., tuple[bool, list[str], int | None, str]] | None = None,
    local_resolve_fn: Callable[[str], list[str]] | None = None,
    ipv6_detect_fn: Callable[[], list[str]] | None = None,
    exit_ip_fn: Callable[..., ExitIpInfo] | None = None,
    port_probe_fn: Callable[[str, int], bool] | None = None,
) -> LeakSelfCheckReport:
    """执行综合防泄漏自检（DNS + 出口 IP 比对 + IPv6 + 本地代理/KillSwitch/LAN 配置审计）。"""
    checks: list[LeakCheckItem] = []
    recs: list[str] = []

    # 1. DNS 防泄漏检测
    dns_rep = run_dns_leak_test(
        dns_anti_leak_enabled=dns_anti_leak_enabled,
        proxy_running=proxy_running,
        proxy_host=proxy_host,
        proxy_port=proxy_port,
        tun_active=tun_active,
        block_ipv6_leak=block_ipv6_leak,
        doh_query_fn=doh_query_fn,
        local_resolve_fn=local_resolve_fn,
        ipv6_detect_fn=ipv6_detect_fn,
    )
    dns_leaked = dns_rep.status == "LEAK_RISK" or (proxy_running and not dns_anti_leak_enabled)
    checks.append(
        LeakCheckItem(
            name="DNS 防泄漏 (DoH)",
            status=dns_rep.status,
            detail=dns_rep.summary,
            recommendation=dns_rep.recommendations[0] if dns_rep.recommendations else "",
        )
    )
    recs.extend(dns_rep.recommendations)

    # 2. 出口 IP 泄漏比对（仅在代理运行时对比直连 vs 代理出口 IP）
    ip_leaked = False
    direct_ip = ""
    proxy_ip = ""
    if proxy_running:
        ip_probe = exit_ip_fn or query_exit_ip
        proxy_info = ip_probe(exit_ip_url, proxy_host=proxy_host, proxy_port=proxy_port)
        direct_info = ip_probe(exit_ip_url, proxy_host=None, proxy_port=None)
        proxy_ip = proxy_info.ip if proxy_info.ok else ""
        direct_ip = direct_info.ip if direct_info.ok else ""

        if not proxy_info.ok:
            ip_status = "LEAK_RISK"
            ip_detail = f"经代理探测出口 IP 失败（{proxy_info.error}），代理隧道可能不可用。"
            ip_rec = "检查当前节点连通性或切换其他节点后重新自检。"
            recs.append(ip_rec)
        elif direct_info.ok and proxy_ip and direct_ip == proxy_ip:
            ip_leaked = True
            ip_status = "LEAK_RISK"
            ip_detail = "代理出口 IP 与直连出口 IP 相同，流量未成功经代理转发，存在真实 IP 泄漏风险。"
            ip_rec = "检查路由模式是否为「全部直连」或节点配置异常，建议切换全局/智能分流并重连。"
            recs.append(ip_rec)
        else:
            ip_status = "SAFE"
            ip_detail = (
                f"代理出口与直连出口已隔离（延迟 {proxy_info.latency_ms or 0} ms）。"
                if direct_ip
                else f"代理出口探测正常（延迟 {proxy_info.latency_ms or 0} ms，直连对比跳过/不可达）。"
            )
            ip_rec = ""
        checks.append(LeakCheckItem(name="出口 IP 隔离检测", status=ip_status, detail=ip_detail, recommendation=ip_rec))
    else:
        checks.append(
            LeakCheckItem(
                name="出口 IP 隔离检测",
                status="SKIPPED",
                detail="核心未运行，已跳过直连/代理出口 IP 对比。",
            )
        )

    # 3. IPv6 旁路泄漏自检
    public_v6 = (ipv6_detect_fn or _detect_local_public_ipv6)()
    ipv6_leaked = bool(public_v6) and not block_ipv6_leak and not tun_active
    if ipv6_leaked:
        v6_status = "LEAK_RISK"
        v6_detail = f"检测到 {len(public_v6)} 个本机公网 IPv6 地址，且未启用 IPv6 抑制或 TUN 接管，存在 IPv6 旁路泄漏风险。"
        v6_rec = "开启「抑制 IPv6 DNS 泄漏」或启用 TUN 模式。"
        recs.append(v6_rec)
    elif public_v6 and not block_ipv6_leak:
        v6_status = "WARNING"
        v6_detail = f"检测到 {len(public_v6)} 个本机公网 IPv6 地址（当前已开启 TUN，仍建议勾选 IPv6 泄漏抑制）。"
        v6_rec = "建议在安全设置中勾选「抑制 IPv6 DNS 泄漏」。"
    else:
        v6_status = "SAFE"
        v6_detail = "已启用 IPv6 泄漏抑制或本机无暴露公网 IPv6。"
        v6_rec = ""
    checks.append(LeakCheckItem(name="IPv6 泄漏自检", status=v6_status, detail=v6_detail, recommendation=v6_rec))

    # 4. 代理端口 & 接管一致性 & 安全边界审计
    proxy_consistent = True
    port_open = (port_probe_fn or _check_tcp_port_open)(proxy_host, proxy_port) if proxy_running else False
    if proxy_running and not port_open:
        proxy_consistent = False
        p_status = "LEAK_RISK"
        p_detail = f"核心标记为运行中，但本地代理端口 {proxy_host}:{proxy_port} 不可达。"
        p_rec = "请断开重连或检查本地端口是否被防火墙/其他进程占用。"
        recs.append(p_rec)
    elif proxy_running and not system_proxy_enabled and not tun_active:
        proxy_consistent = False
        p_status = "WARNING"
        p_detail = "核心已启动，但系统代理与 TUN 均未接管流量，浏览器与应用将直连外网。"
        p_rec = "开启「自动设置系统代理」或启用 TUN 模式。"
        recs.append(p_rec)
    else:
        p_status = "SAFE"
        mode_desc = "TUN 全局接管" if tun_active else ("系统代理已接管" if system_proxy_enabled else "待连接")
        p_detail = f"流量接管状态一致（{mode_desc}；Kill Switch {'已激活' if kill_switch_armed else '未激活'}）。"
        p_rec = ""
    checks.append(LeakCheckItem(name="流量接管与端口一致性", status=p_status, detail=p_detail, recommendation=p_rec))

    if lan_share_enabled and not lan_auth_configured:
        lan_rec = "已开启局域网共享 (0.0.0.0) 但未设置认证用户名/密码，建议设置访问凭据或关闭局域网共享。"
        recs.append(lan_rec)
        checks.append(
            LeakCheckItem(
                name="局域网共享暴露面",
                status="WARNING",
                detail="局域网共享未配置认证凭据，同网段设备可直接经本机代理转发流量。",
                recommendation=lan_rec,
            )
        )
    else:
        checks.append(
            LeakCheckItem(
                name="局域网共享暴露面",
                status="SAFE",
                detail="仅监听本机回环 127.0.0.1 或已启用局域网认证。",
            )
        )

    overall = _worst_status(*(c.status for c in checks))
    if not proxy_running and overall == "SAFE":
        overall = "WARNING"

    dedup_recs = list(dict.fromkeys(r for r in recs if r))
    if overall == "SAFE":
        summary = "所有防泄漏自检项目均通过（DNS/IP/IPv6/接管一致性正常）。"
    elif overall == "WARNING":
        summary = f"自检完成：存在 {sum(1 for c in checks if c.status == 'WARNING')} 项防护改进建议。"
    else:
        summary = f"检测到 {sum(1 for c in checks if c.status == 'LEAK_RISK')} 项高危泄漏风险，请按建议立即修复。"

    return LeakSelfCheckReport(
        status=overall,
        summary=summary,
        checks=checks,
        dns_report=dns_rep,
        exit_ip_direct=direct_ip,
        exit_ip_proxy=proxy_ip,
        ip_leaked=ip_leaked,
        dns_leaked=dns_leaked,
        ipv6_leaked=ipv6_leaked,
        proxy_consistent=proxy_consistent,
        recommendations=dedup_recs,
    )
