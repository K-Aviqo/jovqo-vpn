"""本地配置自动滚动备份与带 SHA-256 完整性校验的一键恢复。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from pathlib import Path
import zipfile


BACKUP_FILES = (
    "nodes.json",
    "settings.json",
    "subscriptions.json",
    "rule_subscriptions.json",
    "traffic_totals.json",
)


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    filename: str
    created_at: str
    size_bytes: int
    file_count: int
    note: str = ""


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class BackupManager:
    """管理 config/backups/ 目录下的滚动配置快照。"""

    def __init__(self, config_dir: Path, max_backups: int = 10) -> None:
        self._config_dir = config_dir
        self._backup_dir = config_dir / "backups"
        self._max_backups = max(1, int(max_backups))

    @property
    def backup_dir(self) -> Path:
        return self._backup_dir

    def set_max_backups(self, limit: int) -> None:
        self._max_backups = max(1, min(50, int(limit)))

    def create_backup(self, note: str = "手动备份") -> BackupInfo:
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        stamp = now.strftime("%Y%m%d-%H%M%S-%f")[:19]
        out_path = self._backup_dir / f"jovqo-vpn-backup-{stamp}.zip"

        manifest_hashes: dict[str, str] = {}
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel_name in BACKUP_FILES:
                src = self._config_dir / rel_name
                if src.is_file():
                    data = src.read_bytes()
                    zf.writestr(rel_name, data)
                    manifest_hashes[rel_name] = _sha256_bytes(data)

            # 同步备份本地缓存的规则订阅
            cache_dir = self._config_dir / "rules_cache"
            if cache_dir.is_dir():
                for p in sorted(cache_dir.glob("*.json")):
                    rel = f"rules_cache/{p.name}"
                    data = p.read_bytes()
                    zf.writestr(rel, data)
                    manifest_hashes[rel] = _sha256_bytes(data)

            from core.models import APP_VERSION

            manifest = {
                "app": "JOVQO VPN",
                "version": APP_VERSION,
                "created_at": now.strftime("%Y-%m-%d %H:%M:%S"),
                "note": note,
                "files": manifest_hashes,
            }
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

        self._prune_old_backups()
        return BackupInfo(
            path=out_path,
            filename=out_path.name,
            created_at=now.strftime("%Y-%m-%d %H:%M:%S"),
            size_bytes=out_path.stat().st_size,
            file_count=len(manifest_hashes),
            note=note,
        )

    def _all_backup_files(self) -> list[Path]:
        from core.legacy_compat import backup_globs

        found: dict[str, Path] = {}
        for pattern in backup_globs():
            for p in self._backup_dir.glob(pattern):
                found[p.name] = p
        return sorted(found.values(), key=lambda p: p.stat().st_mtime, reverse=True)

    def list_backups(self) -> list[BackupInfo]:
        if not self._backup_dir.is_dir():
            return []
        items: list[BackupInfo] = []
        for zp in self._all_backup_files():
            created = ""
            note = ""
            count = 0
            try:
                with zipfile.ZipFile(zp, "r") as zf:
                    if "manifest.json" in zf.namelist():
                        m = json.loads(zf.read("manifest.json").decode("utf-8"))
                        created = str(m.get("created_at") or "")
                        note = str(m.get("note") or "")
                        count = len(m.get("files") or {})
            except Exception:
                note = "备份文件损坏"
            items.append(
                BackupInfo(
                    path=zp,
                    filename=zp.name,
                    created_at=created or datetime.fromtimestamp(zp.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                    size_bytes=zp.stat().st_size,
                    file_count=count,
                    note=note,
                )
            )
        return items

    def verify_backup(self, zip_path: Path) -> tuple[bool, str]:
        """校验备份包内全部文件的 SHA-256 完整性，防止篡改或损坏恢复。"""
        if not zip_path.is_file():
            return False, "备份文件不存在"
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                if "manifest.json" not in zf.namelist():
                    return False, "缺少 manifest.json 校验清单"
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                files_map = manifest.get("files") or {}
                for rel_name, expected_hash in files_map.items():
                    if rel_name not in zf.namelist():
                        return False, f"备份缺失文件：{rel_name}"
                    actual = _sha256_bytes(zf.read(rel_name))
                    if actual != expected_hash:
                        return False, f"文件校验和不一致：{rel_name}"
                return True, f"SHA-256 校验通过（共 {len(files_map)} 个配置文件）"
        except Exception as exc:
            return False, f"备份校验异常：{exc}"

    def restore_backup(self, zip_path: Path, create_safety_snapshot: bool = True) -> str:
        """先验证完整性，再创建恢复前快照，最后安全还原全部配置。"""
        ok, msg = self.verify_backup(zip_path)
        if not ok:
            raise RuntimeError(f"无法恢复备份：{msg}")

        # 先把目标备份全部读入内存：安全快照的滚动清理可能删掉最旧的目标备份本身
        with zipfile.ZipFile(zip_path, "r") as zf:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            files_map = manifest.get("files") or {}
            payloads = {rel_name: zf.read(rel_name) for rel_name in files_map}

        if create_safety_snapshot:
            self.create_backup(note="恢复前自动安全快照")

        config_root = self._config_dir.resolve()
        for rel_name, data in payloads.items():
            # 严防 Zip Slip 路径穿越（须在 config 目录之内）
            target = (self._config_dir / rel_name).resolve()
            if target != config_root and config_root not in target.parents:
                raise RuntimeError(f"检测到非法路径：{rel_name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return f"已从 {zip_path.name} 成功恢复 {len(files_map)} 个配置文件。"

    def delete_backup(self, zip_path: Path) -> None:
        if zip_path.is_file() and zip_path.parent.resolve() == self._backup_dir.resolve():
            zip_path.unlink()

    def _prune_old_backups(self) -> None:
        from core.legacy_compat import NEW_BACKUP_PREFIX

        backups = [p for p in self._all_backup_files() if p.name.startswith(NEW_BACKUP_PREFIX)]
        for old in backups[self._max_backups:]:
            try:
                old.unlink()
            except OSError:
                pass
