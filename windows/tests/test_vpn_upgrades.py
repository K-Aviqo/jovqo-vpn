"""JOVQO VPN 全面升级单测：日志脱敏、状态机、泄漏自检、结构化诊断、OTA Ed25519 签名验证与回滚验证。"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from core.connection_state import (
    ConnectionEvent,
    ConnectionState,
    ConnectionStateMachine,
    InvalidStateTransitionError,
    humanize_failure,
)
from core.diagnostics import (
    build_diagnostic_text,
    check_binary_health,
    export_diagnostic_bundle,
    run_diagnostics,
    sha256_file,
)
from core.dns_leak import run_dns_leak_test, run_leak_self_check
from core.log_store import LogStore
from core.models import ExitIpInfo
from core import ota_update as ota
from core.redact import audit_redaction, contains_sensitive_data, redact_obj, redact_text


def _gen_ed25519_pair():
    priv = Ed25519PrivateKey.generate()
    pub_raw = priv.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    return priv, pub_raw


class FakeResp:
    def __init__(self, body: bytes):
        self.body = body
        self.pos = 0
        self.status = self.code = 200
        self.headers = {"Content-Length": str(len(body))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n: int = -1) -> bytes:
        end = len(self.body) if n is None or n < 0 else min(len(self.body), self.pos + n)
        chunk = self.body[self.pos:end]
        self.pos = end
        return chunk


@contextlib.contextmanager
def fake_ota_net(routes: dict):
    calls: list[str] = []

    def transport(url: str, timeout: float):
        calls.append(url)
        if url not in routes:
            raise urllib.error.URLError(f"404/unexpected: {url}")
        action = routes[url]
        if isinstance(action, Exception):
            raise action
        return FakeResp(action)

    old = (ota._open_url, ota._open_url_no_redirect, ota._EMIT_INTERVAL)
    ota._open_url = ota._open_url_no_redirect = transport
    ota._EMIT_INTERVAL = 0.0
    try:
        yield calls
    finally:
        ota._open_url, ota._open_url_no_redirect, ota._EMIT_INTERVAL = old


class RedactionAndLogStoreTest(unittest.TestCase):
    def test_redact_text_masks_all_sensitive_classes_and_preserves_safe_local(self) -> None:
        raw = (
            "[12:34:56] vless://11111111-2222-3333-4444-555555555555@198.51.100.42:443?pbk=AbCdEf0123456789#hk\n"
            '{"password": "SuperSecretPassword123", "sni": "secret.example.net", "sid": "aabbccdd"}\n'
            "https://alice:hunter2@sub.secret.org/feed?token=xyz987654\n"
            "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c\n"
            "Cookie: session_id=deadbeef12345678\n"
            "IPv6 peer [2001:db8:85a3::8a2e:370:7334]:443 and bare 2001:4860:4860::8888 local ::1 and 127.0.0.1:10809\n"
            "Email user.name@corp.example.com path C:\\Users\\zhangsan\\AppData\\Local\\JOVQO and /home/lisi/.config\n"
            "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQ==\n-----END PRIVATE KEY-----"
        )
        redacted = redact_text(raw)
        # 敏感信息不得残留
        for secret in (
            "11111111-2222-3333-4444-555555555555",
            "198.51.100.42",
            "SuperSecretPassword123",
            "secret.example.net",
            "aabbccdd",
            "alice:hunter2",
            "hunter2",
            "eyJhbGciOiJIUzI1NiJ9",
            "deadbeef12345678",
            "8a2e:370:7334",
            "4860::8888",
            "user.name@corp.example.com",
            "zhangsan",
            "lisi",
            "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQ==",
        ):
            self.assertNotIn(secret, redacted, f"secret leaked: {secret}")

        # 时间戳与本机回环保留便于排障
        self.assertIn("[12:34:56]", redacted)
        self.assertIn("127.0.0.1:10809", redacted)
        self.assertIn("::1", redacted)

        # 脱敏自验通过
        self.assertEqual(audit_redaction(redacted), [])
        self.assertFalse(contains_sensitive_data(redacted))
        self.assertTrue(contains_sensitive_data(raw))

    def test_log_store_redacts_on_append_and_passes_audit(self) -> None:
        store = LogStore(max_entries=20)
        store.append("connect trojan://mysecretpass@203.0.113.9:443", source="core", level="info")
        store.append('{"uuid": "11111111-2222-3333-4444-555555555555", "host": "127.0.0.1"}', source="client", level="warn")
        exported = store.export_text()
        self.assertNotIn("mysecretpass", exported)
        self.assertNotIn("203.0.113.9", exported)
        self.assertNotIn("11111111-2222-3333-4444-555555555555", exported)
        self.assertEqual(store.audit_clean(), [])
        self.assertEqual(len(store.get_recent(limit=10, level="WARN")), 1)


class ConnectionStateMachineTest(unittest.TestCase):
    def test_valid_lifecycle_and_illegal_transition_guards(self) -> None:
        sm = ConnectionStateMachine()
        self.assertEqual(sm.state, ConnectionState.DISCONNECTED)

        # 严禁从未连接直接跳已连接
        with self.assertRaises(InvalidStateTransitionError):
            sm.transition_to(ConnectionState.CONNECTED)
        with self.assertRaises(InvalidStateTransitionError):
            sm.dispatch(ConnectionEvent.CORE_READY)

        sid1 = sm.begin_session(reconnecting=False, reason="user connect")
        self.assertEqual(sm.state, ConnectionState.CONNECTING)
        self.assertEqual(sid1, 1)

        sm.dispatch(ConnectionEvent.CORE_READY, expected_session_id=sid1)
        self.assertEqual(sm.state, ConnectionState.CONNECTED)

        # 模拟断线重连
        sid2 = sm.begin_session(reconnecting=True, reason="core exited")
        self.assertEqual(sm.state, ConnectionState.RECONNECTING)
        self.assertEqual(sm.reconnect_attempts, 1)

        # 过期会话 sid1 的失败回调不得覆盖当前 sid2 状态
        ignored = sm.dispatch(ConnectionEvent.CONNECT_FAILED, reason="timeout", expected_session_id=sid1)
        self.assertIsNone(ignored)
        self.assertEqual(sm.state, ConnectionState.RECONNECTING)

        # sid2 失败后严禁直接跳 CONNECTED
        sm.dispatch(ConnectionEvent.CONNECT_FAILED, reason="TLS handshake failed", expected_session_id=sid2)
        self.assertEqual(sm.state, ConnectionState.FAILED)
        self.assertEqual(sm.last_error_code, "E_TLS")
        with self.assertRaises(InvalidStateTransitionError):
            sm.transition_to(ConnectionState.CONNECTED)

        # 恢复连接成功清空重连计数与错误码
        sid3 = sm.begin_session(reconnecting=False)
        sm.dispatch(ConnectionEvent.CORE_READY, expected_session_id=sid3)
        self.assertEqual(sm.state, ConnectionState.CONNECTED)
        self.assertEqual(sm.reconnect_attempts, 0)
        self.assertEqual(sm.last_error_code, "")
        self.assertGreaterEqual(len(sm.history), 5)

        snap = sm.snapshot()
        self.assertEqual(snap["state"], "connected")
        self.assertEqual(snap["session_id"], 3)

    def test_humanize_failure_new_codes(self) -> None:
        self.assertEqual(humanize_failure("Ed25519 signature verification failed")[0], "E_SIG")
        self.assertEqual(humanize_failure("x509 certificate handshake error")[0], "E_TLS")
        self.assertEqual(humanize_failure("Permission denied on socket")[0], "E_PERM")
        self.assertEqual(humanize_failure("network is unreachable")[0], "E_NET")


class LeakSelfCheckTest(unittest.TestCase):
    def test_all_safe_scenario(self) -> None:
        def fake_exit(url, proxy_host=None, proxy_port=None):
            if proxy_host:
                return ExitIpInfo(ok=True, ip="198.51.100.88", latency_ms=42, via_proxy=True)
            return ExitIpInfo(ok=True, ip="203.0.113.10", latency_ms=15, via_proxy=False)

        rep = run_leak_self_check(
            dns_anti_leak_enabled=True,
            proxy_running=True,
            tun_active=True,
            block_ipv6_leak=True,
            kill_switch_armed=True,
            system_proxy_enabled=True,
            lan_share_enabled=False,
            doh_query_fn=lambda h, p: (True, ["93.184.216.34"], 35, ""),
            local_resolve_fn=lambda d: ["93.184.216.34"],
            ipv6_detect_fn=lambda: [],
            exit_ip_fn=fake_exit,
            port_probe_fn=lambda h, p: True,
        )
        self.assertEqual(rep.status, "SAFE")
        self.assertFalse(rep.ip_leaked)
        self.assertFalse(rep.dns_leaked)
        self.assertFalse(rep.ipv6_leaked)
        self.assertTrue(rep.proxy_consistent)
        self.assertEqual(audit_redaction(rep.format_summary()), [])
        redacted_dict = rep.to_redacted_dict()
        self.assertNotIn("198.51.100.88", json.dumps(redacted_dict))
        self.assertNotIn("203.0.113.10", json.dumps(redacted_dict))

    def test_ip_leak_and_ipv6_leak_detected(self) -> None:
        same_ip = lambda url, proxy_host=None, proxy_port=None: ExitIpInfo(
            ok=True, ip="203.0.113.10", latency_ms=20, via_proxy=bool(proxy_host)
        )
        rep = run_leak_self_check(
            dns_anti_leak_enabled=True,
            proxy_running=True,
            tun_active=False,
            block_ipv6_leak=False,
            system_proxy_enabled=True,
            lan_share_enabled=True,
            lan_auth_configured=False,
            doh_query_fn=lambda h, p: (True, ["93.184.216.34"], 30, ""),
            local_resolve_fn=lambda d: ["10.0.0.1"],  # 本地 DNS 劫持返回私网地址
            ipv6_detect_fn=lambda: ["2001:4860:4860::8888"],
            exit_ip_fn=same_ip,
            port_probe_fn=lambda h, p: True,
        )
        self.assertEqual(rep.status, "LEAK_RISK")
        self.assertTrue(rep.ip_leaked)
        self.assertTrue(rep.ipv6_leaked)
        self.assertTrue(any("局域网共享" in r for r in rep.recommendations))
        self.assertTrue(any("劫持" in r for r in rep.recommendations))

    def test_dns_doh_failure_marks_leak_risk(self) -> None:
        rep = run_dns_leak_test(
            dns_anti_leak_enabled=True,
            proxy_running=True,
            doh_query_fn=lambda h, p: (False, [], None, "timeout"),
            local_resolve_fn=lambda d: ["93.184.216.34"],
            ipv6_detect_fn=lambda: [],
        )
        self.assertEqual(rep.status, "LEAK_RISK")
        self.assertFalse(rep.proxy_doh_ok)


class DiagnosticsTest(unittest.TestCase):
    def test_structured_diagnostics_and_bundle_redaction_verified(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bin_file = Path(td) / "xray.exe"
            bin_file.write_bytes(b"FAKE-XRAY-BIN")
            sm = ConnectionStateMachine()
            sid = sm.begin_session()
            sm.dispatch(ConnectionEvent.CORE_READY, expected_session_id=sid)

            rep = run_diagnostics(
                info={
                    "版本": "JOVQO VPN v4.3.4",
                    "subscription_url": "https://user:pass@sub.example.org/secret",
                    "node_uri": "vless://11111111-2222-3333-4444-555555555555@198.51.100.7:443",
                },
                recent_logs=[
                    "[10:00:00] [CLIENT] [INFO] token=abcdef0123456789abcdef0123456789",
                    "[10:00:01] [CORE] [WARN] peer [2001:db8::1234]:443 C:\\Users\\admin\\xray.json",
                ],
                http_port=10809,
                socks_port=10808,
                proxy_running=True,
                core_binaries={"xray": bin_file},
                state_snapshot=sm.snapshot(),
                leak_summary={"status": "SAFE", "summary": "DNS/IP/IPv6 全部正常"},
                watchdog_summary={"total_restarts": 0, "peak_rss_mb": 48.2},
                port_probe_fn=lambda h, p: True,
            )
            self.assertEqual(rep.summary_status, "HEALTHY")
            self.assertTrue(rep.redaction_verified, rep.redaction_findings)
            self.assertEqual(rep.redaction_findings, [])

            txt = rep.format_text()
            self.assertNotIn("11111111-2222-3333-4444-555555555555", txt)
            self.assertNotIn("198.51.100.7", txt)
            self.assertNotIn("admin", txt)

            out_json = export_diagnostic_bundle(Path(td) / "diag.json", rep)
            out_txt = export_diagnostic_bundle(Path(td) / "diag.txt", rep)
            self.assertTrue(out_json.is_file() and out_txt.is_file())
            self.assertEqual(audit_redaction(out_json.read_text(encoding="utf-8")), [])
            self.assertEqual(audit_redaction(out_txt.read_text(encoding="utf-8")), [])

            # 二进制校验：错误 SHA 报 FAIL
            bad_chk = check_binary_health(bin_file, expected_sha256="0" * 64)
            self.assertEqual(bad_chk.status, "FAIL")
            good_chk = check_binary_health(bin_file, expected_sha256=sha256_file(bin_file))
            self.assertEqual(good_chk.status, "PASS")

            # 兼容旧 build_diagnostic_text
            legacy = build_diagnostic_text({"k": "198.51.100.5"}, ["vless://abc@198.51.100.5:443"])
            self.assertNotIn("198.51.100.5", legacy)


class OtaSignatureAndRollbackTest(unittest.TestCase):
    def setUp(self) -> None:
        self.priv, self.pub = _gen_ed25519_pair()
        self.priv2, self.pub2 = _gen_ed25519_pair()
        self.trusted = {"jovqo-ota-v1": self.pub, "jovqo-ota-v2": self.pub2}
        self.exe_name = "jovqo-vpn-windows-v9.9.9.exe"
        self.payload = b"JOVQO-VPN-SIGNED-RELEASE-v9.9.9" * 100
        self.sha = hashlib.sha256(self.payload).hexdigest()
        self.r2_manifest_url = ota.R2_MANIFEST_URL
        self.r2_dl = ota._r2_file_url("9.9.9", self.exe_name)
        self.r2_sha = self.r2_dl + ".sha256"
        self.r2_sig = self.r2_dl + ".sig"

    def test_signed_r2_manifest_apply_and_explicit_rollback(self) -> None:
        signed = ota.sign_ota_payload(self.priv, ota.REPO, "9.9.9", self.exe_name, self.sha, "jovqo-ota-v1")
        manifest_bytes = json.dumps({
            "version": "9.9.9",
            "asset": self.exe_name,
            "sha256": self.sha,
            "size": len(self.payload),
            "notes": "Signed OTA release",
            "key_id": signed["key_id"],
            "signature": signed["signature"],
        }).encode("utf-8")
        routes = {
            self.r2_manifest_url: manifest_bytes,
            self.r2_sha: f"{self.sha}  {self.exe_name}\n".encode("utf-8"),
            self.r2_dl: self.payload,
        }
        with fake_ota_net(routes), tempfile.TemporaryDirectory() as td:
            target = Path(td) / "JOVQO-VPN.exe"
            target.write_bytes(b"OLD-VPN-v4.3.4")
            check = ota.check_latest("4.3.4")
            self.assertEqual(check["status"], "update")
            info = ota.UpdateInfo(**check["update"])
            self.assertEqual(info.signature, signed["signature"])

            res = ota.apply_update(
                info, target, "4.3.4", confirmed=True, mode="direct",
                trusted_keys=self.trusted, require_signature=True,
            )
            self.assertEqual(res["status"], "updated", res)
            self.assertTrue(res["signature_verified"])
            self.assertEqual(target.read_bytes(), self.payload)

            # 显式回滚验证
            rb = ota.rollback_from_backup(target, Path(res["backup"]))
            self.assertEqual(rb["status"], "rolled_back", rb)
            self.assertEqual(target.read_bytes(), b"OLD-VPN-v4.3.4")
            self.assertEqual(rb["sha256"], hashlib.sha256(b"OLD-VPN-v4.3.4").hexdigest())

    def test_companion_sig_file_and_key_rotation(self) -> None:
        signed = ota.sign_ota_payload(self.priv2, ota.REPO, "9.9.9", self.exe_name, self.sha, "jovqo-ota-v2")
        sig_doc = ota.format_signature_document(
            signed["signature"], signed["key_id"],
            repo=ota.REPO, version="9.9.9", asset=self.exe_name, sha256_hex=self.sha,
        )
        info = ota.UpdateInfo(
            version="9.9.9",
            download_url=self.r2_dl,
            sha256_url=self.r2_sha,
            asset=self.exe_name,
            expected_sha256=self.sha,
            sig_url=self.r2_sig,
        )
        routes = {
            self.r2_sha: f"{self.sha}  {self.exe_name}\n".encode("utf-8"),
            self.r2_sig: sig_doc,
            self.r2_dl: self.payload,
        }
        with fake_ota_net(routes), tempfile.TemporaryDirectory() as td:
            target = Path(td) / "JOVQO-VPN.exe"
            target.write_bytes(b"OLD")
            # v1 撤销，v2 正常放行
            res = ota.apply_update(
                info, target, "4.3.4", confirmed=True, mode="direct",
                trusted_keys=self.trusted, require_signature=True,
                revoked_key_ids={"jovqo-ota-v1"},
            )
            self.assertEqual(res["status"], "updated", res)
            self.assertEqual(target.read_bytes(), self.payload)

    def test_signature_rejection_matrix_deletes_residual_and_preserves_target(self) -> None:
        good_sig = ota.sign_ota_payload(self.priv, ota.REPO, "9.9.9", self.exe_name, self.sha, "jovqo-ota-v1")
        # 1. 篡改签名字节
        bad_bytes = bytearray(base64.b64decode(good_sig["signature"]))
        bad_bytes[0] ^= 0xFF
        tampered_sig = base64.b64encode(bytes(bad_bytes)).decode("ascii")
        # 2. 跨产品重放签名（用 jovqo-ime 仓库名签发）
        cross_repo_sig = ota.sign_ota_payload(self.priv, "K-Aviqo/jovqo-ime", "9.9.9", self.exe_name, self.sha, "jovqo-ota-v1")
        # 3. 跨版本降级重放签名（签的是 9.9.8，却宣称 9.9.9）
        wrong_ver_sig = ota.sign_ota_payload(self.priv, ota.REPO, "9.9.8", self.exe_name, self.sha, "jovqo-ota-v1")

        cases = [
            ("tampered_sig", tampered_sig, "jovqo-ota-v1", set(), "signature_failed"),
            ("cross_repo_replay", cross_repo_sig["signature"], "jovqo-ota-v1", set(), "signature_failed"),
            ("version_replay", wrong_ver_sig["signature"], "jovqo-ota-v1", set(), "signature_failed"),
            ("unknown_key", good_sig["signature"], "unknown-v99", set(), "unknown_key"),
            ("revoked_key", good_sig["signature"], "jovqo-ota-v1", {"jovqo-ota-v1"}, "revoked_key"),
        ]
        for name, sig_b64, kid, revoked, expect_reason in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as td:
                target = Path(td) / "JOVQO-VPN.exe"
                target.write_bytes(b"SAFE-OLD")
                info = ota.UpdateInfo(
                    version="9.9.9",
                    download_url=self.r2_dl,
                    sha256_url=self.r2_sha,
                    asset=self.exe_name,
                    expected_sha256=self.sha,
                    signature=sig_b64,
                    key_id=kid,
                )
                routes = {
                    self.r2_sha: f"{self.sha}  {self.exe_name}\n".encode("utf-8"),
                    self.r2_dl: self.payload,
                }
                with fake_ota_net(routes):
                    res = ota.apply_update(
                        info, target, "4.3.4", confirmed=True, mode="direct",
                        trusted_keys=self.trusted, require_signature=True,
                        revoked_key_ids=revoked,
                    )
                self.assertEqual(res["status"], "refused", (name, res))
                self.assertEqual(res["reason"], expect_reason, (name, res))
                self.assertEqual(target.read_bytes(), b"SAFE-OLD")
                self.assertFalse((Path(td) / ota._DOWNLOAD_NAME).exists())

    def test_missing_signature_refused_when_required(self) -> None:
        info = ota.UpdateInfo(
            version="9.9.9",
            download_url=self.r2_dl,
            sha256_url=self.r2_sha,
            asset=self.exe_name,
            expected_sha256=self.sha,
        )
        routes = {
            self.r2_sha: f"{self.sha}  {self.exe_name}\n".encode("utf-8"),
            self.r2_dl: self.payload,
        }
        with fake_ota_net(routes), tempfile.TemporaryDirectory() as td:
            target = Path(td) / "JOVQO-VPN.exe"
            target.write_bytes(b"SAFE-OLD")
            res = ota.apply_update(
                info, target, "4.3.4", confirmed=True, mode="direct",
                trusted_keys=self.trusted, require_signature=True,
            )
            self.assertEqual(res["status"], "refused", res)
            self.assertEqual(res["reason"], "missing_signature", res)
            self.assertEqual(target.read_bytes(), b"SAFE-OLD")

    def test_replace_failure_triggers_automatic_rollback(self) -> None:
        signed = ota.sign_ota_payload(self.priv, ota.REPO, "9.9.9", self.exe_name, self.sha, "jovqo-ota-v1")
        info = ota.UpdateInfo(
            version="9.9.9",
            download_url=self.r2_dl,
            sha256_url=self.r2_sha,
            asset=self.exe_name,
            expected_sha256=self.sha,
            signature=signed["signature"],
            key_id=signed["key_id"],
        )
        routes = {
            self.r2_sha: f"{self.sha}  {self.exe_name}\n".encode("utf-8"),
            self.r2_dl: self.payload,
        }
        def broken_replace(_src, dst):
            Path(dst).write_bytes(b"CORRUPTED-PARTIAL")
            raise PermissionError("file locked")

        with fake_ota_net(routes), tempfile.TemporaryDirectory() as td:
            target = Path(td) / "JOVQO-VPN.exe"
            target.write_bytes(b"ORIGINAL-HEALTHY-EXE")
            res = ota.apply_update(
                info, target, "4.3.4", confirmed=True, mode="direct",
                replace_fn=broken_replace,
                trusted_keys=self.trusted, require_signature=True,
            )
            self.assertEqual(res["status"], "rolled_back", res)
            self.assertEqual(target.read_bytes(), b"ORIGINAL-HEALTHY-EXE")


if __name__ == "__main__":
    unittest.main()
