"""JOVQO VPN v4.0 双核心子进程管理器（支持开源 Xray-core 与 sing-box + Win32 Job Object 防孤儿进程）。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from typing import Any, Callable

from core.watchdog import CoreWatchdog, WatchdogAction, WatchdogDecision
from core.log_store import LogStore


def attach_windows_job_object(pid: int) -> int | None:
    if sys.platform != "win32":
        return None
    try:
        kernel32 = ctypes.windll.kernel32
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
        JobObjectExtendedLimitInformation = 9
        PROCESS_SET_QUOTA = 0x0100
        PROCESS_TERMINATE = 0x0001

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None

        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel32.SetInformationJobObject(
            job, JobObjectExtendedLimitInformation, ctypes.byref(info), ctypes.sizeof(info)
        ):
            kernel32.CloseHandle(job)
            return None

        proc_handle = kernel32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
        if not proc_handle:
            kernel32.CloseHandle(job)
            return None
        try:
            if not kernel32.AssignProcessToJobObject(job, proc_handle):
                kernel32.CloseHandle(job)
                return None
        finally:
            kernel32.CloseHandle(proc_handle)

        return int(job)
    except Exception:
        return None


def close_windows_handle(handle: int | None) -> None:
    if handle is None or sys.platform != "win32":
        return
    try:
        ctypes.windll.kernel32.CloseHandle(wintypes.HANDLE(handle))
    except Exception:
        pass


def process_working_set_mb(pid: int) -> float | None:
    """读取进程 WorkingSet（MB）；非 Windows 或失败返回 None。"""
    if sys.platform != "win32":
        return None
    try:
        kernel32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi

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

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                return None
            return counters.WorkingSetSize / (1024 * 1024)
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return None


class XrayRunner:
    """统一管理 Xray-core 与 sing-box 子进程生命周期与实时日志流。"""

    def __init__(
        self,
        runtime_config_path: Path,
        log_store: LogStore,
        on_unexpected_exit: Callable[[int], None] | None = None,
    ) -> None:
        self._runtime_config_path = runtime_config_path
        self._log_store = log_store
        self._on_unexpected_exit = on_unexpected_exit
        self._lock = threading.Lock()
        self._process: subprocess.Popen[str] | None = None
        self._job_handle: int | None = None
        self._stopping = False
        self._active_core_name = "xray"
        self._active_binary_path: Path | None = None
        # 内核内存看门狗：超阈值连续两次自动重启内核（同一配置恢复连接）
        self.memory_watchdog_enabled = True
        self.memory_watchdog_threshold_mb = 300
        self._last_start_args: tuple[Path, Path, dict[str, Any], str] | None = None
        self._watchdog_generation = 0
        self.watchdog_interval_sec = 20.0  # 采样间隔；连续 3 次超限（约 1 分钟）才重启
        self._guard = CoreWatchdog(limit_mb=300)
        self.last_watchdog_decision: WatchdogDecision | None = None
        self.on_watchdog_decision: Callable[[WatchdogDecision], None] | None = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    @property
    def pid(self) -> int | None:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return self._process.pid
            return None

    @property
    def active_core_name(self) -> str:
        return self._active_core_name

    @property
    def active_binary_path(self) -> Path | None:
        return self._active_binary_path

    def reset_watchdog_session(self) -> None:
        """用户手动新连接或主动断开时重置看门狗连续超限与熔断计数。"""
        with self._lock:
            self._guard.reset_session()
            self.last_watchdog_decision = None

    def start(
        self,
        binary_path: Path,
        asset_dir: Path,
        config: dict[str, Any],
        core_name: str = "xray",
    ) -> None:
        if not binary_path.is_file():
            raise FileNotFoundError(
                f"未找到 {core_name} 核心文件：{binary_path}\n"
                "请参考 bin/README.md 从官方 GitHub Releases 下载并放入 bin 目录。"
            )

        self.stop()

        self._runtime_config_path.parent.mkdir(parents=True, exist_ok=True)
        self._runtime_config_path.write_text(
            json.dumps(config, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        env = os.environ.copy()
        resolved_asset = str(asset_dir.resolve())
        env["JOVQO_VPN_LOCATION_ASSET"] = resolved_asset
        env["XRAY_LOCATION_ASSET"] = resolved_asset

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0
        # Xray-core 与 sing-box 均采用标准 `run -c <config.json>` 启动方式
        cmd = [str(binary_path), "run", "-c", str(self._runtime_config_path)]
        self._log_store.append(f"正在启动 {core_name} 核心：{binary_path.name}", source="CLIENT", level="INFO")

        with self._lock:
            self._stopping = False
            self._active_core_name = core_name
            self._active_binary_path = binary_path
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                cwd=str(asset_dir),
                creationflags=creationflags,
            )
            self._process = proc
            self._job_handle = attach_windows_job_object(proc.pid)

        self._last_start_args = (binary_path, asset_dir, config, core_name)
        self._watchdog_generation += 1
        threading.Thread(
            target=self._memory_watchdog,
            args=(proc, self._watchdog_generation),
            daemon=True,
            name="core-memory-watchdog",
        ).start()

        if proc.stdout is not None:
            threading.Thread(target=self._pump_stream, args=(proc.stdout, "INFO"), daemon=True, name="core-stdout").start()
        if proc.stderr is not None:
            threading.Thread(target=self._pump_stream, args=(proc.stderr, "ERROR"), daemon=True, name="core-stderr").start()
        threading.Thread(target=self._watch_process, args=(proc,), daemon=True, name="core-watcher").start()

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
            proc = self._process
            self._process = None
            job = self._job_handle
            self._job_handle = None

        if proc is not None:
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        pass
                except OSError:
                    pass
            self._log_store.append(f"{self._active_core_name} 核心已停止。", source="CLIENT", level="INFO")
        close_windows_handle(job)

    def _memory_watchdog(self, proc: subprocess.Popen[str], generation: int) -> None:
        """进程内看门狗（统一生命周期，无独立进程）：定时采样核心内存，
        持续超阈值才重启，带防抖/冷却/熔断（见 core/watchdog.py）。"""
        import time

        while True:
            time.sleep(self.watchdog_interval_sec)
            with self._lock:
                if generation != self._watchdog_generation or self._stopping:
                    return
                if self._process is not proc or proc.poll() is not None:
                    return
                enabled = self.memory_watchdog_enabled
                threshold = max(100, int(self.memory_watchdog_threshold_mb or 300))
            if not enabled:
                continue
            if self._guard.limit_mb != threshold:
                self._guard = CoreWatchdog(limit_mb=threshold)
            decision = self._guard.evaluate([self._guard.sample_process(self._active_core_name, proc.pid, True)])
            self._publish_decision(decision)
            if decision.action != WatchdogAction.RESTART_MEMORY_LIMIT:
                continue
            args = self._last_start_args
            if args is None:
                return
            try:
                self.start(*args[:3], core_name=args[3])
            except Exception as exc:
                self._log_store.append(f"[看门狗] 重启核心失败：{exc}", source="CLIENT", level="ERROR")
            return

    def _publish_decision(self, decision: WatchdogDecision) -> None:
        self.last_watchdog_decision = decision
        if decision.log_message:
            self._log_store.append(decision.log_message, source="CLIENT", level=decision.log_level or "INFO")
        cb = self.on_watchdog_decision
        if cb is not None:
            try:
                cb(decision)
            except Exception:
                pass

    def _pump_stream(self, stream: Any, default_level: str) -> None:
        try:
            for line in iter(stream.readline, ""):
                text = line.strip()
                if not text:
                    continue
                level = default_level
                lower = text.lower()
                if "[error]" in lower or "fatal" in lower or "failed" in lower or "panic" in lower:
                    level = "ERROR"
                elif "[warning]" in lower or "[warn]" in lower or "warn" in lower:
                    level = "WARN"
                self._log_store.append(text, source="XRAY", level=level)
        except Exception:
            pass
        finally:
            try:
                stream.close()
            except Exception:
                pass

    def _watch_process(self, proc: subprocess.Popen[str]) -> None:
        returncode = proc.wait()
        with self._lock:
            was_stopping = self._stopping
            if self._process is proc:
                self._process = None
                close_windows_handle(self._job_handle)
                self._job_handle = None

        if not was_stopping:
            self._log_store.append(
                f"{self._active_core_name} 核心意外退出（退出码 {returncode}）。",
                source="CLIENT",
                level="ERROR",
            )
            if self._on_unexpected_exit is not None:
                try:
                    self._on_unexpected_exit(returncode)
                except Exception:
                    pass
