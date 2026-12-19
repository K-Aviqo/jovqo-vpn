"""Aviqo v3.0 苹果液态玻璃自定义控件（高光玻璃卡、呼吸光晕状态球、动画开关、熔断进度流量卡）。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.models import TrafficSnapshot, format_bytes, format_speed
from core.traffic_guard import QuotaLevel, QuotaStatus


class LiquidGlassCard(QFrame):
    """液态玻璃卡片容器（在 QSS 渐变玻璃之上叠加顶部镜面高光折射条）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        # 顶缘横向液态玻璃高光光泽带
        sheen = QLinearGradient(16, 0, max(32, w - 16), 0)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 0))
        sheen.setColorAt(0.28, QColor(255, 255, 255, 58))
        sheen.setColorAt(0.55, QColor(125, 211, 252, 42))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(QPen(sheen, 1.4))
        painter.drawLine(18, 1, max(19, w - 18), 1)
        painter.end()


class GlassBadge(QLabel):
    """Surge / Clash Verge 风格液态玻璃胶囊状态徽章。"""

    def __init__(self, text: str, tone: str = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("GlassPill")
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        self.setProperty("tone", tone)
        self.style().unpolish(self)
        self.style().polish(self)


class AppleToggleSwitch(QAbstractButton):
    """苹果液态玻璃平滑胶囊开关（带玻璃反光滑块）。"""

    def __init__(self, parent: QWidget | None = None, checked: bool = False) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(50, 28)

        self._knob_pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knobPos", self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate_toggle)

    def get_knob_pos(self) -> float:
        return self._knob_pos

    def set_knob_pos(self, pos: float) -> None:
        self._knob_pos = pos
        self.update()

    knobPos = Property(float, get_knob_pos, set_knob_pos)

    def _animate_toggle(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._knob_pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def set_checked_silently(self, checked: bool) -> None:
        self.blockSignals(True)
        self.setChecked(checked)
        self._knob_pos = 1.0 if checked else 0.0
        self.blockSignals(False)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(50, 28)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        radius = h / 2.0
        t = self._knob_pos

        off_c = QColor(120, 132, 156, 130)
        on_c = QColor(48, 209, 88, 240)
        track = QColor(
            int(off_c.red() + (on_c.red() - off_c.red()) * t),
            int(off_c.green() + (on_c.green() - off_c.green()) * t),
            int(off_c.blue() + (on_c.blue() - off_c.blue()) * t),
            int(off_c.alpha() + (on_c.alpha() - off_c.alpha()) * t),
        )

        painter.setPen(QPen(QColor(255, 255, 255, 55), 1.0))
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), radius, radius)

        margin = 3.0
        knob_d = h - margin * 2
        x = margin + (w - knob_d - margin * 2) * t

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 40))
        painter.drawEllipse(QRectF(x, margin + 1.2, knob_d, knob_d))

        knob_grad = QLinearGradient(x, margin, x, margin + knob_d)
        knob_grad.setColorAt(0.0, QColor("#FFFFFF"))
        knob_grad.setColorAt(1.0, QColor("#E8EFF8"))
        painter.setBrush(knob_grad)
        painter.drawEllipse(QRectF(x, margin, knob_d, knob_d))


class BreathingStatusOrb(QWidget):
    """液态玻璃呼吸灯状态球（连接态青绿流光脉动，重连态琥珀脉动）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = "disconnected"  # disconnected | connected | reconnecting | warning
        self._pulse = 0.0
        self.setFixedSize(30, 30)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1700)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_pulse)

    def _on_pulse(self, val: float) -> None:
        self._pulse = float(val)
        self.update()

    def set_state(self, state: str) -> None:
        self._state = state
        if state in {"connected", "reconnecting"}:
            if self._anim.state() != QVariantAnimation.State.Running:
                self._anim.start()
        else:
            self._anim.stop()
            self._pulse = 0.0
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        color_map = {
            "connected": QColor("#30D158"),
            "reconnecting": QColor("#FF9F0A"),
            "warning": QColor("#FF453A"),
            "disconnected": QColor("#7B88A0"),
        }
        core = color_map.get(self._state, QColor("#7B88A0"))

        # 脉动呼吸外环
        wave = 1.0 - abs(self._pulse * 2.0 - 1.0)  # 0 -> 1 -> 0
        halo_radius = 10.0 + wave * 4.0
        halo = QColor(core)
        halo.setAlpha(int(40 + wave * 65))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        painter.drawEllipse(QRectF(cx - halo_radius, cy - halo_radius, halo_radius * 2, halo_radius * 2))

        # 玻璃高光内核
        painter.setBrush(core)
        painter.drawEllipse(QRectF(cx - 6.5, cy - 6.5, 13.0, 13.0))
        painter.setBrush(QColor(255, 255, 255, 145))
        painter.drawEllipse(QRectF(cx - 3.6, cy - 4.4, 4.2, 2.8))


class MetricCard(LiquidGlassCard):
    """液态玻璃 Bento 指标卡片。"""

    def __init__(self, title: str, value: str = "--", subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(4)

        self._title_lbl = QLabel(title)
        self._title_lbl.setObjectName("SecondaryText")
        self._value_lbl = QLabel(value)
        self._value_lbl.setObjectName("MetricValue")
        self._sub_lbl = QLabel(subtitle)
        self._sub_lbl.setObjectName("MutedText")

        layout.addWidget(self._title_lbl)
        layout.addWidget(self._value_lbl)
        layout.addWidget(self._sub_lbl)

    def set_value(self, value: str, subtitle: str | None = None) -> None:
        self._value_lbl.setText(value)
        if subtitle is not None:
            self._sub_lbl.setText(subtitle)


class TrafficSummaryCard(LiquidGlassCard):
    """三栏流量统计 + 流量熔断额度进度条卡片。"""

    def __init__(self, on_reset=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 14, 20, 14)
        root.setSpacing(10)

        head = QHBoxLayout()
        title = QLabel("流量统计与熔断守护")
        title.setObjectName("SectionTitle")
        self._quota_badge = GlassBadge("限额未开启", tone="neutral")
        reset_btn = QPushButton("清零统计")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if on_reset is not None:
            reset_btn.clicked.connect(on_reset)
        head.addWidget(title)
        head.addWidget(self._quota_badge)
        head.addStretch(1)
        head.addWidget(reset_btn)
        root.addLayout(head)

        cols = QHBoxLayout()
        cols.setSpacing(18)
        self._up_val, self._up_sub = self._build_col(cols, "↑ 上传 (本次)")
        self._down_val, self._down_sub = self._build_col(cols, "↓ 下载 (本次)")
        self._total_val, self._total_sub = self._build_col(cols, "∑ 总计 (本次 / 累计)")
        root.addLayout(cols)

        self._quota_bar = QProgressBar()
        self._quota_bar.setObjectName("QuotaBar")
        self._quota_bar.setRange(0, 100)
        self._quota_bar.setValue(0)
        self._quota_bar.setTextVisible(False)
        self._quota_bar.setFixedHeight(8)
        self._quota_bar.setVisible(False)
        root.addWidget(self._quota_bar)

        self.update_stats(TrafficSnapshot())

    def _build_col(self, parent_layout: QHBoxLayout, label: str) -> tuple[QLabel, QLabel]:
        box = QVBoxLayout()
        box.setSpacing(2)
        title = QLabel(label)
        title.setObjectName("SecondaryText")
        val = QLabel("0 B")
        val.setObjectName("MetricValue")
        sub = QLabel("0 B/s")
        sub.setObjectName("MutedText")
        box.addWidget(title)
        box.addWidget(val)
        box.addWidget(sub)
        parent_layout.addLayout(box, 1)
        return val, sub

    def update_stats(self, snap: TrafficSnapshot, quota: QuotaStatus | None = None) -> None:
        self._up_val.setText(format_bytes(snap.session_up))
        self._up_sub.setText(f"实时 {format_speed(snap.up_speed_bps)} · 累计 {format_bytes(snap.total_up)}")

        self._down_val.setText(format_bytes(snap.session_down))
        self._down_sub.setText(f"实时 {format_speed(snap.down_speed_bps)} · 累计 {format_bytes(snap.total_down)}")

        self._total_val.setText(format_bytes(snap.session_total))
        self._total_sub.setText(f"历史总计 {format_bytes(snap.grand_total)}")

        if quota is None or quota.level == QuotaLevel.DISABLED:
            self._quota_bar.setVisible(False)
            self._quota_badge.setText("限额未开启")
            self._quota_badge.set_tone("neutral")
            return

        self._quota_bar.setVisible(True)
        self._quota_bar.setValue(min(100, int(round(quota.percent))))
        self._quota_bar.setProperty("level", quota.level.value)
        self._quota_bar.style().unpolish(self._quota_bar)
        self._quota_bar.style().polish(self._quota_bar)

        label = f"额度 {format_bytes(quota.used_bytes)} / {format_bytes(quota.quota_bytes)} ({quota.percent:.1f}%)"
        self._quota_badge.setText(label)
        if quota.level == QuotaLevel.TRIPPED:
            self._quota_badge.set_tone("danger")
        elif quota.level == QuotaLevel.WARNING:
            self._quota_badge.set_tone("warn")
        else:
            self._quota_badge.set_tone("active")


def create_app_icon(connected: bool = False, ico_path: Path | None = None) -> QIcon:
    """加载多尺寸 assets/aviqo.ico，并在连接状态叠加液态绿点徽章。"""
    if ico_path is not None and ico_path.is_file():
        base_icon = QIcon(str(ico_path))
        if not connected:
            return base_icon
        pix = base_icon.pixmap(64, 64)
        if not pix.isNull():
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor("#FFFFFF"), 3))
            painter.setBrush(QColor("#30D158"))
            painter.drawEllipse(QRectF(42, 4, 18, 18))
            painter.end()
            return QIcon(pix)

    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    grad = QLinearGradient(0, 0, 64, 64)
    grad.setColorAt(0.0, QColor("#06B6D4"))
    grad.setColorAt(1.0, QColor("#4F46E5"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(grad)
    painter.drawRoundedRect(QRectF(4, 4, 56, 56), 15, 15)
    painter.end()
    return QIcon(pix)
