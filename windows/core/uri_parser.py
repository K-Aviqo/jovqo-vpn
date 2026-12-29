"""JOVQO VPN v4.0 多协议 URI 离线解析、序列化与剪贴板智能批量导入。

支持 6 大国际通用开源协议链接格式（100% 本地离线解析，绝不联网）：
- vless://       (VLESS + REALITY + Vision / TLS)
- vmess://       (V2RayN 标准 Base64 JSON)
- trojan://      (Trojan + TLS / WS / gRPC)
- ss://          (Shadowsocks SIP002 & Legacy Base64)
- hy2:// / hysteria2://  (Hysteria2)
- tuic://        (TUIC v5)
"""

from __future__ import annotations

import base64
import json
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse

from core.models import ProtocolType, ProxyNode


SUPPORTED_SCHEMES = ("vless://", "vmess://", "trojan://", "ss://", "hy2://", "hysteria2://", "tuic://")


class ProxyUriError(ValueError):
    """节点 URI 格式无效。"""


def _b64_decode_str(raw: str) -> str:
    compact = "".join(raw.strip().lstrip("\ufeff").split())
    if not compact:
        raise ProxyUriError("Base64 内容为空")
    # 必须先将 URL-safe 的 -/_ 归一化为 +//，否则标准 b64decode 会静默丢弃 -/_ 导致字节错位乱码！
    normalized = compact.replace("-", "+").replace("_", "/")
    rem = len(normalized) % 4
    if rem == 1:
        raise ProxyUriError("Base64 长度无效")
    padded = normalized + ("=" * ((4 - rem) % 4))
    try:
        return base64.b64decode(padded.encode("ascii"), validate=True).decode("utf-8", errors="replace")
    except Exception as exc:
        raise ProxyUriError("Base64 解码失败") from exc


def _parse_vless(raw: str) -> ProxyNode:
    parsed = urlparse(raw)
    user_uuid = unquote(parsed.username or "").strip()
    host = (parsed.hostname or "").strip()
    port = parsed.port
    if not user_uuid or not host or port is None:
        raise ProxyUriError("VLESS 链接缺少 UUID、主机或端口")

    params = parse_qs(parsed.query, keep_blank_values=True)
    gp = lambda k, d="": unquote(params[k][0]).strip() if k in params and params[k] else d
    remark = unquote(parsed.fragment or "").strip() or f"{host}:{port}"

    network = gp("type", "tcp").lower() or "tcp"
    public_key = gp("pbk", "")
    # security 缺省：带 pbk 视为 reality，否则 none（ws+tls 等链接均显式携带 security）
    security = gp("security", "reality" if public_key else "none").lower() or "none"
    # flow 缺省：仅 tcp/raw+reality 默认 Vision；ws/grpc/tls 无 flow 时保持为空
    flow = gp("flow", "")
    if not flow and network in {"tcp", "raw"} and security == "reality":
        flow = "xtls-rprx-vision"
    if network not in {"tcp", "raw"}:
        flow = ""
    node = ProxyNode(
        name=remark,
        protocol=ProtocolType.VLESS.value,
        address=host,
        port=port,
        uuid=user_uuid,
        flow=flow,
        # encryption 可能是 mlkem768x25519plus.* 长参数（含大小写敏感密钥），严禁 lower()
        encryption=gp("encryption", "none") or "none",
        network=network,
        security=security,
        server_name=gp("sni", ""),
        fingerprint=gp("fp", "chrome").lower() or "chrome",
        public_key=public_key,
        short_id=gp("sid", ""),
        spider_x=gp("spx", "/") or "/",
        alpn=gp("alpn", ""),
        ws_path=gp("path", "/") or "/",
        ws_host=gp("host", "") or gp("sni", ""),
        grpc_service_name=gp("serviceName", ""),
    )
    errs = node.validate()
    if errs:
        raise ProxyUriError("；".join(errs))
    return node


def _parse_vmess(raw: str) -> ProxyNode:
    payload = raw[len("vmess://"):].strip()
    try:
        data = json.loads(_b64_decode_str(payload))
    except json.JSONDecodeError as exc:
        raise ProxyUriError("VMess JSON 解析失败") from exc
    if not isinstance(data, dict):
        raise ProxyUriError("VMess 配置格式无效")

    host = str(data.get("add") or "").strip()
    port = int(data.get("port") or 0)
    user_uuid = str(data.get("id") or "").strip()
    remark = str(data.get("ps") or f"{host}:{port}").strip()

    node = ProxyNode(
        name=remark,
        protocol=ProtocolType.VMESS.value,
        address=host,
        port=port,
        uuid=user_uuid,
        alter_id=int(data.get("aid") or 0),
        vmess_security=str(data.get("scy") or "auto"),
        network=str(data.get("net") or "tcp").lower(),
        security=str(data.get("tls") or "none").lower() or "none",
        server_name=str(data.get("sni") or data.get("host") or ""),
        fingerprint=str(data.get("fp") or "chrome"),
        ws_path=str(data.get("path") or "/"),
        ws_host=str(data.get("host") or ""),
        grpc_service_name=str(data.get("path") or ""),
        alpn=str(data.get("alpn") or ""),
        flow="",
        public_key="",
        short_id="",
    )
    errs = node.validate()
    if errs:
        raise ProxyUriError("；".join(errs))
    return node


def _parse_trojan(raw: str) -> ProxyNode:
    parsed = urlparse(raw)
    password = unquote(parsed.username or "").strip()
    host = (parsed.hostname or "").strip()
    port = parsed.port
    if not password or not host or port is None:
        raise ProxyUriError("Trojan 链接缺少密码、主机或端口")

    params = parse_qs(parsed.query, keep_blank_values=True)
    gp = lambda k, d="": unquote(params[k][0]).strip() if k in params and params[k] else d
    remark = unquote(parsed.fragment or "").strip() or f"{host}:{port}"

    node = ProxyNode(
        name=remark,
        protocol=ProtocolType.TROJAN.value,
        address=host,
        port=port,
        uuid="",
        password=password,
        network=gp("type", "tcp").lower(),
        security=gp("security", "tls").lower() or "tls",
        server_name=gp("sni", host),
        fingerprint=gp("fp", "chrome") or "chrome",
        alpn=gp("alpn", ""),
        ws_path=gp("path", "/"),
        ws_host=gp("host", ""),
        grpc_service_name=gp("serviceName", ""),
        allow_insecure=gp("allowInsecure", "0") in {"1", "true", "True"},
        flow="",
        public_key="",
        short_id="",
    )
    errs = node.validate()
    if errs:
        raise ProxyUriError("；".join(errs))
    return node


def _parse_shadowsocks(raw: str) -> ProxyNode:
    body = raw[len("ss://"):].strip()
    remark = ""
    if "#" in body:
        body, frag = body.split("#", 1)
        remark = unquote(frag).strip()
    if "?" in body:
        body, _query = body.split("?", 1)

    if "@" in body:
        userinfo, hostport = body.rsplit("@", 1)
        userinfo_unq = unquote(userinfo)
        if ":" not in userinfo_unq:
            userinfo = _b64_decode_str(userinfo_unq)
        else:
            userinfo = userinfo_unq
    else:
        decoded = _b64_decode_str(unquote(body))
        if "@" not in decoded:
            raise ProxyUriError("Shadowsocks 链接缺少 @ 分隔符")
        userinfo, hostport = decoded.rsplit("@", 1)

    if ":" not in userinfo:
        raise ProxyUriError("Shadowsocks 链接缺少 method:password")
    method, password = userinfo.split(":", 1)

    parsed_hp = urlparse(f"ss://{hostport}")
    host = (parsed_hp.hostname or "").strip()
    port = parsed_hp.port
    if not host or port is None:
        raise ProxyUriError("Shadowsocks 链接缺少服务器地址或端口")

    node = ProxyNode(
        name=remark or f"{host}:{port}",
        protocol=ProtocolType.SHADOWSOCKS.value,
        address=host,
        port=port,
        uuid="",
        password=unquote(password).strip(),
        method=unquote(method).strip(),
        network="tcp",
        security="none",
        server_name="",
        flow="",
        public_key="",
        short_id="",
    )
    errs = node.validate()
    if errs:
        raise ProxyUriError("；".join(errs))
    return node


def _parse_hysteria2(raw: str) -> ProxyNode:
    normalized = "hysteria2://" + raw.split("://", 1)[1]
    parsed = urlparse(normalized)
    password = unquote(parsed.username or "").strip()
    host = (parsed.hostname or "").strip()
    port = parsed.port or 443
    if not password or not host:
        raise ProxyUriError("Hysteria2 链接缺少密码或服务器地址")

    params = parse_qs(parsed.query, keep_blank_values=True)
    gp = lambda k, d="": unquote(params[k][0]).strip() if k in params and params[k] else d
    remark = unquote(parsed.fragment or "").strip() or f"{host}:{port}"

    node = ProxyNode(
        name=remark,
        protocol=ProtocolType.HYSTERIA2.value,
        address=host,
        port=port,
        uuid="",
        password=password,
        network="udp",
        security="tls",
        server_name=gp("sni", host),
        obfs=gp("obfs", ""),
        obfs_password=gp("obfs-password", ""),
        allow_insecure=gp("insecure", "0") in {"1", "true", "True"},
        flow="",
        public_key="",
        short_id="",
    )
    errs = node.validate()
    if errs:
        raise ProxyUriError("；".join(errs))
    return node


def _parse_tuic(raw: str) -> ProxyNode:
    parsed = urlparse(raw)
    user_uuid = unquote(parsed.username or "").strip()
    password = unquote(parsed.password or "").strip()
    host = (parsed.hostname or "").strip()
    port = parsed.port or 443
    if not user_uuid or not password or not host:
        raise ProxyUriError("TUIC 链接缺少 UUID、密码或服务器地址")

    params = parse_qs(parsed.query, keep_blank_values=True)
    gp = lambda k, d="": unquote(params[k][0]).strip() if k in params and params[k] else d
    remark = unquote(parsed.fragment or "").strip() or f"{host}:{port}"

    node = ProxyNode(
        name=remark,
        protocol=ProtocolType.TUIC.value,
        address=host,
        port=port,
        uuid=user_uuid,
        password=password,
        network="udp",
        security="tls",
        server_name=gp("sni", host),
        alpn=gp("alpn", "h3"),
        congestion_control=gp("congestion_control", "bbr"),
        udp_relay_mode=gp("udp_relay_mode", "native"),
        allow_insecure=gp("allow_insecure", "0") in {"1", "true", "True"},
        flow="",
        public_key="",
        short_id="",
    )
    errs = node.validate()
    if errs:
        raise ProxyUriError("；".join(errs))
    return node


def parse_proxy_uri(uri: str) -> ProxyNode:
    """自动识别并解析 6 大标准协议分享链接。"""
    raw = uri.strip()
    if not raw:
        raise ProxyUriError("链接不能为空")
    low = raw.lower()
    try:
        if low.startswith("vless://"):
            return _parse_vless(raw)
        if low.startswith("vmess://"):
            return _parse_vmess(raw)
        if low.startswith("trojan://"):
            return _parse_trojan(raw)
        if low.startswith("ss://"):
            return _parse_shadowsocks(raw)
        if low.startswith(("hy2://", "hysteria2://")):
            return _parse_hysteria2(raw)
        if low.startswith("tuic://"):
            return _parse_tuic(raw)
    except ProxyUriError:
        raise
    except ValueError as exc:
        raise ProxyUriError(f"链接字段格式错误：{exc}") from exc
    raise ProxyUriError("不支持的链接协议（支持 vless/vmess/trojan/ss/hy2/tuic）")


def build_proxy_uri(node: ProxyNode) -> str:
    """将任意支持协议的 ProxyNode 序列化为标准分享链接（供复制与离线二维码生成）。"""
    proto = node.get_protocol()
    host = node.address.strip()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    frag = quote(node.name.strip() or f"{node.address}:{node.port}", safe="")

    if proto == ProtocolType.VLESS:
        q: list[tuple[str, str]] = [("encryption", node.encryption or "none")]
        if node.flow.strip():
            q.append(("flow", node.flow.strip()))
        q.extend([("security", node.security or "reality"), ("type", node.network or "tcp")])
        if node.server_name.strip():
            q.append(("sni", node.server_name.strip()))
        if node.fingerprint.strip():
            q.append(("fp", node.fingerprint.strip()))
        if node.security == "reality":
            q.append(("pbk", node.public_key.strip()))
            if node.short_id.strip():
                q.append(("sid", node.short_id.strip()))
            if node.spider_x.strip():
                q.append(("spx", node.spider_x.strip()))
        if node.network == "ws":
            q.extend([("path", node.ws_path or "/"), ("host", node.ws_host or "")])
        elif node.network == "grpc" and node.grpc_service_name:
            q.append(("serviceName", node.grpc_service_name))
        return f"vless://{node.uuid.strip()}@{host}:{node.port}?{urlencode(q)}#{frag}"

    if proto == ProtocolType.VMESS:
        obj = {
            "v": "2",
            "ps": node.name,
            "add": node.address,
            "port": str(node.port),
            "id": node.uuid,
            "aid": str(node.alter_id),
            "scy": node.vmess_security or "auto",
            "net": node.network or "tcp",
            "type": "none",
            "host": node.ws_host,
            "path": node.ws_path if node.network == "ws" else node.grpc_service_name,
            "tls": "tls" if node.security == "tls" else "",
            "sni": node.server_name,
            "alpn": node.alpn,
            "fp": node.fingerprint,
        }
        b64 = base64.b64encode(json.dumps(obj, ensure_ascii=False).encode("utf-8")).decode("ascii")
        return f"vmess://{b64}"

    if proto == ProtocolType.TROJAN:
        q = [("security", node.security or "tls"), ("type", node.network or "tcp")]
        if node.server_name.strip():
            q.append(("sni", node.server_name.strip()))
        if node.fingerprint.strip():
            q.append(("fp", node.fingerprint.strip()))
        if node.network == "ws":
            q.extend([("path", node.ws_path or "/"), ("host", node.ws_host or "")])
        elif node.network == "grpc" and node.grpc_service_name:
            q.append(("serviceName", node.grpc_service_name))
        if node.allow_insecure:
            q.append(("allowInsecure", "1"))
        return f"trojan://{quote(node.password.strip(), safe='')}@{host}:{node.port}?{urlencode(q)}#{frag}"

    if proto == ProtocolType.SHADOWSOCKS:
        cred = base64.urlsafe_b64encode(f"{node.method}:{node.password}".encode("utf-8")).decode("ascii").rstrip("=")
        return f"ss://{cred}@{host}:{node.port}#{frag}"

    if proto == ProtocolType.HYSTERIA2:
        q = []
        if node.server_name.strip():
            q.append(("sni", node.server_name.strip()))
        if node.obfs.strip():
            q.append(("obfs", node.obfs.strip()))
            if node.obfs_password.strip():
                q.append(("obfs-password", node.obfs_password.strip()))
        if node.allow_insecure:
            q.append(("insecure", "1"))
        qs = f"?{urlencode(q)}" if q else ""
        return f"hy2://{quote(node.password.strip(), safe='')}@{host}:{node.port}{qs}#{frag}"

    if proto == ProtocolType.TUIC:
        q = [
            ("congestion_control", node.congestion_control or "bbr"),
            ("udp_relay_mode", node.udp_relay_mode or "native"),
        ]
        if node.server_name.strip():
            q.append(("sni", node.server_name.strip()))
        if node.alpn.strip():
            q.append(("alpn", node.alpn.strip()))
        if node.allow_insecure:
            q.append(("allow_insecure", "1"))
        return f"tuic://{node.uuid.strip()}:{quote(node.password.strip(), safe='')}@{host}:{node.port}?{urlencode(q)}#{frag}"

    raise ProxyUriError(f"无法序列化协议：{proto}")


def parse_clipboard_nodes(text: str, subscription_id: str = "") -> tuple[list[ProxyNode], int]:
    """智能解析剪贴板或订阅文本（自动兼容 Base64 订阅串与多行混合协议链接），并去重。"""
    cleaned = text.strip()
    if not cleaned:
        return [], 0

    if not any(s in cleaned.lower() for s in SUPPORTED_SCHEMES):
        try:
            decoded = _b64_decode_str(cleaned)
            if any(s in decoded.lower() for s in SUPPORTED_SCHEMES):
                cleaned = decoded
        except ProxyUriError:
            pass

    nodes: list[ProxyNode] = []
    seen_keys: set[tuple[str, str, int, str, str]] = set()
    skipped = 0

    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if not line.lower().startswith(SUPPORTED_SCHEMES):
            skipped += 1
            continue
        try:
            node = parse_proxy_uri(line)
            node.subscription_id = subscription_id
            dedup_key = (node.protocol, node.address.lower(), node.port, node.uuid, node.password)
            if dedup_key not in seen_keys:
                seen_keys.add(dedup_key)
                nodes.append(node)
        except ProxyUriError:
            skipped += 1

    return nodes, skipped
