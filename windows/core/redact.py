"""日志/诊断/审计预览统一打码：节点链接、密钥、订阅 URL、IPv6、JWT、私密路径永不出现。

只做文本层遮罩，不改变任何连接逻辑。打码宁可多遮，不可漏遮。
"""
from __future__ import annotations

import ipaddress
import re
from typing import Any

_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.I,
)
_URI_RE = re.compile(
    r"\b(vless|vmess|trojan|ss|ssr|hysteria2|hy2|tuic|wireguard|wg|socks5?)://[^\s\"'<>]+",
    re.I,
)
_URL_RE = re.compile(r"\bhttps?://[^\s\"'<>]+", re.I)
_BEARER_BASIC_RE = re.compile(r"(?i)\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}")
_COOKIE_HEADER_RE = re.compile(r"(?im)\b((?:Set-)?Cookie)\s*:\s*[^\r\n]+")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_QUOTED_KV_RE = re.compile(
    r"""(?i)(["']?\b(?:password|passwd|pwd|pass|token|access[_-]?token|refresh[_-]?token|secret|private[_-]?key|public[_-]?key|pbk|short[_-]?id|sid|uuid|auth|authorization|api[_-]?key|psk|obfs[_-]?password|lan[_-]?auth[_-]?pass|sni|server[_-]?name|subscription[_-]?url)\b["']?\s*[:=]\s*)(["'])([^"'\r\n]+)\2"""
)
_KV_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|pass|token|access[_-]?token|refresh[_-]?token|secret|private[_-]?key|public[_-]?key|pbk|short[_-]?id|sid|uuid|auth|authorization|api[_-]?key|psk|obfs[_-]?password|lan[_-]?auth[_-]?pass|sni|server[_-]?name|subscription[_-]?url)\b(\s*[:=]\s*)([^\s,;\"'}\]<>]+)"
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_WIN_USER_PATH_RE = re.compile(r"(?i)([A-Z]:\\Users\\)([^\\/\s\"'<>]+)")
_POSIX_USER_PATH_RE = re.compile(r"(/home/|/Users/)([^/\s\"'<>]+)")
_BRACKET_IPV6_RE = re.compile(r"\[([0-9a-fA-F:]+)\](:\d{1,5})?")
# 匹配完整及任意位置压缩 :: 的 IPv6（如 2001:4860:4860::8888 / ::1），排除纯时间戳 HH:MM:SS（由 ipaddress 二次校验）
_IPV6_CANDIDATE_RE = re.compile(
    r"(?<![0-9a-fA-F:])(?:[0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F]{0,4}(?![0-9a-fA-F:])"
)
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b")
_LONG_TOKEN_RE = re.compile(r"\b[A-Za-z0-9+/=_-]{32,}\b")
_HOSTPORT_RE = re.compile(r"\b(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}:\d{2,5}\b")

_SENSITIVE_KEYS = {
    "id", "uuid", "password", "passwd", "pwd", "pass", "secret", "token",
    "access_token", "refresh_token", "privatekey", "private_key", "publickey",
    "public_key", "pbk", "shortid", "short_id", "sid", "address", "server",
    "server_name", "sni", "host", "auth", "authorization", "api_key", "apikey",
    "key", "psk", "obfs_password", "lan_auth_pass", "cookie", "set_cookie",
    "subscription_url", "url", "uri", "link",
}

_SAFE_LOCAL_VALUES = {"127.0.0.1", "0.0.0.0", "localhost", "::1", "::"}


def _is_valid_ipv4(ip_str: str) -> bool:
    try:
        ipaddress.IPv4Address(ip_str)
        return True
    except ValueError:
        return False


def _mask_url(url: str) -> str:
    m = re.match(
        r"(https?://)(?:([^/\s:@?#]+(?::[^/\s@?#]*)?)@)?(\[[^\]]+\]|[^/\s:?#]+)(?::\d+)?(?:[/?#].*)?$",
        url,
        re.I,
    )
    if not m:
        return "***"
    scheme, userinfo, host = m.group(1), m.group(2), m.group(3)
    host_lower = host.lower().strip("[]")
    if host_lower in _SAFE_LOCAL_VALUES:
        return f"{scheme}{host}/***"
    # 遮罩带凭据 URL 的 userinfo；若 host 为 IP 也遮罩
    if _is_valid_ipv4(host_lower):
        parts = host_lower.split(".")
        masked_host = f"{parts[0]}.{parts[1]}.*.*"
    elif ":" in host_lower:
        masked_host = "[****:****]"
    else:
        masked_host = host
    if userinfo:
        return f"{scheme}***@{masked_host}/***"
    return f"{scheme}{masked_host}/***"


def _mask_ipv4(m: re.Match) -> str:
    s = m.group(0)
    host_part, _, port_part = s.partition(":")
    if not _is_valid_ipv4(host_part):
        return s
    if host_part in {"127.0.0.1", "0.0.0.0"}:
        return s  # 本机回环不是秘密，保留便于诊断端口
    parts = host_part.split(".")
    masked = f"{parts[0]}.{parts[1]}.*.*"
    return f"{masked}:{port_part}" if port_part else masked


def _mask_ipv6_addr(addr: str) -> str | None:
    try:
        ip = ipaddress.IPv6Address(addr)
    except ValueError:
        return None
    if ip.is_loopback or ip.is_unspecified:
        return addr
    exploded = ip.exploded.split(":")
    return f"{exploded[0]}:{exploded[1]}:****:****"


def _mask_bracket_ipv6(m: re.Match) -> str:
    addr = m.group(1)
    port = m.group(2) or ""
    masked = _mask_ipv6_addr(addr)
    if masked is None:
        return m.group(0)
    return f"[{masked}]{port}"


def _mask_bare_ipv6(m: re.Match) -> str:
    s = m.group(0)
    # 避免误伤 HH:MM:SS（如 12:34:56）等不含 :: 且只有 2 个冒号的时间戳
    if "::" not in s and s.count(":") < 3:
        return s
    masked = _mask_ipv6_addr(s)
    return masked if masked is not None else s


def _mask_quoted_kv(m: re.Match) -> str:
    prefix, quote, val = m.group(1), m.group(2), m.group(3)
    if val.strip() in _SAFE_LOCAL_VALUES or val.strip() == "***":
        return m.group(0)
    return f"{prefix}{quote}***{quote}"


def _mask_kv(m: re.Match) -> str:
    key, sep, val = m.group(1), m.group(2), m.group(3)
    if val.strip() in _SAFE_LOCAL_VALUES or val.strip() == "***":
        return m.group(0)
    return f"{key}{sep}***"


def redact_text(text: str) -> str:
    """遮罩一段任意文本中的敏感信息（日志行、错误信息、诊断文本）。"""
    if not text:
        return text
    out = _PEM_BLOCK_RE.sub("***-private-key-***", text)
    out = _URI_RE.sub(lambda m: f"{m.group(1).lower()}://***", out)
    out = _URL_RE.sub(lambda m: _mask_url(m.group(0)), out)
    out = _BEARER_BASIC_RE.sub(lambda m: f"{m.group(1)} ***", out)
    out = _COOKIE_HEADER_RE.sub(lambda m: f"{m.group(1)}: ***", out)
    out = _JWT_RE.sub("***-jwt-***", out)
    out = _QUOTED_KV_RE.sub(_mask_quoted_kv, out)
    out = _KV_RE.sub(_mask_kv, out)
    out = _UUID_RE.sub("***-uuid-***", out)
    out = _EMAIL_RE.sub("***@***", out)
    out = _WIN_USER_PATH_RE.sub(r"\1***", out)
    out = _POSIX_USER_PATH_RE.sub(r"\1***", out)
    out = _HOSTPORT_RE.sub("***:***", out)
    out = _BRACKET_IPV6_RE.sub(_mask_bracket_ipv6, out)
    out = _IPV6_CANDIDATE_RE.sub(_mask_bare_ipv6, out)
    out = _IPV4_RE.sub(_mask_ipv4, out)
    out = _LONG_TOKEN_RE.sub("***", out)
    return out


def audit_redaction(text: str) -> list[str]:
    """脱敏自检：扫描文本是否仍残留未遮罩的高危敏感特征，返回命中的类别列表（空即通过）。"""
    if not text:
        return []
    findings: list[str] = []
    if _PEM_BLOCK_RE.search(text):
        findings.append("pem_private_key")
    for m in _URI_RE.finditer(text):
        if not m.group(0).endswith("://***"):
            findings.append("proxy_uri")
            break
    if _JWT_RE.search(text):
        findings.append("jwt")
    if _BEARER_BASIC_RE.search(text):
        findings.append("auth_header")
    if _UUID_RE.search(text):
        findings.append("uuid")
    if _EMAIL_RE.search(text):
        findings.append("email")
    for m in _WIN_USER_PATH_RE.finditer(text):
        if m.group(2) != "***":
            findings.append("win_user_path")
            break
    for m in _IPV4_RE.finditer(text):
        host = m.group(0).split(":")[0]
        if _is_valid_ipv4(host) and host not in {"127.0.0.1", "0.0.0.0"}:
            findings.append("ipv4")
            break
    for m in _IPV6_CANDIDATE_RE.finditer(text):
        s = m.group(0)
        if "::" not in s and s.count(":") < 3:
            continue
        if _mask_ipv6_addr(s) not in (None, s):
            findings.append("ipv6")
            break
    return findings


def contains_sensitive_data(text: str) -> bool:
    """快捷布尔判定：文本是否存在未脱敏的高危敏感信息。"""
    return bool(audit_redaction(text))


def redact_obj(obj: Any) -> Any:
    """递归遮罩 dict/list 中的敏感键（运行时配置审计预览与诊断报告用）。"""
    if isinstance(obj, dict):
        result = {}
        for k, v in obj.items():
            key = str(k).strip().lower().replace("-", "_")
            if key in _SENSITIVE_KEYS and isinstance(v, (str, int, float)) and str(v):
                # 本机监听地址保留，其余一律遮罩
                result[k] = v if str(v) in _SAFE_LOCAL_VALUES else "***"
            else:
                result[k] = redact_obj(v)
        return result
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj
