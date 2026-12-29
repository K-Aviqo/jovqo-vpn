"""连接/断开异步化回归测试（离屏 Qt + 假核心，不联网、不动真实系统）。

验证：点连接/断开时界面线程立即返回（不被停核心/等端口/防火墙/注册表阻塞），
后台完成后状态一致；防连点；连接中收到断开请求会排队并最终断开；
核心起不来时清理并回到未连接，按钮可再次点击。
"""
from __future__ import annotations

import os
import stat
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from core.backup import BackupManager  # noqa: E402
from core.kill_switch import KillSwitchManager  # noqa: E402
from core.log_store import LogStore  # noqa: E402
from core.models import AppSettings, ProxyNode  # noqa: E402
from core.paths import AppPaths  # noqa: E402
from core.storage import LocalConfigStore  # noqa: E402
from core.system_proxy import SystemProxyManager  # noqa: E402
from core.connection_state import ConnectionState  # noqa: E402

FAKE_CORE = textwrap.dedent('''\
    #!/usr/bin/env python3
    import json, socket, sys, time
    cfg = json.load(open(sys.argv[3]))
    delay = float(__import__("os").environ.get("FAKE_CORE_DELAY", "0"))
    if __import__("os").environ.get("FAKE_CORE_FAIL"):
        sys.exit(3)
    time.sleep(delay)
    port = int(__import__("os").environ["FAKE_CORE_PORT"])
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", port)); s.listen(8)
    while True:
        time.sleep(0.2)
''')


def _free_port() -> int:
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class AsyncConnectTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        (t / "bin").mkdir(); (t / "config").mkdir()
        fake = t / "bin" / "fakecore"
        fake.write_text(FAKE_CORE.replace("#!/usr/bin/env python3", f"#!{sys.executable}"))
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        self.http_port, self.socks_port = _free_port(), _free_port()
        os.environ["FAKE_CORE_PORT"] = str(self.http_port)
        os.environ["FAKE_CORE_DELAY"] = "0.8"
        os.environ.pop("FAKE_CORE_FAIL", None)

        from ui.main_window import MainWindow
        paths = AppPaths(app_dir=t, resource_dir=ROOT, bin_dir=t / "bin", config_dir=t / "config")
        store = LocalConfigStore(paths.config_dir)
        node = ProxyNode(name="t", protocol="trojan", address="198.51.100.7", port=443,
                         password="pw", security="tls", server_name="t.test")
        st = AppSettings()
        st.selected_node_id = node.id
        st.xray_binary_path = str(fake)
        st.http_port, st.socks_port = self.http_port, self.socks_port
        st.kill_switch_enabled = False
        st.auto_enable_system_proxy = False
        st.tun_enabled = False
        store.save_nodes([node]); store.save_settings(st)
        self.win = MainWindow(
            paths=paths, store=store,
            proxy_manager=SystemProxyManager(state_file=t / "config" / ".p.json"),
            kill_switch=KillSwitchManager(state_file=t / "config" / ".k.json"),
            backup_manager=BackupManager(config_dir=paths.config_dir, max_backups=3),
            log_store=LogStore(max_entries=500),
        )
        self._dialogs: list[str] = []
        QMessageBox.warning = staticmethod(lambda *a, **k: self._dialogs.append(a[1]))  # type: ignore
        QMessageBox.critical = staticmethod(lambda *a, **k: self._dialogs.append(a[1]))  # type: ignore

    def tearDown(self) -> None:
        self.win.shutdown()
        self.win.deleteLater()
        self.tmp.cleanup()

    def _pump(self, cond, timeout=10.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self.app.processEvents()
            if cond():
                return True
            time.sleep(0.01)
        return False

    def test_connect_does_not_block_ui_and_disconnect_cleans_up(self) -> None:
        w = self.win
        t0 = time.monotonic()
        w._toggle_connection()
        self.assertLess(time.monotonic() - t0, 0.3, "点击连接必须立即返回（核心启动 0.8s 在后台）")
        self.assertFalse(w._connect_btn.isEnabled())
        self.assertEqual(w._connect_btn.text(), "连接中…")
        w._toggle_connection()  # 防连点：忽略
        ticks = []
        self.assertTrue(self._pump(lambda: ticks.append(1) or not w._conn_op_busy))
        self.assertGreater(len(ticks), 20, "后台连接期间事件循环应持续运转")
        self.assertTrue(w._runner.is_running)
        self.assertTrue(w._connect_btn.isEnabled())
        self.assertEqual(w._connect_btn.text(), "断开连接")

        t0 = time.monotonic()
        w._toggle_connection()
        self.assertLess(time.monotonic() - t0, 0.3)
        self.assertEqual(w._connect_btn.text(), "断开中…")
        self.assertTrue(self._pump(lambda: not w._conn_op_busy))
        self.assertFalse(w._runner.is_running)
        self.assertEqual(w._connect_btn.text(), "连接")
        self.assertTrue(w._connect_btn.isEnabled())

    def test_disconnect_during_connecting_is_queued(self) -> None:
        w = self.win
        w._toggle_connection()
        w._disconnect_vpn(user_initiated=True)  # 连接尚未完成就要求断开
        self.assertTrue(w._pending_disconnect)
        self.assertTrue(self._pump(lambda: not w._conn_op_busy and not w._pending_disconnect))
        self.assertTrue(self._pump(lambda: not w._conn_op_busy))
        self.assertFalse(w._runner.is_running, "排队的断开必须最终生效")

    def test_core_exit_on_start_cleans_up_and_allows_retry(self) -> None:
        os.environ["FAKE_CORE_FAIL"] = "1"
        w = self.win
        w._toggle_connection()
        self.assertTrue(self._pump(lambda: not w._conn_op_busy))
        self.assertFalse(w._runner.is_running)
        self.assertTrue(w._connect_btn.isEnabled())
        self.assertEqual(w._connect_btn.text(), "连接")
        self.assertTrue(self._dialogs, "失败必须弹窗说明，不能假装已连接")
        self.assertEqual(w._conn_state, ConnectionState.FAILED)

    def test_port_conflict_reports_and_recovers(self) -> None:
        import socket
        blocker = socket.socket(); blocker.bind(("127.0.0.1", self.socks_port)); blocker.listen(1)
        try:
            self.win._toggle_connection()
            self.assertTrue(self._pump(lambda: not self.win._conn_op_busy))
            self.assertFalse(self.win._runner.is_running)
            self.assertTrue(any("端口" in str(d) or "冲突" in str(d) for d in self._dialogs))
        finally:
            blocker.close()


if __name__ == "__main__":
    unittest.main()
