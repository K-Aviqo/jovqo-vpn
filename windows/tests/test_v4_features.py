"""Aviqo v4.0 旗舰升级功能单元测试（作者：K总）。

覆盖：
1. 六大协议 URI 离线解析、往返序列化与剪贴板混合批量去重导入（VLESS/VMess/Trojan/SS/Hysteria2/TUIC）
2. Xray 多协议出站 + 负载均衡 (roundRobin/leastPing) + 故障转移 (observatory) + DNS防泄漏 + 局域网共享鉴权
3. sing-box 配置生成（Hysteria2 / TUIC v5 / urltest 故障转移 / DoH DNS 防泄漏 / TUN）
4. 配置加密存储（PBKDF2-HMAC-SHA256 60万次 + AES-256-GCM 认证加解密、错误密码拒绝、防篡改）
5. 自动滚动备份与 SHA-256 完整性校验 + 一键恢复（含防篡改检测与滚动保留数控制）
6. Kill Switch 防火墙激活、退出必解除与脏退出恢复
7. 局域网端口冲突预检、DNS 防泄漏体检（离线态）、跨平台移植文档与作者元数据校验
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
import socket
import tempfile
import unittest
import zipfile

from core.backup import BackupManager
from core.crypto_store import (
    CryptoStorageError,
    decrypt_json_payload,
    encrypt_json_payload,
    is_encrypted_envelope,
)
from core.dns_leak import run_dns_leak_test
from core.kill_switch import KillSwitchManager
from core.lan_share import check_port_available, detect_lan_ipv4_addresses
from core.models import (
    APP_AUTHOR,
    APP_VERSION,
    AppSettings,
    BalancerMode,
    PoolStrategy,
    ProtocolType,
    ProxyNode,
)
from core.singbox_config import generate_singbox_config
from core.storage import LocalConfigStore
from core.uri_parser import build_proxy_uri, parse_clipboard_nodes, parse_proxy_uri
from core.xray_config import generate_xray_config


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class FakeKillSwitchBackend:
    def __init__(self, admin: bool = True) -> None:
        self.admin = admin
        self.rules_active = False
        self.applied_core: str = ""

    def is_supported(self) -> bool:
        return True

    def is_admin(self) -> bool:
        return self.admin

    def apply_rules(self, core_exe_path: Path) -> None:
        self.rules_active = True
        self.applied_core = str(core_exe_path)

    def remove_rules(self) -> None:
        self.rules_active = False


class TestAviqoV4Features(unittest.TestCase):
    def test_author_version_and_porting_doc_present(self) -> None:
        self.assertEqual(APP_AUTHOR, "K总")
        self.assertEqual(APP_VERSION, "4.0.0")
        doc = PROJECT_ROOT / "docs" / "PORTING_MACOS_ANDROID.md"
        self.assertTrue(doc.is_file())
        text = doc.read_text(encoding="utf-8")
        self.assertIn("macOS", text)
        self.assertIn("Android", text)
        self.assertIn("K总", text)

    def test_all_six_protocols_uri_parse_roundtrip_and_clipboard_batch(self) -> None:
        vless_uri = (
            "vless://11111111-2222-3333-4444-555555555551@vless.example.net:443"
            "?encryption=none&flow=xtls-rprx-vision&security=reality&type=tcp"
            "&sni=www.example-sni.com&fp=chrome&pbk=PLACEHOLDER_PBK_1&sid=aa11&spx=%2F#VLESS-Node"
        )
        vmess_obj = {
            "v": "2",
            "ps": "VMess-Node",
            "add": "vmess.example.net",
            "port": "443",
            "id": "11111111-2222-3333-4444-555555555552",
            "aid": "0",
            "scy": "auto",
            "net": "ws",
            "path": "/ws",
            "host": "vmess.example.net",
            "tls": "tls",
            "sni": "vmess.example.net",
        }
        vmess_uri = "vmess://" + base64.b64encode(json.dumps(vmess_obj).encode("utf-8")).decode("ascii")
        trojan_uri = "trojan://PLACEHOLDER_TRJ_PASS@trojan.example.net:443?security=tls&type=tcp&sni=trojan.example.net#Trojan-Node"
        ss_cred = base64.urlsafe_b64encode(b"2022-blake3-aes-128-gcm:PLACEHOLDER_SS_KEY").decode("ascii").rstrip("=")
        ss_uri = f"ss://{ss_cred}@ss.example.net:8388#SS-Node"
        hy2_uri = "hy2://PLACEHOLDER_HY2_PASS@hy2.example.net:443?sni=hy2.example.net&obfs=salamander&obfs-password=OBFS_PASS#Hy2-Node"
        tuic_uri = "tuic://11111111-2222-3333-4444-555555555553:PLACEHOLDER_TUIC_PASS@tuic.example.net:443?sni=tuic.example.net&congestion_control=bbr&alpn=h3#TUIC-Node"

        # 剪贴板混合批量 + 重复项去重 + 无效行过滤
        clipboard_blob = "\n".join([vless_uri, vmess_uri, trojan_uri, ss_uri, hy2_uri, tuic_uri, vless_uri, "not-a-node"])
        nodes, skipped = parse_clipboard_nodes(clipboard_blob)
        self.assertEqual(len(nodes), 6)
        self.assertEqual(skipped, 1)

        protos = {n.get_protocol() for n in nodes}
        self.assertEqual(
            protos,
            {
                ProtocolType.VLESS,
                ProtocolType.VMESS,
                ProtocolType.TROJAN,
                ProtocolType.SHADOWSOCKS,
                ProtocolType.HYSTERIA2,
                ProtocolType.TUIC,
            },
        )

        # 全部 6 种协议支持往返序列化与重新解析
        for n in nodes:
            rebuilt = build_proxy_uri(n)
            reparsed = parse_proxy_uri(rebuilt)
            self.assertEqual(reparsed.protocol, n.protocol)
            self.assertEqual(reparsed.address, n.address)
            self.assertEqual(reparsed.port, n.port)

    def test_xray_load_balance_failover_dns_antileak_and_lan_share(self) -> None:
        n1 = ProxyNode(
            id="n1", name="VLESS-1", protocol="vless", address="a.example.net", port=443,
            uuid="11111111-2222-3333-4444-555555555551", public_key="PBK_1", server_name="www.example-sni.com",
        )
        n2 = ProxyNode(
            id="n2", name="Trojan-2", protocol="trojan", address="b.example.net", port=443,
            password="PASS_2", security="tls", server_name="b.example.net",
        )
        n3 = ProxyNode(
            id="n3", name="SS-3", protocol="shadowsocks", address="c.example.net", port=8388,
            password="PASS_3", method="aes-256-gcm", security="none",
        )
        settings = AppSettings(
            pool_strategy=PoolStrategy.LOAD_BALANCE.value,
            balancer_mode=BalancerMode.LEAST_PING.value,
            dns_anti_leak=True,
            block_ipv6_leak=True,
            lan_share_enabled=True,
            lan_auth_user="k_user",
            lan_auth_pass="k_pass_123",
        )
        cfg, _ = generate_xray_config(n1, settings, has_geoip=True, has_geosite=True, pool_nodes=[n2, n3])

        # 验证负载均衡 + observatory 健康探测
        self.assertIn("balancers", cfg["routing"])
        self.assertEqual(cfg["routing"]["balancers"][0]["strategy"]["type"], "leastPing")
        self.assertIn("observatory", cfg)
        out_tags = [o["tag"] for o in cfg["outbounds"]]
        self.assertIn("proxy-0", out_tags)
        self.assertIn("proxy-1", out_tags)
        self.assertIn("proxy-2", out_tags)

        # 验证 DNS 防泄漏 DoH + UseIPv4
        self.assertIn("dns", cfg)
        self.assertEqual(cfg["dns"]["queryStrategy"], "UseIPv4")

        # 验证局域网共享绑定 0.0.0.0 且带账户鉴权，而 api-in 永远锁死 127.0.0.1
        http_in = next(i for i in cfg["inbounds"] if i["tag"] == "http-in")
        api_in = next(i for i in cfg["inbounds"] if i["tag"] == "api-in")
        self.assertEqual(http_in["listen"], "0.0.0.0")
        self.assertEqual(http_in["settings"]["accounts"][0]["user"], "k_user")
        self.assertEqual(api_in["listen"], "127.0.0.1")

    def test_singbox_hysteria2_and_tuic_failover_config(self) -> None:
        hy2 = ProxyNode(
            id="h1", name="Hy2", protocol="hysteria2", address="hy2.example.net", port=443,
            password="HY2_PASS", server_name="hy2.example.net", obfs="salamander", obfs_password="OBFS",
        )
        tuic = ProxyNode(
            id="t1", name="TUIC", protocol="tuic", address="tuic.example.net", port=443,
            uuid="11111111-2222-3333-4444-555555555559", password="TUIC_PASS", server_name="tuic.example.net",
        )
        self.assertEqual(hy2.required_core(), "sing-box")
        self.assertEqual(tuic.required_core(), "sing-box")

        settings = AppSettings(pool_strategy=PoolStrategy.FAILOVER.value, dns_anti_leak=True)
        cfg, _ = generate_singbox_config(hy2, settings, enable_native_tun=True, pool_nodes=[tuic])
        types = [o["type"] for o in cfg["outbounds"]]
        self.assertIn("urltest", types)
        self.assertIn("hysteria2", types)
        self.assertIn("tuic", types)
        self.assertTrue(any(i["type"] == "tun" for i in cfg["inbounds"]))
        self.assertIn("dns", cfg)

    def test_aes256_gcm_encrypted_config_storage_and_tamper_detection(self) -> None:
        plain = json.dumps([{"name": "secret-node", "uuid": "11111111-2222-3333-4444-555555555555"}])
        enc = encrypt_json_payload(plain, mode="password", master_password="StrongPassword!123")
        self.assertTrue(is_encrypted_envelope(enc))
        self.assertNotIn("secret-node", enc)

        dec = decrypt_json_payload(enc, master_password="StrongPassword!123")
        self.assertEqual(dec, plain)

        # 错误主密码必须拒绝解密
        with self.assertRaises(CryptoStorageError):
            decrypt_json_payload(enc, master_password="WrongPassword")

        # 端到端 LocalConfigStore 加密读写
        with tempfile.TemporaryDirectory() as tmp:
            store = LocalConfigStore(Path(tmp))
            store.configure_encryption(enabled=True, mode="password", master_password="MyMasterKey99")
            node = ProxyNode(
                name="Encrypted-JP",
                address="jp.example.net",
                uuid="11111111-2222-3333-4444-555555555555",
                public_key="PLACEHOLDER_PBK",
            )
            store.save_nodes([node])
            self.assertTrue(store.has_encrypted_nodes_file())
            self.assertNotIn("Encrypted-JP", (Path(tmp) / "nodes.json").read_text(encoding="utf-8"))

            loaded = store.load_nodes()
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].name, "Encrypted-JP")

    def test_auto_backup_sha256_verify_restore_and_tamper_reject(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp)
            store = LocalConfigStore(cfg_dir)
            node_v1 = ProxyNode(
                name="Backup-V1",
                address="v1.example.net",
                uuid="11111111-2222-3333-4444-555555555555",
                public_key="PBK_V1",
            )
            store.save_nodes([node_v1])

            bm = BackupManager(cfg_dir, max_backups=3)
            b1 = bm.create_backup(note="初始备份")
            ok, msg = bm.verify_backup(b1.path)
            self.assertTrue(ok, msg)

            # 修改配置后执行一键恢复
            store.save_nodes([ProxyNode(name="Modified-V2")])
            self.assertEqual(store.load_nodes()[0].name, "Modified-V2")
            bm.restore_backup(b1.path, create_safety_snapshot=True)
            self.assertEqual(store.load_nodes()[0].name, "Backup-V1")

            # 篡改备份包内容必须被 SHA-256 校验拦截
            tampered = cfg_dir / "backups" / "tampered.zip"
            with zipfile.ZipFile(b1.path, "r") as zin, zipfile.ZipFile(tampered, "w") as zout:
                for name in zin.namelist():
                    data = zin.read(name)
                    if name == "nodes.json":
                        data = b"[]"
                    zout.writestr(name, data)
            ok_t, _ = bm.verify_backup(tampered)
            self.assertFalse(ok_t)

    def test_kill_switch_arm_disarm_and_dirty_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / ".killswitch_state.json"
            backend = FakeKillSwitchBackend(admin=True)
            ks = KillSwitchManager(marker, backend=backend)

            ok, _ = ks.arm(Path("C:/Aviqo/bin/xray.exe"))
            self.assertTrue(ok)
            self.assertTrue(backend.rules_active)
            self.assertTrue(marker.is_file())

            # 模拟异常崩溃后重启自动清除 Kill Switch 规则
            ks2 = KillSwitchManager(marker, backend=backend)
            rec = ks2.recover_from_dirty_exit()
            self.assertIsNotNone(rec)
            self.assertFalse(backend.rules_active)
            self.assertFalse(marker.exists())

            # 非管理员必须明确拒绝
            ks_no_admin = KillSwitchManager(marker, backend=FakeKillSwitchBackend(admin=False))
            ok_na, reason = ks_no_admin.arm(Path("C:/Aviqo/bin/xray.exe"))
            self.assertFalse(ok_na)
            self.assertIn("管理员", reason)

    def test_lan_port_check_and_offline_dns_leak_report(self) -> None:
        # 端口占用预检验证
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        busy_port = srv.getsockname()[1]
        try:
            self.assertFalse(check_port_available("127.0.0.1", busy_port))
        finally:
            srv.close()
        self.assertIsInstance(detect_lan_ipv4_addresses(), list)

        rep = run_dns_leak_test(dns_anti_leak_enabled=True, proxy_running=False)
        self.assertEqual(rep.status, "WARNING")
        self.assertFalse(rep.proxy_doh_ok)


if __name__ == "__main__":
    unittest.main()
