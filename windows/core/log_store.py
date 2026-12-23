"""线程安全的内存环形日志缓冲区（上限 2000 条，支持分级、过滤与导出）。"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
import threading
from typing import Callable

from core.redact import redact_text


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
            # 入仓即打码：界面日志、导出、诊断永不出现节点链接/密钥/订阅 URL
            message=redact_text(message.rstrip("\r\n")),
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

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def export_text(self) -> str:
        with self._lock:
            return "\n".join(item.format_line() for item in self._entries)
