"""线程安全的内存环形日志缓冲区（上限 2000 条，支持分级、过滤、二次脱敏导出与脱敏审计）。"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
import threading
from typing import Callable

from core.redact import audit_redaction, redact_text


@dataclass(frozen=True)
class LogEntry:
    timestamp: str
    source: str
    level: str
    message: str

    def format_line(self) -> str:
        return f"[{self.timestamp}] [{self.source}] [{self.level}] {self.message}"


class LogStore:
    def __init__(self, max_entries: int = 2000) -> None:
        self._entries: deque[LogEntry] = deque(maxlen=max_entries)
        self._lock = threading.Lock()
        self._listeners: list[Callable[[LogEntry], None]] = []

    def add_listener(self, callback: Callable[[LogEntry], None]) -> None:
        with self._lock:
            self._listeners.append(callback)

    def append(self, message: str, source: str = "CLIENT", level: str = "INFO") -> LogEntry:
        entry = LogEntry(
            timestamp=datetime.now().strftime("%H:%M:%S"),
            source=source.upper(),
            level=level.upper(),
            # 入仓即打码：界面日志、导出、诊断永不出现节点链接/密钥/订阅 URL/IPv6/JWT
            message=redact_text(str(message).rstrip("\r\n")),
        )
        with self._lock:
            self._entries.append(entry)
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(entry)
            except Exception:
                pass
        return entry

    def get_all(self) -> list[LogEntry]:
        with self._lock:
            return list(self._entries)

    def get_recent(self, limit: int = 100, level: str | None = None, source: str | None = None) -> list[LogEntry]:
        lvl = level.upper() if level else None
        src = source.upper() if source else None
        with self._lock:
            items = list(self._entries)
        if lvl:
            items = [e for e in items if e.level == lvl]
        if src:
            items = [e for e in items if e.source == src]
        if limit > 0:
            items = items[-limit:]
        return items

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def export_text(self) -> str:
        with self._lock:
            raw = "\n".join(item.format_line() for item in self._entries)
        # 导出出口再次统一脱敏兜底
        return redact_text(raw)

    def audit_clean(self) -> list[str]:
        """审计当前缓冲日志导出文本是否存在未脱敏敏感特征（空列表即完全合规）。"""
        return audit_redaction(self.export_text())
