"""流量熔断提醒状态机（防止按量计费节点超额扣费）。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from core.models import BreakerAction, format_bytes


BYTES_PER_GB = 1024 * 1024 * 1024


class QuotaLevel(str, Enum):
    DISABLED = "disabled"
    NORMAL = "normal"
    WARNING = "warning"
    TRIPPED = "tripped"


@dataclass(frozen=True)
class QuotaStatus:
    level: QuotaLevel
    used_bytes: int
    quota_bytes: int
    percent: float
    newly_warned: bool = False
    newly_tripped: bool = False
    should_disconnect: bool = False
    message: str = ""


class TrafficGuard:
    """根据累计流量与用户设定额度触发 80% 预警与 100% 熔断（提醒或自动断开）。"""

    def __init__(
        self,
        quota_gb: float = 0.0,
        warn_percent: int = 80,
        action: BreakerAction = BreakerAction.WARN_ONLY,
    ) -> None:
        self._quota_bytes = int(max(0.0, float(quota_gb)) * BYTES_PER_GB)
        self._warn_percent = min(99, max(50, int(warn_percent)))
        self._action = action
        self._warned_sent = False
        self._tripped_sent = False

    def configure(self, quota_gb: float, warn_percent: int, action: BreakerAction) -> None:
        new_quota = int(max(0.0, float(quota_gb)) * BYTES_PER_GB)
        if new_quota != self._quota_bytes:
            self._warned_sent = False
            self._tripped_sent = False
        self._quota_bytes = new_quota
        self._warn_percent = min(99, max(50, int(warn_percent)))
        self._action = action

    def reset(self) -> None:
        self._warned_sent = False
        self._tripped_sent = False

    def evaluate(self, used_bytes: int) -> QuotaStatus:
        used = max(0, int(used_bytes))
        if self._quota_bytes <= 0:
            return QuotaStatus(
                level=QuotaLevel.DISABLED,
                used_bytes=used,
                quota_bytes=0,
                percent=0.0,
            )

        pct = (used / self._quota_bytes) * 100.0

        if used >= self._quota_bytes:
            newly = not self._tripped_sent
            self._tripped_sent = True
            self._warned_sent = True
            do_disconnect = newly and self._action == BreakerAction.DISCONNECT
            msg = (
                f"流量已达到熔断上限（{format_bytes(used)} / {format_bytes(self._quota_bytes)}），"
                + ("已自动断开连接并关闭系统代理。" if do_disconnect else "请注意控制用量。")
            )
            return QuotaStatus(
                level=QuotaLevel.TRIPPED,
                used_bytes=used,
                quota_bytes=self._quota_bytes,
                percent=min(100.0, pct),
                newly_tripped=newly,
                should_disconnect=do_disconnect,
                message=msg,
            )

        if pct >= self._warn_percent:
            newly = not self._warned_sent
            self._warned_sent = True
            msg = (
                f"流量预警：已使用 {pct:.1f}%（{format_bytes(used)} / {format_bytes(self._quota_bytes)}），"
                f"接近设定限额。"
            )
            return QuotaStatus(
                level=QuotaLevel.WARNING,
                used_bytes=used,
                quota_bytes=self._quota_bytes,
                percent=pct,
                newly_warned=newly,
                message=msg,
            )

        return QuotaStatus(
            level=QuotaLevel.NORMAL,
            used_bytes=used,
            quota_bytes=self._quota_bytes,
            percent=pct,
        )
