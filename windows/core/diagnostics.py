"""一键诊断文本生成（自动打码）与更新包哈希校验（手动触发，零静默联网）。

无代码签名证书时（LIU 已决定不花钱），靠 GitHub 发布 + SHA-256 哈希
校验 + 开源可审计缓解 SmartScreen 提示；绝不自签名冒充。
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Mapping

from core.redact import redact_text


def build_diagnostic_text(info: Mapping[str, object], recent_logs: list[str]) -> str:
    lines = ["JOVQO VPN 一键诊断（已自动打码：无节点链接/密钥/订阅地址）", ""]
    for key, value in info.items():
        lines.append(f"{key}: {value}")
    lines.append("")
    lines.append("最近日志（已打码）:")
    lines.extend(recent_logs[-40:] if recent_logs else ["（无）"])
    return redact_text("\n".join(lines))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_file_sha256(path: Path, expected_hex: str) -> bool:
    expected = (expected_hex or "").strip().lower()
    if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
        return False
    return sha256_file(path).lower() == expected


def parse_sha256sums(text: str) -> dict[str, str]:
    """解析 `哈希  文件名` 格式的 SHA256SUMS 内容。"""
    result: dict[str, str] = {}
    for line in (text or "").splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            result[parts[-1].lstrip("*")] = parts[0].lower()
    return result
