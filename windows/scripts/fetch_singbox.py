#!/usr/bin/env python3
"""可复现获取并校验官方 sing-box Windows 二进制（GPL-3.0-or-later 合规脚本）。

设计说明：
- 默认安装包为控制体积（从 +31MB 缩减为按需下载），仅内置 JOVQO VPN Core (MPL-2.0)。
- 用户可在软件「偏好设置 -> 可选组件」一键下载并自动校验 SHA-256，或运行本脚本离线预置到 bin/：
    python scripts/fetch_singbox.py --dest bin
- 本脚本严格校验官方压缩包 SHA-256、sing-box.exe SHA-256 与 LICENSE SHA-256，
  自动剔除无需使用的 libcronet.dll（节省 9.9 MB），并同步写入 SING-BOX-LICENSE 与 SING-BOX-NOTICE。
"""

from __future__ import annotations

import argparse
import io
from pathlib import Path
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.components import (  # noqa: E402
    SINGBOX_EXE_SHA256,
    SINGBOX_LICENSE_SHA256,
    SINGBOX_NOTICE_TEXT,
    SINGBOX_VERSION,
    SINGBOX_ZIP_SHA256,
    SINGBOX_ZIP_URL,
    sha256_hex,
)


def fetch_and_verify(dest_dir: Path, archive_path: Path | None = None) -> Path:
    if archive_path is not None:
        blob = Path(archive_path).read_bytes()
    else:
        print(f"Downloading {SINGBOX_ZIP_URL} ...")
        req = urllib.request.Request(SINGBOX_ZIP_URL, headers={"User-Agent": "JOVQO-VPN-FetchScript"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            blob = resp.read()

    got_zip = sha256_hex(blob)
    if got_zip != SINGBOX_ZIP_SHA256:
        raise RuntimeError(f"Archive SHA-256 mismatch: expected {SINGBOX_ZIP_SHA256}, got {got_zip}")

    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        exe_entry = next((n for n in zf.namelist() if n.replace("\\", "/").endswith("sing-box.exe")), "")
        lic_entry = next((n for n in zf.namelist() if n.replace("\\", "/").endswith("/LICENSE") or n == "LICENSE"), "")
        if not exe_entry or not lic_entry:
            raise RuntimeError("Archive missing sing-box.exe or LICENSE")
        exe_bytes = zf.read(exe_entry)
        lic_bytes = zf.read(lic_entry)

    if sha256_hex(exe_bytes) != SINGBOX_EXE_SHA256:
        raise RuntimeError("sing-box.exe SHA-256 mismatch")
    if sha256_hex(lic_bytes) != SINGBOX_LICENSE_SHA256:
        raise RuntimeError("LICENSE SHA-256 mismatch")

    dest_dir.mkdir(parents=True, exist_ok=True)
    out_exe = dest_dir / "sing-box.exe"
    out_exe.write_bytes(exe_bytes)
    (dest_dir / "SING-BOX-LICENSE").write_bytes(lic_bytes)
    (dest_dir / "SING-BOX-NOTICE").write_text(SINGBOX_NOTICE_TEXT, encoding="utf-8")
    print(f"Verified sing-box v{SINGBOX_VERSION} -> {out_exe} ({len(exe_bytes)} bytes)")
    print(f"SHA-256: {SINGBOX_EXE_SHA256.lower()}")
    return out_exe


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch & verify official sing-box binary for JOVQO VPN")
    ap.add_argument("--dest", type=Path, default=ROOT / "bin", help="Destination bin directory")
    ap.add_argument("--from-zip", type=Path, default=None, help="Verify an already-downloaded zip archive")
    args = ap.parse_args()
    fetch_and_verify(args.dest, args.from_zip)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
