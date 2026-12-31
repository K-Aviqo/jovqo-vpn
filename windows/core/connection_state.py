"""连接状态机与人话失败原因（纯逻辑，线程安全，可单测）。

状态只有五种：未连接 / 连接中 / 已连接 / 重连中 / 失败。
界面、托盘、系统代理、核心进程都以同一状态机为准，不许假装已连接、不许非法跳变或过期回调覆盖新会话。
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import threading
from typing import Callable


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


class ConnectionEvent(str, Enum):
    CONNECT_REQUESTED = "connect_requested"
    CORE_READY = "core_ready"
    DISCONNECT_REQUESTED = "disconnect_requested"
    RECONNECT_SCHEDULED = "reconnect_scheduled"
    CORE_EXITED = "core_exited"
    CONNECT_FAILED = "connect_failed"
    RESET = "reset"


class InvalidStateTransitionError(ValueError):
    """非法连接状态转移异常。"""


# 合法状态转移表（含幂等自转换保护由状态机显式控制）
ALLOWED_TRANSITIONS: dict[ConnectionState, frozenset[ConnectionState]] = {
    ConnectionState.DISCONNECTED: frozenset({
        ConnectionState.CONNECTING,
        ConnectionState.RECONNECTING,
        ConnectionState.FAILED,
        ConnectionState.DISCONNECTED,
    }),
    ConnectionState.CONNECTING: frozenset({
        ConnectionState.CONNECTED,
        ConnectionState.FAILED,
        ConnectionState.DISCONNECTED,
        ConnectionState.RECONNECTING,
        ConnectionState.CONNECTING,
    }),
    ConnectionState.CONNECTED: frozenset({
        ConnectionState.DISCONNECTED,
        ConnectionState.RECONNECTING,
        ConnectionState.FAILED,
        ConnectionState.CONNECTING,
        ConnectionState.CONNECTED,
    }),
    ConnectionState.RECONNECTING: frozenset({
        ConnectionState.CONNECTED,
        ConnectionState.FAILED,
        ConnectionState.DISCONNECTED,
        ConnectionState.CONNECTING,
        ConnectionState.RECONNECTING,
    }),
    ConnectionState.FAILED: frozenset({
        ConnectionState.CONNECTING,
        ConnectionState.RECONNECTING,
        ConnectionState.DISCONNECTED,
        ConnectionState.FAILED,
    }),
}

# 严格禁止从 DISCONNECTED 或 FAILED 未经 CONNECTING/RECONNECTING 直接宣称 CONNECTED
STRICT_EVENT_RULES: dict[tuple[ConnectionState, ConnectionEvent], ConnectionState] = {
    (ConnectionState.DISCONNECTED, ConnectionEvent.CONNECT_REQUESTED): ConnectionState.CONNECTING,
    (ConnectionState.DISCONNECTED, ConnectionEvent.RECONNECT_SCHEDULED): ConnectionState.RECONNECTING,
    (ConnectionState.DISCONNECTED, ConnectionEvent.CONNECT_FAILED): ConnectionState.FAILED,
    (ConnectionState.DISCONNECTED, ConnectionEvent.DISCONNECT_REQUESTED): ConnectionState.DISCONNECTED,
    (ConnectionState.DISCONNECTED, ConnectionEvent.RESET): ConnectionState.DISCONNECTED,
    (ConnectionState.CONNECTING, ConnectionEvent.CORE_READY): ConnectionState.CONNECTED,
    (ConnectionState.CONNECTING, ConnectionEvent.CONNECT_FAILED): ConnectionState.FAILED,
    (ConnectionState.CONNECTING, ConnectionEvent.CORE_EXITED): ConnectionState.FAILED,
    (ConnectionState.CONNECTING, ConnectionEvent.DISCONNECT_REQUESTED): ConnectionState.DISCONNECTED,
    (ConnectionState.CONNECTING, ConnectionEvent.RECONNECT_SCHEDULED): ConnectionState.RECONNECTING,
    (ConnectionState.CONNECTING, ConnectionEvent.RESET): ConnectionState.DISCONNECTED,
    (ConnectionState.CONNECTED, ConnectionEvent.DISCONNECT_REQUESTED): ConnectionState.DISCONNECTED,
    (ConnectionState.CONNECTED, ConnectionEvent.RECONNECT_SCHEDULED): ConnectionState.RECONNECTING,
    (ConnectionState.CONNECTED, ConnectionEvent.CORE_EXITED): ConnectionState.FAILED,
    (ConnectionState.CONNECTED, ConnectionEvent.CONNECT_FAILED): ConnectionState.FAILED,
    (ConnectionState.CONNECTED, ConnectionEvent.CONNECT_REQUESTED): ConnectionState.CONNECTING,
    (ConnectionState.CONNECTED, ConnectionEvent.RESET): ConnectionState.DISCONNECTED,
    (ConnectionState.RECONNECTING, ConnectionEvent.CORE_READY): ConnectionState.CONNECTED,
    (ConnectionState.RECONNECTING, ConnectionEvent.CONNECT_FAILED): ConnectionState.FAILED,
    (ConnectionState.RECONNECTING, ConnectionEvent.CORE_EXITED): ConnectionState.FAILED,
    (ConnectionState.RECONNECTING, ConnectionEvent.DISCONNECT_REQUESTED): ConnectionState.DISCONNECTED,
    (ConnectionState.RECONNECTING, ConnectionEvent.RECONNECT_SCHEDULED): ConnectionState.RECONNECTING,
    (ConnectionState.RECONNECTING, ConnectionEvent.CONNECT_REQUESTED): ConnectionState.CONNECTING,
    (ConnectionState.RECONNECTING, ConnectionEvent.RESET): ConnectionState.DISCONNECTED,
    (ConnectionState.FAILED, ConnectionEvent.CONNECT_REQUESTED): ConnectionState.CONNECTING,
    (ConnectionState.FAILED, ConnectionEvent.RECONNECT_SCHEDULED): ConnectionState.RECONNECTING,
    (ConnectionState.FAILED, ConnectionEvent.DISCONNECT_REQUESTED): ConnectionState.DISCONNECTED,
    (ConnectionState.FAILED, ConnectionEvent.RESET): ConnectionState.DISCONNECTED,
}


@dataclass(frozen=True)
class StateTransition:
    timestamp: str
    from_state: ConnectionState
    to_state: ConnectionState
    event: str
    session_id: int
    error_code: str = ""
    reason: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "timestamp": self.timestamp,
            "from": self.from_state.value,
            "to": self.to_state.value,
            "event": self.event,
            "session_id": self.session_id,
            "error_code": self.error_code,
            "reason": self.reason,
        }


class ConnectionStateMachine:
    """线程安全连接状态机：守卫合法状态转移、跟踪会话代际并记录可审计转移历史。"""

    def __init__(self, max_history: int = 100) -> None:
        self._lock = threading.RLock()
        self._state = ConnectionState.DISCONNECTED
        self._session_id = 0
        self._last_error_code = ""
        self._last_failure = ""
        self._reconnect_attempts = 0
        self._history: deque[StateTransition] = deque(maxlen=max(10, int(max_history)))
        self._listeners: list[Callable[[StateTransition], None]] = []

    @property
    def state(self) -> ConnectionState:
        with self._lock:
            return self._state

    @property
    def session_id(self) -> int:
        with self._lock:
            return self._session_id

    @property
    def last_error_code(self) -> str:
        with self._lock:
            return self._last_error_code

    @property
    def last_failure(self) -> str:
        with self._lock:
            return self._last_failure

    @property
    def reconnect_attempts(self) -> int:
        with self._lock:
            return self._reconnect_attempts

    @property
    def history(self) -> list[StateTransition]:
        with self._lock:
            return list(self._history)

    def add_listener(self, callback: Callable[[StateTransition], None]) -> None:
        with self._lock:
            self._listeners.append(callback)

    def can_transition_to(self, target: ConnectionState) -> bool:
        with self._lock:
            return target in ALLOWED_TRANSITIONS[self._state]

    def is_current_session(self, session_id: int) -> bool:
        with self._lock:
            return int(session_id) == self._session_id

    def begin_session(self, reconnecting: bool = False, reason: str = "") -> int:
        """发起一次新的连接/重连会话并返回单调递增 session_id（用于丢弃旧后台线程回调）。"""
        event = ConnectionEvent.RECONNECT_SCHEDULED if reconnecting else ConnectionEvent.CONNECT_REQUESTED
        with self._lock:
            self._session_id += 1
            sid = self._session_id
            if reconnecting:
                self._reconnect_attempts += 1
            else:
                self._reconnect_attempts = 0
            self.dispatch(event, reason=reason, expected_session_id=sid)
            return sid

    def dispatch(
        self,
        event: ConnectionEvent,
        *,
        reason: str = "",
        error_code: str = "",
        expected_session_id: int | None = None,
    ) -> StateTransition | None:
        """事件驱动状态转移。若传入过期 expected_session_id，静默忽略并返回 None。"""
        with self._lock:
            if expected_session_id is not None and int(expected_session_id) != self._session_id:
                return None
            key = (self._state, event)
            if key not in STRICT_EVENT_RULES:
                raise InvalidStateTransitionError(
                    f"非法事件转移: state={self._state.value}, event={event.value}"
                )
            target = STRICT_EVENT_RULES[key]
            return self._apply_locked(target, event.value, reason=reason, error_code=error_code)

    def transition_to(
        self,
        target: ConnectionState,
        *,
        event: str = "manual",
        reason: str = "",
        error_code: str = "",
        expected_session_id: int | None = None,
    ) -> StateTransition | None:
        """受转移矩阵守卫的直接状态切换（禁止未经过连接态直接跳到 CONNECTED）。"""
        with self._lock:
            if expected_session_id is not None and int(expected_session_id) != self._session_id:
                return None
            if target not in ALLOWED_TRANSITIONS[self._state]:
                raise InvalidStateTransitionError(
                    f"非法状态转移: {self._state.value} -> {target.value}"
                )
            return self._apply_locked(target, event, reason=reason, error_code=error_code)

    def _apply_locked(
        self,
        target: ConnectionState,
        event_name: str,
        *,
        reason: str = "",
        error_code: str = "",
    ) -> StateTransition:
        prev = self._state
        self._state = target
        if target == ConnectionState.CONNECTED:
            self._reconnect_attempts = 0
            self._last_error_code = ""
            self._last_failure = ""
        elif target == ConnectionState.DISCONNECTED:
            self._reconnect_attempts = 0
        elif target == ConnectionState.FAILED:
            if not error_code and reason:
                code, title, _advice = humanize_failure(reason)
                error_code = code
                self._last_failure = f"{code} {title}"
            else:
                self._last_failure = reason or self._last_failure
            self._last_error_code = error_code or self._last_error_code
        elif reason:
            self._last_failure = reason

        rec = StateTransition(
            timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            from_state=prev,
            to_state=target,
            event=event_name,
            session_id=self._session_id,
            error_code=error_code,
            reason=reason,
        )
        self._history.append(rec)
        listeners = list(self._listeners)
        for cb in listeners:
            try:
                cb(rec)
            except Exception:
                pass
        return rec

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "state": self._state.value,
                "label": self._state.label,
                "session_id": self._session_id,
                "reconnect_attempts": self._reconnect_attempts,
                "last_error_code": self._last_error_code,
                "last_failure": self._last_failure,
                "history_count": len(self._history),
                "recent_transitions": [t.to_dict() for t in list(self._history)[-10:]],
            }


# 错误码对照表：客服/自己看一眼就知道下一步
FAILURE_TABLE: dict[str, tuple[str, str]] = {
    "E_PORT": ("本地端口被占用", "到「偏好设置」换一个 HTTP/SOCKS 端口，或关掉占用端口的程序后重试。"),
    "E_TIMEOUT": ("节点连接超时", "节点可能已失效或被封锁，先测速，换备用节点或更新订阅。"),
    "E_SUB": ("订阅失效或内容无效", "检查订阅链接是否过期，重新更新订阅；旧节点不会被清空。"),
    "E_TUN": ("TUN 虚拟网卡未起来", "确认以管理员身份运行且 wintun.dll 存在，或先关 TUN 用系统代理模式。"),
    "E_DNS": ("DNS 解析异常", "检查 DNS 防泄漏设置与远程 DNS 地址，或换国内直连模式重试。"),
    "E_TLS": ("TLS/REALITY 握手或证书校验失败", "检查节点 SNI、公钥/shortId 及本机系统时间是否准确。"),
    "E_PERM": ("系统权限不足", "请以管理员身份运行，或关闭需要提权的 TUN / 防火墙选项后重试。"),
    "E_NET": ("网络连接中断或不可达", "检查本机网络与路由状态，恢复网络后将自动重连。"),
    "E_SIG": ("更新包签名或完整性校验失败", "更新文件可能被篡改或签名无效，已自动拦截并删除，请稍后重试官方发布。"),
    "E_CORE": ("核心进程启动失败", "核心文件缺失或配置无效，看实时日志最后一行，或换一个节点重试。"),
    "E_NODE": ("节点配置无效", "节点参数不完整，重新导入节点链接或编辑补全。"),
    "E_UNKNOWN": ("连接失败", "看实时日志最后一行，把一键诊断发给维护者排查。"),
}


def humanize_failure(raw: str) -> tuple[str, str, str]:
    """把原始错误归类为 (错误码, 人话原因, 下一步建议)。"""
    text = (raw or "").lower()
    rules: list[tuple[str, tuple[str, ...]]] = [
        ("E_SIG", ("signature", "签名", "checksum", "sha256", "tamper")),
        ("E_PORT", ("端口", "address already in use", "bind", "占用")),
        ("E_TUN", ("tun", "wintun", "虚拟网卡", "管理员")),
        ("E_PERM", ("permission denied", "access is denied", "权限不足", "eperm")),
        ("E_SUB", ("订阅", "subscription", "http 401", "http 403", "http 404")),
        ("E_DNS", ("dns", "解析", "name resolution", "getaddrinfo", "nxdomain")),
        ("E_TLS", ("tls", "ssl", "certificate", "handshake", "reality", "x509")),
        ("E_TIMEOUT", ("超时", "timeout", "timed out", "deadline")),
        ("E_NET", ("network is unreachable", "no route to host", "connection refused", "断网")),
        ("E_NODE", ("节点配置", "占位符", "未选择节点", "invalid node")),
        ("E_CORE", ("核心", "xray", "sing-box", "未找到", "启动")),
    ]
    for code, keys in rules:
        if any(k in text for k in keys):
            title, advice = FAILURE_TABLE[code]
            return code, title, advice
    title, advice = FAILURE_TABLE["E_UNKNOWN"]
    return "E_UNKNOWN", title, advice
