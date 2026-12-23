"""Windows 11 原生毛玻璃 / 云母材质（DWM Backdrop）与深色标题栏适配。

说明：
- 在 Windows 11 (22H2+) 上通过系统原生 `dwmapi.dll` 开启 Acrylic/Mica 背景、圆角窗口与沉浸式标题栏。
- 在 Windows 10 或非 Windows 系统上安全跳过，不影响界面正常渲染。
"""

from __future__ import annotations

import ctypes
import sys


DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38

DWMWCP_ROUND = 2
DWMSBT_MAINWINDOW = 2       # Mica
DWMSBT_TRANSIENTWINDOW = 3  # Acrylic 毛玻璃
DWMSBT_TABBEDWINDOW = 4     # Mica Alt


def apply_windows_liquid_glass(hwnd: int, dark: bool = True) -> bool:
    """尝试对指定窗口应用 Windows 11 原生毛玻璃与沉浸式标题栏。"""
    if sys.platform != "win32" or not hwnd:
        return False

    try:
        dwmapi = ctypes.windll.dwmapi
        dark_val = ctypes.c_int(1 if dark else 0)
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            DWMWA_USE_IMMERSIVE_DARK_MODE,
            ctypes.byref(dark_val),
            ctypes.sizeof(dark_val),
        )

        corner_val = ctypes.c_int(DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(hwnd),
            DWMWA_WINDOW_CORNER_PREFERENCE,
            ctypes.byref(corner_val),
            ctypes.sizeof(corner_val),
        )

        # 克制版玻璃：用 Mica 实底材质而非 Acrylic 重模糊。
        # Acrylic 全窗模糊会吃掉小字对比度且滚动/切页反复重绘导致不丝滑；
        # Mica 保留材质感但底色实、重绘便宜，玻璃只做侧边/顶部装饰。
        build = sys.getwindowsversion().build  # type: ignore[attr-defined]
        if build >= 22621:
            backdrop = ctypes.c_int(DWMSBT_MAINWINDOW)
            dwmapi.DwmSetWindowAttribute(
                ctypes.c_void_p(hwnd),
                DWMWA_SYSTEMBACKDROP_TYPE,
                ctypes.byref(backdrop),
                ctypes.sizeof(backdrop),
            )
        return True
    except Exception:
        return False
