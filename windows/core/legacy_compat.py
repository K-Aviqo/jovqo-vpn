"""旧版本配置兼容层（集中管理）。

【用途】JOVQO VPN 的前身版本使用过其他产品名。为了让老用户升级后配置、加密数据、备份、
自启项与防火墙规则不丢失，本模块集中保存“旧版名称常量”和迁移逻辑。
本模块中的旧名称仅用于读取/迁移/清理，绝不会显示在界面上；新数据一律以 JOVQO VPN 命名写入。

其他模块不得自行硬编码旧名称，应统一从这里引用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shutil

# ---------------------------------------------------------------- 新名称（当前版本）
NEW_DIR_NAME = "JOVQO VPN"
NEW_ENV_PREFIX = "JOVQO_VPN_"
NEW_AAD = b"JOVQO-VPN-v4-Config"
NEW_ENVELOPE_MARKER = "jovqo-vpn_encrypted"
NEW_BACKUP_PREFIX = "jovqo-vpn-backup-"
NEW_RUN_VALUE = "JOVQO VPN"
NEW_FIREWALL_PREFIX = "JOVQO_VPN_KillSwitch_"
NEW_SHORTCUT_NAME = "JOVQO VPN"
NEW_TUN_INTERFACE_NAME = "JOVQO VPN Tun"

# ---------------------------------------------------------------- 旧名称（仅兼容用途）
LEGACY_DIR_NAMES = ("JOVQO Tun", "Aviqo", "AeroLink")
LEGACY_ENV_PREFIXES = ("JOVQO_TUN_", "AVIQO_")  # 优先级：JOVQO_VPN_ > JOVQO_TUN_ > AVIQO_
LEGACY_AADS = (b"JOVQO-Tun-v4-Config", b"Aviqo-v4-Config", b"AeroLink-v4-Config")
LEGACY_ENVELOPE_MARKERS = ("jovqo-tun_encrypted", "aviqo_encrypted", "aerolink_encrypted")
LEGACY_BACKUP_PREFIXES = ("jovqo-tun-backup-", "aviqo-backup-", "aerolink-backup-")
LEGACY_RUN_VALUES = ("JOVQO Tun", "Aviqo", "AeroLink")
LEGACY_FIREWALL_PREFIXES = ("JOVQO_Tun_KillSwitch_", "Aviqo_KillSwitch_", "AeroLink_KillSwitch_")
LEGACY_SHORTCUT_NAMES = ("JOVQO Tun", "Aviqo", "AeroLink")
LEGACY_TUN_INTERFACE_NAMES = ("AviqoTun", "JovqoTun", "AeroLinkTun", "JOVQO Tun")


def normalize_tun_interface_name(raw: str | None) -> str:
    """将空值或历史旧版虚拟网卡名统一迁移为标准网卡名 `JOVQO VPN Tun`。"""
    val = str(raw or "").strip()
    if not val or val in LEGACY_TUN_INTERFACE_NAMES:
        return NEW_TUN_INTERFACE_NAME
    return val

# 配置目录中需要迁移的文件/目录
CONFIG_ITEMS = (
    "nodes.json",
    "settings.json",
    "subscriptions.json",
    "rule_subscriptions.json",
    "traffic_totals.json",
    "rules_cache",
    "backups",
)
_PRIMARY_MARKERS = ("nodes.json", "settings.json", "subscriptions.json")


# ---------------------------------------------------------------- 环境变量
def get_env(name: str, default: str | None = None, environ: dict | None = None) -> str | None:
    """读取环境变量 `JOVQO_VPN_<name>`，其次回退旧前缀。`name` 不含前缀。"""
    env = os.environ if environ is None else environ
    for prefix in (NEW_ENV_PREFIX, *LEGACY_ENV_PREFIXES):
        val = env.get(prefix + name)
        if val not in (None, ""):
            return val
    return default


# ---------------------------------------------------------------- 配置目录迁移
@dataclass
class MigrationResult:
    migrated: bool = False
    source: Path | None = None
    effective_dir: Path | None = None
    copied: list[str] = field(default_factory=list)
    error: str = ""


def has_config(directory: Path) -> bool:
    return any((directory / n).is_file() for n in _PRIMARY_MARKERS)


def legacy_config_dirs(local_app_data: Path) -> list[Path]:
    return [local_app_data / n / "config" for n in LEGACY_DIR_NAMES]


def find_legacy_config_dir(local_app_data: Path) -> Path | None:
    for cand in legacy_config_dirs(local_app_data):
        if cand.is_dir() and has_config(cand):
            return cand
    return None


def migrate_legacy_config(new_dir: Path, local_app_data: Path) -> MigrationResult:
    """若新目录无配置，则从旧目录非破坏性复制。

    - 不覆盖新目录已有文件；不删除旧目录；
    - 复制失败则回滚已创建的文件，并把旧目录作为有效目录返回（数据不丢失）。
    """
    result = MigrationResult(effective_dir=new_dir)
    if has_config(new_dir):
        return result
    source = find_legacy_config_dir(local_app_data)
    if source is None:
        return result
    result.source = source
    created: list[Path] = []
    try:
        new_dir.mkdir(parents=True, exist_ok=True)
        for item in CONFIG_ITEMS:
            src = source / item
            dst = new_dir / item
            if not src.exists() or dst.exists():
                continue
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
            created.append(dst)
            result.copied.append(item)
        result.migrated = True
    except Exception as exc:  # 回滚并回退到旧目录
        for p in created:
            try:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
            except OSError:
                pass
        result.migrated = False
        result.copied = []
        result.error = str(exc)
        result.effective_dir = source
    return result


# ---------------------------------------------------------------- 加密信封兼容
def is_legacy_marker(obj: object) -> bool:
    return isinstance(obj, dict) and any(obj.get(m) for m in LEGACY_ENVELOPE_MARKERS)


def is_legacy_envelope_text(raw_text: str) -> bool:
    try:
        return is_legacy_marker(json.loads(raw_text))
    except (ValueError, TypeError):
        return False


def candidate_aads() -> tuple[bytes, ...]:
    return (NEW_AAD, *LEGACY_AADS)


# ---------------------------------------------------------------- 备份
def backup_globs() -> tuple[str, ...]:
    return tuple(p + "*.zip" for p in (NEW_BACKUP_PREFIX, *LEGACY_BACKUP_PREFIXES))


# ---------------------------------------------------------------- 自启
def cleanup_legacy_run_values(backend) -> int:
    """删除旧自启值，避免双自启。返回删除数量。"""
    removed = 0
    for name in LEGACY_RUN_VALUES:
        try:
            if backend.get_value(name):
                backend.delete_value(name)
                removed += 1
        except Exception:
            pass
    return removed


# ---------------------------------------------------------------- 快捷方式
def legacy_shortcut_names() -> tuple[str, ...]:
    return LEGACY_SHORTCUT_NAMES
