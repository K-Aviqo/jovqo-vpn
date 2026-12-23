"""节点订阅链接拉取与多协议解析模块（支持 VLESS/VMess/Trojan/SS/Hysteria2/TUIC，仅手动触发）。"""

from __future__ import annotations

from dataclasses import dataclass
import http.client
import ssl
from urllib.parse import urljoin, urlparse

from core.models import ProxyNode
from core.uri_parser import parse_clipboard_nodes


MAX_SUBSCRIPTION_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 3


class SubscriptionError(RuntimeError):
    """节点订阅拉取或解析异常。"""


@dataclass
class SubscriptionParseResult:
    nodes: list[ProxyNode]
    skipped_count: int
    total_lines: int


def parse_subscription_content(raw_text: str, subscription_id: str = "") -> SubscriptionParseResult:
    nodes, skipped = parse_clipboard_nodes(raw_text, subscription_id=subscription_id)
    return SubscriptionParseResult(nodes=nodes, skipped_count=skipped, total_lines=len(nodes) + skipped)


def fetch_subscription_text(
    url: str,
    proxy_host: str | None = None,
    proxy_port: int | None = None,
    timeout: float = 10.0,
) -> str:
    current_url = url.strip()
    for _ in range(MAX_REDIRECTS + 1):
        parsed = urlparse(current_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise SubscriptionError("订阅链接必须为合法的 http:// 或 https:// 地址")

        host = parsed.hostname
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        headers = {
            "Host": f"{host}:{port}" if parsed.port else host,
            "User-Agent": "JOVQO-VPN/4.0",
            "Accept": "text/plain,*/*",
            "Connection": "close",
        }

        conn: http.client.HTTPConnection | None = None
        try:
            use_proxy = bool(proxy_host and proxy_port)
            if parsed.scheme == "https":
                ctx = ssl.create_default_context()
                if use_proxy:
                    conn = http.client.HTTPSConnection(proxy_host, int(proxy_port), timeout=timeout, context=ctx)
                    conn.set_tunnel(host, port)
                else:
                    conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=ctx)
                conn.request("GET", path, headers=headers)
            else:
                if use_proxy:
                    conn = http.client.HTTPConnection(proxy_host, int(proxy_port), timeout=timeout)
                    conn.request("GET", f"http://{host}:{port}{path}", headers=headers)
                else:
                    conn = http.client.HTTPConnection(host, port, timeout=timeout)
                    conn.request("GET", path, headers=headers)

            resp = conn.getresponse()
            if resp.status in {301, 302, 303, 307, 308}:
                location = resp.getheader("Location")
                resp.read(1024)
                if not location:
                    raise SubscriptionError(f"订阅服务器返回 {resp.status} 但缺少 Location")
                current_url = urljoin(current_url, location)
                continue

            if not (200 <= resp.status < 300):
                raise SubscriptionError(f"订阅请求失败：HTTP {resp.status}")

            body = resp.read(MAX_SUBSCRIPTION_BYTES + 1)
            if len(body) > MAX_SUBSCRIPTION_BYTES:
                raise SubscriptionError("订阅内容超过 2 MB 安全上限，已中止解析")
            return body.decode("utf-8", errors="replace")
        except SubscriptionError:
            raise
        except Exception as exc:
            raise SubscriptionError(f"订阅请求失败：{exc}") from exc
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    raise SubscriptionError("订阅重定向次数过多")
