"""规则订阅拉取与多格式解析器（Surge / Shadowrocket / Clash Rule-Provider 兼容）。

安全与审计要点：
- 仅在用户主动点击「更新规则订阅」时发起请求，绝不后台静默联网。
- 限制单份规则文件上限 4 MB，避免恶意超大文件消耗内存。
- 解析结果转换为标准 Xray routing domain/ip 条目并缓存至本地 config/rules_cache/。
"""

from __future__ import annotations

from dataclasses import dataclass
import http.client
import ipaddress
import ssl
from urllib.parse import urljoin, urlparse


MAX_RULE_BYTES = 4 * 1024 * 1024
MAX_REDIRECTS = 3


class RuleSubscriptionError(RuntimeError):
    """规则订阅拉取或解析异常。"""


@dataclass
class ParsedRulesResult:
    domains: list[str]
    ips: list[str]
    skipped_lines: int


def _is_valid_ip_or_cidr(value: str) -> bool:
    try:
        ipaddress.ip_network(value.strip(), strict=False)
        return True
    except ValueError:
        return False


def _clean_yaml_item(line: str) -> str:
    text = line.strip()
    if text.startswith("- "):
        text = text[2:].strip()
    if (text.startswith("'") and text.endswith("'")) or (text.startswith('"') and text.endswith('"')):
        text = text[1:-1].strip()
    return text


def parse_rule_list_content(raw_text: str) -> ParsedRulesResult:
    """解析 Surge / Shadowrocket / Clash Classical / Clash YAML payload / 纯域名与 CIDR 列表。"""
    domains: list[str] = []
    ips: list[str] = []
    seen_domains: set[str] = set()
    seen_ips: set[str] = set()
    skipped = 0

    def add_domain(rule: str) -> None:
        if rule and rule not in seen_domains:
            seen_domains.add(rule)
            domains.append(rule)

    def add_ip(rule: str) -> None:
        if rule and rule not in seen_ips:
            seen_ips.add(rule)
            ips.append(rule)

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//") or line.startswith(";"):
            continue
        if line.lower() in {"payload:", "rules:"}:
            continue

        item = _clean_yaml_item(line)
        if not item:
            continue

        # 1. Surge / Shadowrocket / Clash Classical 逗号规则
        if "," in item:
            parts = [p.strip() for p in item.split(",")]
            rule_type = parts[0].upper()
            target = parts[1] if len(parts) > 1 else ""
            if not target:
                skipped += 1
                continue

            if rule_type == "DOMAIN":
                add_domain(f"full:{target}")
            elif rule_type == "DOMAIN-SUFFIX":
                add_domain(f"domain:{target.lstrip('.')}")
            elif rule_type == "DOMAIN-KEYWORD":
                add_domain(f"keyword:{target}")
            elif rule_type in {"IP-CIDR", "IP-CIDR6"}:
                if _is_valid_ip_or_cidr(target):
                    add_ip(target)
                else:
                    skipped += 1
            else:
                skipped += 1
            continue

        # 2. Clash 域名通配格式 '+.example.com' / '.example.com'
        if item.startswith("+.") or item.startswith("*."):
            host = item[2:].strip()
            if host:
                add_domain(f"domain:{host}")
            else:
                skipped += 1
            continue
        if item.startswith("."):
            host = item[1:].strip()
            if host:
                add_domain(f"domain:{host}")
            else:
                skipped += 1
            continue

        # 3. 纯 IP / CIDR
        if _is_valid_ip_or_cidr(item):
            add_ip(item)
            continue

        # 4. 已带 Xray 前缀或纯域名
        if item.startswith(("domain:", "full:", "keyword:", "regexp:", "geosite:")):
            add_domain(item)
        elif "." in item and " " not in item and "/" not in item:
            add_domain(f"domain:{item}")
        else:
            skipped += 1

    return ParsedRulesResult(domains=domains, ips=ips, skipped_lines=skipped)


def fetch_rule_subscription_text(
    url: str,
    proxy_host: str | None = None,
    proxy_port: int | None = None,
    timeout: float = 12.0,
) -> str:
    """仅在用户手动触发时拉取规则订阅文本（可选经本机 Xray HTTP 代理）。"""
    current_url = url.strip()
    for _ in range(MAX_REDIRECTS + 1):
        parsed = urlparse(current_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise RuleSubscriptionError("规则订阅链接必须为合法的 http:// 或 https:// 地址")

        host = parsed.hostname
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        headers = {
            "Host": f"{host}:{port}" if parsed.port else host,
            "User-Agent": "JOVQO-VPN/3.0",
            "Accept": "text/plain,text/yaml,*/*",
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
                    raise RuleSubscriptionError(f"规则源返回 {resp.status} 但缺少 Location")
                current_url = urljoin(current_url, location)
                continue

            if not (200 <= resp.status < 300):
                raise RuleSubscriptionError(f"规则订阅拉取失败：HTTP {resp.status}")

            body = resp.read(MAX_RULE_BYTES + 1)
            if len(body) > MAX_RULE_BYTES:
                raise RuleSubscriptionError("规则文件超过 4 MB 安全上限，已中止")
            return body.decode("utf-8", errors="replace")
        except RuleSubscriptionError:
            raise
        except Exception as exc:
            raise RuleSubscriptionError(f"规则订阅拉取失败：{exc}") from exc
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    raise RuleSubscriptionError("规则订阅重定向次数过多")
