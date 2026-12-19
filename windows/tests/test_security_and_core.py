"""Aviqo v3.0 静态零上报安全审计与核心单元测试（URI、代理退出清理、子进程日志、本地存储）。"""

from __future__ import annotations

import ast
from pathlib import Path
import socket
import stat
import sys
import tempfile
import threading
import time
import unittest

from core.latency import measure_tcp_latency
from core.log_store import LogStore
from core.models import AppSettings, VlessRealityNode
from core.storage import LocalConfigStore
from core.system_proxy import ProxySnapshot, SystemProxyManager
from core.vless_uri import VlessUriError, build_vless_uri, parse_vless_uri
from core.xray_runner import XrayRunner


PROJECT_ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_IMPORTS = {
    "requests",
    "httpx",
    "aiohttp",
    "urllib3",
    "sentry_sdk",
    "posthog",
    "mixpanel",
    "telemetry",
    "analytics",
    "urllib.request",
    "keyboard",
    "pynput",
}

ALLOWED_NETWORK_MODULES = {
    "core/latency.py",
    "core/subscription.py",
    "core/rule_subscription.py",
    "core/exit_ip.py",
    "core/dns_leak.py",
    "core/lan_share.py",
}


class FakeProxyBackend:
    def __init__(self) -> None:
        self.state = ProxySnapshot(enabled=False, server="", override="")

    def is_supported(self) -> bool:
        return True

    def read(self) -> ProxySnapshot:
        return self.state

    def write(self, snapshot: ProxySnapshot) -> None:
        self.state = snapshot


class TestSecurityAndCore(unittest.TestCase):
    def test_static_security_audit_zero_telemetry_and_syntax(self) -> None:
        source_files = (
            [PROJECT_ROOT / "main.py"]
            + sorted((PROJECT_ROOT / "core").glob("*.py"))
            + sorted((PROJECT_ROOT / "ui").glob("*.py"))
        )
        self.assertGreaterEqual(len(source_files), 24)

        for py_file in source_files:
            content = py_file.read_text(encoding="utf-8")
            tree = ast.parse(content, filename=str(py_file))
            rel = py_file.relative_to(PROJECT_ROOT).as_posix()

            imported: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imported.add(alias.name)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module)

            for bad in FORBIDDEN_IMPORTS:
                self.assertFalse(
                    any(m == bad or m.startswith(f"{bad}.") for m in imported),
                    f"{rel} 发现禁用依赖：{bad}",
                )

            if rel not in ALLOWED_NETWORK_MODULES:
                self.assertNotIn("socket", imported, f"{rel} 不应直接导入 socket")
                self.assertNotIn("http.client", imported, f"{rel} 不应直接导入 http.client")

    def test_vless_uri_roundtrip_and_reject_invalid(self) -> None:
        uri = (
            "vless://11111111-2222-3333-4444-555555555555@proxy.example.net:443"
            "?encryption=none&flow=xtls-rprx-vision&security=reality&type=tcp"
            "&sni=www.example-sni.com&fp=chrome&pbk=PLACEHOLDER_PUBKEY_VALUE&sid=a1b2c3d4&spx=%2F#JP-01"
        )
        node = parse_vless_uri(uri)
        self.assertEqual(node.name, "JP-01")
        self.assertFalse(node.is_placeholder())
        reparsed = parse_vless_uri(build_vless_uri(node))
        self.assertEqual(reparsed.public_key, node.public_key)

        with self.assertRaises(VlessUriError):
            parse_vless_uri("vmess://invalid")

    def test_system_proxy_auto_disable_and_dirty_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / ".proxy_state.json"
            backend = FakeProxyBackend()
            mgr = SystemProxyManager(state_file=marker, backend=backend)

            mgr.enable("127.0.0.1", 10809)
            self.assertTrue(backend.state.enabled)
            self.assertTrue(marker.is_file())

            # 模拟强杀重启恢复
            mgr2 = SystemProxyManager(state_file=marker, backend=backend)
            msg = mgr2.recover_from_dirty_exit()
            self.assertIsNotNone(msg)
            self.assertFalse(backend.state.enabled)
            self.assertFalse(marker.exists())

    def test_loopback_latency_and_placeholder_guard(self) -> None:
        self.assertFalse(measure_tcp_latency(VlessRealityNode()).ok)

        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def accept_once() -> None:
            try:
                conn, _ = srv.accept()
                conn.close()
            finally:
                srv.close()

        t = threading.Thread(target=accept_once, daemon=True)
        t.start()
        node = VlessRealityNode(
            name="Loopback",
            address="127.0.0.1",
            port=port,
            uuid="11111111-2222-3333-4444-555555555555",
            public_key="PLACEHOLDER_PUBKEY",
        )
        res = measure_tcp_latency(node, timeout=2.0)
        t.join(timeout=2.0)
        self.assertTrue(res.ok)
        self.assertGreaterEqual(res.latency_ms or 0, 1)

    def test_xray_runner_log_stream_and_crash_callback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            crash_script = tmp_dir / "mock_xray.py"
            crash_script.write_text(
                f"#!{sys.executable}\n"
                "import sys\n"
                "print('Aviqo mock core booted', flush=True)\n"
                "sys.exit(3)\n",
                encoding="utf-8",
            )
            crash_script.chmod(crash_script.stat().st_mode | stat.S_IEXEC)

            logs = LogStore()
            done = threading.Event()
            codes: list[int] = []

            def on_exit(c: int) -> None:
                codes.append(c)
                done.set()

            runner = XrayRunner(tmp_dir / "xray.runtime.json", logs, on_unexpected_exit=on_exit)
            runner.start(crash_script, tmp_dir, {})
            self.assertTrue(done.wait(timeout=3.0))
            self.assertEqual(codes, [3])
            time.sleep(0.05)
            self.assertTrue(any("Aviqo mock core booted" in e.message for e in logs.get_all()))

    def test_storage_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = LocalConfigStore(Path(tmp))
            nodes = store.load_nodes()
            self.assertEqual(len(nodes), 1)
            self.assertTrue(nodes[0].is_placeholder())
            s = AppSettings(http_port=12809, socks_port=12808, api_port=12810)
            store.save_settings(s)
            self.assertEqual(store.load_settings().http_port, 12809)


if __name__ == "__main__":
    unittest.main()
