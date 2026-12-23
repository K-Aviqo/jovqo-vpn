"""断线自动重连状态机（指数退避：2s -> 4s -> 8s -> 15s -> 30s）。"""

from __future__ import annotations

from dataclasses import dataclass


DEFAULT_BACKOFF_SECONDS = (2, 4, 8, 15, 30)


@dataclass(frozen=True)
class ReconnectPlan:
    should_retry: bool
    attempt: int
    max_retries: int
    delay_seconds: int


class ReconnectManager:
    """管理 Xray 意外断开后的自动重连退避计数与取消。"""

    def __init__(self, enabled: bool = True, max_retries: int = 5) -> None:
        self._enabled = bool(enabled)
        self._max_retries = max(1, int(max_retries))
        self._attempts = 0
        self._user_disconnected = False

    def configure(self, enabled: bool, max_retries: int) -> None:
        self._enabled = bool(enabled)
        self._max_retries = max(1, int(max_retries))

    def mark_user_connected(self) -> None:
        self._user_disconnected = False

    def mark_user_disconnected(self) -> None:
        self._user_disconnected = True
        self._attempts = 0

    def mark_connection_healthy(self) -> None:
        """连接稳定运行一段时间后重置重试次数。"""
        self._attempts = 0

    @property
    def attempts(self) -> int:
        return self._attempts

    def on_unexpected_disconnect(self) -> ReconnectPlan:
        """当核心意外退出时计算下一次重连计划。"""
        if not self._enabled or self._user_disconnected:
            return ReconnectPlan(False, self._attempts, self._max_retries, 0)
        if self._attempts >= self._max_retries:
            return ReconnectPlan(False, self._attempts, self._max_retries, 0)

        idx = min(self._attempts, len(DEFAULT_BACKOFF_SECONDS) - 1)
        delay = DEFAULT_BACKOFF_SECONDS[idx]
        self._attempts += 1
        return ReconnectPlan(True, self._attempts, self._max_retries, delay)
