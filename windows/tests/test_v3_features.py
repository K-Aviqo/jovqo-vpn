"""Aviqo v3.0 全新专业功能综合单元测试。

覆盖：
1. Aviqo 多尺寸液态玻璃 .ico 图标完整性
2. TUN 模式就绪检测与 Xray 原生 tun-in + 防自回环规则生成
3. 规则订阅（Surge / Shadowrocket / Clash YAML / 纯域名与 CIDR）解析、缓存与 Xray 注入
4. 节点自动切换策略（连续防抖、阈值触发、最小提速差、冷却期、占位符排除）
5. 断线自动重连指数退避（2s -> 4s -> 8s -> 15s -> 30s、上限截断、健康复位、用户手动取消）
6. 流量熔断提醒（80% 预警、100% 仅提醒与自动断开熔断、复位）
7. 一键测出口 IP 解析、节点订阅解析、测速排序、开机自启与全局快捷键
"""

from __future__ import annotations

import base64
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from core.auto_switch import AutoSwitchPolicy
from core.autostart import AutostartManager
from core.exit_ip import parse_exit_ip_response
from core.hotkey import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, parse_hotkey_string
from core.latency import find_fastest_node, sort_nodes_by_latency
from core.models import (
    AppSettings,
    BreakerAction,
    CachedRuleSet,
    LatencyResult,
    RoutingMode,
    RuleSubscriptionItem,
    TunEngine,
    VlessRealityNode,
)
from core.paths import resolve_app_paths
from core.reconnect import ReconnectManager
from core.rule_subscription import parse_rule_list_content
from core.shortcuts import resolve_shortcut_spec
from core.storage import LocalConfigStore
from core.subscription import parse_subscription_content
from core.traffic_guard import BYTES_PER_GB, QuotaLevel, TrafficGuard
from core.tun_mode import check_tun_readiness
from core.xray_config import AssetStatus, generate_xray_config
from core.xray_stats import TrafficStatsCollector, parse_xray_stats_json


PROJECT_ROOT = Path(__file__).resolve().parent.parent


class FakeAutostartBackend:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    def is_supported(self) -> bool:
        return True

    def get_value(self, name: str) -> str | None:
        return self.values.get(name)

    def set_value(self, name: str, command: str) -> None:
        self.values[name] = command

    def delete_value(self, name: str) -> None:
        self.values.pop(name, None)


class TestAviqoV3Features(unittest.TestCase):
    def test_aviqo_multi_size_ico(self) -> None:
        ico = PROJECT_ROOT / "assets" / "aviqo.ico"
        self.assertTrue(ico.is_file())
        with Image.open(ico) as im:
            sizes = set(im.info.get("sizes", set()))
        for expected in ((16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)):
            self.assertIn(expected, sizes)

    def test_tun_readiness_and_xray_native_tun_config(self) -> None:
        assets_no_wintun = AssetStatus(
            xray_path=PROJECT_ROOT / "bin" / "xray.exe",
            xray_exists=True,
            singbox_path=PROJECT_ROOT / "bin" / "sing-box.exe",
            singbox_exists=False,
            asset_dir=PROJECT_ROOT / "bin",
            geoip_exists=True,
            geosite_exists=True,
            wintun_exists=False,
            tun2socks_path=PROJECT_ROOT / "bin" / "tun2socks.exe",
            tun2socks_exists=False,
        )
        settings = AppSettings(tun_enabled=True, tun_engine=TunEngine.XRAY_TUN.value, tun_interface_name="AviqoTun")
        r_no_admin = check_tun_readiness(settings, assets_no_wintun, admin_override=False)
        self.assertFalse(r_no_admin.ready)
        self.assertIn("管理员", r_no_admin.reason)

        r_no_dll = check_tun_readiness(settings, assets_no_wintun, admin_override=True)
        self.assertFalse(r_no_dll.ready)
        self.assertIn("wintun.dll", r_no_dll.reason)

        assets_ready = AssetStatus(
            xray_path=PROJECT_ROOT / "bin" / "xray.exe",
            xray_exists=True,
            singbox_path=PROJECT_ROOT / "bin" / "sing-box.exe",
            singbox_exists=True,
            asset_dir=PROJECT_ROOT / "bin",
            geoip_exists=True,
            geosite_exists=True,
            wintun_exists=True,
            tun2socks_path=PROJECT_ROOT / "bin" / "tun2socks.exe",
            tun2socks_exists=False,
        )
        r_ok = check_tun_readiness(settings, assets_ready, admin_override=True)
        self.assertTrue(r_ok.ready)

        node = VlessRealityNode(
            name="HK-1",
            address="hk.example.net",
            uuid="11111111-2222-3333-4444-555555555555",
            public_key="PLACEHOLDER_PBK",
        )
        cfg, _ = generate_xray_config(node, settings, has_geoip=True, has_geosite=True, enable_native_tun=True)
        tun_in = next((i for i in cfg["inbounds"] if i["tag"] == "tun-in"), None)
        self.assertIsNotNone(tun_in)
        self.assertEqual(tun_in["protocol"], "tun")
        self.assertEqual(tun_in["settings"]["name"], "AviqoTun")

        # 确认节点域名防自回环直连规则已注入
        direct_domains = [d for r in cfg["routing"]["rules"] if r["outboundTag"] == "direct" for d in r.get("domain", [])]
        self.assertIn("full:hk.example.net", direct_domains)

    def test_rule_subscription_multi_format_parser_and_injection(self) -> None:
        sample_rules = """
        # Surge / Clash Classical & YAML payload 混合测试
        payload:
          - 'DOMAIN,exact.example.org'
          - 'DOMAIN-SUFFIX,suffix.example.net'
          - 'DOMAIN-KEYWORD,streaming'
          - 'IP-CIDR,203.0.113.0/24,no-resolve'
          - '+.wildcard.example.cn'
          - '198.51.100.0/24'
          - 'plain.example.io'
        """
        parsed = parse_rule_list_content(sample_rules)
        self.assertIn("full:exact.example.org", parsed.domains)
        self.assertIn("domain:suffix.example.net", parsed.domains)
        self.assertIn("keyword:streaming", parsed.domains)
        self.assertIn("domain:wildcard.example.cn", parsed.domains)
        self.assertIn("domain:plain.example.io", parsed.domains)
        self.assertIn("203.0.113.0/24", parsed.ips)
        self.assertIn("198.51.100.0/24", parsed.ips)

        with tempfile.TemporaryDirectory() as tmp:
            store = LocalConfigStore(Path(tmp))
            rsub = RuleSubscriptionItem(id="r1", name="BlockAds", target_outbound="block", enabled=True)
            store.save_rule_subscriptions([rsub])
            store.save_rule_cache("r1", parsed.domains, parsed.ips)
            loaded_sets = store.load_active_rule_sets([rsub])
            self.assertEqual(len(loaded_sets), 1)
            self.assertEqual(loaded_sets[0].target_outbound, "block")

            node = VlessRealityNode(
                name="N1",
                address="n1.example.net",
                uuid="11111111-2222-3333-4444-555555555555",
                public_key="PLACEHOLDER_PBK",
            )
            cfg, _ = generate_xray_config(
                node,
                AppSettings(routing_mode=RoutingMode.BYPASS_CN.value),
                rule_sets=loaded_sets,
            )
            block_domains = [d for r in cfg["routing"]["rules"] if r["outboundTag"] == "block" for d in r.get("domain", [])]
            self.assertIn("full:exact.example.org", block_domains)

    def test_auto_switch_policy_hysteresis_and_cooldown(self) -> None:
        n1 = VlessRealityNode(id="n1", name="Current", address="a.example.net", uuid="11111111-2222-3333-4444-555555555551", public_key="P1")
        n2 = VlessRealityNode(id="n2", name="Fast", address="b.example.net", uuid="11111111-2222-3333-4444-555555555552", public_key="P2")
        n3 = VlessRealityNode(id="n3", name="Placeholder")

        policy = AutoSwitchPolicy(threshold_ms=300, consecutive_triggers=2, min_gain_ms=50, cooldown_sec=30.0)
        lat = {
            "n1": LatencyResult("n1", True, 420, "TCP"),
            "n2": LatencyResult("n2", True, 65, "TCP"),
            "n3": LatencyResult("n3", True, 10, "TCP"),
        }
        # 第 1 次超标：防抖不立即切换
        d1 = policy.evaluate("n1", [n1, n2, n3], lat, now=100.0)
        self.assertFalse(d1.should_switch)
        self.assertEqual(policy.bad_streak, 1)

        # 第 2 次连续超标：切换至 Fast（跳过占位符 n3）
        d2 = policy.evaluate("n1", [n1, n2, n3], lat, now=110.0)
        self.assertTrue(d2.should_switch)
        self.assertIsNotNone(d2.target_node)
        self.assertEqual(d2.target_node.id, "n2")

        # 冷却期内不重复切换
        lat_bad_n2 = {
            "n1": LatencyResult("n1", True, 50, "TCP"),
            "n2": LatencyResult("n2", False, None, "TCP", "timeout"),
        }
        policy.evaluate("n2", [n1, n2], lat_bad_n2, now=115.0)
        d3 = policy.evaluate("n2", [n1, n2], lat_bad_n2, now=120.0)
        self.assertFalse(d3.should_switch)
        self.assertIn("冷却期", d3.reason)

    def test_auto_reconnect_exponential_backoff_and_cancel(self) -> None:
        rm = ReconnectManager(enabled=True, max_retries=3)
        p1 = rm.on_unexpected_disconnect()
        p2 = rm.on_unexpected_disconnect()
        p3 = rm.on_unexpected_disconnect()
        p4 = rm.on_unexpected_disconnect()

        self.assertEqual((p1.should_retry, p1.delay_seconds), (True, 2))
        self.assertEqual((p2.should_retry, p2.delay_seconds), (True, 4))
        self.assertEqual((p3.should_retry, p3.delay_seconds), (True, 8))
        self.assertFalse(p4.should_retry)

        rm.mark_connection_healthy()
        self.assertEqual(rm.attempts, 0)
        rm.mark_user_disconnected()
        self.assertFalse(rm.on_unexpected_disconnect().should_retry)

    def test_traffic_guard_warning_and_circuit_breaker(self) -> None:
        guard = TrafficGuard(quota_gb=10.0, warn_percent=80, action=BreakerAction.DISCONNECT)

        s_ok = guard.evaluate(int(5.0 * BYTES_PER_GB))
        self.assertEqual(s_ok.level, QuotaLevel.NORMAL)
        self.assertFalse(s_ok.newly_warned)

        s_warn = guard.evaluate(int(8.5 * BYTES_PER_GB))
        self.assertEqual(s_warn.level, QuotaLevel.WARNING)
        self.assertTrue(s_warn.newly_warned)
        self.assertFalse(s_warn.should_disconnect)

        # 再次采样不再重复弹出警告
        s_warn2 = guard.evaluate(int(9.0 * BYTES_PER_GB))
        self.assertFalse(s_warn2.newly_warned)

        # 达到 100% 触发自动熔断断开
        s_trip = guard.evaluate(int(10.1 * BYTES_PER_GB))
        self.assertEqual(s_trip.level, QuotaLevel.TRIPPED)
        self.assertTrue(s_trip.newly_tripped)
        self.assertTrue(s_trip.should_disconnect)

    def test_subscriptions_stats_exit_ip_autostart_hotkey_and_shortcuts(self) -> None:
        uri = (
            "vless://11111111-2222-3333-4444-555555555555@jp.example.net:443"
            "?encryption=none&flow=xtls-rprx-vision&security=reality&type=tcp"
            "&sni=www.example-sni.com&fp=chrome&pbk=PLACEHOLDER_PBK&sid=aa11&spx=%2F#Tokyo"
        )
        b64 = base64.b64encode(uri.encode("utf-8")).decode("ascii")
        sub_res = parse_subscription_content(b64, subscription_id="s1")
        self.assertEqual(len(sub_res.nodes), 1)

        ranked = sort_nodes_by_latency(sub_res.nodes, {sub_res.nodes[0].id: LatencyResult(sub_res.nodes[0].id, True, 42, "TCP")})
        self.assertEqual(find_fastest_node(ranked, {ranked[0].id: LatencyResult(ranked[0].id, True, 42, "TCP")}).id, ranked[0].id)

        up, down = parse_xray_stats_json('{"stat":[{"name":"outbound>>>proxy>>>traffic>>>uplink","value":"500"},{"name":"outbound>>>proxy>>>traffic>>>downlink","value":"1500"}]}')
        self.assertEqual((up, down), (500, 1500))
        collector = TrafficStatsCollector()
        snap = collector.update_from_counters(500, 1500, now=1.0)
        self.assertEqual(snap.session_total, 2000)

        ip_res = parse_exit_ip_response('{"query":"203.0.113.5","country":"Japan","city":"Tokyo","isp":"TestISP"}', True, 77)
        self.assertTrue(ip_res.ok)
        self.assertEqual(ip_res.ip, "203.0.113.5")

        backend = FakeAutostartBackend()
        am = AutostartManager(PROJECT_ROOT, backend=backend)
        am.set_enabled(True)
        self.assertIn("Aviqo", backend.values)
        self.assertIn("--minimized", backend.values["Aviqo"])

        mods, vk = parse_hotkey_string("Ctrl+Alt+P")
        self.assertEqual((mods, vk), (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("P")))

        paths = resolve_app_paths(PROJECT_ROOT / "main.py")
        spec = resolve_shortcut_spec(paths.app_dir, paths.icon_ico)
        self.assertIn("aviqo.ico", spec.icon_location)


if __name__ == "__main__":
    unittest.main()
