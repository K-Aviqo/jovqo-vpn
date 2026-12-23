"""向后兼容封装：将 vless_uri 接口转发至统一多协议 core/uri_parser.py。"""

from __future__ import annotations

from core.models import ProxyNode
from core.uri_parser import ProxyUriError, build_proxy_uri, parse_proxy_uri


VlessUriError = ProxyUriError


def parse_vless_uri(uri: str) -> ProxyNode:
    if not uri.strip().lower().startswith("vless://"):
        raise VlessUriError("仅支持 vless:// 开头的标准链接")
    return parse_proxy_uri(uri)


def build_vless_uri(node: ProxyNode) -> str:
    return build_proxy_uri(node)
