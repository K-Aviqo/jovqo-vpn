"""Windows 桌面与开始菜单快捷方式管理器（JOVQO VPN.lnk）。"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys


APP_SHORTCUT_NAME = "JOVQO VPN"


@dataclass(frozen=True)
class ShortcutSpec:
    target_path: str
    arguments: str
    working_dir: str
    icon_location: str
    description: str = "JOVQO VPN - 玻璃风格可审计 Xray 客户端"


def resolve_shortcut_spec(app_dir: Path, icon_ico: Path) -> ShortcutSpec:
    if getattr(sys, "frozen", False):
        exe_path = Path(sys.executable).resolve()
        return ShortcutSpec(
            target_path=str(exe_path),
            arguments="",
            working_dir=str(exe_path.parent),
            icon_location=f"{exe_path},0",
        )

    python_exe = Path(sys.executable).resolve()
    pythonw = python_exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.is_file() else python_exe
    entry_script = (app_dir / "main.py").resolve()
    icon_loc = str(icon_ico.resolve()) if icon_ico.is_file() else f"{launcher},0"
    return ShortcutSpec(
        target_path=str(launcher),
        arguments=f'"{entry_script}"',
        working_dir=str(app_dir.resolve()),
        icon_location=icon_loc,
    )


def get_desktop_shortcut_path() -> Path:
    user_profile = os.environ.get("USERPROFILE")
    base = Path(user_profile) if user_profile else Path.home()
    return base / "Desktop" / f"{APP_SHORTCUT_NAME}.lnk"


def get_start_menu_shortcut_path() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else (Path.home() / "AppData" / "Roaming")
    return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_SHORTCUT_NAME / f"{APP_SHORTCUT_NAME}.lnk"


def _create_windows_lnk(lnk_path: Path, spec: ShortcutSpec) -> None:
    if sys.platform != "win32":
        raise RuntimeError("快捷方式创建仅支持 Windows 平台")

    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        "$WshShell = New-Object -ComObject WScript.Shell; "
        "$Shortcut = $WshShell.CreateShortcut($env:JOVQO_VPN_LNK_PATH); "
        "$Shortcut.TargetPath = $env:JOVQO_VPN_TARGET_PATH; "
        "$Shortcut.Arguments = $env:JOVQO_VPN_ARGUMENTS; "
        "$Shortcut.WorkingDirectory = $env:JOVQO_VPN_WORKING_DIR; "
        "$Shortcut.IconLocation = $env:JOVQO_VPN_ICON_LOCATION; "
        "$Shortcut.Description = $env:JOVQO_VPN_DESCRIPTION; "
        "$Shortcut.Save()"
    )
    env = os.environ.copy()
    env["JOVQO_VPN_LNK_PATH"] = str(lnk_path)
    env["JOVQO_VPN_TARGET_PATH"] = spec.target_path
    env["JOVQO_VPN_ARGUMENTS"] = spec.arguments
    env["JOVQO_VPN_WORKING_DIR"] = spec.working_dir
    env["JOVQO_VPN_ICON_LOCATION"] = spec.icon_location
    env["JOVQO_VPN_DESCRIPTION"] = spec.description

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        env=env,
        capture_output=True,
        text=True,
        timeout=10.0,
        creationflags=creationflags,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "PowerShell 创建快捷方式失败")


class ShortcutManager:
    def __init__(self, app_dir: Path, icon_ico: Path) -> None:
        self._app_dir = app_dir
        self._icon_ico = icon_ico

    @property
    def is_supported(self) -> bool:
        return sys.platform == "win32"

    def desktop_exists(self) -> bool:
        return get_desktop_shortcut_path().is_file()

    def start_menu_exists(self) -> bool:
        return get_start_menu_shortcut_path().is_file()

    def _cleanup_legacy_desktop(self) -> None:
        from core.legacy_compat import legacy_shortcut_names

        desk = get_desktop_shortcut_path().parent
        for old_name in legacy_shortcut_names():
            old_lnk = desk / f"{old_name}.lnk"
            try:
                if old_lnk.is_file():
                    old_lnk.unlink()
            except OSError:
                pass

    def _cleanup_legacy_start_menu(self) -> None:
        from core.legacy_compat import legacy_shortcut_names

        programs_dir = get_start_menu_shortcut_path().parent.parent
        for old_name in legacy_shortcut_names():
            old_dir = programs_dir / old_name
            old_lnk = old_dir / f"{old_name}.lnk"
            try:
                if old_lnk.is_file():
                    old_lnk.unlink()
                if old_dir.is_dir() and not any(old_dir.iterdir()):
                    old_dir.rmdir()
            except OSError:
                pass

    def create_desktop_shortcut(self) -> Path:
        self._cleanup_legacy_desktop()
        lnk = get_desktop_shortcut_path()
        _create_windows_lnk(lnk, resolve_shortcut_spec(self._app_dir, self._icon_ico))
        return lnk

    def remove_desktop_shortcut(self) -> bool:
        self._cleanup_legacy_desktop()
        lnk = get_desktop_shortcut_path()
        if lnk.is_file():
            lnk.unlink()
            return True
        return False

    def create_start_menu_shortcut(self) -> Path:
        self._cleanup_legacy_start_menu()
        lnk = get_start_menu_shortcut_path()
        _create_windows_lnk(lnk, resolve_shortcut_spec(self._app_dir, self._icon_ico))
        return lnk

    def remove_start_menu_shortcut(self) -> bool:
        self._cleanup_legacy_start_menu()
        lnk = get_start_menu_shortcut_path()
        removed = False
        if lnk.is_file():
            lnk.unlink()
            removed = True
        try:
            if lnk.parent.is_dir() and not any(lnk.parent.iterdir()):
                lnk.parent.rmdir()
        except OSError:
            pass
        return removed
