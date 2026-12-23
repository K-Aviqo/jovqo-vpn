"""JOVQO VPN v4.0 多协议节点编辑弹窗（支持 VLESS / VMess / Trojan / Shadowsocks / Hysteria2 / TUIC）。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.models import (
    PLACEHOLDER_PASSWORD,
    PLACEHOLDER_PUBLIC_KEY,
    PLACEHOLDER_SERVER,
    PLACEHOLDER_SHORT_ID,
    PLACEHOLDER_SNI,
    PLACEHOLDER_UUID,
    ProtocolType,
    ProxyNode,
    SUPPORTED_FINGERPRINTS,
    SUPPORTED_FLOWS,
    SUPPORTED_NETWORKS,
    SUPPORTED_SS_METHODS,
)
from ui.widgets import NoWheelComboBox, NoWheelSpinBox
from core.uri_parser import ProxyUriError, parse_proxy_uri
from ui.widgets import LiquidGlassCard


class NodeEditDialog(QDialog):
    """玻璃多协议节点表单，支持 6 种协议 URI 一键离线解析填充。"""

    def __init__(self, node: ProxyNode | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._editing_node = node
        self._parsed_node: ProxyNode | None = None
        self._result_node: ProxyNode | None = None

        self.setWindowTitle("编辑多协议节点" if node else "新增节点（支持 6 大标准协议）")
        self.setMinimumWidth(560)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        import_card = QFrame()
        import_card.setObjectName("SubtleCard")
        imp_layout = QVBoxLayout(import_card)
        imp_layout.setContentsMargins(12, 10, 12, 10)
        imp_layout.setSpacing(6)
        imp_hint = QLabel("支持粘贴 vless:// / vmess:// / trojan:// / ss:// / hy2:// / tuic:// 链接离线解析填充")
        imp_hint.setObjectName("SecondaryText")
        imp_hint.setWordWrap(True)
        imp_row = QHBoxLayout()
        self._uri_input = QLineEdit()
        self._uri_input.setPlaceholderText("粘贴任意支持协议的分享链接...")
        parse_btn = QPushButton("解析填充")
        parse_btn.clicked.connect(self._on_parse_uri)
        imp_row.addWidget(self._uri_input, 1)
        imp_row.addWidget(parse_btn)
        imp_layout.addWidget(imp_hint)
        imp_layout.addLayout(imp_row)
        root.addWidget(import_card)

        form_card = LiquidGlassCard()
        self._form = QFormLayout(form_card)
        self._form.setContentsMargins(16, 14, 16, 14)
        self._form.setSpacing(9)

        self._proto_combo = NoWheelComboBox()
        for pt in ProtocolType:
            self._proto_combo.addItem(pt.label, pt.value)
        self._proto_combo.currentIndexChanged.connect(self._sync_protocol_fields)

        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText("例如：东京节点-01")
        self._address_edit = QLineEdit()
        self._address_edit.setPlaceholderText(PLACEHOLDER_SERVER)
        self._port_spin = NoWheelSpinBox()
        self._port_spin.setRange(1, 65535)
        self._port_spin.setValue(443)

        self._uuid_edit = QLineEdit()
        self._uuid_edit.setPlaceholderText(PLACEHOLDER_UUID)
        self._password_edit = QLineEdit()
        self._password_edit.setPlaceholderText(PLACEHOLDER_PASSWORD)
        self._method_combo = NoWheelComboBox()
        self._method_combo.setEditable(True)
        self._method_combo.addItems(list(SUPPORTED_SS_METHODS))

        self._security_combo = NoWheelComboBox()
        self._security_combo.addItems(["reality", "tls", "none"])
        self._network_combo = NoWheelComboBox()
        self._network_combo.addItems(list(SUPPORTED_NETWORKS))
        self._flow_combo = NoWheelComboBox()
        self._flow_combo.addItems(list(SUPPORTED_FLOWS))

        self._sni_edit = QLineEdit()
        self._sni_edit.setPlaceholderText(PLACEHOLDER_SNI)
        self._fp_combo = NoWheelComboBox()
        self._fp_combo.addItems(list(SUPPORTED_FINGERPRINTS))
        self._pbk_edit = QLineEdit()
        self._pbk_edit.setPlaceholderText(PLACEHOLDER_PUBLIC_KEY)
        self._sid_edit = QLineEdit()
        self._sid_edit.setPlaceholderText(f"{PLACEHOLDER_SHORT_ID}（可留空）")
        self._ws_path_edit = QLineEdit("/")
        self._obfs_edit = QLineEdit()
        self._obfs_edit.setPlaceholderText("salamander（Hysteria2 可选）")
        self._obfs_pass_edit = QLineEdit()
        self._cc_combo = NoWheelComboBox()
        self._cc_combo.addItems(["bbr", "cubic", "new_reno"])
        self._insecure_chk = QCheckBox("跳过 TLS 证书校验（仅自签证书测试使用，生产不推荐）")

        self._form.addRow("协议类型", self._proto_combo)
        self._form.addRow("节点名称", self._name_edit)
        self._form.addRow("服务器地址", self._address_edit)
        self._form.addRow("端口", self._port_spin)
        self._form.addRow("UUID", self._uuid_edit)
        self._form.addRow("密码 (Password)", self._password_edit)
        self._form.addRow("加密方式 (SS)", self._method_combo)
        self._form.addRow("安全层", self._security_combo)
        self._form.addRow("传输层", self._network_combo)
        self._form.addRow("流控 (Flow)", self._flow_combo)
        self._form.addRow("SNI / ServerName", self._sni_edit)
        self._form.addRow("uTLS 指纹", self._fp_combo)
        self._form.addRow("REALITY PublicKey", self._pbk_edit)
        self._form.addRow("REALITY ShortId", self._sid_edit)
        self._form.addRow("WS Path / gRPC Name", self._ws_path_edit)
        self._form.addRow("Hy2 混淆 (obfs)", self._obfs_edit)
        self._form.addRow("Hy2 混淆密码", self._obfs_pass_edit)
        self._form.addRow("TUIC 拥塞控制", self._cc_combo)
        self._form.addRow("证书选项", self._insecure_chk)

        root.addWidget(form_card)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("保存节点")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._on_save)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

        if node is not None:
            self._fill_from_node(node)
        else:
            self._sync_protocol_fields()

    def _set_row_visible(self, widget: QWidget, visible: bool) -> None:
        self._form.setRowVisible(widget, visible)

    def _sync_protocol_fields(self) -> None:
        proto = ProtocolType(str(self._proto_combo.currentData() or ProtocolType.VLESS.value))
        self._set_row_visible(self._uuid_edit, proto in {ProtocolType.VLESS, ProtocolType.VMESS, ProtocolType.TUIC})
        self._set_row_visible(self._password_edit, proto in {ProtocolType.TROJAN, ProtocolType.SHADOWSOCKS, ProtocolType.HYSTERIA2, ProtocolType.TUIC})
        self._set_row_visible(self._method_combo, proto == ProtocolType.SHADOWSOCKS)
        self._set_row_visible(self._security_combo, proto in {ProtocolType.VLESS, ProtocolType.VMESS, ProtocolType.TROJAN})
        self._set_row_visible(self._network_combo, proto in {ProtocolType.VLESS, ProtocolType.VMESS, ProtocolType.TROJAN})
        self._set_row_visible(self._flow_combo, proto == ProtocolType.VLESS)
        self._set_row_visible(self._sni_edit, proto != ProtocolType.SHADOWSOCKS)
        self._set_row_visible(self._fp_combo, proto in {ProtocolType.VLESS, ProtocolType.VMESS, ProtocolType.TROJAN})
        self._set_row_visible(self._pbk_edit, proto == ProtocolType.VLESS)
        self._set_row_visible(self._sid_edit, proto == ProtocolType.VLESS)
        self._set_row_visible(self._ws_path_edit, proto in {ProtocolType.VLESS, ProtocolType.VMESS, ProtocolType.TROJAN})
        self._set_row_visible(self._obfs_edit, proto == ProtocolType.HYSTERIA2)
        self._set_row_visible(self._obfs_pass_edit, proto == ProtocolType.HYSTERIA2)
        self._set_row_visible(self._cc_combo, proto == ProtocolType.TUIC)
        self._set_row_visible(self._insecure_chk, proto in {ProtocolType.TROJAN, ProtocolType.HYSTERIA2, ProtocolType.TUIC, ProtocolType.VMESS})

    def _fill_from_node(self, node: ProxyNode) -> None:
        idx_p = self._proto_combo.findData(node.get_protocol().value)
        if idx_p >= 0:
            self._proto_combo.setCurrentIndex(idx_p)
        self._name_edit.setText(node.name)
        self._address_edit.setText(node.address)
        self._port_spin.setValue(int(node.port))
        self._uuid_edit.setText(node.uuid)
        self._password_edit.setText(node.password)
        self._method_combo.setCurrentText(node.method or "2022-blake3-aes-128-gcm")

        idx_sec = self._security_combo.findText(node.security)
        if idx_sec >= 0:
            self._security_combo.setCurrentIndex(idx_sec)
        idx_net = self._network_combo.findText(node.network)
        if idx_net >= 0:
            self._network_combo.setCurrentIndex(idx_net)
        idx_flow = self._flow_combo.findText(node.flow)
        if idx_flow >= 0:
            self._flow_combo.setCurrentIndex(idx_flow)

        self._sni_edit.setText(node.server_name)
        idx_fp = self._fp_combo.findText(node.fingerprint)
        if idx_fp >= 0:
            self._fp_combo.setCurrentIndex(idx_fp)
        self._pbk_edit.setText(node.public_key)
        self._sid_edit.setText(node.short_id)
        self._ws_path_edit.setText(node.ws_path or node.grpc_service_name or "/")
        self._obfs_edit.setText(node.obfs)
        self._obfs_pass_edit.setText(node.obfs_password)
        idx_cc = self._cc_combo.findText(node.congestion_control)
        if idx_cc >= 0:
            self._cc_combo.setCurrentIndex(idx_cc)
        self._insecure_chk.setChecked(node.allow_insecure)
        self._sync_protocol_fields()

    def _on_parse_uri(self) -> None:
        try:
            parsed = parse_proxy_uri(self._uri_input.text().strip())
            self._parsed_node = parsed
        except ProxyUriError as exc:
            QMessageBox.warning(self, "链接解析失败", str(exc))
            return
        self._fill_from_node(parsed)

    def _on_save(self) -> None:
        proto = ProtocolType(str(self._proto_combo.currentData() or ProtocolType.VLESS.value))
        net = self._network_combo.currentText().strip() or "tcp"
        path_val = self._ws_path_edit.text().strip() or "/"
        candidate = ProxyNode(
            id=self._editing_node.id if self._editing_node else ProxyNode().id,
            name=self._name_edit.text().strip(),
            protocol=proto.value,
            address=self._address_edit.text().strip(),
            port=self._port_spin.value(),
            uuid=self._uuid_edit.text().strip(),
            password=self._password_edit.text().strip(),
            method=self._method_combo.currentText().strip(),
            flow=(self._flow_combo.currentText().strip() if net in {"tcp", "raw"} else "") if proto == ProtocolType.VLESS else "",
            encryption=((self._parsed_node.encryption if self._parsed_node else None) or (self._editing_node.encryption if self._editing_node else None) or "none") if proto == ProtocolType.VLESS else "none",
            network="udp" if proto in {ProtocolType.HYSTERIA2, ProtocolType.TUIC} else net,
            security="tls" if proto in {ProtocolType.HYSTERIA2, ProtocolType.TUIC} else self._security_combo.currentText().strip(),
            server_name=self._sni_edit.text().strip(),
            fingerprint=self._fp_combo.currentText().strip() or "chrome",
            public_key=self._pbk_edit.text().strip(),
            short_id=self._sid_edit.text().strip(),
            ws_path=path_val if net == "ws" else "/",
            ws_host=((self._parsed_node.ws_host if self._parsed_node else "") or (self._editing_node.ws_host if self._editing_node else "") or self._sni_edit.text().strip()) if net == "ws" else "",
            alpn=(self._parsed_node.alpn if self._parsed_node else "") or (self._editing_node.alpn if self._editing_node else ""),
            spider_x=(self._parsed_node.spider_x if self._parsed_node else "") or (self._editing_node.spider_x if self._editing_node else "") or "/",
            grpc_service_name=path_val if net == "grpc" else "",
            obfs=self._obfs_edit.text().strip(),
            obfs_password=self._obfs_pass_edit.text().strip(),
            congestion_control=self._cc_combo.currentText().strip() or "bbr",
            allow_insecure=self._insecure_chk.isChecked(),
        )
        errors = candidate.validate()
        if errors:
            QMessageBox.warning(self, "参数校验未通过", "\n".join(f"• {e}" for e in errors))
            return
        self._result_node = candidate
        self.accept()

    def get_node(self) -> ProxyNode | None:
        return self._result_node
