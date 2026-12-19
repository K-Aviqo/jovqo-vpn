"""Aviqo v4.0 Windows Firewall Kill Switch（防断线明文流量泄漏，带退出与崩溃必解除保障）。

安全与审计要点：
- 仅操作带 `Aviqo_KillSwitch_` 专属前缀的 Windows 高级防火墙出站规则，绝不修改用户原有防火墙策略。
- 仅在用户主动开启 Kill Switch 且拥有管理员权限时启用：
  放行：本机回环 (127.0.0.0/8)、局域网 RFC1918 网段、当前运行中的核心程序 (xray.exe / sing-box.exe)；
  阻断：其它应用在隧道异常中断时绕过代理直接明文出网。
- 通过本地 `.killswitch_state.json` 标记文件保证：正常退出、信号中断、崩溃或下次启动脏恢复时，
  必定清除全部 `Aviqo_KillSwitch_*` 规则，绝不让用户永久断网。
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
from typing import Protocol


RULE_PREFIX = "Aviqo_KillSwitch_"
RULE_NAMES = (
    f"{RULE_PREFIX}Allow_Core",
    f"{RULE_PREFIX}Allow_Loopback",
    f"{RULE_PREFIX}Allow_LAN",
    f"{RULE_PREFIX}Block_All_Outbound",
)


class KillSwitchBackend(Protocol):
    def is_supported(self) -> bool: ...
    def is_admin(self) -> bool: ...
    def apply_rules(self, core_exe_path: Path) -> None: ...
    def remove_rules(self) -> None: ...


class WindowsNetshKillSwitchBackend:
    """Windows 原生 netsh advfirewall 实现（零第三方依赖）。"""

    def is_supported(self) -> bool:
        return sys.platform == "win32"

    def is_admin(self) -> bool:
        from core.tun_mode import is_windows_admin
        return is_windows_admin()

    def _run_netsh(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0
        return subprocess.run(
            ["netsh", "advfirewall", "firewall"] + args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10.0,
            creationflags=creationflags,
        )

    def apply_rules(self, core_exe_path: Path) -> None:
        self.remove_rules()
        rules_cmds = [
            [
                "add", "rule", f"name={RULE_PREFIX}Allow_Core",
                "dir=out", "action=allow", f"program={core_exe_path.resolve()}", "enable=yes",
            ],
            [
                "add", "rule", f"name={RULE_PREFIX}Allow_Loopback",
                "dir=out", "action=allow", "remoteip=127.0.0.0/8,::1", "enable=yes",
            ],
            [
                "add", "rule", f"name={RULE_PREFIX}Allow_LAN",
                "dir=out", "action=allow",
                "remoteip=10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,169.254.0.0/16", "enable=yes",
            ],
            [
                "add", "rule", f"name={RULE_PREFIX}Block_All_Outbound",
                "dir=out", "action=block", "remoteip=any", "enable=yes",
            ],
        ]
        for cmd in rules_cmds:
            proc = self._run_netsh(cmd)
            if proc.returncode != 0:
                self.remove_rules()
                raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "添加 Kill Switch 防火墙规则失败")

    def remove_rules(self) -> None:
        if not self.is_supported():
            return
        for name in RULE_NAMES:
            try:
                self._run_netsh(["delete", "rule", f"name={name}"])
            except Exception:
                pass


class KillSwitchManager:
    """带异常退出自动恢复的 Kill Switch 控制器。"""

    def __init__(self, state_file: Path, backend: KillSwitchBackend | None = None) -> None:
        self._state_file = state_file
        self._backend: KillSwitchBackend = backend or WindowsNetshKillSwitchBackend()
        self._armed = False

    @property
    def is_armed(self) -> bool:
        return self._armed

    @property
    def is_supported(self) -> bool:
        return self._backend.is_supported()

    def arm(self, core_exe_path: Path) -> tuple[bool, str]:
        """启用防火墙 Kill Switch，仅放行核心进程、回环与局域网。"""
        if not self._backend.is_supported():
            self._armed = True
            self._save_marker(armed=True, core_path=str(core_exe_path))
            return True, "非 Windows 平台模拟启用 Kill Switch（仅记录状态）"

        if not self._backend.is_admin():
            return False, "Kill Switch 需要 Windows 管理员权限来配置防火墙规则，请以管理员身份重启 Aviqo。"

        try:
            self._backend.apply_rules(core_exe_path)
            self._armed = True
            self._save_marker(armed=True, core_path=str(core_exe_path))
            return True, f"Kill Switch 已激活：仅放行核心（{core_exe_path.name}）、本机回环与局域网出站。"
        except Exception as exc:
            self._armed = False
            self._clear_marker()
            return False, f"Kill Switch 激活失败：{exc}"

    def disarm(self) -> str:
        """彻底移除全部 Aviqo Kill Switch 防火墙规则（退出/崩溃必调，幂等安全）。"""
        was_armed = self._armed or self._has_marker()
        self._armed = False
        if self._backend.is_supported() and was_armed:
            try:
                self._backend.remove_rules()
            except Exception:
                pass
        self._clear_marker()
        return "已解除 Kill Switch 防火墙规则。" if was_armed else "Kill Switch 未处于激活状态。"

    def recover_from_dirty_exit(self) -> str | None:
        """启动时若发现上次异常崩溃遗留的 Kill Switch 规则，立即清除恢复联网。"""
        if not self._has_marker():
            return None
        if self._backend.is_supported():
            try:
                self._backend.remove_rules()
            except Exception:
                pass
        self._armed = False
        self._clear_marker()
        return "检测到上次异常退出残留的 Kill Switch 防火墙规则，已自动清除恢复网络。"

    def _save_marker(self, armed: bool, core_path: str) -> None:
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        self._state_file.write_text(
            json.dumps({"armed": armed, "core_path": core_path}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _has_marker(self) -> bool:
        return self._state_file.is_file()

    def _clear_marker(self) -> None:
        try:
            if self._state_file.exists():
                self._state_file.unlink()
        except OSError:
            pass
