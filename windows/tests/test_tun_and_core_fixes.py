"""JOVQO VPN v4.3.3 全面修复回归测试：
- sing-box 1.14 统一 TUN 配置（网卡名 JOVQO VPN Tun、WS/gRPC/TLS、DNS 防泄漏、reject 规则）
- TUN 就绪检测（内置 Wintun，不再误拦缺少外部 wintun.dll）
- 系统代理死端口清零与异常退出恢复
- 订阅解析（URL-safe Base64 防静默错位、SIP002 百分号编码、坏行跳过不崩全表）
- wait_local_port 端口未监听超时返回 False（绝不假连接）
- OTA Windows 批处理脚本 chcp 65001 UTF-8 中文路径支持
- 旧版配置兼容（旧目录非破坏性迁移、环境变量优先级、旧 AAD 解密自动升级、旧备份恢复、旧网卡名归一化）
- UI 约束与中英双语零残留中文校验（六大侧栏标签、法律提示原文、三套主题切换、EN 模式零残留中文）
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QWidget,
)

from core.autostart import AutostartManager  # noqa: E402
from core.backup import BackupManager  # noqa: E402
from core.crypto_store import PBKDF2_ITERATIONS, _derive_aes256_key, decrypt_json_payload_ex  # noqa: E402
from core.kill_switch import KillSwitchManager  # noqa: E402
from core.latency import wait_local_port  # noqa: E402
from core.legacy_compat import (  # noqa: E402
    LEGACY_AADS,
    LEGACY_BACKUP_PREFIXES,
    LEGACY_DIR_NAMES,
    LEGACY_ENVELOPE_MARKERS,
    LEGACY_RUN_VALUES,
    NEW_AAD,
    NEW_ENVELOPE_MARKER,
    get_env,
    migrate_legacy_config,
    normalize_tun_interface_name,
)
from core.log_store import LogStore  # noqa: E402
from core.models import APP_NAME, APP_VERSION, AppSettings, CachedRuleSet, ProxyNode, ThemeName  # noqa: E402
from core.ota_update import build_updater_script  # noqa: E402
from core.paths import AppPaths  # noqa: E402
from core.singbox_config import generate_singbox_config  # noqa: E402
from core.storage import LocalConfigStore  # noqa: E402
from core.system_proxy import ProxySnapshot, SystemProxyManager  # noqa: E402
from core.tun_mode import check_tun_readiness  # noqa: E402
from core.uri_parser import parse_clipboard_nodes, parse_proxy_uri  # noqa: E402
from core.xray_config import AssetStatus  # noqa: E402

LEGAL_NOTICE = (
    "温馨提示：JOVQO VPN 是一款纯净的网络工具，不附带任何服务器资源。"
    "请根据您的需要自行配置代理服务，并请遵守当地法律法规。"
)


class _FakeProxyBackend:
    def __init__(self, initial: ProxySnapshot | None = None) -> None:
        self.snap = initial or ProxySnapshot(False, "", "")

    def is_supported(self) -> bool:
        return True

    def read(self) -> ProxySnapshot:
        return self.snap

    def write(self, snapshot: ProxySnapshot) -> None:
        self.snap = snapshot


class _FakeRunBackend:
    def __init__(self, data: dict[str, str] | None = None) -> None:
        self.data = dict(data or {})

    def is_supported(self) -> bool:
        return True

    def get_value(self, name: str) -> str | None:
        return self.data.get(name)

    def set_value(self, name: str, command: str) -> None:
        self.data[name] = command

    def delete_value(self, name: str) -> None:
        self.data.pop(name, None)


class TunAndCoreFixesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_brand_and_tun_interface_names(self) -> None:
        self.assertEqual(APP_NAME, "JOVQO VPN")
        self.assertEqual(AppSettings().tun_interface_name, "JOVQO VPN Tun")
        for old_iface in ("", "AviqoTun", "JovqoTun", "AeroLinkTun", "JOVQO Tun"):
            self.assertEqual(normalize_tun_interface_name(old_iface), "JOVQO VPN Tun")

    def test_singbox_tun_config_and_readiness(self) -> None:
        node = ProxyNode(
            name="WS-TLS",
            protocol="vmess",
            address="vm.example.com",
            port=443,
            uuid="12345678-1234-1234-1234-123456789abc",
            network="ws",
            security="tls",
            ws_path="/ws",
            ws_host="cdn.example.com",
            server_name="vm.example.com",
        )
        st = AppSettings(
            tun_enabled=True,
            remote_dns_url="https://cloudflare-dns.com/dns-query",
            custom_proxy_domains=["openai.com"],
            block_ads=True,
        )
        rsets = [CachedRuleSet(subscription_id="s1", target_outbound="block", domains=["domain:ad.test"], ips=[])]
        cfg, _ = generate_singbox_config(node, st, rule_sets=rsets, enable_native_tun=True)

        tun_in = next(i for i in cfg["inbounds"] if i["type"] == "tun")
        self.assertEqual(tun_in["interface_name"], "JOVQO VPN Tun")
        self.assertTrue(tun_in["auto_route"])
        self.assertTrue(tun_in["strict_route"])
        self.assertFalse(any(o.get("type") == "block" for o in cfg["outbounds"]))

        vmess_out = next(o for o in cfg["outbounds"] if o["tag"] == "proxy")
        self.assertTrue(vmess_out["tls"]["enabled"])
        self.assertEqual(vmess_out["transport"]["type"], "ws")
        self.assertEqual(vmess_out["transport"]["headers"]["Host"], "cdn.example.com")

        doh = next(s for s in cfg["dns"]["servers"] if s["tag"] == "remote-doh")
        self.assertEqual(doh["detour"], "proxy")
        self.assertEqual(doh["domain_resolver"], "local-cn")
        self.assertTrue(any(r.get("action") == "hijack-dns" for r in cfg["route"]["rules"]))
        self.assertTrue(any(r.get("action") == "reject" for r in cfg["route"]["rules"]))

        sb_linux = Path("/tmp/sb_inspect/sing-box-1.14.10-linux-amd64/sing-box")
        if sb_linux.is_file():
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
                json.dump(cfg, tf)
                p = Path(tf.name)
            try:
                rc = subprocess.run([str(sb_linux), "check", "-c", str(p)], capture_output=True, text=True)
                self.assertEqual(rc.returncode, 0, rc.stderr)
            finally:
                p.unlink(missing_ok=True)

        # TUN readiness: sing-box embeds Wintun, must NOT fail when external wintun.dll is absent
        assets_ok = AssetStatus(
            xray_path=Path("/tmp/x"), xray_exists=True,
            singbox_path=Path("/tmp/sb"), singbox_exists=True,
            asset_dir=Path("/tmp"), geoip_exists=True, geosite_exists=True, wintun_exists=False,
        )
        self.assertTrue(check_tun_readiness(st, assets_ok, admin_override=True).ready)
        assets_no_sb = AssetStatus(
            xray_path=Path("/tmp/x"), xray_exists=True,
            singbox_path=Path("/tmp/sb"), singbox_exists=False,
            asset_dir=Path("/tmp"), geoip_exists=True, geosite_exists=True, wintun_exists=True,
        )
        self.assertFalse(check_tun_readiness(st, assets_no_sb, admin_override=True).ready)

    def test_system_proxy_clean_disable_and_dirty_exit_restore(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_file = Path(td) / ".proxy_state.json"
            backend = _FakeProxyBackend(ProxySnapshot(enabled=False, server="", override=""))
            mgr = SystemProxyManager(state_file=state_file, backend=backend)
            mgr.enable("127.0.0.1", 10809)
            self.assertTrue(backend.snap.enabled)
            self.assertEqual(backend.snap.server, "127.0.0.1:10809")

            # Simulate crash and restart with a fresh manager instance
            crashed_mgr = SystemProxyManager(state_file=state_file, backend=backend)
            msg = crashed_mgr.recover_from_dirty_exit()
            self.assertIsNotNone(msg)
            self.assertFalse(backend.snap.enabled)
            self.assertEqual(backend.snap.server, "", "Dirty-exit recovery must clear dead 127.0.0.1:10809 server residue")

    def test_urlsafe_base64_and_sip002_and_bad_line_resilience(self) -> None:
        vmess_json = json.dumps({
            "v": "2", "ps": "测试-节点_01~~~~", "add": "vm.example.com",
            "port": "443", "id": "12345678-1234-1234-1234-123456789abc",
            "aid": "0", "net": "ws", "path": "/ws", "tls": "tls", "sni": "vm.example.com",
        }, ensure_ascii=False)
        vmess_uri = "vmess://" + base64.urlsafe_b64encode(vmess_json.encode("utf-8")).decode("ascii")
        ss_cred = base64.b64encode(b"2022-blake3-aes-128-gcm:secretpass").decode("ascii")
        ss_pct_uri = f"ss://{ss_cred.replace('=', '%3D')}@198.51.100.8:8388#HK-SS"
        bad_port_uri = "vless://12345678-1234-1234-1234-123456789abc@example.com:notaport?security=none#Bad"

        sub_blob = base64.urlsafe_b64encode(f"{vmess_uri}\n{bad_port_uri}\n{ss_pct_uri}".encode("utf-8")).decode("ascii")
        nodes, skipped = parse_clipboard_nodes(sub_blob)
        self.assertEqual(len(nodes), 2)
        self.assertEqual(skipped, 1)
        self.assertEqual(nodes[0].name, "测试-节点_01~~~~")
        self.assertEqual(nodes[1].name, "HK-SS")
        self.assertRaises(Exception, parse_proxy_uri, bad_port_uri)

    def test_wait_local_port_returns_false_when_port_unlistening(self) -> None:
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        unused_port = s.getsockname()[1]
        s.close()
        self.assertFalse(
            wait_local_port(unused_port, timeout_sec=0.25, is_alive=lambda: True),
            "Alive process with unlistening port must return False, never pretend connected",
        )

    def test_ota_updater_script_sets_utf8_codepage(self) -> None:
        bat = build_updater_script(Path("C:/用户/桌面/JOVQO VPN.exe"), Path("C:/tmp/new.exe"), Path("C:/tmp/bak.exe"))
        self.assertIn("chcp 65001 >nul", bat)

    def test_legacy_compat_migration_env_aad_backup_and_autostart(self) -> None:
        # 1. Env priority: JOVQO_VPN_ > JOVQO_TUN_ > AVIQO_
        env = {"AVIQO_CORE": "from_old2", "JOVQO_TUN_CORE": "from_old1", "JOVQO_VPN_CORE": "from_new"}
        self.assertEqual(get_env("CORE", environ=env), "from_new")
        env.pop("JOVQO_VPN_CORE")
        self.assertEqual(get_env("CORE", environ=env), "from_old1")
        env.pop("JOVQO_TUN_CORE")
        self.assertEqual(get_env("CORE", environ=env), "from_old2")

        with tempfile.TemporaryDirectory() as td:
            appdata = Path(td)
            old_dir = appdata / LEGACY_DIR_NAMES[1] / "config"
            old_dir.mkdir(parents=True)
            (old_dir / "settings.json").write_text('{"tun_interface_name": "AviqoTun"}', encoding="utf-8")

            # Legacy encrypted nodes.json with old marker & old AAD
            salt, nonce = os.urandom(16), os.urandom(12)
            pwd = "correct-horse-battery"
            key = _derive_aes256_key(pwd, salt, PBKDF2_ITERATIONS)
            plain_nodes = json.dumps([ProxyNode(name="MigratedNode", protocol="trojan", address="198.51.100.9", port=443, password="pw", security="tls", server_name="t.test").to_dict()])
            ct = AESGCM(key).encrypt(nonce, plain_nodes.encode("utf-8"), LEGACY_AADS[1])
            legacy_env_json = json.dumps({
                LEGACY_ENVELOPE_MARKERS[1]: True,
                "version": 4,
                "alg": "AES-256-GCM",
                "iterations": PBKDF2_ITERATIONS,
                "salt": base64.b64encode(salt).decode("ascii"),
                "nonce": base64.b64encode(nonce).decode("ascii"),
                "ciphertext": base64.b64encode(ct).decode("ascii"),
            })
            (old_dir / "nodes.json").write_text(legacy_env_json, encoding="utf-8")

            new_dir = appdata / "JOVQO VPN" / "config"
            mig = migrate_legacy_config(new_dir, appdata)
            self.assertTrue(mig.migrated)
            self.assertTrue((old_dir / "nodes.json").is_file(), "Legacy config must NOT be deleted")

            store = LocalConfigStore(new_dir)
            st = store.load_settings()
            self.assertEqual(st.tun_interface_name, "JOVQO VPN Tun")

            store.configure_encryption(enabled=True, mode="password", master_password=pwd)
            loaded_nodes = store.load_nodes()
            self.assertEqual(len(loaded_nodes), 1)
            self.assertEqual(loaded_nodes[0].name, "MigratedNode")

            # Verify file was upgraded in-place to NEW_ENVELOPE_MARKER and NEW_AAD
            upgraded_raw = (new_dir / "nodes.json").read_text(encoding="utf-8")
            self.assertIn(NEW_ENVELOPE_MARKER, upgraded_raw)
            _, used_legacy = decrypt_json_payload_ex(upgraded_raw, master_password=pwd)
            self.assertFalse(used_legacy)

            # Legacy backup zip recognition & restore
            bm = BackupManager(new_dir, max_backups=5)
            info = bm.create_backup(note="new")
            legacy_zip = bm.backup_dir / f"{LEGACY_BACKUP_PREFIXES[1]}20260101-000000.zip"
            legacy_zip.write_bytes(info.path.read_bytes())
            listed_names = {b.filename for b in bm.list_backups()}
            self.assertIn(legacy_zip.name, listed_names)
            self.assertIn("成功恢复", bm.restore_backup(legacy_zip, create_safety_snapshot=False))

            # Autostart cleans up legacy Run values
            run_backend = _FakeRunBackend({LEGACY_RUN_VALUES[0]: "old1.exe", LEGACY_RUN_VALUES[1]: "old2.exe"})
            am = AutostartManager(ROOT, backend=run_backend)
            am.set_enabled(True)
            self.assertIn("JOVQO VPN", run_backend.data)
            for old_rv in LEGACY_RUN_VALUES:
                self.assertNotIn(old_rv, run_backend.data)
            with zipfile.ZipFile(legacy_zip, "r") as zf:
                self.assertIn("manifest.json", zf.namelist())

    def test_ui_constraints_themes_and_bilingual_zero_chinese_residue(self) -> None:
        from ui.main_window import MainWindow, _OtaProgressDialog

        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "bin").mkdir()
            (t / "config").mkdir()
            paths = AppPaths(app_dir=t, resource_dir=ROOT, bin_dir=t / "bin", config_dir=t / "config")
            store = LocalConfigStore(paths.config_dir)
            win = MainWindow(
                paths=paths,
                store=store,
                proxy_manager=SystemProxyManager(state_file=t / "config" / ".p.json"),
                kill_switch=KillSwitchManager(state_file=t / "config" / ".k.json"),
                backup_manager=BackupManager(config_dir=paths.config_dir, max_backups=3),
                log_store=LogStore(max_entries=200),
            )
            try:
                # 1. Six sidebar labels immutable
                nav_labels = [b.text().strip() for b in win._nav_buttons]
                self.assertEqual(
                    nav_labels,
                    ["控制中心", "节点与订阅", "分流与均衡", "安全与备份", "实时日志", "偏好设置"],
                )

                # 2. Verbatim legal notice in About page and OTA dialog
                all_zh_labels = "\n".join(lbl.text() for lbl in win.findChildren(QLabel))
                self.assertIn(LEGAL_NOTICE, all_zh_labels)
                self.assertIn(f"版本 {APP_VERSION}", all_zh_labels)
                self.assertIn("XTLS/Xray-core", all_zh_labels)

                ota_dlg = _OtaProgressDialog(
                    win, win._ota_tr, "9.9.9",
                    on_cancel=lambda: None, on_background=lambda: None, on_confirm=lambda: None,
                )
                ota_labels = "\n".join(lbl.text() for lbl in ota_dlg.findChildren(QLabel))
                self.assertIn(LEGAL_NOTICE, ota_labels)
                ota_dlg._allow_close = True
                ota_dlg.close()

                # 3. Three themes switch cleanly
                for th in (ThemeName.PORCELAIN, ThemeName.MIDNIGHT, ThemeName.OBSIDIAN, ThemeName.PORCELAIN):
                    win._apply_theme(th)
                    self.assertEqual(win._settings.get_theme(), th)

                # 4. Switch to English and check ALL 6 pages for zero leftover Chinese
                win._toggle_language()
                self.assertEqual(win._lang, "en")
                cjk_re = re.compile(r"[\u4e00-\u9fff]")
                leftovers: list[str] = []
                for page_idx in range(6):
                    win._switch_page(page_idx, animate=False)
                    for w in win.findChildren(QWidget):
                        if w is win._lang_btn:
                            continue  # Intentional bilingual toggle "EN · 中文"
                        texts: list[str] = []
                        if isinstance(w, (QLabel, QPushButton, QCheckBox, QRadioButton)):
                            texts.append(w.text())
                        elif isinstance(w, QComboBox):
                            texts.extend(w.itemText(i) for i in range(w.count()))
                        elif isinstance(w, QAbstractSpinBox):
                            texts.extend([w.prefix(), w.suffix()])
                        elif isinstance(w, (QLineEdit, QPlainTextEdit)):
                            texts.append(w.placeholderText())
                        elif isinstance(w, QTableWidget):
                            for c in range(w.columnCount()):
                                hi = w.horizontalHeaderItem(c)
                                if hi is not None:
                                    texts.append(hi.text())
                        for txt in texts:
                            if txt and cjk_re.search(txt):
                                leftovers.append(f"page={page_idx} {type(w).__name__}({w.objectName()}): {txt!r}")
                self.assertEqual(leftovers, [], "Untranslated Chinese in EN mode:\n" + "\n".join(leftovers[:30]))

                # Switch back to ZH cleanly
                win._toggle_language()
                self.assertEqual(win._lang, "zh")
                self.assertEqual([b.text().strip() for b in win._nav_buttons], nav_labels)
            finally:
                win.shutdown()
                win.deleteLater()


if __name__ == "__main__":
    unittest.main()
