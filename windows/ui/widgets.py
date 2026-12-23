"""JOVQO VPN v3.0 玻璃自定义控件（高光玻璃卡、呼吸光晕状态球、动画开关、熔断进度流量卡）。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import (
    QPointF,
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import QBrush, QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QDoubleSpinBox,
    QSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.models import TrafficSnapshot, format_bytes, format_speed
from core.traffic_guard import QuotaLevel, QuotaStatus


class NoWheelComboBox(QComboBox):
    """下拉框：鼠标滚轮滑过不改值（滚轮只滚动页面），必须点击打开选择。

    宽度按最长选项自适应：EN 译文变长后（主题/字号/热键）完整显示不截断。
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

    def _content_width(self) -> int:
        fm = self.fontMetrics()
        widest = max((fm.horizontalAdvance(self.itemText(i)) for i in range(self.count())), default=0)
        # QSS padding 左右各 10 + 下拉箭头区约 28 + 边框/安全余量
        return widest + 56

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        return QSize(max(hint.width(), self._content_width()), hint.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def addItem(self, *args, **kwargs) -> None:  # noqa: N802
        super().addItem(*args, **kwargs)
        self.updateGeometry()

    def addItems(self, texts) -> None:  # noqa: N802
        super().addItems(texts)
        self.updateGeometry()

    def setItemText(self, index: int, text: str) -> None:  # noqa: N802
        super().setItemText(index, text)
        self.updateGeometry()

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()


class NoWheelSpinBox(QSpinBox):
    """数字框：鼠标滚轮滑过不改值，必须点击后输入/点箭头。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()


class NoWheelDoubleSpinBox(QDoubleSpinBox):
    """小数框：鼠标滚轮滑过不改值，必须点击后输入/点箭头。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()


class LiquidGlassCard(QFrame):
    """玻璃卡片容器（在 QSS 渐变玻璃之上叠加顶部镜面高光折射条）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        # 顶缘横向玻璃高光光泽带
        sheen = QLinearGradient(16, 0, max(32, w - 16), 0)
        sheen.setColorAt(0.0, QColor(255, 255, 255, 0))
        sheen.setColorAt(0.28, QColor(255, 255, 255, 24))
        sheen.setColorAt(0.55, QColor(125, 211, 252, 16))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(QPen(sheen, 1.4))
        painter.drawLine(18, 1, max(19, w - 18), 1)
        painter.end()


class GlassBadge(QLabel):
    """Surge / Clash Verge 风格玻璃胶囊状态徽章。"""

    def __init__(self, text: str, tone: str = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("GlassPill")
        # 胶囊按文字自适应宽度：不许被布局压缩，1000+ ms/超时等长文本不出框不截断
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(False)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.set_tone(tone)

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        # 左右各留足内边距余量（QSS padding 之外再加安全边距）
        return QSize(hint.width() + 18, max(hint.height(), 30))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self.updateGeometry()

    def set_tone(self, tone: str) -> None:
        self.setProperty("tone", tone)
        self.style().unpolish(self)
        self.style().polish(self)


class CapsuleToggleSwitch(QAbstractButton):
    """玻璃平滑胶囊开关（带玻璃反光滑块）。"""

    def __init__(self, parent: QWidget | None = None, checked: bool = False) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(50, 28)

        self._knob_pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knobPos", self)
        self._anim.setDuration(180)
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
    """玻璃呼吸灯状态球（连接态青绿流光脉动，重连态琥珀脉动）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = "disconnected"  # disconnected | connected | reconnecting | warning
        self._pulse = 0.0
        self.setFixedSize(30, 30)

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(2400)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._anim.setLoopCount(-1)
        self._anim.valueChanged.connect(self._on_pulse)

    def _on_pulse(self, val: float) -> None:
        self._pulse = float(val)
        self.update()

    def set_state(self, state: str) -> None:
        self._state = state
        if state in {"connected", "reconnecting"} and self.isVisible():
            if self._anim.state() != QVariantAnimation.State.Running:
                self._anim.start()
        else:
            self._anim.stop()
            self._pulse = 0.0
        self.update()

    def hideEvent(self, event) -> None:  # noqa: N802
        # 页面切走/窗口隐藏时暂停呼吸动画，不空转重绘拖慢界面
        self._anim.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._state in {"connected", "reconnecting"}:
            if self._anim.state() != QVariantAnimation.State.Running:
                self._anim.start()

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
        halo.setAlpha(int(26 + wave * 42))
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
    """玻璃 Bento 指标卡片。"""

    def __init__(self, title: str, value: str = "--", subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(4)

        self._title_lbl = QLabel(title)
        self._title_lbl.setObjectName("SecondaryText")
        self._value_lbl = QLabel(value)
        self._value_lbl.setObjectName("MetricValue")
        self._value_lbl.setWordWrap(True)
        self._sub_lbl = QLabel(subtitle)
        self._sub_lbl.setObjectName("MutedText")
        self._sub_lbl.setWordWrap(True)

        layout.addWidget(self._title_lbl)
        layout.addWidget(self._value_lbl)
        layout.addWidget(self._sub_lbl)

    def set_value(self, value: str, subtitle: str | None = None) -> None:
        self._value_lbl.setText(value)
        if subtitle is not None:
            self._sub_lbl.setText(subtitle)
        self.updateGeometry()


class TrafficSummaryCard(LiquidGlassCard):
    """三栏流量统计 + 流量熔断额度进度条卡片。"""

    def __init__(self, on_reset=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 14, 20, 14)
        root.setSpacing(10)

        head = QHBoxLayout()
        title = QLabel("流量统计")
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
    """加载多尺寸 assets/jovqo.ico，并在连接状态叠加液态绿点徽章。"""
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


def make_sidebar_icon(kind: str, active: bool = True, color: str | None = None) -> QIcon:
    """侧边栏统一图标（LIU 2026-12-20 批准效果图）：24 网格、2.2 线宽、
    圆角端点、蓝→紫渐变描边；选中态全亮，未选中只降亮度。
    kind: dashboard/nodes/split/shield/log/settings/globe/theme
    """
    import math

    scale = 4  # 26px 显示，4 倍绘制保证高清屏锐利
    pix = QPixmap(24 * scale, 24 * scale)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(scale, scale)

    # v4.3.1：单色线性图标，颜色随主题（active=强调色，未选中=次级灰）
    base = QColor(color or ("#1D4ED8" if active else "#64748B"))
    grad = QLinearGradient(2, 2, 22, 22)
    grad.setColorAt(0.0, base)
    grad.setColorAt(1.0, base)
    brush = QBrush(grad)
    pen = QPen(brush, 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    def line(x1, y1, x2, y2):
        painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    def dot(x, y, r=2.1):
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(brush)
        painter.drawEllipse(QPointF(x, y), r, r)
        painter.restore()

    if kind == "dashboard":  # 仪表盘：半圆弧 + 指针 + 底线
        painter.drawArc(QRectF(3.2, 4.6, 17.6, 15.2), 0, 180 * 16)
        line(12, 12.2, 16.4, 7.6)
        dot(12, 12.2, 1.7)
        line(3.2, 20.2, 20.8, 20.2)
    elif kind == "nodes":  # 节点枢纽：中心连三端点
        line(12, 11, 5.2, 5.2)
        line(12, 11, 18.8, 5.2)
        line(12, 11, 12, 18.6)
        dot(5.2, 5.2); dot(18.8, 5.2); dot(12, 18.8)
        dot(12, 11, 2.4)
    elif kind == "split":  # 分流：左入，右三出
        line(6.4, 12, 11, 12)
        line(11, 12, 16.6, 6.2)
        line(11, 12, 17.4, 12)
        line(11, 12, 16.6, 17.8)
        dot(4.6, 12, 2.4)
        dot(18.4, 5.2, 1.9); dot(19.4, 12, 1.9); dot(18.4, 18.8, 1.9)
    elif kind == "shield":  # 安全盾牌 + 对勾
        path = QPainterPath()
        path.moveTo(12, 3.0)
        path.lineTo(18.8, 5.4)
        path.lineTo(18.8, 11.0)
        path.cubicTo(18.8, 15.8, 15.6, 18.6, 12, 21.0)
        path.cubicTo(8.4, 18.6, 5.2, 15.8, 5.2, 11.0)
        path.lineTo(5.2, 5.4)
        path.closeSubpath()
        painter.drawPath(path)
        line(8.6, 11.8, 11.0, 14.2)
        line(11.0, 14.2, 15.6, 9.2)
    elif kind == "log":  # 实时日志：圆角列表
        painter.drawRoundedRect(QRectF(6.0, 3.4, 12.0, 17.2), 2.2, 2.2)
        for y in (8.2, 12.0, 15.8):
            dot(9.2, y, 1.15)
            line(12.0, y, 15.4, y)
    elif kind == "settings":  # 偏好设置：齿轮（中心圆 + 八辐条）
        painter.drawEllipse(QPointF(12, 12), 3.1, 3.1)
        for i in range(8):
            a = math.radians(i * 45)
            line(12 + 5.0 * math.cos(a), 12 + 5.0 * math.sin(a),
                 12 + 7.6 * math.cos(a), 12 + 7.6 * math.sin(a))
    elif kind == "globe":  # 语言地球
        painter.drawEllipse(QPointF(12, 12), 8.4, 8.4)
        painter.drawEllipse(QRectF(7.6, 3.6, 8.8, 16.8))
        line(3.6, 12, 20.4, 12)
    elif kind == "theme":  # 配色半圆
        painter.drawEllipse(QPointF(12, 12), 8.2, 8.2)
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(brush)
        painter.drawPie(QRectF(3.8, 3.8, 16.4, 16.4), 90 * 16, 180 * 16)
        painter.restore()
    elif kind == "plus":
        line(12, 5, 12, 19); line(5, 12, 19, 12)
    elif kind == "scan":
        for x1,y1,x2,y2 in [(4,8,4,4),(4,4,8,4),(16,4,20,4),(20,4,20,8),(20,16,20,20),(20,20,16,20),(8,20,4,20),(4,20,4,16)]:
            line(x1,y1,x2,y2)
        line(4, 12, 20, 12)
    elif kind == "list":
        for y in (6, 12, 18):
            dot(5, y, 1.3); line(9, y, 20, y)
    elif kind == "refresh":
        painter.drawArc(QRectF(5, 5, 14, 14), 60 * 16, 300 * 16)
        line(19, 4, 19, 9); line(19, 9, 14, 9)
    elif kind == "bolt":
        path = QPainterPath(); path.moveTo(13, 3); path.lineTo(6, 13); path.lineTo(11, 13)
        path.lineTo(10, 21); path.lineTo(18, 10); path.lineTo(13, 10); path.closeSubpath()
        painter.drawPath(path)
    elif kind == "sort":
        line(7, 5, 7, 19); line(4, 16, 7, 19); line(10, 16, 7, 19)
        line(14, 7, 20, 7); line(14, 12, 19, 12); line(14, 17, 17, 17)
    elif kind == "target":
        painter.drawEllipse(QPointF(12, 12), 8, 8)
        painter.drawEllipse(QPointF(12, 12), 4.5, 4.5)
        dot(12, 12, 1.6)
    painter.end()
    return QIcon(pix)
