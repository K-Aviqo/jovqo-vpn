"""JOVQO VPN Windows Kill Switch（防核心意外退出后明文泄漏）。

实现方式（2026-12-21 修复）：
- 旧实现用 netsh 建 ``Block_All_Outbound remoteip=any``，且
  ``remoteip=127.0.0.0/8,::1`` 混写 IPv4/IPv6 被 netsh 判为无效地址，
  武装必然失败、规则被回滚，只留一条 WARN 日志——用户以为开着其实没开。
  另外 Windows 防火墙 block 规则优先于 allow，旧设计即使建上也会连核心一起挡。
- 新实现：把三类防火墙配置的默认出站动作设为 Block，再用 PowerShell
  NetSecurity 放行规则开口：核心程序、TUN 网卡、回环、局域网（剔除默认网关
  与 DNS 服务器地址，防 DNS 泄漏到路由器）、Tailscale 网段与 tailscaled
  程序、节点服务器地址、DHCP（UDP 67 到网关）。
  核心死亡后 TUN 网卡消失，普通应用出站无放行规则可用，IPv4/IPv6/DNS/
  WebRTC 全部被默认 Block 挡住，不会回落家里宽带直连。
- 武装前保存三类配置原默认出站动作到标记文件；解除/崩溃恢复时按原值还原，
  只删 ``JOVQO_VPN_KillSwitch_*`` 与旧版前缀规则，不动用户原有策略。
"""

from __future__ import annotations

import ipaddress
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Protocol


RULE_PREFIX = "JOVQO_VPN_KillSwitch_"
LEGACY_FIREWALL_PREFIXES = ("JOVQO_Tun_KillSwitch_", "AeroLink_KillSwitch_")
_LEGACY_SUFFIXES = ("Allow_Core", "Allow_Loopback", "Allow_LAN", "Block_All_Outbound")
# 旧版（含同前缀旧规则）全部清理名单，测试与兼容层依赖此常量。
LEGACY_RULE_NAMES = tuple(
    f"{prefix}{suffix}"
    for prefix in (*LEGACY_FIREWALL_PREFIXES, RULE_PREFIX)
    for suffix in _LEGACY_SUFFIXES
)
RULE_NAMES = (
    f"{RULE_PREFIX}Allow_Core",
    f"{RULE_PREFIX}Allow_TUN",
    f"{RULE_PREFIX}Allow_Loopback",
    f"{RULE_PREFIX}Allow_LAN",
    f"{RULE_PREFIX}Allow_LAN6",
    f"{RULE_PREFIX}Allow_Tailscale",
    f"{RULE_PREFIX}Allow_Tailscaled",
    f"{RULE_PREFIX}Allow_Node",
    f"{RULE_PREFIX}Allow_DHCP",
)

_LAN_V4_NETS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")
_LAN_V6_NETS = ("fe80::/10", "fd00::/8")
_TAILSCALE_NETS = ("100.64.0.0/10", "fd7a:115c:a1e0::/48")


def _carve(nets: tuple[str, ...], excluded: list[str]) -> list[str]:
    """从网段列表中剔除单个 IP（网关/DNS），返回 CIDR 字符串列表。"""
    result: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = [
        ipaddress.ip_network(n) for n in nets
    ]
    for raw in excluded:
        try:
            ip = ipaddress.ip_address(str(raw).split("%")[0].strip())
        except ValueError:
            continue
        carved: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        for net in result:
            if ip.version == net.version and ip in net:
                carved.extend(net.address_exclude(ipaddress.ip_network(ip)))
            else:
                carved.append(net)
        result = carved
    return [str(n) for n in result]


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _ps_array(values: list[str]) -> str:
    return "@(" + ",".join(_ps_quote(v) for v in values) + ")"


class KillSwitchBackend(Protocol):
    def is_supported(self) -> bool: ...
    def is_admin(self) -> bool: ...
    def apply_rules(self, core_exe_path: Path, **kwargs: Any) -> dict[str, Any] | None: ...
    def remove_rules(self, state: dict[str, Any] | None = None) -> None: ...


class WindowsNetshKillSwitchBackend:
    """Windows 防火墙后端（PowerShell NetSecurity + netsh 清理旧规则）。"""

    def is_supported(self) -> bool:
        return sys.platform == "win32"

    def is_admin(self) -> bool:
        from core.tun_mode import is_windows_admin

        return is_windows_admin()

    # ------------------------------------------------------------ 执行器
    def _run_netsh(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0
        return subprocess.run(
            ["netsh", "advfirewall", "firewall"] + args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15.0,
            creationflags=creationflags,
        )

    def _run_powershell(self, script: str, timeout: float = 60.0) -> subprocess.CompletedProcess[str]:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0
        return subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=creationflags,
        )

    # ------------------------------------------------------------ 环境探测
    def _detect_environment(self) -> dict[str, Any]:
        script = (
            "$ErrorActionPreference='SilentlyContinue';"
            "$gw4=@(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object RouteMetric | "
            "Select-Object -ExpandProperty NextHop);"
            "$gw6=@(Get-NetRoute -DestinationPrefix '::/0' | Sort-Object RouteMetric | "
            "Select-Object -ExpandProperty NextHop);"
            "$dns=@(Get-DnsClientServerAddress | Select-Object -ExpandProperty ServerAddresses);"
            "$ts=(Get-Process tailscaled -ErrorAction SilentlyContinue | Select-Object -First 1).Path;"
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "@{gateways=@($gw4+$gw6);dns=@($dns);tailscaled=[string]$ts} | ConvertTo-Json -Compress"
        )
        try:
            proc = self._run_powershell(script, timeout=30.0)
            for line in reversed(proc.stdout.splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    data = json.loads(line)
                    if isinstance(data, dict):
                        return data
        except Exception:
            pass
        return {"gateways": [], "dns": [], "tailscaled": ""}

    # ------------------------------------------------------------ 武装
    def apply_rules(
        self,
        core_exe_path: Path,
        node_address: str = "",
        tun_interface_name: str = "",
    ) -> dict[str, Any]:
        env = self._detect_environment()
        gateways = [str(x) for x in env.get("gateways") or []]
        dns_servers = [str(x) for x in env.get("dns") or []]
        excluded = gateways + dns_servers

        core_paths: list[str] = []
        for candidate in (
            Path(core_exe_path),
            Path(core_exe_path).parent / "sing-box.exe",
            Path(core_exe_path).parent / "jovqo-vpn-core.exe",
            Path(core_exe_path).parent / "xray.exe",
        ):
            try:
                resolved = str(candidate.resolve())
            except OSError:
                resolved = str(candidate)
            if candidate.is_file() and resolved not in core_paths:
                core_paths.append(resolved)
        if not core_paths:
            core_paths = [str(core_exe_path)]

        tailscaled = str(env.get("tailscaled") or "")
        if not tailscaled or not Path(tailscaled).is_file():
            fallback = Path(r"C:\Program Files\Tailscale\tailscaled.exe")
            tailscaled = str(fallback) if fallback.is_file() else ""

        node_ip = ""
        try:
            node_ip = str(ipaddress.ip_address(str(node_address).strip().strip("[]")))
        except ValueError:
            node_ip = ""

        lan_v4 = _carve(_LAN_V4_NETS, excluded)
        lan_v6 = _carve(_LAN_V6_NETS, excluded)
        dhcp_gateways = [
            g for g in gateways
            if _is_ipv4(g)
        ]

        rule_cmds: list[str] = []
        for idx, path in enumerate(core_paths):
            name = f"{RULE_PREFIX}Allow_Core" if idx == 0 else f"{RULE_PREFIX}Allow_Core{idx + 1}"
            rule_cmds.append(
                f"New-NetFirewallRule -DisplayName {_ps_quote(name)} -Direction Outbound "
                f"-Action Allow -Program {_ps_quote(path)} -Profile Any -Enabled True | Out-Null"
            )
        if tun_interface_name.strip():
            rule_cmds.append(
                f"New-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + 'Allow_TUN')} -Direction Outbound "
                f"-Action Allow -InterfaceAlias {_ps_quote(tun_interface_name.strip())} "
                "-Profile Any -Enabled True | Out-Null"
            )
        rule_cmds.append(
            f"New-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + 'Allow_Loopback')} -Direction Outbound "
            "-Action Allow -RemoteAddress @('127.0.0.0/8') -Profile Any -Enabled True | Out-Null"
        )
        if lan_v4:
            rule_cmds.append(
                f"New-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + 'Allow_LAN')} -Direction Outbound "
                f"-Action Allow -RemoteAddress {_ps_array(lan_v4)} -Profile Any -Enabled True | Out-Null"
            )
        if lan_v6:
            rule_cmds.append(
                f"New-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + 'Allow_LAN6')} -Direction Outbound "
                f"-Action Allow -RemoteAddress {_ps_array(lan_v6)} -Profile Any -Enabled True | Out-Null"
            )
        rule_cmds.append(
            f"New-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + 'Allow_Tailscale')} -Direction Outbound "
            f"-Action Allow -RemoteAddress {_ps_array(list(_TAILSCALE_NETS))} -Profile Any -Enabled True | Out-Null"
        )
        if tailscaled:
            rule_cmds.append(
                f"New-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + 'Allow_Tailscaled')} -Direction Outbound "
                f"-Action Allow -Program {_ps_quote(tailscaled)} -Profile Any -Enabled True | Out-Null"
            )
        if node_ip:
            rule_cmds.append(
                f"New-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + 'Allow_Node')} -Direction Outbound "
                f"-Action Allow -RemoteAddress @({_ps_quote(node_ip)}) -Profile Any -Enabled True | Out-Null"
            )
        if dhcp_gateways:
            rule_cmds.append(
                f"New-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + 'Allow_DHCP')} -Direction Outbound "
                f"-Action Allow -Protocol UDP -RemotePort 67 -RemoteAddress {_ps_array(dhcp_gateways)} "
                "-Profile Any -Enabled True | Out-Null"
            )

        script = (
            "$ErrorActionPreference='Stop';"
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "$profiles=@{};"
            "foreach($p in Get-NetFirewallProfile){$profiles[$p.Name.ToString()]=$p.DefaultOutboundAction.ToString()};"
            # 残留再武装防护：已有本软件规则且三档全 Block = 上次未解除的残留，"
            # 原状按 Windows 默认 NotConfigured 记，绝不把 Block 记成原状，
            # 否则断开还原时又回到 Block，浏览器/其他 VPN 全部上不了网（2026-12-23 实机事故）。
            f"$hadRules=@(Get-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + '*')} -ErrorAction SilentlyContinue).Count;"
            "if($hadRules -gt 0 -and @($profiles.Values | Where-Object {$_ -ne 'Block'}).Count -eq 0)"
            "{foreach($k in @($profiles.Keys)){$profiles[$k]='NotConfigured'}};"
            "try{"
            f"Get-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + '*')} -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue;"
            + "".join(
                f"Get-NetFirewallRule -DisplayName {_ps_quote(p + '*')} -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue;"
                for p in LEGACY_FIREWALL_PREFIXES
            )
            + ";".join(rule_cmds)
            + ";Set-NetFirewallProfile -Profile Domain,Private,Public -DefaultOutboundAction Block;"
            "$bad=@(Get-NetFirewallProfile | Where-Object {$_.DefaultOutboundAction -ne 'Block'});"
            "if($bad.Count -gt 0){throw 'DefaultOutboundAction not Block on all profiles'};"
            f"$rules=@(Get-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + '*')} | Select-Object -ExpandProperty DisplayName);"
            "if($rules.Count -lt 4){throw 'Kill Switch rules missing after arm'};"
            "'JOVQO_KS_JSON=' + (@{profiles=$profiles;rules=@($rules)} | ConvertTo-Json -Compress);"
            "}catch{"
            f"Get-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + '*')} -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue;"
            "foreach($k in $profiles.Keys){try{Set-NetFirewallProfile -Profile $k -DefaultOutboundAction $profiles[$k]}catch{}};"
            "Write-Error $_.Exception.Message; exit 1}"
        )
        proc = self._run_powershell(script)
        state: dict[str, Any] | None = None
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.startswith("JOVQO_KS_JSON="):
                try:
                    state = json.loads(line[len("JOVQO_KS_JSON="):])
                except json.JSONDecodeError:
                    state = None
        if proc.returncode != 0 or not state:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            raise RuntimeError(detail[-1] if detail else "Kill Switch 武装失败")
        state["excluded_gateways_dns"] = excluded
        state["node_ip"] = node_ip
        return state

    # ------------------------------------------------------------ 解除
    def remove_rules(self, state: dict[str, Any] | None = None) -> None:
        """删规则 + 还原默认出站 + 回读验证。失败抛 RuntimeError，绝不假装已解除。

        state 缺失/损坏时三档一律还原 NotConfigured（Windows 默认）：
        宁可回到系统默认，也不能把用户留在全 Block 上不了网（2026-12-23 事故）。
        """
        if not self.is_supported():
            return
        for name in LEGACY_RULE_NAMES:
            try:
                self._run_netsh(["delete", "rule", f"name={name}"])
            except Exception:
                pass
        profiles = (state or {}).get("profiles") if isinstance(state, dict) else None
        restore: dict[str, str] = {}
        for profile in ("Domain", "Private", "Public"):
            action = profiles.get(profile) if isinstance(profiles, dict) else None
            restore[profile] = action if action in ("NotConfigured", "Allow", "Block") else "NotConfigured"
        # 原状三档全 Block 只可能是残留误记（见 apply 防护），按默认还原
        if all(v == "Block" for v in restore.values()):
            restore = {k: "NotConfigured" for k in restore}
        restore_cmds = "".join(
            f"Set-NetFirewallProfile -Profile {profile} -DefaultOutboundAction {action};"
            for profile, action in restore.items()
        )
        script = (
            "$ErrorActionPreference='Stop';"
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            f"Get-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + '*')} -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue;"
            + "".join(
                f"Get-NetFirewallRule -DisplayName {_ps_quote(pfx + '*')} -ErrorAction SilentlyContinue | Remove-NetFirewallRule -ErrorAction SilentlyContinue;"
                for pfx in LEGACY_FIREWALL_PREFIXES
            )
            + restore_cmds
            + f"$left=@(Get-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + '*')} -ErrorAction SilentlyContinue).Count;"
            "$prof=@{};foreach($p in Get-NetFirewallProfile){$prof[$p.Name.ToString()]=$p.DefaultOutboundAction.ToString()};"
            "'JOVQO_KS_REMOVE=' + (@{left=$left;profiles=$prof} | ConvertTo-Json -Compress)"
        )
        proc = self._run_powershell(script, timeout=60.0)
        result = None
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.startswith("JOVQO_KS_REMOVE="):
                try:
                    result = json.loads(line[len("JOVQO_KS_REMOVE="):])
                except json.JSONDecodeError:
                    result = None
        if proc.returncode != 0 or not isinstance(result, dict):
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            raise RuntimeError("Kill Switch 解除失败：" + (detail[-1] if detail else "PowerShell 无回读"))
        if int(result.get("left") or 0) > 0:
            raise RuntimeError(f"Kill Switch 解除失败：仍残留 {result.get('left')} 条规则")
        got = result.get("profiles") or {}
        bad = {k: got.get(k) for k, v in restore.items() if got.get(k) != v}
        if bad:
            raise RuntimeError(f"Kill Switch 解除失败：防火墙默认出站未还原 {bad}")

    def stranded_state(self) -> dict[str, Any] | None:
        """无标记时探测残留：本软件规则还在，或三档全 Block。返回状态 dict 或 None。"""
        if not self.is_supported():
            return None
        script = (
            "$ErrorActionPreference='SilentlyContinue';"
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            f"$n=@(Get-NetFirewallRule -DisplayName {_ps_quote(RULE_PREFIX + '*')}).Count;"
            "$prof=@{};foreach($p in Get-NetFirewallProfile){$prof[$p.Name.ToString()]=$p.DefaultOutboundAction.ToString()};"
            "'JOVQO_KS_STATE=' + (@{rules=$n;profiles=$prof} | ConvertTo-Json -Compress)"
        )
        try:
            proc = self._run_powershell(script, timeout=30.0)
            for line in proc.stdout.splitlines():
                line = line.strip()
                if line.startswith("JOVQO_KS_STATE="):
                    data = json.loads(line[len("JOVQO_KS_STATE="):])
                    if isinstance(data, dict):
                        return data
        except Exception:
            pass
        return None


def _is_ipv4(value: str) -> bool:
    try:
        return ipaddress.ip_address(str(value).strip()).version == 4
    except ValueError:
        return False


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

    def arm(
        self,
        core_exe_path: Path,
        node_address: str = "",
        tun_interface_name: str = "",
    ) -> tuple[bool, str]:
        """启用 Kill Switch：默认出站 Block，仅放行核心/TUN/回环/局域网/Tailscale/节点。"""
        if not self._backend.is_supported():
            self._armed = True
            self._save_marker(armed=True, core_path=str(core_exe_path), state=None)
            return True, "非 Windows 平台模拟启用 Kill Switch（仅记录状态）"

        if not self._backend.is_admin():
            self._armed = False
            return False, "Kill Switch 需要 Windows 管理员权限来配置防火墙规则，请以管理员身份重启 JOVQO VPN。"

        try:
            try:
                state = self._backend.apply_rules(
                    core_exe_path,
                    node_address=node_address,
                    tun_interface_name=tun_interface_name,
                )
            except TypeError:
                state = self._backend.apply_rules(core_exe_path)  # type: ignore[call-arg]
            self._armed = True
            self._save_marker(
                armed=True,
                core_path=str(core_exe_path),
                state=state if isinstance(state, dict) else None,
            )
            return True, (
                f"Kill Switch 已武装：默认出站阻断，仅放行核心（{core_exe_path.name}）、"
                "TUN 网卡、回环、局域网、Tailscale 与节点地址；核心意外退出不会明文泄漏。"
            )
        except Exception as exc:
            self._armed = False
            self._clear_marker()
            return False, f"Kill Switch 激活失败：{exc}"

    def _stranded(self) -> bool:
        fn = getattr(self._backend, "stranded_state", None)
        if not callable(fn):
            return False
        try:
            data = fn()
        except Exception:
            return False
        if not isinstance(data, dict):
            return False
        if int(data.get("rules") or 0) > 0:
            return True
        prof = data.get("profiles") or {}
        return len(prof) >= 3 and all(v == "Block" for v in prof.values())

    def disarm(self) -> str:
        """彻底移除规则并还原默认出站（幂等）。验证通过才清标记；
        失败保留标记与武装状态并明示，绝不假装已解除把用户留在断网里。"""
        was_armed = self._armed or self._has_marker()
        state = self._read_marker_state()
        if not self._backend.is_supported():
            self._armed = False
            self._clear_marker()
            return "已解除 Kill Switch 防火墙规则。" if was_armed else "Kill Switch 未处于激活状态。"
        if not was_armed and not self._stranded():
            return "Kill Switch 未处于激活状态。"
        try:
            self._remove(state)
        except Exception as exc:
            self._armed = True
            return f"Kill Switch 解除失败，网络仍被防火墙阻断：{exc}。请以管理员身份运行后重试断开。"
        self._armed = False
        self._clear_marker()
        return "已解除 Kill Switch 防火墙规则，网络已恢复。"

    def recover_from_dirty_exit(self) -> str | None:
        """启动时清除残留：有标记，或无标记但规则/全 Block 残留（旧版清标记事故）。"""
        if not self._has_marker() and not (self._backend.is_supported() and self._stranded()):
            return None
        state = self._read_marker_state()
        if self._backend.is_supported():
            try:
                self._remove(state)
            except Exception as exc:
                self._armed = True
                return f"检测到 Kill Switch 残留但清除失败，网络可能仍被阻断：{exc}。请以管理员身份运行。"
        self._armed = False
        self._clear_marker()
        return "检测到上次异常退出残留的 Kill Switch 防火墙规则，已自动清除恢复网络。"

    def _remove(self, state: dict[str, Any] | None) -> None:
        try:
            self._backend.remove_rules(state)
        except TypeError:
            self._backend.remove_rules()  # type: ignore[call-arg]

    def _save_marker(self, armed: bool, core_path: str, state: dict[str, Any] | None) -> None:
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        self._state_file.write_text(
            json.dumps(
                {"armed": armed, "core_path": core_path, "backend_state": state},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def _read_marker_state(self) -> dict[str, Any] | None:
        try:
            data = json.loads(self._state_file.read_text(encoding="utf-8"))
            state = data.get("backend_state") if isinstance(data, dict) else None
            return state if isinstance(state, dict) else None
        except Exception:
            return None

    def _has_marker(self) -> bool:
        return self._state_file.is_file()

    def _clear_marker(self) -> None:
        try:
            if self._state_file.exists():
                self._state_file.unlink()
        except OSError:
            pass
