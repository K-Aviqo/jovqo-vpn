"""Windows 开机自启管理器（HKCU\\...\\Run\\JOVQO VPN，无需管理员权限）。"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Protocol


RUN_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_RUN_VALUE = "JOVQO VPN"


class AutostartBackend(Protocol):
    def is_supported(self) -> bool: ...
    def get_value(self, name: str) -> str | None: ...
    def set_value(self, name: str, command: str) -> None: ...
    def delete_value(self, name: str) -> None: ...


class WindowsRunRegistryBackend:
    def is_supported(self) -> bool:
        return sys.platform == "win32"

    def get_value(self, name: str) -> str | None:
        if not self.is_supported():
            return None
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_SUBKEY, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, name)
                return str(val)
        except FileNotFoundError:
            return None

    def set_value(self, name: str, command: str) -> None:
        if not self.is_supported():
            return
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_SUBKEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)

    def delete_value(self, name: str) -> None:
        if not self.is_supported():
            return
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_SUBKEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass


def build_launch_command(app_dir: Path, minimized: bool = True) -> str:
    flag = " --minimized" if minimized else ""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        return f'"{exe}"{flag}'

    python_exe = Path(sys.executable).resolve()
    pythonw = python_exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.is_file() else python_exe
    entry_script = (app_dir / "main.py").resolve()
    return f'"{launcher}" "{entry_script}"{flag}'


class AutostartManager:
    def __init__(self, app_dir: Path, backend: AutostartBackend | None = None) -> None:
        self._app_dir = app_dir
        self._backend: AutostartBackend = backend or WindowsRunRegistryBackend()

    @property
    def is_supported(self) -> bool:
        return self._backend.is_supported()

    def is_enabled(self) -> bool:
        if not self._backend.is_supported():
            return False
        return bool(self._backend.get_value(APP_RUN_VALUE))

    def set_enabled(self, enabled: bool) -> str:
        from core.legacy_compat import cleanup_legacy_run_values

        if not self._backend.is_supported():
            return "当前为非 Windows 系统，已跳过开机自启注册表写入。"
        cleanup_legacy_run_values(self._backend)
        if enabled:
            cmd = build_launch_command(self._app_dir, minimized=True)
            self._backend.set_value(APP_RUN_VALUE, cmd)
            return f"已开启 Windows 开机自启（静默入托盘）：{cmd}"
        self._backend.delete_value(APP_RUN_VALUE)
        return "已关闭 Windows 开机自启。"
