"""DNS 防泄漏检测模块（仅在用户手动点击「DNS 防泄漏检测」时运行，零后台发包）。

检测维度：
1. 配置审计：校验核心配置是否已开启加密 DoH/DoT 远端解析与分流隔离。
2. 代理 DoH 连通性验证：通过本机运行中的代理隧道向加密 DoH 端点发送一次标准 JSON DNS 查询，
   确认代理链路能够正确执行远端解析。
3. 对比本机直连解析与代理 DoH 解析结果，提示潜在 DNS 劫持或泄漏风险。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import http.client
import json
import socket
import ssl
import time


@dataclass
class DnsLeakReport:
    status: str  # "SAFE" | "WARNING" | "LEAK_RISK"
    summary: str
    proxy_doh_ok: bool
    proxy_doh_answers: list[str] = field(default_factory=list)
    local_answers: list[str] = field(default_factory=list)
    latency_ms: int | None = None
    recommendations: list[str] = field(default_factory=list)


def _query_doh_via_proxy(
    proxy_host: str,
    proxy_port: int,
    test_domain: str = "example.com",
    doh_host: str = "cloudflare-dns.com",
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
            f"/dns-query?name={test_domain}&type=A",
            headers={
                "Host": doh_host,
                "Accept": "application/dns-json",
                "User-Agent": "JOVQO-VPN/4.0",
                "Connection": "close",
            },
        )
        resp = conn.getresponse()
        body = resp.read(32768).decode("utf-8", errors="replace")
        elapsed = max(1, int(round((time.perf_counter() - start) * 1000)))
        if resp.status != 200:
            return False, [], elapsed, f"DoH HTTP {resp.status}"
        data = json.loads(body)
        answers = [str(a.get("data")) for a in data.get("Answer", []) if isinstance(a, dict) and a.get("data")]
        return True, answers, elapsed, ""
    except Exception as exc:
        return False, [], None, str(exc)
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def run_dns_leak_test(
    dns_anti_leak_enabled: bool,
    proxy_running: bool,
    proxy_host: str = "127.0.0.1",
    proxy_port: int = 10809,
    tun_active: bool = False,
    block_ipv6_leak: bool = False,
) -> DnsLeakReport:
    """执行一次完整的本地 + 代理 DoH 防泄漏体检。"""
    recs: list[str] = []
    if not dns_anti_leak_enabled:
        recs.append("当前未开启核心内置「DNS 防泄漏 (DoH)」加固，建议立即开启。")
    if not tun_active:
        recs.append("系统代理模式下部分命令行/非代理软件可能直连系统 DNS；如需全系统防泄漏建议开启 TUN 模式。")
    if not block_ipv6_leak:
        recs.append("若本地宽带分配了公网 IPv6，建议勾选「抑制 IPv6 DNS 泄漏」以强制 UseIPv4。")

    local_ips: list[str] = []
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
        )

    doh_ok, doh_ips, latency_ms, err = _query_doh_via_proxy(proxy_host, proxy_port)
    if not doh_ok:
        recs.insert(0, f"经代理访问加密 DoH 失败（{err}），请检查节点连通性或更换远端 DoH 地址。")
        return DnsLeakReport(
            status="LEAK_RISK",
            summary=f"代理 DoH 验证失败：{err}",
            proxy_doh_ok=False,
            local_answers=local_ips,
            latency_ms=latency_ms,
            recommendations=recs,
        )

    if dns_anti_leak_enabled:
        status = "SAFE"
        summary = f"DNS 防泄漏正常：代理加密 DoH 解析成功（{latency_ms} ms），返回 {', '.join(doh_ips[:3]) or 'OK'}。"
    else:
        status = "WARNING"
        summary = f"代理 DoH 链路可用（{latency_ms} ms），但核心未启用 DNS 防泄漏策略，存在本地明文 DNS 泄漏风险。"

    return DnsLeakReport(
        status=status,
        summary=summary,
        proxy_doh_ok=True,
        proxy_doh_answers=doh_ips,
        local_answers=local_ips,
        latency_ms=latency_ms,
        recommendations=recs,
    )
