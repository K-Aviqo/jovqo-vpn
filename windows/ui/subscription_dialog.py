"""节点订阅链接管理对话框（仅手动点击触发更新）。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.models import PLACEHOLDER_SUB_URL, SubscriptionItem
from ui.widgets import LiquidGlassCard


class _SubEditDialog(QDialog):
    def __init__(self, item: SubscriptionItem | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._editing = item
        self._result: SubscriptionItem | None = None
        self.setWindowTitle("编辑节点订阅" if item else "添加节点订阅")
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        card = LiquidGlassCard()
        form = QFormLayout(card)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(10)

        self._name = QLineEdit(item.name if item else "")
        self._name.setPlaceholderText("例如：自建 VLESS-REALITY 订阅")
        self._url = QLineEdit(item.url if item else "")
        self._url.setPlaceholderText(PLACEHOLDER_SUB_URL)
        self._use_proxy = QCheckBox("更新时经本机运行中的 Xray HTTP 代理拉取")
        self._use_proxy.setChecked(item.use_proxy if item else False)

        form.addRow("订阅名称", self._name)
        form.addRow("订阅地址", self._url)
        form.addRow("拉取方式", self._use_proxy)
        root.addWidget(card)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        ok = QPushButton("保存")
        ok.setObjectName("PrimaryButton")
        ok.clicked.connect(self._on_save)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        root.addLayout(btns)

    def _on_save(self) -> None:
        name = self._name.text().strip()
        url = self._url.text().strip()
        if not name:
            QMessageBox.warning(self, "提示", "订阅名称不能为空。")
            return
        if not (url.startswith("http://") or url.startswith("https://")):
            QMessageBox.warning(self, "提示", "订阅链接必须以 http:// 或 https:// 开头。")
            return
        self._result = SubscriptionItem(
            id=self._editing.id if self._editing else SubscriptionItem().id,
            name=name,
            url=url,
            use_proxy=self._use_proxy.isChecked(),
            last_updated=self._editing.last_updated if self._editing else "",
            node_count=self._editing.node_count if self._editing else 0,
        )
        self.accept()

    def get_item(self) -> SubscriptionItem | None:
        return self._result


class SubscriptionManagerDialog(QDialog):
    def __init__(self, subscriptions: list[SubscriptionItem], on_update_requested, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._subs = [SubscriptionItem.from_dict(s.to_dict()) for s in subscriptions]
        self._on_update_requested = on_update_requested

        self.setWindowTitle("节点订阅管理")
        self.resize(680, 420)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        hint = QLabel("安全说明：手动点击「更新」或开启「订阅自动更新」时拉取链接（偏好设置可关闭）；仅导入合规 VLESS+REALITY 节点。")
        hint.setObjectName("SecondaryText")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self._table = QTableWidget(0, 5)
        self._table.setHorizontalHeaderLabels(["名称", "订阅地址", "方式", "节点数", "上次更新"])
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self._table, 1)

        row_btns = QHBoxLayout()
        add_btn = QPushButton("+ 添加订阅")
        add_btn.clicked.connect(self._add_sub)
        edit_btn = QPushButton("编辑")
        edit_btn.clicked.connect(self._edit_sub)
        del_btn = QPushButton("删除")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self._del_sub)

        update_one_btn = QPushButton("更新选中")
        update_one_btn.clicked.connect(self._update_selected)
        update_all_btn = QPushButton("更新全部")
        update_all_btn.setObjectName("PrimaryButton")
        update_all_btn.clicked.connect(self._update_all)
        done_btn = QPushButton("关闭")
        done_btn.clicked.connect(self.accept)

        row_btns.addWidget(add_btn)
        row_btns.addWidget(edit_btn)
        row_btns.addWidget(del_btn)
        row_btns.addStretch(1)
        row_btns.addWidget(update_one_btn)
        row_btns.addWidget(update_all_btn)
        row_btns.addWidget(done_btn)
        root.addLayout(row_btns)

        self._refresh_table()

    def get_subscriptions(self) -> list[SubscriptionItem]:
        return self._subs

    def _refresh_table(self) -> None:
        self._table.setRowCount(len(self._subs))
        for r, item in enumerate(self._subs):
            self._table.setItem(r, 0, QTableWidgetItem(item.name))
            self._table.setItem(r, 1, QTableWidgetItem(item.url))
            self._table.setItem(r, 2, QTableWidgetItem("经代理" if item.use_proxy else "直连"))
            self._table.setItem(r, 3, QTableWidgetItem(str(item.node_count)))
            self._table.setItem(r, 4, QTableWidgetItem(item.last_updated or "从未"))

    def _current_item(self) -> SubscriptionItem | None:
        r = self._table.currentRow()
        return self._subs[r] if 0 <= r < len(self._subs) else None

    def _add_sub(self) -> None:
        dlg = _SubEditDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            item = dlg.get_item()
            if item is not None:
                self._subs.append(item)
                self._refresh_table()

    def _edit_sub(self) -> None:
        cur = self._current_item()
        if cur is None:
            return
        dlg = _SubEditDialog(item=cur, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            updated = dlg.get_item()
            if updated is not None:
                for i, s in enumerate(self._subs):
                    if s.id == updated.id:
                        self._subs[i] = updated
                        break
                self._refresh_table()

    def _del_sub(self) -> None:
        cur = self._current_item()
        if cur is None:
            return
        self._subs = [s for s in self._subs if s.id != cur.id]
        self._refresh_table()

    def _update_selected(self) -> None:
        cur = self._current_item()
        if cur is None:
            QMessageBox.information(self, "提示", "请先选中一条订阅。")
            return
        self._on_update_requested(self._subs, [cur.id])
        self.accept()

    def _update_all(self) -> None:
        if not self._subs:
            QMessageBox.information(self, "提示", "尚未添加节点订阅。")
            return
        self._on_update_requested(self._subs, [s.id for s in self._subs])
        self.accept()
