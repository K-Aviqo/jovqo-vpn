"""Windows 原生全局快捷键管理器（RegisterHotKey / UnregisterHotKey，无键盘钩子）。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys


WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
DEFAULT_HOTKEY_ID = 0x414C  # "AL"


def parse_hotkey_string(hotkey: str) -> tuple[int, int]:
    raw = hotkey.strip()
    if not raw:
        raise ValueError("快捷键不能为空")

    parts = [p.strip().upper() for p in raw.split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError("全局快捷键至少需包含一个修饰键（Ctrl/Alt/Shift）与一个主键，例如 Ctrl+Alt+P")

    modifiers = 0
    key_token = ""
    for token in parts:
        if token in {"CTRL", "CONTROL"}:
            modifiers |= MOD_CONTROL
        elif token == "ALT":
            modifiers |= MOD_ALT
        elif token == "SHIFT":
            modifiers |= MOD_SHIFT
        elif token in {"WIN", "SUPER", "META"}:
            modifiers |= MOD_WIN
        else:
            if key_token:
                raise ValueError(f"快捷键包含多个主键：{hotkey}")
            key_token = token

    if modifiers == 0:
        raise ValueError("全局快捷键必须包含修饰键（Ctrl / Alt / Shift）")
    if not key_token:
        raise ValueError("全局快捷键缺少主键（例如 P 或 F9）")

    if len(key_token) == 1 and ("A" <= key_token <= "Z" or "0" <= key_token <= "9"):
        vk = ord(key_token)
    elif key_token.startswith("F") and key_token[1:].isdigit():
        num = int(key_token[1:])
        if not (1 <= num <= 12):
            raise ValueError(f"不支持的功能键：{key_token}")
        vk = 0x6F + num
    else:
        raise ValueError(f"不支持的主键：{key_token}（支持 A-Z、0-9、F1-F12）")

    return modifiers | MOD_NOREPEAT, vk


class WindowsGlobalHotkey:
    def __init__(self, hotkey_id: int = DEFAULT_HOTKEY_ID) -> None:
        self._hotkey_id = hotkey_id
        self._hwnd: int | None = None
        self._registered = False
        self._current_combo = ""

    @property
    def is_supported(self) -> bool:
        return sys.platform == "win32"

    @property
    def current_combo(self) -> str:
        return self._current_combo

    @property
    def hotkey_id(self) -> int:
        return self._hotkey_id

    def register(self, hwnd: int, combo: str) -> tuple[bool, str]:
        self.unregister()
        cleaned = combo.strip()
        if not cleaned:
            return True, "已禁用全局快捷键"

        try:
            modifiers, vk = parse_hotkey_string(cleaned)
        except ValueError as exc:
            return False, str(exc)

        if not self.is_supported:
            self._current_combo = cleaned
            return True, f"非 Windows 平台已记录快捷键配置：{cleaned}"

        ok = bool(ctypes.windll.user32.RegisterHotKey(wintypes.HWND(hwnd), self._hotkey_id, modifiers, vk))
        if not ok:
            return False, f"全局快捷键 {cleaned} 注册失败（可能已被其他程序占用，请更换组合键）"

        self._hwnd = hwnd
        self._registered = True
        self._current_combo = cleaned
        return True, f"已注册全局快捷键：{cleaned}（一键开关系统代理）"

    def unregister(self) -> None:
        if self._registered and self._hwnd is not None and self.is_supported:
            try:
                ctypes.windll.user32.UnregisterHotKey(wintypes.HWND(self._hwnd), self._hotkey_id)
            except Exception:
                pass
        self._registered = False
        self._hwnd = None
        self._current_combo = ""
