"""JOVQO VPN v3.0 TUN 全局虚拟网卡模式管理（支持 Xray 原生 TUN 与 tun2socks 双引擎）。

安全与审计要点：
- 绝不静默提权；仅在用户明确点击「以管理员身份重启」时通过 Windows ShellExecuteW("runas") 请求 UAC。
- 当使用 tun2socks 引擎时，子进程绑定至 Win32 Job Object（KILL_ON_JOB_CLOSE），客户端退出必销毁虚拟网卡进程。
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
import threading

from core.log_store import LogStore
from core.models import AppSettings, TunEngine
from core.xray_config import AssetStatus
from core.xray_runner import attach_windows_job_object, close_windows_handle


@dataclass(frozen=True)
class TunReadiness:
    ready: bool
    is_admin: bool
    engine: TunEngine
    reason: str = ""


def is_windows_admin() -> bool:
    """检测当前进程是否具有 Windows 管理员权限（创建 Wintun 虚拟网卡必须）。"""
    if sys.platform != "win32":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(app_dir: Path, extra_args: list[str] | None = None) -> bool:
    """在用户明确同意后，以 Windows UAC 管理员身份重新启动 JOVQO VPN。"""
    if sys.platform != "win32":
        return False
    args_list = list(extra_args or [])
    if getattr(sys, "frozen", False):
        exe = str(Path(sys.executable).resolve())
        params = " ".join(f'"{a}"' for a in args_list)
    else:
        python_exe = Path(sys.executable).resolve()
        pythonw = python_exe.with_name("pythonw.exe")
        exe = str(pythonw if pythonw.is_file() else python_exe)
        entry = str((app_dir / "main.py").resolve())
        params = " ".join([f'"{entry}"'] + [f'"{a}"' for a in args_list])

    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, str(app_dir), 1)
    return int(ret) > 32


def check_tun_readiness(settings: AppSettings, assets: AssetStatus, admin_override: bool | None = None) -> TunReadiness:
    """检查当前环境是否满足启用 TUN 模式的条件。"""
    engine = settings.get_tun_engine()
    admin = is_windows_admin() if admin_override is None else admin_override

    if not admin:
        return TunReadiness(
            ready=False,
            is_admin=False,
            engine=engine,
            reason="TUN 虚拟网卡需要 Windows 管理员权限，请点击「以管理员身份重启」后再开启。",
        )

    if not assets.wintun_exists:
        return TunReadiness(
            ready=False,
            is_admin=True,
            engine=engine,
            reason=f"未检测到 {assets.asset_dir / 'wintun.dll'}，请参考 bin/README.md 放置官方 Wintun 驱动库。",
        )

    if engine == TunEngine.TUN2SOCKS and not assets.tun2socks_exists:
        return TunReadiness(
            ready=False,
            is_admin=True,
            engine=engine,
            reason=f"当前选择了 tun2socks 引擎，但未找到 {assets.tun2socks_path}；请放置 tun2socks.exe 或切换为 Xray 原生 TUN。",
        )

    return TunReadiness(ready=True, is_admin=True, engine=engine)


class Tun2SocksRunner:
    """可选独立 tun2socks 子进程托管器（兼容旧版 Xray-core）。"""

    def __init__(self, log_store: LogStore) -> None:
        self._log_store = log_store
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._job_handle: int | None = None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._proc is not None and self._proc.poll() is None

    def start(self, tun2socks_path: Path, iface_name: str, socks_port: int, mtu: int = 1500) -> None:
        if not tun2socks_path.is_file():
            raise FileNotFoundError(f"未找到 tun2socks 可执行文件：{tun2socks_path}")
        self.stop()

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0
        cmd = [
            str(tun2socks_path),
            "-device",
            f"tun://{iface_name.strip() or 'JOVQO VPN Tun'}",
            "-proxy",
            f"socks5://127.0.0.1:{int(socks_port)}",
            "-mtu",
            str(max(1280, min(9000, int(mtu)))),
            "-loglevel",
            "warning",
        ]
        self._log_store.append(f"正在启动 tun2socks TUN 引擎（接口：{iface_name}）...", source="CLIENT", level="INFO")

        with self._lock:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(tun2socks_path.parent),
                creationflags=creationflags,
            )
            self._proc = proc
            self._job_handle = attach_windows_job_object(proc.pid)

        if proc.stderr is not None:
            threading.Thread(
                target=self._pump_stderr,
                args=(proc.stderr,),
                daemon=True,
                name="tun2socks-stderr",
            ).start()

    def stop(self) -> None:
        with self._lock:
            proc = self._proc
            self._proc = None
            job = self._job_handle
            self._job_handle = None

        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()
            except OSError:
                pass
            self._log_store.append("tun2socks 虚拟网卡进程已停止。", source="CLIENT", level="INFO")
        close_windows_handle(job)

    def _pump_stderr(self, stream) -> None:
        try:
            for line in iter(stream.readline, ""):
                txt = line.strip()
                if txt:
                    self._log_store.append(f"[TUN] {txt}", source="XRAY", level="WARN")
        except Exception:
            pass
        finally:
            try:
                stream.close()
            except Exception:
                pass
