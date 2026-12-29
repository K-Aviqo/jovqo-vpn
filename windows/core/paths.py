"""JOVQO VPN 统一路径解析器（兼容源码运行、PyInstaller --onefile 与只读安装目录）。"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sys


@dataclass(frozen=True)
class AppPaths:
    """应用运行时的全部目录路径。"""

    app_dir: Path        # 程序所在目录（JOVQO VPN.exe 同级目录或源码根目录）
    resource_dir: Path   # 只读内嵌资源目录（PyInstaller --onefile 下为 sys._MEIPASS）
    bin_dir: Path        # Xray 核心、Geo 数据与可选 TUN 组件目录（<app_dir>/bin）
    config_dir: Path     # 用户可写配置目录（优先便携 <app_dir>/config，不可写回退 %LOCALAPPDATA%/JOVQO VPN/config）

    @property
    def icon_ico(self) -> Path:
        return self.resource_dir / "assets" / "jovqo.ico"

    @property
    def icon_png(self) -> Path:
        return self.resource_dir / "assets" / "jovqo.png"

    @property
    def rules_cache_dir(self) -> Path:
        return self.config_dir / "rules_cache"


def _is_dir_writable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write_probe.tmp"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def resolve_app_paths(entry_file: Path | None = None) -> AppPaths:
    """解析源码或单文件 EXE 下的目录布局。"""
    if getattr(sys, "frozen", False):
        app_dir = Path(sys.executable).resolve().parent
        meipass = getattr(sys, "_MEIPASS", None)
        resource_dir = Path(meipass).resolve() if meipass else app_dir
    else:
        anchor = entry_file.resolve() if entry_file else Path(__file__).resolve().parent.parent
        app_dir = anchor.parent if anchor.is_file() else anchor
        resource_dir = app_dir

    bin_dir = app_dir / "bin"
    portable_config = app_dir / "config"

    local_app_data = Path(os.environ.get("LOCALAPPDATA") or str(Path.home()))
    if _is_dir_writable(portable_config):
        config_dir = portable_config
    else:
        from core.legacy_compat import NEW_DIR_NAME

        config_dir = local_app_data / NEW_DIR_NAME / "config"
        config_dir.mkdir(parents=True, exist_ok=True)

    from core.legacy_compat import migrate_legacy_config

    migration = migrate_legacy_config(config_dir, local_app_data)
    if migration.effective_dir is not None:
        config_dir = migration.effective_dir

    return AppPaths(
        app_dir=app_dir,
        resource_dir=resource_dir,
        bin_dir=bin_dir,
        config_dir=config_dir,
    )
