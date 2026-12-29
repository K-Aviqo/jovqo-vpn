"""JOVQO VPN 进程内核心看门狗（统一生命周期管理，无独立看门狗进程/脚本）。

功能职责：
1. 统一在主程序进程内监控核心子进程（JOVQO VPN Core 与 sing-box TUN）存活状态与物理内存（RSS / WorkingSetSize）。
2. 内存阈值默认 300 MB，采用连续超限防抖（默认连续 3 次采样 >= 300 MB 才触发平滑重启），瞬时内存波峰不误杀。
3. 内置重启冷却期（默认 60 秒）与时间窗风暴熔断（默认 300 秒内最多自动重启 3 次），彻底杜绝死循环重启。
4. 零第三方监控依赖（Windows 原生 Win32 K32GetProcessMemoryInfo / GetProcessMemoryInfo，Linux /proc/<pid>/status），零联网上报。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
import sys
import time
from typing import Callable


DEFAULT_MEMORY_LIMIT_MB = 300
BYTES_PER_MB = 1024 * 1024
DEFAULT_MEMORY_LIMIT_BYTES = DEFAULT_MEMORY_LIMIT_MB * BYTES_PER_MB


class WatchdogAction(str, Enum):
    NONE = "none"
    WARN_OVER_LIMIT = "warn_over_limit"
    RESTART_MEMORY_LIMIT = "restart_memory_limit"
    COOLDOWN = "cooldown"
    CIRCUIT_OPEN = "circuit_open"
    PROCESS_EXITED = "process_exited"


@dataclass(frozen=True)
class ProcessSample:
    name: str
    pid: int | None
    alive: bool
    rss_bytes: int = 0


@dataclass(frozen=True)
class WatchdogDecision:
    action: WatchdogAction
    total_rss_bytes: int
    peak_rss_bytes: int
    limit_bytes: int
    over_limit_streak: int
    sustained_checks: int
    restart_count: int
    cooldown_remaining_sec: int = 0
    exited_process: str = ""
    ui_badge_text: str = "GUARD 300MB"
    ui_badge_tone: str = "neutral"
    status_text: str = "看门狗待命"
    log_message: str = ""
    log_level: str = "INFO"

    @property
    def total_rss_mb(self) -> float:
        return self.total_rss_bytes / BYTES_PER_MB

    @property
    def limit_mb(self) -> int:
        return self.limit_bytes // BYTES_PER_MB


def read_process_rss_bytes(pid: int | None) -> int | None:
    """读取指定 PID 的常驻物理内存字节数（Windows WorkingSetSize / Linux VmRSS）。"""
    if pid is None or pid <= 0:
        return None

    if sys.platform == "win32":
        return _read_windows_working_set(pid)

    status_path = Path(f"/proc/{int(pid)}/status")
    if status_path.is_file():
        try:
            for line in status_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("VmRSS:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        return int(parts[1]) * 1024
        except OSError:
            return None
    return None


def _read_windows_working_set(pid: int) -> int | None:
    if sys.platform != "win32":
        return None
    try:
        kernel32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        PROCESS_VM_READ = 0x0010

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, int(pid))
        if not handle:
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return None

        try:
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
            get_mem = getattr(kernel32, "K32GetProcessMemoryInfo", None)
            if get_mem is None:
                psapi = ctypes.windll.psapi
                get_mem = psapi.GetProcessMemoryInfo
            ok = get_mem(handle, ctypes.byref(counters), counters.cb)
            if not ok:
                return None
            return int(counters.WorkingSetSize)
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return None


class CoreWatchdog:
    """主程序内置核心看门狗状态机（存活检测 + 300MB 持续超限自动重启 + 防抖/冷却/防循环）。"""

    def __init__(
        self,
        limit_mb: int = DEFAULT_MEMORY_LIMIT_MB,
        sustained_checks: int = 3,
        cooldown_sec: float = 60.0,
        max_restarts_in_window: int = 3,
        window_sec: float = 300.0,
        memory_reader: Callable[[int | None], int | None] = read_process_rss_bytes,
    ) -> None:
        self._limit_bytes = max(64, int(limit_mb)) * BYTES_PER_MB
        self._sustained_checks = max(2, int(sustained_checks))
        self._cooldown_sec = max(5.0, float(cooldown_sec))
        self._max_restarts_in_window = max(1, int(max_restarts_in_window))
        self._window_sec = max(self._cooldown_sec, float(window_sec))
        self._memory_reader = memory_reader

        self._over_limit_streak = 0
        self._peak_rss_bytes = 0
        self._last_rss_bytes = 0
        self._total_restarts = 0
        self._restart_timestamps: list[float] = []
        self._last_restart_at: float | None = None
        self._circuit_open_logged = False
        self._cooldown_logged = False

    @property
    def limit_bytes(self) -> int:
        return self._limit_bytes

    @property
    def limit_mb(self) -> int:
        return self._limit_bytes // BYTES_PER_MB

    @property
    def over_limit_streak(self) -> int:
        return self._over_limit_streak

    @property
    def total_restarts(self) -> int:
        return self._total_restarts

    @property
    def last_rss_bytes(self) -> int:
        return self._last_rss_bytes

    @property
    def peak_rss_bytes(self) -> int:
        return self._peak_rss_bytes

    def reset_session(self) -> None:
        """用户手动发起新连接或主动断开时重置会话计数。"""
        self._over_limit_streak = 0
        self._last_rss_bytes = 0
        self._peak_rss_bytes = 0
        self._restart_timestamps.clear()
        self._last_restart_at = None
        self._circuit_open_logged = False
        self._cooldown_logged = False

    def reset_after_manual_stop(self) -> None:
        self.reset_session()
        self._total_restarts = 0

    def sample_process(self, name: str, pid: int | None, alive: bool) -> ProcessSample:
        if not alive or pid is None:
            return ProcessSample(name=name, pid=pid, alive=False, rss_bytes=0)
        rss = self._memory_reader(pid)
        return ProcessSample(name=name, pid=pid, alive=True, rss_bytes=max(0, int(rss or 0)))

    def evaluate(
        self,
        samples: list[ProcessSample],
        now: float | None = None,
    ) -> WatchdogDecision:
        """评估当前周期的子进程存活与内存状态，返回下一步动作与 UI/日志提示。"""
        ts = time.monotonic() if now is None else float(now)
        if not samples:
            return WatchdogDecision(
                action=WatchdogAction.NONE,
                total_rss_bytes=0,
                peak_rss_bytes=self._peak_rss_bytes,
                limit_bytes=self._limit_bytes,
                over_limit_streak=0,
                sustained_checks=self._sustained_checks,
                restart_count=self._total_restarts,
                ui_badge_text=f"GUARD {self.limit_mb}MB",
                ui_badge_tone="neutral",
                status_text="看门狗待命",
            )

        # 1. 存活检查：任一应存活的核心/TUN 子进程意外退出，立即上报触发恢复
        for sp in samples:
            if not sp.alive:
                self._over_limit_streak = 0
                return WatchdogDecision(
                    action=WatchdogAction.PROCESS_EXITED,
                    total_rss_bytes=self._last_rss_bytes,
                    peak_rss_bytes=self._peak_rss_bytes,
                    limit_bytes=self._limit_bytes,
                    over_limit_streak=0,
                    sustained_checks=self._sustained_checks,
                    restart_count=self._total_restarts,
                    exited_process=sp.name,
                    ui_badge_text="GUARD EXIT",
                    ui_badge_tone="danger",
                    status_text=f"检测到 {sp.name} 异常退出，正在恢复",
                    log_message=f"[看门狗] 检测到 {sp.name} 进程已退出，触发统一恢复流程。",
                    log_level="ERROR",
                )

        # 2. 统计核心进程组内存（主核心 + 可选 sing-box TUN 进程）
        total_rss = sum(max(0, sp.rss_bytes) for sp in samples)
        self._last_rss_bytes = total_rss
        if total_rss > self._peak_rss_bytes:
            self._peak_rss_bytes = total_rss

        rss_mb = total_rss / BYTES_PER_MB
        limit_mb = self.limit_mb

        # 清理滑动时间窗外的历史重启记录
        self._restart_timestamps = [t for t in self._restart_timestamps if (ts - t) <= self._window_sec]

        # 3. 内存正常：清零连续超限计数，恢复绿灯状态
        if total_rss < self._limit_bytes:
            self._over_limit_streak = 0
            self._cooldown_logged = False
            return WatchdogDecision(
                action=WatchdogAction.NONE,
                total_rss_bytes=total_rss,
                peak_rss_bytes=self._peak_rss_bytes,
                limit_bytes=self._limit_bytes,
                over_limit_streak=0,
                sustained_checks=self._sustained_checks,
                restart_count=self._total_restarts,
                ui_badge_text=f"GUARD {rss_mb:.0f}/{limit_mb}MB",
                ui_badge_tone="success",
                status_text=f"内存 {rss_mb:.1f}/{limit_mb} MB · 看门狗正常"
                + (f"（已自愈 {self._total_restarts} 次）" if self._total_restarts else ""),
            )

        # 4. 内存 >= 300MB：累加连续超限计数（防抖）
        self._over_limit_streak += 1
        if self._over_limit_streak < self._sustained_checks:
            return WatchdogDecision(
                action=WatchdogAction.WARN_OVER_LIMIT,
                total_rss_bytes=total_rss,
                peak_rss_bytes=self._peak_rss_bytes,
                limit_bytes=self._limit_bytes,
                over_limit_streak=self._over_limit_streak,
                sustained_checks=self._sustained_checks,
                restart_count=self._total_restarts,
                ui_badge_text=f"GUARD {rss_mb:.0f}MB ({self._over_limit_streak}/{self._sustained_checks})",
                ui_badge_tone="warn",
                status_text=f"内存超限预警 {rss_mb:.1f}/{limit_mb} MB（连续 {self._over_limit_streak}/{self._sustained_checks} 次）",
                log_message=(
                    f"[看门狗] 核心内存超阈值预警：{rss_mb:.1f} MB >= {limit_mb} MB "
                    f"（连续第 {self._over_limit_streak}/{self._sustained_checks} 次采样，持续超限将自动重启）。"
                ),
                log_level="WARN",
            )

        # 5. 已达持续超限阈值：检查冷却期
        if self._last_restart_at is not None and (ts - self._last_restart_at) < self._cooldown_sec:
            rem = max(1, int(round(self._cooldown_sec - (ts - self._last_restart_at))))
            log_msg = ""
            if not self._cooldown_logged:
                self._cooldown_logged = True
                log_msg = (
                    f"[看门狗] 核心内存 {rss_mb:.1f} MB 仍高于 {limit_mb} MB，当前处于重启冷却期（剩余 {rem}s），暂不重复重启。"
                )
            return WatchdogDecision(
                action=WatchdogAction.COOLDOWN,
                total_rss_bytes=total_rss,
                peak_rss_bytes=self._peak_rss_bytes,
                limit_bytes=self._limit_bytes,
                over_limit_streak=self._over_limit_streak,
                sustained_checks=self._sustained_checks,
                restart_count=self._total_restarts,
                cooldown_remaining_sec=rem,
                ui_badge_text=f"GUARD 冷却 {rem}s",
                ui_badge_tone="warn",
                status_text=f"内存 {rss_mb:.1f} MB · 看门狗冷却中 ({rem}s)",
                log_message=log_msg,
                log_level="WARN",
            )

        # 6. 检查滑动窗口重启次数上限（防无限循环重启）
        if len(self._restart_timestamps) >= self._max_restarts_in_window:
            log_msg = ""
            if not self._circuit_open_logged:
                self._circuit_open_logged = True
                log_msg = (
                    f"[看门狗] 核心在 {int(self._window_sec)} 秒内已连续自动重启 {len(self._restart_timestamps)} 次且内存仍达 "
                    f"{rss_mb:.1f} MB，已触发防循环重启熔断保护，暂停自动重启。"
                )
            return WatchdogDecision(
                action=WatchdogAction.CIRCUIT_OPEN,
                total_rss_bytes=total_rss,
                peak_rss_bytes=self._peak_rss_bytes,
                limit_bytes=self._limit_bytes,
                over_limit_streak=self._over_limit_streak,
                sustained_checks=self._sustained_checks,
                restart_count=self._total_restarts,
                ui_badge_text="GUARD 熔断暂停",
                ui_badge_tone="danger",
                status_text=f"内存 {rss_mb:.1f} MB · 已触发防循环重启保护",
                log_message=log_msg,
                log_level="ERROR",
            )

        # 7. 执行自动重启核心
        self._last_restart_at = ts
        self._restart_timestamps.append(ts)
        self._total_restarts += 1
        self._over_limit_streak = 0
        self._cooldown_logged = False
        self._circuit_open_logged = False

        return WatchdogDecision(
            action=WatchdogAction.RESTART_MEMORY_LIMIT,
            total_rss_bytes=total_rss,
            peak_rss_bytes=self._peak_rss_bytes,
            limit_bytes=self._limit_bytes,
            over_limit_streak=0,
            sustained_checks=self._sustained_checks,
            restart_count=self._total_restarts,
            ui_badge_text=f"GUARD 自愈#{self._total_restarts}",
            ui_badge_tone="warn",
            status_text=f"内存持续超 {limit_mb} MB（{rss_mb:.1f} MB），正在自动重启核心（第 {self._total_restarts} 次）",
            log_message=(
                f"[看门狗] 核心内存持续超限（{rss_mb:.1f} MB >= {limit_mb} MB），"
                f"正在执行第 {self._total_restarts} 次平滑自动重启（冷却 {int(self._cooldown_sec)}s）..."
            ),
            log_level="WARN",
        )
