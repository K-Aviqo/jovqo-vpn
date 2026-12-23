"""本地 Xray 流量统计采集器（上传 / 下载 / 总计与实时速率）。"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import time

from core.models import TrafficSnapshot


def parse_xray_stats_json(raw_json: str) -> tuple[int, int]:
    text = raw_json.strip()
    if not text:
        return 0, 0
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return 0, 0

    up = 0
    down = 0
    stats_list = data.get("stat") if isinstance(data, dict) else None
    if not isinstance(stats_list, list):
        return 0, 0

    for item in stats_list:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        try:
            value = max(0, int(item.get("value") or 0))
        except (ValueError, TypeError):
            value = 0
        # 单节点 tag=proxy，均衡池 tag=proxy-0/proxy-1...，全部累加
        if name.startswith("outbound>>>proxy") and name.endswith(">>>traffic>>>uplink"):
            up += value
        elif name.startswith("outbound>>>proxy") and name.endswith(">>>traffic>>>downlink"):
            down += value
    return up, down


class TrafficStatsCollector:
    def __init__(self, initial_total_up: int = 0, initial_total_down: int = 0) -> None:
        self._base_total_up = max(0, int(initial_total_up))
        self._base_total_down = max(0, int(initial_total_down))
        self._last_session_up = 0
        self._last_session_down = 0
        self._last_sample_time: float | None = None

    def reset_session(self) -> None:
        self._base_total_up += self._last_session_up
        self._base_total_down += self._last_session_down
        self._last_session_up = 0
        self._last_session_down = 0
        self._last_sample_time = None

    def reset_all(self) -> TrafficSnapshot:
        self._base_total_up = 0
        self._base_total_down = 0
        self._last_session_up = 0
        self._last_session_down = 0
        self._last_sample_time = time.monotonic()
        return TrafficSnapshot()

    def get_persisted_totals(self) -> tuple[int, int]:
        return self._base_total_up + self._last_session_up, self._base_total_down + self._last_session_down

    def update_from_counters(self, session_up: int, session_down: int, now: float | None = None) -> TrafficSnapshot:
        ts = time.monotonic() if now is None else now
        up = max(0, int(session_up))
        down = max(0, int(session_down))

        up_speed = 0.0
        down_speed = 0.0
        if self._last_sample_time is not None:
            dt = max(0.05, ts - self._last_sample_time)
            up_speed = max(0.0, (up - self._last_session_up) / dt)
            down_speed = max(0.0, (down - self._last_session_down) / dt)

        self._last_session_up = up
        self._last_session_down = down
        self._last_sample_time = ts

        return TrafficSnapshot(
            session_up=up,
            session_down=down,
            total_up=self._base_total_up + up,
            total_down=self._base_total_down + down,
            up_speed_bps=up_speed,
            down_speed_bps=down_speed,
        )

    def poll_xray(self, xray_path: Path, api_port: int, timeout: float = 2.0) -> TrafficSnapshot | None:
        if not xray_path.is_file():
            return None

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0
        cmd = [
            str(xray_path),
            "api",
            "statsquery",
            f"-server=127.0.0.1:{int(api_port)}",
            "-pattern=outbound>>>proxy>>>traffic",
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=creationflags,
            )
            if proc.returncode != 0:
                return None
            up, down = parse_xray_stats_json(proc.stdout)
            return self.update_from_counters(up, down)
        except (OSError, subprocess.SubprocessError):
            return None
