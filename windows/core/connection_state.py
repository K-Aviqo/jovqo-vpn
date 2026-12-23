"""连接状态机与人话失败原因（纯逻辑，可单测）。

状态只有五种：未连接 / 连接中 / 已连接 / 重连中 / 失败。
界面、托盘、系统代理、核心进程都以同一状态为准，不许假装已连接。
"""
from __future__ import annotations

from enum import Enum


class ConnectionState(str, Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
    FAILED = "failed"

    @property
    def label(self) -> str:
        return {
            ConnectionState.DISCONNECTED: "未连接",
            ConnectionState.CONNECTING: "连接中",
            ConnectionState.CONNECTED: "已连接",
            ConnectionState.RECONNECTING: "重连中",
            ConnectionState.FAILED: "连接失败",
        }[self]


# 错误码对照表：客服/自己看一眼就知道下一步
FAILURE_TABLE: dict[str, tuple[str, str]] = {
    "E_PORT": ("本地端口被占用", "到「偏好设置」换一个 HTTP/SOCKS 端口，或关掉占用端口的程序后重试。"),
    "E_TIMEOUT": ("节点连接超时", "节点可能已失效或被封锁，先测速，换备用节点或更新订阅。"),
    "E_SUB": ("订阅失效或内容无效", "检查订阅链接是否过期，重新更新订阅；旧节点不会被清空。"),
    "E_TUN": ("TUN 虚拟网卡未起来", "确认以管理员身份运行且 wintun.dll 存在，或先关 TUN 用系统代理模式。"),
    "E_DNS": ("DNS 解析异常", "检查 DNS 防泄漏设置与远程 DNS 地址，或换国内直连模式重试。"),
    "E_CORE": ("核心进程启动失败", "核心文件缺失或配置无效，看实时日志最后一行，或换一个节点重试。"),
    "E_NODE": ("节点配置无效", "节点参数不完整，重新导入节点链接或编辑补全。"),
    "E_UNKNOWN": ("连接失败", "看实时日志最后一行，把一键诊断发给维护者排查。"),
}


def humanize_failure(raw: str) -> tuple[str, str, str]:
    """把原始错误归类为 (错误码, 人话原因, 下一步建议)。"""
    text = (raw or "").lower()
    rules: list[tuple[str, tuple[str, ...]]] = [
        ("E_PORT", ("端口", "address already in use", "bind", "占用")),
        ("E_TUN", ("tun", "wintun", "虚拟网卡", "管理员")),
        ("E_SUB", ("订阅", "subscription", "http 401", "http 403", "http 404")),
        ("E_DNS", ("dns", "解析", "name resolution", "getaddrinfo")),
        ("E_TIMEOUT", ("超时", "timeout", "timed out", "deadline")),
        ("E_NODE", ("节点配置", "占位符", "未选择节点", "invalid node")),
        ("E_CORE", ("核心", "xray", "sing-box", "未找到", "启动")),
    ]
    for code, keys in rules:
        if any(k in text for k in keys):
            title, advice = FAILURE_TABLE[code]
            return code, title, advice
    title, advice = FAILURE_TABLE["E_UNKNOWN"]
    return "E_UNKNOWN", title, advice
