"""JOVQO VPN v3.0 TUN 全局虚拟网卡模式管理（统一 sing-box TUN 单一路径）。

安全与审计要点：
- 绝不静默提权；仅在用户明确点击「以管理员身份重启」时通过 Windows ShellExecuteW("runas") 请求 UAC。
- TUN 由 sing-box 子进程承载，绑定至 Win32 Job Object（KILL_ON_JOB_CLOSE），客户端退出必销毁虚拟网卡进程。
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from pathlib import Path
import sys

from core.models import AppSettings, TunEngine
from core.xray_config import AssetStatus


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
    """检查当前环境是否满足启用统一 sing-box TUN 模式的条件（需管理员权限与 sing-box 核心，内置 Wintun）。"""
    engine = settings.get_tun_engine()
    admin = is_windows_admin() if admin_override is None else admin_override

    if not admin:
        return TunReadiness(
            ready=False,
            is_admin=False,
            engine=engine,
            reason="TUN 虚拟网卡需要 Windows 管理员权限，请点击「以管理员身份重启」后再开启。",
        )

    if not assets.singbox_exists:
        return TunReadiness(
            ready=False,
            is_admin=True,
            engine=engine,
            reason="TUN 模式需要可选组件 sing-box 核心，请前往「偏好设置」一键下载（自动校验 SHA-256）或放入 bin/sing-box.exe。",
        )

    return TunReadiness(ready=True, is_admin=True, engine=engine)
