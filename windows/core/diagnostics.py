"""一键诊断引擎（结构化体检 + 自动打码 + 脱敏自验 + 导出包）与文件 SHA-256 校验（手动触发，零静默联网）。

绝不在诊断报告中保留节点链接、密钥、订阅 URL、JWT、私密路径或未脱敏公网 IP。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import socket
from typing import Any, Mapping

from core.redact import audit_redaction, redact_obj, redact_text


@dataclass(frozen=True)
class DiagnosticCheck:
    name: str
    status: str  # "PASS" | "WARN" | "FAIL"
    detail: str
    advice: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass
class DiagnosticReport:
    generated_at: str
    summary_status: str  # "HEALTHY" | "DEGRADED" | "UNHEALTHY"
    info: dict[str, Any] = field(default_factory=dict)
    checks: list[DiagnosticCheck] = field(default_factory=list)
    recent_logs: list[str] = field(default_factory=list)
    state_history: list[dict[str, Any]] = field(default_factory=list)
    leak_summary: dict[str, Any] | None = None
    redaction_verified: bool = True
    redaction_findings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "generated_at": self.generated_at,
            "summary_status": self.summary_status,
            "info": redact_obj(self.info),
            "checks": [redact_obj(c.to_dict()) for c in self.checks],
            "recent_logs": [redact_text(ln) for ln in self.recent_logs],
            "state_history": redact_obj(self.state_history),
            "leak_summary": redact_obj(self.leak_summary) if self.leak_summary is not None else None,
            "redaction_verified": self.redaction_verified,
            "redaction_findings": list(self.redaction_findings),
        }
        return payload

    def format_text(self) -> str:
        lines = [
            f"JOVQO VPN 一键诊断报告（已自动打码 · 脱敏自验: {'PASS' if self.redaction_verified else 'CHECK'}）",
            f"生成时间: {self.generated_at} | 综合状态: {self.summary_status}",
            "",
            "[运行环境与核心状态]",
        ]
        for key, value in redact_obj(self.info).items():
            lines.append(f"  {key}: {value}")

        if self.checks:
            lines.append("")
            lines.append("[健康体检项]")
            for chk in self.checks:
                suffix = f" -> 建议: {chk.advice}" if chk.advice else ""
                lines.append(f"  [{chk.status}] {chk.name}: {chk.detail}{suffix}")

        if self.state_history:
            lines.append("")
            lines.append("[最近连接状态转移]")
            for tr in self.state_history[-10:]:
                err = f" ({tr.get('error_code')})" if tr.get("error_code") else ""
                lines.append(
                    f"  {tr.get('timestamp', '')} #{tr.get('session_id', 0)} "
                    f"{tr.get('from', '')} -> {tr.get('to', '')} [{tr.get('event', '')}]{err}"
                )

        if self.leak_summary:
            lines.append("")
            lines.append("[防泄漏自检摘要]")
            lines.append(
                f"  状态: {self.leak_summary.get('status', '-')} | {self.leak_summary.get('summary', '')}"
            )

        lines.append("")
        lines.append("[最近日志（已打码）]")
        lines.extend(self.recent_logs[-40:] if self.recent_logs else ["（无）"])
        return redact_text("\n".join(lines))


def build_diagnostic_text(info: Mapping[str, object], recent_logs: list[str]) -> str:
    """向后兼容的一键诊断文本入口（自动脱敏）。"""
    lines = ["JOVQO VPN 一键诊断（已自动打码：无节点链接/密钥/订阅地址）", ""]
    for key, value in info.items():
        lines.append(f"{key}: {value}")
    lines.append("")
    lines.append("最近日志（已打码）:")
    lines.extend(recent_logs[-40:] if recent_logs else ["（无）"])
    return redact_text("\n".join(lines))


def check_port_listening(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def check_binary_health(path: Path | str | None, expected_sha256: str = "") -> DiagnosticCheck:
    if not path:
        return DiagnosticCheck(
            name="核心二进制文件",
            status="WARN",
            detail="未配置核心二进制路径",
            advice="检查 xray / sing-box 核心文件是否已就位。",
        )
    p = Path(path)
    if not p.is_file():
        return DiagnosticCheck(
            name=f"核心文件 ({p.name})",
            status="FAIL",
            detail="文件不存在",
            advice="重新下载或恢复核心组件文件。",
        )
    size = p.stat().st_size
    if size <= 0:
        return DiagnosticCheck(
            name=f"核心文件 ({p.name})",
            status="FAIL",
            detail="文件大小为 0 字节",
            advice="文件已损坏，请重新安装核心组件。",
        )
    digest = sha256_file(p)
    if expected_sha256:
        if digest.lower() != expected_sha256.strip().lower():
            return DiagnosticCheck(
                name=f"核心文件 ({p.name})",
                status="FAIL",
                detail=f"SHA-256 校验不匹配（size={size}）",
                advice="核心文件可能已被篡改或损坏，请重新验证下载。",
            )
        return DiagnosticCheck(
            name=f"核心文件 ({p.name})",
            status="PASS",
            detail=f"存在且 SHA-256 校验通过（{size} bytes, sha256={digest[:12]}…）",
        )
    return DiagnosticCheck(
        name=f"核心文件 ({p.name})",
        status="PASS",
        detail=f"存在且可读（{size} bytes, sha256={digest[:12]}…）",
    )


def run_diagnostics(
    info: Mapping[str, object],
    recent_logs: list[str],
    *,
    http_port: int | None = None,
    socks_port: int | None = None,
    proxy_running: bool = False,
    core_binaries: Mapping[str, Path | str | None] | None = None,
    state_snapshot: Mapping[str, Any] | None = None,
    leak_summary: Mapping[str, Any] | None = None,
    watchdog_summary: Mapping[str, Any] | None = None,
    port_probe_fn=None,
) -> DiagnosticReport:
    """运行全量结构化诊断，产出经脱敏自验的 DiagnosticReport。"""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    probe = port_probe_fn or check_port_listening

    merged_info: dict[str, Any] = {
        "平台": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "Python": platform.python_version(),
    }
    for k, v in info.items():
        merged_info[str(k)] = v

    checks: list[DiagnosticCheck] = []

    # 1. 本地端口状态检查
    for label, port in (("HTTP 代理端口", http_port), ("SOCKS 代理端口", socks_port)):
        if port is None:
            continue
        listening = probe("127.0.0.1", int(port))
        if proxy_running:
            checks.append(
                DiagnosticCheck(
                    name=f"{label} ({port})",
                    status="PASS" if listening else "FAIL",
                    detail="监听正常" if listening else "核心运行中但端口未监听",
                    advice="" if listening else "检查核心日志或更换本地监听端口。",
                )
            )
        else:
            checks.append(
                DiagnosticCheck(
                    name=f"{label} ({port})",
                    status="WARN" if listening else "PASS",
                    detail="端口已被其他进程占用" if listening else "端口空闲可用",
                    advice="若连接报 E_PORT 请更换端口或关闭占用进程。" if listening else "",
                )
            )

    # 2. 核心二进制文件健康检查
    if core_binaries:
        for _label, bin_path in core_binaries.items():
            checks.append(check_binary_health(bin_path))

    # 3. 状态机健康检查
    state_history: list[dict[str, Any]] = []
    if state_snapshot:
        state_history = list(state_snapshot.get("recent_transitions") or [])
        cur_state = str(state_snapshot.get("state") or "disconnected")
        last_err = str(state_snapshot.get("last_error_code") or "")
        if cur_state == "failed":
            checks.append(
                DiagnosticCheck(
                    name="连接状态机",
                    status="FAIL",
                    detail=f"当前处于失败态（{last_err or 'E_UNKNOWN'}）",
                    advice="查看最近状态转移记录与错误码建议。",
                )
            )
        elif cur_state == "reconnecting":
            checks.append(
                DiagnosticCheck(
                    name="连接状态机",
                    status="WARN",
                    detail=f"正在自动重连（第 {state_snapshot.get('reconnect_attempts', 0)} 次）",
                )
            )
        else:
            checks.append(
                DiagnosticCheck(
                    name="连接状态机",
                    status="PASS",
                    detail=f"状态={cur_state}，会话=#{state_snapshot.get('session_id', 0)}",
                )
            )

    # 4. 看门狗状态摘要
    if watchdog_summary:
        restarts = int(watchdog_summary.get("total_restarts", 0) or 0)
        peak_mb = float(watchdog_summary.get("peak_rss_mb", 0.0) or 0.0)
        checks.append(
            DiagnosticCheck(
                name="核心内存看门狗",
                status="WARN" if restarts >= 2 else "PASS",
                detail=f"峰值内存 {peak_mb:.1f} MB，累计自愈重启 {restarts} 次",
                advice="若频繁触发内存重启，建议排查节点/分流规则规模。" if restarts >= 2 else "",
            )
        )

    # 5. 防泄漏自检摘要
    sanitized_leak = redact_obj(dict(leak_summary)) if leak_summary is not None else None
    if sanitized_leak is not None:
        l_status = str(sanitized_leak.get("status") or "WARNING")
        checks.append(
            DiagnosticCheck(
                name="防泄漏自检",
                status="PASS" if l_status == "SAFE" else ("FAIL" if l_status == "LEAK_RISK" else "WARN"),
                detail=str(sanitized_leak.get("summary") or l_status),
            )
        )

    # 6. 脱敏并做二次自验
    safe_logs = [redact_text(str(ln)) for ln in recent_logs[-40:]]
    safe_info = redact_obj(merged_info)
    safe_history = redact_obj(state_history)

    has_fail = any(c.status == "FAIL" for c in checks)
    has_warn = any(c.status == "WARN" for c in checks)
    summary_status = "UNHEALTHY" if has_fail else ("DEGRADED" if has_warn else "HEALTHY")

    report = DiagnosticReport(
        generated_at=now,
        summary_status=summary_status,
        info=safe_info,
        checks=checks,
        recent_logs=safe_logs,
        state_history=safe_history,
        leak_summary=sanitized_leak,
    )
    rendered = report.format_text()
    findings = audit_redaction(rendered)
    report.redaction_findings = findings
    report.redaction_verified = len(findings) == 0
    return report


def export_diagnostic_bundle(output_path: Path, report: DiagnosticReport) -> Path:
    """将诊断报告以 JSON + 纯文本摘要形式安全落盘（强制脱敏）。"""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.suffix.lower() == ".json":
        payload = report.to_dict()
        output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        output_path.write_text(report.format_text(), encoding="utf-8")
    return output_path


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
