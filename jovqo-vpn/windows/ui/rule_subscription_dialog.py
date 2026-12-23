"""规则订阅管理对话框（兼容 Surge / Shadowrocket / Clash Rule-Provider 列表，仅手动更新）。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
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

from core.models import PLACEHOLDER_RULE_URL, RuleSubscriptionItem
from ui.widgets import LiquidGlassCard, NoWheelComboBox


OUTBOUND_LABELS = {
    "direct": "直连 (DIRECT)",
    "proxy": "代理 (PROXY)",
    "block": "拦截 (REJECT)",
}


class _RuleSubEditDialog(QDialog):
    def __init__(self, item: RuleSubscriptionItem | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._editing = item
        self._result: RuleSubscriptionItem | None = None
        self.setWindowTitle("编辑规则订阅" if item else "添加规则订阅 (Rule-Provider)")
        self.setMinimumWidth(500)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        card = LiquidGlassCard()
        form = QFormLayout(card)
        form.setContentsMargins(16, 16, 16, 16)
        form.setSpacing(10)

        self._name = QLineEdit(item.name if item else "")
        self._name.setPlaceholderText("例如：国内补充直连 / 广告拦截 / 流媒体代理")
        self._url = QLineEdit(item.url if item else "")
        self._url.setPlaceholderText(PLACEHOLDER_RULE_URL)

        self._outbound = NoWheelComboBox()
        for code, label in OUTBOUND_LABELS.items():
            self._outbound.addItem(label, code)
        if item is not None:
            idx = self._outbound.findData(item.target_outbound)
            if idx >= 0:
                self._outbound.setCurrentIndex(idx)

        self._enabled = QCheckBox("启用此规则集并注入 Xray 路由")
        self._enabled.setChecked(item.enabled if item else True)
        self._use_proxy = QCheckBox("更新时经本机运行中的 Xray 代理拉取")
        self._use_proxy.setChecked(item.use_proxy if item else False)

        form.addRow("规则集名称", self._name)
        form.addRow("规则订阅链接", self._url)
        form.addRow("命中策略", self._outbound)
        form.addRow("启用状态", self._enabled)
        form.addRow("拉取方式", self._use_proxy)
        root.addWidget(card)

        note = QLabel("支持格式：Surge / Shadowrocket / Clash Classical、Clash YAML payload、纯域名与 IP-CIDR 列表。")
        note.setObjectName("MutedText")
        note.setWordWrap(True)
        root.addWidget(note)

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
            QMessageBox.warning(self, "提示", "规则集名称不能为空。")
            return
        if not (url.startswith("http://") or url.startswith("https://")):
            QMessageBox.warning(self, "提示", "规则链接必须以 http:// 或 https:// 开头。")
            return
        self._result = RuleSubscriptionItem(
            id=self._editing.id if self._editing else RuleSubscriptionItem().id,
            name=name,
            url=url,
            target_outbound=str(self._outbound.currentData() or "direct"),
            enabled=self._enabled.isChecked(),
            use_proxy=self._use_proxy.isChecked(),
            last_updated=self._editing.last_updated if self._editing else "",
            domain_count=self._editing.domain_count if self._editing else 0,
            ip_count=self._editing.ip_count if self._editing else 0,
        )
        self.accept()

    def get_item(self) -> RuleSubscriptionItem | None:
        return self._result


class RuleSubscriptionManagerDialog(QDialog):
    """管理全部外部规则订阅并手动拉取缓存到本地。"""

    def __init__(
        self,
        rule_subs: list[RuleSubscriptionItem],
        on_update_requested,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._subs = [RuleSubscriptionItem.from_dict(r.to_dict()) for r in rule_subs]
        self._on_update_requested = on_update_requested
        self._deleted_ids: list[str] = []

        self.setWindowTitle("规则订阅管理 (Rule-Providers)")
        self.resize(740, 440)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        hint = QLabel(
            "规则订阅兼容 Surge / Shadowrocket / Clash 常见规则列表；仅在你手动点击「更新规则」时拉取并缓存到本地 config/rules_cache/。"
        )
        hint.setObjectName("SecondaryText")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(["启用", "名称", "命中策略", "规则订阅地址", "规则数(域/IP)", "上次更新"])
        self._table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self._table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self._table, 1)

        btns = QHBoxLayout()
        add_btn = QPushButton("+ 添加规则订阅")
        add_btn.clicked.connect(self._add_rule)
        edit_btn = QPushButton("编辑")
        edit_btn.clicked.connect(self._edit_rule)
        del_btn = QPushButton("删除")
        del_btn.setObjectName("DangerButton")
        del_btn.clicked.connect(self._del_rule)

        upd_one = QPushButton("更新选中")
        upd_one.clicked.connect(self._update_selected)
        upd_all = QPushButton("更新全部规则")
        upd_all.setObjectName("PrimaryButton")
        upd_all.clicked.connect(self._update_all)
        done_btn = QPushButton("完成")
        done_btn.clicked.connect(self.accept)

        btns.addWidget(add_btn)
        btns.addWidget(edit_btn)
        btns.addWidget(del_btn)
        btns.addStretch(1)
        btns.addWidget(upd_one)
        btns.addWidget(upd_all)
        btns.addWidget(done_btn)
        root.addLayout(btns)

        self._refresh_table()

    def get_rule_subscriptions(self) -> list[RuleSubscriptionItem]:
        return self._subs

    def get_deleted_ids(self) -> list[str]:
        return self._deleted_ids

    def _refresh_table(self) -> None:
        self._table.setRowCount(len(self._subs))
        for r, item in enumerate(self._subs):
            self._table.setItem(r, 0, QTableWidgetItem("启用" if item.enabled else "停用"))
            self._table.setItem(r, 1, QTableWidgetItem(item.name))
            self._table.setItem(r, 2, QTableWidgetItem(OUTBOUND_LABELS.get(item.target_outbound, item.target_outbound)))
            self._table.setItem(r, 3, QTableWidgetItem(item.url))
            self._table.setItem(r, 4, QTableWidgetItem(f"{item.domain_count} / {item.ip_count}"))
            self._table.setItem(r, 5, QTableWidgetItem(item.last_updated or "从未"))

    def _current_item(self) -> RuleSubscriptionItem | None:
        r = self._table.currentRow()
        return self._subs[r] if 0 <= r < len(self._subs) else None

    def _add_rule(self) -> None:
        dlg = _RuleSubEditDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            item = dlg.get_item()
            if item is not None:
                self._subs.append(item)
                self._refresh_table()

    def _edit_rule(self) -> None:
        cur = self._current_item()
        if cur is None:
            return
        dlg = _RuleSubEditDialog(item=cur, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            updated = dlg.get_item()
            if updated is not None:
                for i, s in enumerate(self._subs):
                    if s.id == updated.id:
                        self._subs[i] = updated
                        break
                self._refresh_table()

    def _del_rule(self) -> None:
        cur = self._current_item()
        if cur is None:
            return
        self._deleted_ids.append(cur.id)
        self._subs = [s for s in self._subs if s.id != cur.id]
        self._refresh_table()

    def _update_selected(self) -> None:
        cur = self._current_item()
        if cur is None:
            QMessageBox.information(self, "提示", "请先选中一条规则订阅。")
            return
        self._on_update_requested(self._subs, self._deleted_ids, [cur.id])
        self.accept()

    def _update_all(self) -> None:
        if not self._subs:
            QMessageBox.information(self, "提示", "尚未添加规则订阅。")
            return
        self._on_update_requested(self._subs, self._deleted_ids, [s.id for s in self._subs])
        self.accept()
