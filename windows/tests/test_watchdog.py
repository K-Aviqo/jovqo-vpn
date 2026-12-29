"""进程内核心看门狗单元测试（300MB 阈值、防抖、冷却、防循环熔断、进程退出、正常不误杀）。"""

from __future__ import annotations

import os
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.watchdog import (  # noqa: E402
    BYTES_PER_MB,
    CoreWatchdog,
    ProcessSample,
    WatchdogAction,
    read_process_rss_bytes,
)


class CoreWatchdogTest(unittest.TestCase):
    def test_normal_memory_never_kills(self) -> None:
        wd = CoreWatchdog(limit_mb=300, sustained_checks=3, cooldown_sec=60, max_restarts_in_window=3, window_sec=300)
        for step in range(10):
            dec = wd.evaluate([ProcessSample("xray", 1001, True, 86 * BYTES_PER_MB)], now=step * 20.0)
            self.assertEqual(dec.action, WatchdogAction.NONE)
            self.assertEqual(dec.ui_badge_tone, "success")
            self.assertEqual(wd.total_restarts, 0)

    def test_transient_spike_debounced_not_restarted(self) -> None:
        wd = CoreWatchdog(limit_mb=300, sustained_checks=3)
        d1 = wd.evaluate([ProcessSample("sing-box", 2002, True, 340 * BYTES_PER_MB)], now=10.0)
        d2 = wd.evaluate([ProcessSample("sing-box", 2002, True, 350 * BYTES_PER_MB)], now=30.0)
        self.assertEqual(d1.action, WatchdogAction.WARN_OVER_LIMIT)
        self.assertEqual(d2.action, WatchdogAction.WARN_OVER_LIMIT)
        # 第三次采样回落到 120MB：防抖清零，不重启
        d3 = wd.evaluate([ProcessSample("sing-box", 2002, True, 120 * BYTES_PER_MB)], now=50.0)
        self.assertEqual(d3.action, WatchdogAction.NONE)
        self.assertEqual(wd.over_limit_streak, 0)
        self.assertEqual(wd.total_restarts, 0)

    def test_sustained_over_300mb_triggers_restart_then_cooldown_and_circuit_breaker(self) -> None:
        wd = CoreWatchdog(limit_mb=300, sustained_checks=3, cooldown_sec=60.0, max_restarts_in_window=2, window_sec=300.0)
        over = [ProcessSample("xray", 3003, True, 320 * BYTES_PER_MB)]

        self.assertEqual(wd.evaluate(over, now=0.0).action, WatchdogAction.WARN_OVER_LIMIT)
        self.assertEqual(wd.evaluate(over, now=20.0).action, WatchdogAction.WARN_OVER_LIMIT)
        r1 = wd.evaluate(over, now=40.0)
        self.assertEqual(r1.action, WatchdogAction.RESTART_MEMORY_LIMIT)
        self.assertEqual(wd.total_restarts, 1)

        # 冷却期内（40s + 60s = 100s 前）持续超限也不得重复重启
        wd.evaluate(over, now=55.0)
        wd.evaluate(over, now=70.0)
        cool = wd.evaluate(over, now=85.0)
        self.assertEqual(cool.action, WatchdogAction.COOLDOWN)
        self.assertGreater(cool.cooldown_remaining_sec, 0)
        self.assertEqual(wd.total_restarts, 1)

        # 冷却结束后第 2 次重启成功
        r2 = wd.evaluate(over, now=105.0)
        self.assertEqual(r2.action, WatchdogAction.RESTART_MEMORY_LIMIT)
        self.assertEqual(wd.total_restarts, 2)

        # 300s 窗口内已达上限 2 次，再次持续超限触发防循环熔断 CIRCUIT_OPEN
        wd.evaluate(over, now=170.0)
        wd.evaluate(over, now=190.0)
        cb = wd.evaluate(over, now=210.0)
        self.assertEqual(cb.action, WatchdogAction.CIRCUIT_OPEN)
        self.assertEqual(cb.ui_badge_tone, "danger")
        self.assertEqual(wd.total_restarts, 2)

        # 手动重连 reset_session 后解除熔断
        wd.reset_session()
        self.assertEqual(wd.evaluate(over, now=220.0).action, WatchdogAction.WARN_OVER_LIMIT)

    def test_process_exit_detected(self) -> None:
        wd = CoreWatchdog(limit_mb=300)
        dec = wd.evaluate([ProcessSample("sing-box", 4004, False, 0)], now=12.0)
        self.assertEqual(dec.action, WatchdogAction.PROCESS_EXITED)
        self.assertEqual(dec.exited_process, "sing-box")

    def test_read_current_process_rss_bytes(self) -> None:
        rss = read_process_rss_bytes(os.getpid())
        self.assertIsNotNone(rss)
        self.assertGreater(int(rss or 0), 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
