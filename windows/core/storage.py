"""JOVQO VPN v4.0 纯本地配置存储（支持明文 JSON 与 DPAPI / AES-256-GCM 加密存储）。"""

from __future__ import annotations

import json
import os
from pathlib import Path

from core.crypto_store import (
    CryptoStorageError,
    decrypt_json_payload_ex,
    encrypt_json_payload,
    is_encrypted_envelope,
)
from core.models import (
    AppSettings,
    CachedRuleSet,
    ProxyNode,
    RuleSubscriptionItem,
    SubscriptionItem,
)


class LocalConfigStore:
    """将全部节点、订阅、规则缓存与设置保存在本地 config/ 目录，支持透明加解密。"""

    def __init__(self, config_dir: Path) -> None:
        self._config_dir = config_dir
        self._nodes_path = config_dir / "nodes.json"
        self._settings_path = config_dir / "settings.json"
        self._subs_path = config_dir / "subscriptions.json"
        self._rule_subs_path = config_dir / "rule_subscriptions.json"
        self._rules_cache_dir = config_dir / "rules_cache"
        self._traffic_path = config_dir / "traffic_totals.json"

        self._encrypt_enabled = False
        self._encrypt_mode = "dpapi"
        self._master_password = ""

    @property
    def config_dir(self) -> Path:
        return self._config_dir

    def configure_encryption(self, enabled: bool, mode: str = "dpapi", master_password: str = "") -> None:
        self._encrypt_enabled = bool(enabled)
        self._encrypt_mode = mode
        self._master_password = master_password

    def has_encrypted_nodes_file(self) -> bool:
        if not self._nodes_path.is_file():
            return False
        try:
            return is_encrypted_envelope(self._nodes_path.read_text(encoding="utf-8"))
        except OSError:
            return False

    def _read_sensitive_json(self, path: Path) -> object:
        raw_text = self._read_text_with_fallback(path)
        plain, used_legacy = decrypt_json_payload_ex(raw_text, master_password=self._master_password)
        data = json.loads(plain)
        if used_legacy and self._encrypt_enabled:
            try:
                self._write_sensitive_json(path, data)
            except Exception:
                pass
        return data

    @staticmethod
    def _atomic_write(path: Path, text: str) -> None:
        """原子写：临时文件→校验→留上一版 .bak→替换。断电/崩溃不损坏配置。"""
        path.parent.mkdir(parents=True, exist_ok=True)
        json.loads(text)  # 写前校验，坏数据绝不落盘
        tmp = path.with_name(path.name + ".tmp")
        bak = path.with_name(path.name + ".bak")
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            if path.is_file():
                # 上一版备份（可回滚），备份失败不阻断主写
                try:
                    bak.write_bytes(path.read_bytes())
                except OSError:
                    pass
            os.replace(tmp, path)
        finally:
            try:
                if tmp.is_file():
                    tmp.unlink()
            except OSError:
                pass

    @staticmethod
    def _read_text_with_fallback(path: Path) -> str:
        """主文件损坏时自动回滚上一版 .bak。"""
        raw = path.read_text(encoding="utf-8")
        try:
            json.loads(raw)
            return raw
        except json.JSONDecodeError:
            bak = path.with_name(path.name + ".bak")
            if bak.is_file():
                bak_raw = bak.read_text(encoding="utf-8")
                json.loads(bak_raw)  # 备份也坏则抛给上层走默认/空
                return bak_raw
            raise

    def _write_sensitive_json(self, path: Path, payload: object) -> None:
        self._config_dir.mkdir(parents=True, exist_ok=True)
        plain = json.dumps(payload, ensure_ascii=False, indent=2)
        if self._encrypt_enabled:
            out = encrypt_json_payload(plain, mode=self._encrypt_mode, master_password=self._master_password)
        else:
            out = plain
        self._atomic_write(path, out)

    def load_nodes(self) -> list[ProxyNode]:
        if not self._nodes_path.is_file():
            sample = ProxyNode()
            self.save_nodes([sample])
            return [sample]
        try:
            raw = self._read_sensitive_json(self._nodes_path)
        except CryptoStorageError:
            raise
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(raw, list):
            return []
        return [ProxyNode.from_dict(item) for item in raw if isinstance(item, dict)]

    def save_nodes(self, nodes: list[ProxyNode]) -> None:
        self._write_sensitive_json(self._nodes_path, [n.to_dict() for n in nodes])

    def load_subscriptions(self) -> list[SubscriptionItem]:
        if not self._subs_path.is_file():
            return []
        try:
            raw = self._read_sensitive_json(self._subs_path)
        except CryptoStorageError:
            raise
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(raw, list):
            return []
        return [SubscriptionItem.from_dict(item) for item in raw if isinstance(item, dict)]

    def save_subscriptions(self, subs: list[SubscriptionItem]) -> None:
        self._write_sensitive_json(self._subs_path, [s.to_dict() for s in subs])

    def load_rule_subscriptions(self) -> list[RuleSubscriptionItem]:
        if not self._rule_subs_path.is_file():
            return []
        try:
            raw = json.loads(self._read_text_with_fallback(self._rule_subs_path))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(raw, list):
            return []
        return [RuleSubscriptionItem.from_dict(item) for item in raw if isinstance(item, dict)]

    def save_rule_subscriptions(self, rule_subs: list[RuleSubscriptionItem]) -> None:
        self._atomic_write(
            self._rule_subs_path,
            json.dumps([r.to_dict() for r in rule_subs], ensure_ascii=False, indent=2),
        )

    def save_rule_cache(self, sub_id: str, domains: list[str], ips: list[str]) -> None:
        self._rules_cache_dir.mkdir(parents=True, exist_ok=True)
        safe_id = "".join(c for c in sub_id if c.isalnum() or c in ("-", "_")) or "rule"
        self._atomic_write(
            self._rules_cache_dir / f"{safe_id}.json",
            json.dumps({"domains": domains, "ips": ips}, ensure_ascii=False, indent=2),
        )

    def delete_rule_cache(self, sub_id: str) -> None:
        safe_id = "".join(c for c in sub_id if c.isalnum() or c in ("-", "_")) or "rule"
        p = self._rules_cache_dir / f"{safe_id}.json"
        try:
            if p.is_file():
                p.unlink()
        except OSError:
            pass

    def load_active_rule_sets(self, rule_subs: list[RuleSubscriptionItem]) -> list[CachedRuleSet]:
        result: list[CachedRuleSet] = []
        for sub in rule_subs:
            if not sub.enabled:
                continue
            safe_id = "".join(c for c in sub.id if c.isalnum() or c in ("-", "_")) or "rule"
            p = self._rules_cache_dir / f"{safe_id}.json"
            if not p.is_file():
                continue
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                domains = [str(x) for x in raw.get("domains", []) if str(x).strip()]
                ips = [str(x) for x in raw.get("ips", []) if str(x).strip()]
                if domains or ips:
                    result.append(CachedRuleSet(sub.id, sub.target_outbound, domains, ips))
            except (OSError, json.JSONDecodeError):
                continue
        return result

    def load_settings(self) -> AppSettings:
        if not self._settings_path.is_file():
            settings = AppSettings()
            self.save_settings(settings)
            return settings
        try:
            raw = json.loads(self._read_text_with_fallback(self._settings_path))
        except (OSError, json.JSONDecodeError):
            return AppSettings()
        if not isinstance(raw, dict):
            return AppSettings()
        return AppSettings.from_dict(raw)

    def save_settings(self, settings: AppSettings) -> None:
        self._atomic_write(
            self._settings_path,
            json.dumps(settings.to_dict(), ensure_ascii=False, indent=2),
        )

    def load_traffic_totals(self) -> tuple[int, int]:
        if not self._traffic_path.is_file():
            return 0, 0
        try:
            raw = json.loads(self._read_text_with_fallback(self._traffic_path))
            return max(0, int(raw.get("total_up", 0))), max(0, int(raw.get("total_down", 0)))
        except (OSError, json.JSONDecodeError, ValueError, TypeError):
            return 0, 0

    def save_traffic_totals(self, total_up: int, total_down: int) -> None:
        self._atomic_write(
            self._traffic_path,
            json.dumps({"total_up": max(0, int(total_up)), "total_down": max(0, int(total_down))}, indent=2),
        )
