"""一键测出口 IP 模块（仅用户主动点击时经本地代理探测，绝不后台静默上报）。"""

from __future__ import annotations

import http.client
import json
import ssl
import time
from urllib.parse import urlparse

from core.models import ExitIpInfo


def parse_exit_ip_response(body: str, via_proxy: bool, latency_ms: int) -> ExitIpInfo:
    text = body.strip()
    if not text:
        return ExitIpInfo(ok=False, via_proxy=via_proxy, error="接口返回为空")

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        ip_line = text.splitlines()[0].strip()
        if len(ip_line) <= 64 and ("." in ip_line or ":" in ip_line):
            return ExitIpInfo(ok=True, ip=ip_line, latency_ms=latency_ms, via_proxy=via_proxy)
        return ExitIpInfo(ok=False, via_proxy=via_proxy, error="无法解析出口 IP 响应")

    if not isinstance(data, dict):
        return ExitIpInfo(ok=False, via_proxy=via_proxy, error="出口 IP 响应格式无效")

    ip = str(data.get("ip") or data.get("query") or "").strip()
    if not ip:
        return ExitIpInfo(ok=False, via_proxy=via_proxy, error="响应中未包含 IP 字段")

    country = str(data.get("country") or data.get("countryCode") or "").strip()
    city = str(data.get("city") or "").strip()
    location = " · ".join(p for p in (country, city) if p)
    isp = str(data.get("isp") or data.get("org") or "").strip()

    return ExitIpInfo(
        ok=True,
        ip=ip,
        location=location,
        isp=isp,
        latency_ms=latency_ms,
        via_proxy=via_proxy,
    )


def query_exit_ip(
    endpoint_url: str,
    proxy_host: str | None = None,
    proxy_port: int | None = None,
    timeout: float = 6.0,
) -> ExitIpInfo:
    via_proxy = bool(proxy_host and proxy_port)
    parsed = urlparse(endpoint_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return ExitIpInfo(ok=False, via_proxy=via_proxy, error="出口 IP 接口地址无效")

    host = parsed.hostname
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = parsed.path or "/"
    if parsed.query:
        path = f"{path}?{parsed.query}"

    headers = {
        "Host": f"{host}:{port}" if parsed.port else host,
        "User-Agent": "JOVQO-VPN/3.0",
        "Accept": "application/json,text/plain",
        "Connection": "close",
    }

    start = time.perf_counter()
    conn: http.client.HTTPConnection | None = None
    try:
        if parsed.scheme == "https":
            ctx = ssl.create_default_context()
            if via_proxy:
                conn = http.client.HTTPSConnection(proxy_host, int(proxy_port), timeout=timeout, context=ctx)
                conn.set_tunnel(host, port)
            else:
                conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=ctx)
            conn.request("GET", path, headers=headers)
        else:
            if via_proxy:
                conn = http.client.HTTPConnection(proxy_host, int(proxy_port), timeout=timeout)
                conn.request("GET", f"http://{host}:{port}{path}", headers=headers)
            else:
                conn = http.client.HTTPConnection(host, port, timeout=timeout)
                conn.request("GET", path, headers=headers)

        resp = conn.getresponse()
        body = resp.read(65536).decode("utf-8", errors="replace")
        elapsed_ms = max(1, int(round((time.perf_counter() - start) * 1000)))
        if not (200 <= resp.status < 300):
            return ExitIpInfo(ok=False, via_proxy=via_proxy, error=f"HTTP {resp.status}")
        return parse_exit_ip_response(body, via_proxy=via_proxy, latency_ms=elapsed_ms)
    except Exception as exc:
        return ExitIpInfo(ok=False, via_proxy=via_proxy, error=str(exc))
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
