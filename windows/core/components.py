"""Optional components (download on demand, SHA-256 verified).

Default install ships only the Xray main core + slim CN geo pack.
sing-box (Hysteria2/TUIC) and the full global geo pack are optional
components downloaded only when the user asks, verified by SHA-256,
written atomically, retried on failure. No silent networking: every
download is user-triggered from the settings page or a connect prompt.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import http.client
import ssl
from urllib.parse import urljoin, urlparse
import zipfile
from dataclasses import dataclass
from pathlib import Path

SINGBOX_VERSION = "1.14.5"
SINGBOX_ZIP_URL = (
    "https://github.com/SagerNet/sing-box/releases/download/"
    f"v{SINGBOX_VERSION}/sing-box-{SINGBOX_VERSION}-windows-amd64.zip"
)
# SHA-256 of sing-box.exe inside the official v1.14.5 windows-amd64 zip
# (pinned from the previously bundled, verified binary).
SINGBOX_EXE_SHA256 = "EDFF63565F767B921C5A07497A5793A9ED39F3837AEF0DB63F79EAED66AC32A4"

GEO_FULL_BASE = "https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download"
SLIM_GEOSITE_CATEGORIES = ("CN", "PRIVATE", "GEOLOCATION-CN")
SLIM_GEOIP_CATEGORIES = ("CN", "PRIVATE")


class ComponentError(RuntimeError):
    pass


@dataclass(frozen=True)
class ComponentStatus:
    singbox_installed: bool
    geo_pack: str  # "slim" | "full" | "unknown" | "missing"
    geosite_categories: tuple[str, ...] | None  # None = assume full


def _fetch_once(url: str, proxy_port: int | None, timeout: float) -> bytes:
    current = url
    for _ in range(6):
        parsed = urlparse(current)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ComponentError("component URL must be https")
        host = parsed.hostname
        port = parsed.port or 443
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"
        headers = {"Host": host, "User-Agent": "JOVQO-VPN", "Connection": "close"}
        ctx = ssl.create_default_context()
        if proxy_port:
            conn = http.client.HTTPSConnection("127.0.0.1", proxy_port, timeout=timeout, context=ctx)
            conn.set_tunnel(host, port)
        else:
            conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=ctx)
        try:
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            if resp.status in {301, 302, 303, 307, 308}:
                location = resp.getheader("Location")
                resp.read(1024)
                if not location:
                    raise ComponentError(f"HTTP {resp.status} without Location")
                current = urljoin(current, location)
                continue
            if not (200 <= resp.status < 300):
                raise ComponentError(f"HTTP {resp.status}")
            return resp.read(200 * 1024 * 1024)
        finally:
            conn.close()
    raise ComponentError("too many redirects")


def _fetch(url: str, timeout: float = 60.0) -> bytes:
    """Direct first, then local JOVQO proxy ports (user-triggered only)."""
    last: Exception | None = None
    for proxy_port in (None, 10809, 10808):
        try:
            return _fetch_once(url, proxy_port, timeout)
        except Exception as exc:  # noqa: BLE001 - retry next route
            last = exc
    raise ComponentError(f"download failed: {url} ({last})")


def _atomic_write(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, dest)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def download_singbox(bin_dir: Path, fetch=_fetch, retries: int = 3) -> Path:
    """Download official sing-box zip, verify exe SHA-256, install atomically."""
    last: Exception | None = None
    for _ in range(max(1, retries)):
        try:
            blob = fetch(SINGBOX_ZIP_URL)
            with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                names = [n for n in zf.namelist() if n.replace("\\", "/").endswith("sing-box.exe")]
                if not names:
                    raise ComponentError("sing-box.exe not found in archive")
                exe = zf.read(names[0])
            if sha256_hex(exe) != SINGBOX_EXE_SHA256:
                raise ComponentError("sing-box SHA-256 mismatch, refusing to install")
            dest = Path(bin_dir) / "sing-box.exe"
            _atomic_write(dest, exe)
            return dest
        except Exception as exc:  # noqa: BLE001
            last = exc
    raise ComponentError(f"sing-box download failed after {retries} tries: {last}")


def download_geo_full(bin_dir: Path, fetch=_fetch, retries: int = 3) -> list[Path]:
    """Download full geosite/geoip, verify against upstream .sha256sum files."""
    out: list[Path] = []
    for name in ("geosite.dat", "geoip.dat"):
        last: Exception | None = None
        done = False
        for _ in range(max(1, retries)):
            try:
                data = fetch(f"{GEO_FULL_BASE}/{name}")
                sums = fetch(f"{GEO_FULL_BASE}/{name}.sha256sum").decode("utf-8", "ignore")
                expected = sums.split()[0].strip().upper() if sums.split() else ""
                if not expected or sha256_hex(data) != expected:
                    raise ComponentError(f"{name} SHA-256 mismatch, refusing to install")
                dest = Path(bin_dir) / name
                _atomic_write(dest, data)
                out.append(dest)
                done = True
                break
            except Exception as exc:  # noqa: BLE001
                last = exc
        if not done:
            raise ComponentError(f"{name} download failed after {retries} tries: {last}")
    write_geo_manifest(Path(bin_dir), "full", None)
    return out


def write_geo_manifest(bin_dir: Path, pack: str, categories) -> Path:
    manifest = {
        "pack": pack,
        "geosite_categories": list(categories) if categories else None,
    }
    dest = Path(bin_dir) / "geo-manifest.json"
    _atomic_write(dest, json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    return dest


def component_status(bin_dir: Path) -> ComponentStatus:
    bin_dir = Path(bin_dir)
    singbox = (bin_dir / "sing-box.exe").is_file() or (bin_dir / "sing-box").is_file()
    if not (bin_dir / "geosite.dat").is_file():
        return ComponentStatus(singbox, "missing", ())
    manifest = bin_dir / "geo-manifest.json"
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            cats = data.get("geosite_categories")
            return ComponentStatus(
                singbox,
                str(data.get("pack") or "unknown"),
                tuple(cats) if cats else None,
            )
        except Exception:
            pass
    # No manifest: legacy full pack if large, slim otherwise.
    size = (bin_dir / "geosite.dat").stat().st_size
    if size > 5_000_000:
        return ComponentStatus(singbox, "full", None)
    return ComponentStatus(singbox, "slim", SLIM_GEOSITE_CATEGORIES)
