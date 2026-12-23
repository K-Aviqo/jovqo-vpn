"""日志/诊断/审计预览统一打码：节点链接、密钥、订阅 URL 永不出现。

只做文本层遮罩，不改变任何连接逻辑。打码宁可多遮，不可漏遮。
"""
from __future__ import annotations

import re
from typing import Any

_URI_RE = re.compile(r"\b(vless|vmess|trojan|ss|hysteria2|hy2|tuic)://[^\s\"'<>]+", re.I)
_URL_RE = re.compile(r"\bhttps?://[^\s\"'<>]+", re.I)
_UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d{1,5})?\b")
_KV_RE = re.compile(
    r"(?i)\b(password|passwd|pwd|token|secret|private[_-]?key|public[_-]?key|short[_-]?id|uuid|auth|authorization|api[_-]?key)\b(\s*[:=]\s*)[^\s,;\"']+"
)
_LONG_TOKEN_RE = re.compile(r"\b[A-Za-z0-9+/=_-]{32,}\b")
_HOSTPORT_RE = re.compile(r"\b(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}:\d{2,5}\b")

_SENSITIVE_KEYS = {
    "id", "uuid", "password", "passwd", "pwd", "pass", "secret", "token",
    "privatekey", "private_key", "publickey", "public_key", "shortid",
    "short_id", "address", "server", "server_name", "sni", "host",
    "auth", "authorization", "api_key", "apikey", "key", "psk",
    "subscription_url", "url", "uri", "link",
}


def redact_text(text: str) -> str:
    """遮罩一段任意文本中的敏感信息（日志行、错误信息、诊断文本）。"""
    if not text:
        return text
    out = _URI_RE.sub(lambda m: f"{m.group(1).lower()}://***", text)
    out = _URL_RE.sub(lambda m: _mask_url(m.group(0)), out)
    out = _KV_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}***", out)
    out = _UUID_RE.sub("***-uuid-***", out)
    out = _HOSTPORT_RE.sub("***:***", out)
    out = _IPV4_RE.sub(_mask_ipv4, out)
    out = _LONG_TOKEN_RE.sub("***", out)
    return out


def _mask_url(url: str) -> str:
    m = re.match(r"(https?://)([^/\s:?#]+)(?::\d+)?(?:[/?#].*)?$", url, re.I)
    if not m:
        return "***"
    return f"{m.group(1)}{m.group(2)}/***"


def _mask_ipv4(m: re.Match) -> str:
    s = m.group(0)
    if s.startswith("127.0.0.1") or s.startswith("0.0.0.0"):
        return s  # 本机回环不是秘密，保留便于诊断端口
    parts = s.split(":")[0].split(".")
    return f"{parts[0]}.{parts[1]}.*.*"


def redact_obj(obj: Any) -> Any:
    """递归遮罩 dict/list 中的敏感键（运行时配置审计预览用）。"""
    if isinstance(obj, dict):
        result = {}
        for k, v in obj.items():
            key = str(k).strip().lower().replace("-", "_")
            if key in _SENSITIVE_KEYS and isinstance(v, (str, int, float)) and str(v):
                # 本机监听地址保留，其余一律遮罩
                result[k] = v if str(v) in {"127.0.0.1", "0.0.0.0", "localhost"} else "***"
            else:
                result[k] = redact_obj(v)
        return result
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    if isinstance(obj, str):
        return redact_text(obj)
    return obj
