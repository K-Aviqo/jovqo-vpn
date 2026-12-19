"""液态玻璃风格多协议节点二维码分享弹窗（100% 本地离线生成）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.models import ProxyNode
from core.qrcode_gen import QrCodeError, build_qr_matrix
from core.uri_parser import build_proxy_uri
from ui.widgets import LiquidGlassCard


def _render_qr_pixmap(matrix: list[list[bool]], size_px: int = 280, quiet_modules: int = 4) -> QPixmap:
    n = len(matrix)
    total_modules = n + quiet_modules * 2
    scale = max(2, size_px // total_modules)
    actual_size = total_modules * scale

    pix = QPixmap(actual_size, actual_size)
    pix.fill(QColor("#FFFFFF"))

    painter = QPainter(pix)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#111111"))
    for r, row in enumerate(matrix):
        for c, dark in enumerate(row):
            if dark:
                painter.drawRect((c + quiet_modules) * scale, (r + quiet_modules) * scale, scale, scale)
    painter.end()
    return pix


class QrShareDialog(QDialog):
    def __init__(self, node: ProxyNode, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._node = node
        self._uri = build_proxy_uri(node)
        self._qr_pixmap: QPixmap | None = None

        self.setWindowTitle(f"分享节点二维码 · {node.name}")
        self.setFixedWidth(410)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(14)

        title = QLabel(node.name)
        title.setObjectName("HeroTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        subtitle = QLabel(f"[{node.get_protocol().badge}] {node.address}:{node.port}")
        subtitle.setObjectName("SecondaryText")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        root.addWidget(title)
        root.addWidget(subtitle)

        qr_card = LiquidGlassCard()
        qr_layout = QVBoxLayout(qr_card)
        qr_layout.setContentsMargins(20, 20, 20, 20)
        qr_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        qr_lbl = QLabel()
        qr_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        try:
            matrix = build_qr_matrix(self._uri)
            self._qr_pixmap = _render_qr_pixmap(matrix, size_px=270)
            qr_lbl.setPixmap(self._qr_pixmap)
        except QrCodeError as exc:
            qr_lbl.setWordWrap(True)
            qr_lbl.setText(f"二维码生成失败：\n{exc}")

        qr_layout.addWidget(qr_lbl)
        root.addWidget(qr_card)

        uri_box = QLineEdit(self._uri)
        uri_box.setReadOnly(True)
        root.addWidget(uri_box)

        privacy_note = QLabel("✓ 二维码由本地离线算法生成，节点密钥绝不上传")
        privacy_note.setObjectName("MutedText")
        privacy_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(privacy_note)

        btns = QHBoxLayout()
        copy_btn = QPushButton("复制分享链接")
        copy_btn.clicked.connect(self._copy_uri)
        save_btn = QPushButton("保存 PNG")
        save_btn.setEnabled(self._qr_pixmap is not None)
        save_btn.clicked.connect(self._save_png)
        close_btn = QPushButton("完成")
        close_btn.setObjectName("PrimaryButton")
        close_btn.clicked.connect(self.accept)

        btns.addWidget(copy_btn)
        btns.addWidget(save_btn)
        btns.addStretch(1)
        btns.addWidget(close_btn)
        root.addLayout(btns)

    def _copy_uri(self) -> None:
        QApplication.clipboard().setText(self._uri)
        QMessageBox.information(self, "已复制", "节点分享链接已复制到剪贴板。")

    def _save_png(self) -> None:
        if self._qr_pixmap is None:
            return
        safe_name = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in self._node.name) or "aviqo_node"
        path, _ = QFileDialog.getSaveFileName(self, "保存节点二维码", f"{safe_name}_qr.png", "PNG 图片 (*.png)")
        if not path:
            return
        if self._qr_pixmap.save(path, "PNG"):
            QMessageBox.information(self, "保存成功", f"二维码图片已保存至：\n{path}")
        else:
            QMessageBox.warning(self, "保存失败", "无法写入 PNG 文件，请检查路径权限。")
