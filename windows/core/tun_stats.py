"""TUN 模式流量统计：读 Windows 网卡计数器（JOVQO VPN Tun）。

根因：原 _poll_traffic_async 只在 active_core_name == "xray" 时轮询
Xray stats API；TUN 模式核心是 sing-box，无该 API，统计被跳过。

方案：轮询 TUN 网卡 ReceivedBytes/SentBytes，取相对连接基线的增量
喂给现有 TrafficStatsCollector.update_from_counters()，复用速率/累计/
持久化/熔断逻辑。网卡计数在重连后可能清零或继续累计，用基线+回退
处理：counter < baseline 时把当前值视为新基线后的增量起点。
"""
from __future__ import annotations

import ctypes
import json
import subprocess
import sys


class _GUID(ctypes.Structure):
    _fields_ = [
        ("d1", ctypes.c_uint32),
        ("d2", ctypes.c_uint16),
        ("d3", ctypes.c_uint16),
        ("d4", ctypes.c_ubyte * 8),
    ]


class _MIB_IF_ROW2(ctypes.Structure):
    """Windows SDK netioapi.h MIB_IF_ROW2 (1352 bytes, c_uint16 保证跨平台 WCHAR=2B 对齐)。"""

    _fields_ = [
        ("InterfaceLuid", ctypes.c_uint64),
        ("InterfaceIndex", ctypes.c_uint32),
        ("InterfaceGuid", _GUID),
        ("Alias", ctypes.c_uint16 * 257),
        ("Description", ctypes.c_uint16 * 257),
        ("PhysicalAddressLength", ctypes.c_uint32),
        ("PhysicalAddress", ctypes.c_ubyte * 32),
        ("PermanentPhysicalAddress", ctypes.c_ubyte * 32),
        ("Mtu", ctypes.c_uint32),
        ("Type", ctypes.c_uint32),
        ("TunnelType", ctypes.c_uint32),
        ("MediaType", ctypes.c_uint32),
        ("PhysicalMediumType", ctypes.c_uint32),
        ("AccessType", ctypes.c_uint32),
        ("DirectionType", ctypes.c_uint32),
        ("InterfaceAndOperStatusFlags", ctypes.c_ubyte),
        ("OperStatus", ctypes.c_uint32),
        ("AdminStatus", ctypes.c_uint32),
        ("MediaConnectState", ctypes.c_uint32),
        ("NetworkGuid", _GUID),
        ("ConnectionType", ctypes.c_uint32),
        ("TransmitLinkSpeed", ctypes.c_uint64),
        ("ReceiveLinkSpeed", ctypes.c_uint64),
        ("InOctets", ctypes.c_uint64),
        ("InUcastPkts", ctypes.c_uint64),
        ("InNUcastPkts", ctypes.c_uint64),
        ("InDiscards", ctypes.c_uint64),
        ("InErrors", ctypes.c_uint64),
        ("InUnknownProtos", ctypes.c_uint64),
        ("InUcastOctets", ctypes.c_uint64),
        ("InMulticastOctets", ctypes.c_uint64),
        ("InBroadcastOctets", ctypes.c_uint64),
        ("OutOctets", ctypes.c_uint64),
        ("OutUcastPkts", ctypes.c_uint64),
        ("OutNUcastPkts", ctypes.c_uint64),
        ("OutDiscards", ctypes.c_uint64),
        ("OutErrors", ctypes.c_uint64),
        ("OutQLen", ctypes.c_uint64),
        ("OutUcastOctets", ctypes.c_uint64),
        ("OutMulticastOctets", ctypes.c_uint64),
        ("OutBroadcastOctets", ctypes.c_uint64),
    ]


def _read_adapter_counters_win32(interface_name: str) -> tuple[int, int] | None:
    """进程内直接调用 iphlpapi.GetIfEntry2（<0.1ms，零子进程开销）。"""
    try:
        iphlpapi = ctypes.windll.iphlpapi
        luid = ctypes.c_uint64(0)
        rc = iphlpapi.ConvertInterfaceAliasToLuid(ctypes.c_wchar_p(interface_name), ctypes.byref(luid))
        if rc != 0:
            return None
        row = _MIB_IF_ROW2()
        row.InterfaceLuid = luid.value
        if iphlpapi.GetIfEntry2(ctypes.byref(row)) != 0:
            return None
        return max(0, int(row.OutOctets)), max(0, int(row.InOctets))
    except Exception:
        return None


def read_adapter_counters(interface_name: str, timeout: float = 3.0) -> tuple[int, int] | None:
    """返回 (sent_bytes, received_bytes)；优先原生 Win32 API，失败回退 PowerShell。"""
    if sys.platform != "win32" or not interface_name.strip():
        return None
    clean = interface_name.strip()
    fast = _read_adapter_counters_win32(clean)
    if fast is not None:
        return fast
    name = clean.replace("'", "''")
    cmd = [
        "powershell", "-NoProfile", "-NonInteractive", "-Command",
        f"$s=Get-NetAdapterStatistics -Name '{name}' -ErrorAction Stop;"
        "[pscustomobject]@{sent=[int64]$s.SentBytes;recv=[int64]$s.ReceivedBytes}"
        "|ConvertTo-Json -Compress",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout.strip())
        return max(0, int(data["sent"])), max(0, int(data["recv"]))
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


class TunCounterTracker:
    """把网卡绝对计数转成会话增量（处理计数清零/网卡重建）。"""

    def __init__(self) -> None:
        self._base_sent: int | None = None
        self._base_recv: int | None = None
        self._acc_sent = 0
        self._acc_recv = 0
        self._last_sent = 0
        self._last_recv = 0

    def reset(self) -> None:
        self.__init__()

    def update(self, sent: int, recv: int) -> tuple[int, int]:
        sent, recv = max(0, int(sent)), max(0, int(recv))
        if self._base_sent is None:
            self._base_sent, self._base_recv = sent, recv
            self._last_sent, self._last_recv = sent, recv
            return 0, 0
        # 计数回退（网卡重建清零）：已累计部分保留，新计数从 0 起算增量
        if sent < self._last_sent:
            self._acc_sent += self._last_sent - self._base_sent
            self._base_sent = 0
        if recv < self._last_recv:
            self._acc_recv += self._last_recv - self._base_recv
            self._base_recv = 0
        self._last_sent, self._last_recv = sent, recv
        return (self._acc_sent + sent - self._base_sent,
                self._acc_recv + recv - self._base_recv)
