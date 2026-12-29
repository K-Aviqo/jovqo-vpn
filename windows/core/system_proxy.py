"""Windows 系统代理管理器（带退出自动关闭与异常断电恢复机制）。"""

from __future__ import annotations

from dataclasses import dataclass
import ctypes
import json
from pathlib import Path
import sys
from typing import Protocol


INTERNET_SETTINGS_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
INTERNET_OPTION_SETTINGS_CHANGED = 39
INTERNET_OPTION_REFRESH = 37

DEFAULT_BYPASS_LIST = (
    "localhost;127.*;10.*;172.16.*;172.17.*;172.18.*;172.19.*;172.20.*;"
    "172.21.*;172.22.*;172.23.*;172.24.*;172.25.*;172.26.*;172.27.*;"
    "172.28.*;172.29.*;172.30.*;172.31.*;192.168.*;<local>"
)


@dataclass
class ProxySnapshot:
    enabled: bool
    server: str
    override: str


class ProxyBackend(Protocol):
    def is_supported(self) -> bool: ...
    def read(self) -> ProxySnapshot: ...
    def write(self, snapshot: ProxySnapshot) -> None: ...


class WindowsRegistryProxyBackend:
    def is_supported(self) -> bool:
        return sys.platform == "win32"

    def read(self) -> ProxySnapshot:
        if not self.is_supported():
            return ProxySnapshot(enabled=False, server="", override="")
        import winreg

        enabled = False
        server = ""
        override = ""
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INTERNET_SETTINGS_SUBKEY, 0, winreg.KEY_READ) as key:
            try:
                val, _ = winreg.QueryValueEx(key, "ProxyEnable")
                enabled = bool(val)
            except FileNotFoundError:
                enabled = False
            try:
                val, _ = winreg.QueryValueEx(key, "ProxyServer")
                server = str(val)
            except FileNotFoundError:
                server = ""
            try:
                val, _ = winreg.QueryValueEx(key, "ProxyOverride")
                override = str(val)
            except FileNotFoundError:
                override = ""
        return ProxySnapshot(enabled=enabled, server=server, override=override)

    def write(self, snapshot: ProxySnapshot) -> None:
        if not self.is_supported():
            return
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INTERNET_SETTINGS_SUBKEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1 if snapshot.enabled else 0)
            winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, snapshot.server or "")
            if snapshot.override or not snapshot.enabled:
                winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, snapshot.override or "")

        wininet = ctypes.windll.wininet
        wininet.InternetSetOptionW(0, INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
        wininet.InternetSetOptionW(0, INTERNET_OPTION_REFRESH, 0, 0)


class SystemProxyManager:
    def __init__(self, state_file: Path, backend: ProxyBackend | None = None) -> None:
        self._state_file = state_file
        self._backend: ProxyBackend = backend or WindowsRegistryProxyBackend()
        self._active = False
        self._applied_server = ""

    @property
    def is_supported(self) -> bool:
        return self._backend.is_supported()

    @property
    def is_enabled_by_app(self) -> bool:
        return self._active

    def enable(self, host: str, http_port: int, bypass: str = DEFAULT_BYPASS_LIST) -> str:
        proxy_server = f"{host}:{int(http_port)}"
        if not self._backend.is_supported():
            self._active = True
            self._applied_server = proxy_server
            self._save_marker(managed=True, applied_server=proxy_server, previous=ProxySnapshot(False, "", ""))
            return f"非 Windows 平台模拟开启系统代理：{proxy_server}"

        previous = self._backend.read()
        # 若注册表中已是本程序上次残留的同一地址且标记仍在，不把死端口当作原配置覆盖
        existing_marker = self._load_marker()
        if existing_marker and existing_marker.get("managed_by_app") and previous.server == proxy_server:
            previous = ProxySnapshot(
                enabled=bool(existing_marker.get("previous_enabled")),
                server=str(existing_marker.get("previous_server") or ""),
                override=str(existing_marker.get("previous_override") or ""),
            )
        self._backend.write(ProxySnapshot(enabled=True, server=proxy_server, override=bypass))
        self._active = True
        self._applied_server = proxy_server
        self._save_marker(managed=True, applied_server=proxy_server, previous=previous)
        return f"已开启 Windows 系统代理：{proxy_server}"

    def disable(self) -> str:
        marker = self._load_marker()
        was_managed = self._active or bool(marker and marker.get("managed_by_app"))
        self._active = False
        self._applied_server = ""

        if not self._backend.is_supported():
            self._clear_marker()
            return "已关闭系统代理（非 Windows 模拟）"

        current = self._backend.read()
        applied_server = str(marker.get("applied_server", "")) if marker else ""

        # 只动本程序自己开的代理；别人的代理（v2rayN 等）绝不关
        if was_managed or (applied_server and current.server == applied_server):
            if marker and "previous_enabled" in marker:
                # 恢复开启前的原代理配置，并清空本程序写入的死端口残留
                self._backend.write(
                    ProxySnapshot(
                        enabled=bool(marker.get("previous_enabled")),
                        server=str(marker.get("previous_server") or ""),
                        override=str(marker.get("previous_override") or ""),
                    )
                )
            else:
                self._backend.write(
                    ProxySnapshot(
                        enabled=False,
                        server="",
                        override=current.override or DEFAULT_BYPASS_LIST,
                    )
                )
            self._clear_marker()
            return "已关闭 Windows 系统代理并恢复原配置"

        self._clear_marker()
        return "系统代理非本程序开启，未作改动"

    def recover_from_dirty_exit(self) -> str | None:
        marker = self._load_marker()
        if not marker or not marker.get("managed_by_app"):
            return None

        applied_server = str(marker.get("applied_server") or "")
        if self._backend.is_supported():
            current = self._backend.read()
            if (current.enabled or current.server == applied_server) and (not applied_server or current.server == applied_server):
                if "previous_enabled" in marker:
                    self._backend.write(
                        ProxySnapshot(
                            enabled=bool(marker.get("previous_enabled")),
                            server=str(marker.get("previous_server") or ""),
                            override=str(marker.get("previous_override") or ""),
                        )
                    )
                else:
                    self._backend.write(
                        ProxySnapshot(
                            enabled=False,
                            server="",
                            override=current.override or DEFAULT_BYPASS_LIST,
                        )
                    )
                self._clear_marker()
                return f"检测到上次异常退出残留的系统代理（{applied_server}），已自动还原。"
        self._clear_marker()
        return None

    def _save_marker(self, managed: bool, applied_server: str, previous: ProxySnapshot) -> None:
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "managed_by_app": managed,
            "applied_server": applied_server,
            "previous_enabled": previous.enabled,
            "previous_server": previous.server,
            "previous_override": previous.override,
        }
        self._state_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_marker(self) -> dict | None:
        if not self._state_file.is_file():
            return None
        try:
            return json.loads(self._state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _clear_marker(self) -> None:
        try:
            if self._state_file.exists():
                self._state_file.unlink()
        except OSError:
            pass
