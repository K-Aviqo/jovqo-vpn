"""JOVQO VPN 中/EN 界面语言切换（作者：JOVQO）。

运行时文本替换方案：维护中文→英文映射表，切换语言时遍历控件树
（标签/按钮/复选框/下拉项/表头/菜单/占位符/标题）按表替换文本。
- 整串精确匹配优先；未命中时按中文片段长度降序做子串替换，
  使「已连接 · xray」这类动态拼接文本也能翻译。
- 幂等保证（2026-12-19 修复套娃增长 bug）：每个控件保存原始中文文本，
  切换/周期刷新永远从原文翻译，切回中文直接还原原文，禁止对译文
  再做反向子串替换（旧实现「局域网共享（LAN Sharing）」等词条中英
  互译时会互相嵌套无限增长）。程序动态 setText 的新文本会被识别为
  新原文（与上次译文不一致即视为外部更新）。
"""

from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QTableWidget,
    QTabWidget,
    QTextEdit,
    QTreeWidget,
    QWidget,
)

# 中文 → English（界面文案；长词在替换时自动优先）
ZH_EN: dict[str, str] = {
    # OTA 软件更新
    "检查更新": "Check for updates",
    "软件更新": "Software update",
    "软件更新：点击检查更新": "Software update: click to check",
    "软件更新：检查中…": "Software update: checking…",
    "软件更新：发现新版本": "Software update: new version available",
    "软件更新：已取消，未下载": "Software update: cancelled, nothing downloaded",
    "软件更新：已是最新版本": "Software update: you are up to date",
    "软件更新：暂无发布版本": "Software update: no release published yet",
    "软件更新：新版本缺少校验文件，已拒绝更新": "Software update: release lacks a checksum file; update refused",
    "软件更新：新版本缺少 Windows 安装包，已拒绝更新": "Software update: release lacks a Windows package; update refused",
    "软件更新：新版本资产不合格，已拒绝更新": "Software update: release assets are not acceptable; update refused",
    "软件更新：检查失败，请稍后重试": "Software update: check failed, please retry later",
    "软件更新：正在下载": "Software update: downloading",
    "并校验 SHA-256…": " and verifying SHA-256…",
    "软件更新：校验通过，正在重启完成更新…": "Software update: verified, restarting to finish the update…",
    "软件更新：下载或 SHA-256 校验失败，已拒绝替换，当前版本不受影响": "Software update: download or SHA-256 verification failed; nothing was replaced",
    "软件更新：缺少校验文件，已拒绝更新": "Software update: checksum file missing; update refused",
    "软件更新：更新未执行，当前版本不受影响": "Software update: not applied; current version untouched",
    "发现新版本": "New version available",
    "当前": "current",
    "更新说明：": "Release notes:",
    "确认后将下载更新包并校验 SHA-256，校验通过才备份当前版本并替换，": "The update package will be downloaded and SHA-256 verified; only then is the current version backed up and replaced, ",
    "替换失败自动回滚。更新期间将断开连接并重启软件。": "with automatic rollback on failure. The connection will drop and the app will restart during the update.",
    "更新包已通过 SHA-256 校验，系统若弹出 SmartScreen 提示请选择「仍要运行」。": "The package is SHA-256 verified; if Windows SmartScreen appears, choose \u201cRun anyway\u201d.",
    "立即更新": "Update now",
    "更新前请确认已阅读上方提示。": "Please make sure you have read the notice above before updating.",
    "开发模式下不执行 OTA 替换，请使用打包版。": "OTA replacement is disabled in development mode; use the packaged build.",
    "软件目录不可写，无法备份与替换。请以管理员身份运行或手动下载新版。": "The app folder is not writable, so backup/replace cannot run. Run as administrator or download the new version manually.",
    "点击检查更新": "click to check",
    "检查中…": "checking…",
    "已取消，未下载": "cancelled, nothing downloaded",
    "已是最新版本": "you are up to date",
    "暂无发布版本": "no release published yet",
    "新版本缺少校验文件，已拒绝更新": "release lacks a checksum file; update refused",
    "新版本缺少 Windows 安装包，已拒绝更新": "release lacks a Windows package; update refused",
    "新版本资产不合格，已拒绝更新": "release assets are not acceptable; update refused",
    "检查失败，请稍后重试": "check failed, please retry later",
    "下载或 SHA-256 校验失败，已拒绝替换，当前版本不受影响": "download or SHA-256 verification failed; nothing was replaced",
    "缺少校验文件，已拒绝更新": "checksum file missing; update refused",
    "更新未执行，当前版本不受影响": "not applied; current version untouched",

    # OTA 进度弹窗（阶段/百分比/大小/速度/剩余/取消/后台）
    "正在更新到": "Updating to",
    "检查": "Check",
    "下载": "Download",
    "校验": "Verify",
    "备份": "Backup",
    "安装": "Install",
    "已取消": "Cancelled",
    "阶段：": "Stage: ",
    "已下载": "Downloaded",
    "速度": "Speed",
    "剩余": "Remaining",
    "后台下载": "Download in background",
    "取消更新": "Cancel update",
    "取消中…": "Cancelling…",
    "软件更新：已取消更新，未替换，当前版本不受影响": "Software update: cancelled; nothing was replaced",
    "已取消更新，未替换，当前版本不受影响": "cancelled; nothing was replaced",
    "软件更新：SHA-256 校验失败，已拒绝替换，当前版本不受影响": "Software update: SHA-256 verification failed; nothing was replaced",
    "SHA-256 校验失败，已拒绝替换，当前版本不受影响": "SHA-256 verification failed; nothing was replaced",
    "软件更新：下载失败，已拒绝替换，当前版本不受影响": "Software update: download failed; nothing was replaced",
    "下载失败，已拒绝替换，当前版本不受影响": "download failed; nothing was replaced",
    "软件更新：替换失败，已自动回滚到当前版本": "Software update: replacement failed; rolled back automatically",
    "替换失败，已自动回滚到当前版本": "replacement failed; rolled back automatically",
    "软件更新：已更新到": "Software update: updated to",
    "重启后生效": "takes effect after restart",
    "⚠ 温馨提示：JOVQO VPN 是一款纯净的网络工具，不附带任何服务器资源。请根据您的需要自行配置代理服务，并请遵守当地法律法规。": "Notice: JOVQO VPN is a clean network tool and does not include any server resources. Please configure your own proxy service as needed, and comply with local laws and regulations.",

    # 导航与品牌
    "  控制中心": "  Dashboard",
    "  节点与订阅": "  Nodes & Subs",
    "  分流与均衡": "  Routing",
    "  安全与备份": "  Security",
    "  实时日志": "  Live Logs",
    "  偏好设置": "  Settings",
    "分流与均衡": "Routing & Balancing",
    "安全与备份": "Security & Backup",
    "控制中心": "Dashboard",
    "节点与订阅": "Nodes & Subscriptions",
    "偏好设置": "Settings",
    "实时日志": "Live Logs",
    " · 作者：": " · Author: ",
    "（作者：": " (Author: ",
    "作者：": "Author: ",
    "切换主题": "Switch Theme",
    "无遥测": "No telemetry",
    "双核心就绪": "Dual core ready",
    "主力核心就绪": "Main core ready",
    "主力核心缺失": "Main core missing",
    "可选组件（按需下载）": "Optional components (on demand)",
    "默认只带 Xray 主力核心与中国分流小包。sing-box 与全球规则包需要时一键下载，下载后自动校验 SHA-256。": "Ships with the Xray main core and slim CN routing pack only. Download sing-box or the full geo pack on demand; SHA-256 is verified automatically.",
    "sing-box 核心（Hysteria2 / TUIC）：检测中": "sing-box core (Hysteria2 / TUIC): checking",
    "sing-box 核心（Hysteria2 / TUIC）：已安装": "sing-box core (Hysteria2 / TUIC): installed",
    "sing-box 核心（Hysteria2 / TUIC）：未安装（可选）": "sing-box core (Hysteria2 / TUIC): not installed (optional)",
    "下载 sing-box": "Download sing-box",
    "重新下载 sing-box": "Re-download sing-box",
    "Geo 规则包：检测中": "Geo rule pack: checking",
    "Geo 规则包：中国分流小包（默认）": "Geo rule pack: slim CN pack (default)",
    "Geo 规则包：全球规则包": "Geo rule pack: full global pack",
    "Geo 规则包：缺失": "Geo rule pack: missing",
    "下载全球规则包": "Download full geo pack",
    "下载中...": "Downloading...",
    "下载失败": "Download failed",
    "下载完成": "Download complete",
    "可选组件下载失败，可重试。": "Optional component download failed. Please retry.",
    "sing-box 已下载并通过 SHA-256 校验。": "sing-box downloaded and SHA-256 verified.",
    "全球规则包已下载并通过 SHA-256 校验，重新连接后生效。": "Full geo pack downloaded and SHA-256 verified. Reconnect to apply.",
    "需要可选组件 sing-box": "Optional component required: sing-box",
    "立即下载 sing-box": "Download sing-box now",
    "双核心：检测中": "Dual core: checking…",
    "Geo / TUN：检测中": "Geo / TUN: checking…",
    # 控制中心
    "连接": "Connect",
    "断开连接": "Disconnect",
    "连接中…": "Connecting…",
    "字体大小（大字模式）": "Font size (large text)",
    "标准": "Standard",
    "大字": "Large",
    "特大": "Extra large",
    "一键诊断（打码复制）": "Diagnostics",
    "切换节点": "Switch node",
    "路由模式": "Routing mode",
    "暂无节点": "No nodes",
    "国内直连": "Bypass CN",
    "全局代理": "Global",
    "全部直连": "Direct",
    "断开中…": "Disconnecting…",
    "已连接": "Connected",
    "未连接": "Not connected",
    "等待连接": "Waiting to connect",
    "断线重连中": "Reconnecting",
    "当前节点延迟": "Current node latency",
    "点击测延迟查看": "Click to test latency",
    "点击测速查看": "Click to test speed",
    "测延迟": "Test latency",
    "批量测速": "Batch speed test",
    "测速中...": "Testing…",
    "检测出口 IP": "Check Exit IP",
    "出口 IP 与归属地": "Exit IP & Location",
    "出口 IP：": "Exit IP: ",
    "查询出口 IP...": "Querying exit IP…",
    "复制 IP": "Copy IP",
    "已复制": "Copied",
    "未检测 · 仅在手动点击时经代理查询，零后台静默上报": "Not checked · queried via proxy only when you click, zero background reporting",
    "未检测": "Not checked",
    "检测中...": "Checking…",
    "重新检测": "Re-check",
    "检测失败": "Check failed",
    "内核运行状态": "Core Status",
    "核心已停止": "Core stopped",
    "未运行": "Not running",
    "运行中": "Running",
    "已运行": "Uptime",
    "流量统计": "Traffic Stats & Quota Guard",
    "↑ 上传 (本次)": "↑ Upload (session)",
    "↓ 下载 (本次)": "↓ Download (session)",
    "∑ 总计 (本次 / 累计)": "∑ Total (session / all-time)",
    " · 累计 ": " · all-time ",
    "历史总计 ": "All-time total ",
    "清零统计": "Reset stats",
    "限额未开启": "Quota off",
    "流量限额": "Quota guard active",
    "流量限额": "Traffic quota reached",
    "额度 ": "Quota ",
    "Windows 系统代理": "Windows System Proxy",
    "开启系统代理": "Enable system proxy",
    "关闭系统代理": "Disable system proxy",
    "已开启系统代理": "System proxy on",
    "已关闭系统代理": "System proxy off",
    "已关闭 · 退出自动关闭系统代理": "Off · auto-disabled on exit",
    "系统代理联动": "System proxy linkage",
    "连接时自动开启 Windows 系统代理": "Auto-enable Windows system proxy on connect",
    "TUN 全局虚拟网卡模式": "TUN Global Virtual Adapter",
    "接管全系统终端/游戏/UDP 流量（需管理员权限与 wintun.dll）": "Capture all system / game / UDP traffic (admin + wintun.dll required)",
    "接管全部终端/游戏/UDP 流量（需管理员权限与 wintun.dll）": "Capture all terminal / game / UDP traffic (admin + wintun.dll required)",
    "已启用（连接时挂载虚拟网卡）": "Enabled (adapter mounts on connect)",
    "待连接后激活": "Activates after connecting",
    "TUN 组件未就绪": "TUN components not ready",
    "延迟高自动切换节点": "Auto-switch on high latency",
    "开启节点高延迟自动切换": "Enable high-latency auto-switch",
    "高延迟阈值": "Latency threshold",
    "巡检间隔": "Probe interval",
    "防抖次数": "Debounce count",
    "断线自动重连": "Auto-reconnect",
    "开启断线指数退避自动重连": "Enable exponential-backoff auto-reconnect",
    "最大重试次数": "Max retries",
    "出站池：": "Outbound pool: ",
    "当前池成员：0 个节点": "Pool members: 0 nodes",
    " · 当前节点池成员：": " · pool members: ",
    "个节点": "nodes",
    "尚未配置节点，请先前往「节点与订阅」导入": "No node configured yet — import one in “Nodes & Subscriptions”",
    "当前节点仍为示例占位符，请先导入或编辑真实节点。": "Current node is a placeholder — import or edit a real node first.",
    "当前为占位符节点": "Placeholder node",
    "（占位符，请替换）": " (placeholder, please replace)",
    "未选择节点": "No node selected",
    "提示：支持 VLESS / VMess / Trojan / Shadowsocks / Hysteria2 / TUIC 六大协议；请点击「剪贴板导入」「扫一扫导入」或「编辑」替换示例占位符。": "Supports VLESS / VMess / Trojan / Shadowsocks / Hysteria2 / TUIC. Use “Clipboard Import”, “Scan QR” or “Edit” to replace the placeholder.",
    # 节点页
    "节点与订阅": "Nodes & Subscriptions",
    "管理代理节点和订阅来源": "Manage proxy nodes and subscription sources",
    "共": "Total",
    "个节点": "nodes",
    "双击节点快速切换": "Double-click a node to switch",
    "未测试": "Not tested",
    "失败": "Failed",
    "手动": "Manual",
    "池": "pool",
    "占位符": "placeholder",
    "支持 VLESS / VMess / Trojan / SS / Hysteria2 / TUIC": "Supports VLESS / VMess / Trojan / SS / Hysteria2 / TUIC",
    "剪贴板导入": "Clipboard Import",
    "从剪贴板导入节点": "Import nodes from clipboard",
    "扫一扫导入": "Scan QR",
    "扫描当前屏幕二维码（离线截屏）": "Scan QR on screen (offline capture)",
    "从二维码图片文件导入（PNG/JPG）": "Import from QR image file (PNG/JPG)",
    "调用本机摄像头扫一扫": "Scan with camera",
    "摄像头扫一扫": "Camera scan",
    "屏幕扫一扫": "Screen scan",
    "+ 新增节点": "+ Add Node",
    "新增节点（支持 6 大标准协议）": "Add node (6 standard protocols)",
    "节点订阅": "Node Subscriptions",
    "搜索名称 / 协议 / 服务器...": "Search name / protocol / server…",
    "名称": "Name",
    "协议": "Protocol",
    "服务器": "Server",
    "端口": "Port",
    "延迟": "Latency",
    "状态": "Status",
    "来源 / 均衡池": "Source / Pool",
    "● 当前": "● Current",
    " · ★ 池": " · ★ Pool",
    "未测试": "Not tested",
    "不可达": "Unreachable",
    "超时/失败": "Timeout / failed",
    "编辑": "Edit",
    "删除": "Delete",
    "设为当前": "Set as current",
    "二维码分享": "QR Share",
    "复制分享链接": "Copy share link",
    "复制链接": "Copy link",
    "★ 加入/移出均衡池": "★ Add/Remove from Pool",
    "全选有效节点入池": "Add all valid nodes to pool",
    "按延迟排序": "Sort by latency",
    "选中最快": "Select fastest",
    "批量测速后自动按延迟升序排序": "Auto-sort by latency after batch test",
    "自动排序": "Auto-sort",
    # 分流页
    "分流、负载均衡、规则订阅与配置审计": "Routing, load balancing, rule subscriptions & config audit",
    "分流策略与出站调度": "Routing Policy & Outbound Scheduling",
    "国内直连分流 · 单节点 / 负载均衡 / 故障转移": "Direct for domestic traffic · Single / Load balance / Failover",
    "国内直连": "Bypass CN",
    "全局代理": "Global",
    "全部直连": "Direct",
    "负载均衡 & 故障转移节点池": "Load Balancing & Failover Pool",
    "应用调度策略": "Apply scheduling policy",
    "策略：": "Policy: ",
    " · 调度：": " · scheduling: ",
    "外部规则订阅 (Rule-Providers)": "External Rule Subscriptions (Rule-Providers)",
    "管理规则订阅": "Manage rule subscriptions",
    "更新全部规则": "Update all rules",
    "尚未添加外部规则订阅 · 支持 Surge / Shadowrocket / Clash 规则集": "No rule subscriptions yet · Surge / Shadowrocket / Clash rule sets supported",
    "自定义直连与代理域名": "Custom Direct & Proxy Domains",
    "强制直连域名（每行一个）...": "Force-direct domains (one per line)…",
    "强制代理域名（每行一个）...": "Force-proxy domains (one per line)…",
    "保存规则": "Save rules",
    "屏蔽广告（geosite:category-ads-all）": "Block ads (geosite:category-ads-all)",
    "运行时核心配置 JSON（实时可审计预览）": "Runtime core config JSON (live auditable preview)",
    "运行时 Xray-core 配置 JSON（实时可审计预览）": "Runtime Xray-core config JSON (live auditable preview)",
    "运行时 sing-box 配置 JSON（Hysteria2 / TUIC 实时可审计预览）": "Runtime sing-box config JSON (Hysteria2 / TUIC, live auditable preview)",
    "复制配置 JSON": "Copy config JSON",
    # 安全页
    "安全、隐私防泄漏与自动备份": "Security, anti-leak privacy & auto backup",
    "JOVQO VPN v4 专属：安全、隐私、防泄漏、局域网共享、加密与自动备份恢复中心。": "JOVQO VPN v4 exclusive: security, privacy, anti-leak, LAN sharing, encryption & backup recovery center.",
    "Kill Switch（防火墙断线锁死保护）": "Kill Switch (firewall drop protection)",
    "启用后仅放行核心进程、本机回环与局域网，阻止断线时明文出网泄漏；退出或崩溃时必定自动清除规则恢复网络（需管理员权限）。": "When on, only the core process, loopback and LAN are allowed, blocking plaintext leaks if the tunnel drops. Rules are always cleared on exit/crash (admin required).",
    "防火墙规则已激活": "Firewall rules active",
    "已预约 Kill Switch：连接节点后自动激活防火墙规则。": "Kill Switch armed: firewall rules activate once connected.",
    "未激活": "Inactive",
    "DNS 防泄漏加固与检测": "DNS Anti-Leak Hardening & Check",
    "启用核心内置加密 DoH 远端解析（非国内域名绝不走本地明文 DNS）": "Encrypted DoH for remote domains (no plaintext DNS)",
    "远端加密 DoH": "Remote encrypted DoH",
    "国内直连 DNS": "Domestic direct DNS",
    "IPv6 防泄漏": "IPv6 anti-leak",
    "抑制 IPv6 DNS 泄漏（强制 UseIPv4 解析）": "Suppress IPv6 DNS leaks (force UseIPv4)",
    "一键 DNS 防泄漏检测": "DNS leak check",
    "点击右侧「一键 DNS 防泄漏检测」可验证当前隧道的 DoH 加密解析与风险项。": "Click “One-click DNS leak check” to verify DoH encryption and leak risks of the current tunnel.",
    "正在验证代理加密 DoH 解析与本地 DNS 状态...": "Verifying proxied DoH resolution and local DNS state…",
    "安全无泄漏": "Safe, no leaks",
    "存在风险": "Risk detected",
    "需注意": "Caution",
    "保存 DNS 防泄漏设置": "Save DNS settings",
    "局域网共享（LAN Sharing）": "LAN Sharing",
    "局域网共享开启": "LAN sharing on",
    "未开启 · 仅本机 127.0.0.1 可访问": "Off · only 127.0.0.1 can access",
    "未开启 · 代理端口严格绑定 127.0.0.1（仅限本机访问）": "Off · proxy ports strictly bound to 127.0.0.1 (local only)",
    "开启（绑定 0.0.0.0）": "On (bind 0.0.0.0)",
    "关闭（仅 127.0.0.1）": "Off (127.0.0.1 only)",
    "仅本机回环": "Loopback only",
    "仅限本机回环": "Loopback only",
    "本机局域网IP": "Local LAN IP",
    "可选：局域网认证用户名（留空则免密）": "Optional: LAN auth username (blank = no auth)",
    "可选：局域网认证密码": "Optional: LAN auth password",
    "免密接入": "No-auth access",
    "已开启密码鉴权": "Password auth on",
    "保存局域网设置": "Save LAN settings",
    "配置加密存储（节点与订阅密文落盘）": "Encrypted Config Storage (nodes & subscriptions encrypted at rest)",
    "关闭加密（明文 JSON，便于直接文本审计）": "Encryption off (plaintext JSON, easy to audit)",
    "Windows DPAPI 加密（绑定本机当前用户账户，免输主密码）": "Windows DPAPI encryption (bound to this user account, no password)",
    "主密码 AES-256-GCM 加密（PBKDF2-HMAC-SHA256 60万次迭代）": "Master-password AES-256-GCM (PBKDF2-HMAC-SHA256, 600k iterations)",
    "应用加密策略": "Apply encryption",
    "加密策略已生效": "Encryption policy applied",
    "明文 JSON": "Plaintext JSON",
    "自动备份与一键恢复（含 SHA-256 完整性清单）": "Auto Backup & One-Click Restore (SHA-256 manifest)",
    "立即创建备份": "Create backup",
    "一键恢复选中备份": "Restore selected backup",
    "校验 SHA-256 完整性": "Verify SHA-256 integrity",
    "删除备份": "Delete backup",
    "备份文件名": "Backup file",
    "创建时间": "Created",
    "大小": "Size",
    "文件数": "Files",
    "备注": "Note",
    "用户手动备份": "Manual backup",
    "切换配置加密前自动备份": "Auto-backup before encryption change",
    "订阅更新/恢复前自动备份": "Auto-backup before updates",
    "更新节点订阅前自动备份": "Auto-backup before node subscription update",
    "前自动备份": " auto-backup",
    # 日志页
    "按关键字筛选日志...": "Filter logs by keyword…",
    "全部": "All",
    "警告 / 错误": "Warnings",
    "内核日志": "Core logs",
    "自动滚动": "Auto-scroll",
    "导出日志": "Export logs",
    "清空": "Clear",
    # 设置页
    "偏好设置与关于": "Settings & About",
    "外观与 Windows 系统集成": "Appearance & Windows Integration",
    "主题": "Theme",
    "配色：": "Theme: ",
    "开机自动启动（静默最小化到系统托盘）": "Start on boot (minimized to tray)",
    "关闭窗口行为": "Close-window behavior",
    "点击窗口关闭按钮最小化到系统托盘（托盘退出必关代理与 Kill Switch）": "Close button minimizes to tray (tray Exit always disables proxy & Kill Switch)",
    "创建桌面快捷方式": "Create desktop shortcut",
    "移除桌面快捷方式": "Remove desktop shortcut",
    "创建开始菜单快捷方式": "Create Start-menu shortcut",
    "移除开始菜单快捷方式": "Remove Start-menu shortcut",
    "桌面快捷方式：检测中": "Desktop shortcut: checking…",
    "开始菜单快捷方式：检测中": "Start-menu shortcut: checking…",
    "桌面快捷方式：": "Desktop shortcut: ",
    "开始菜单快捷方式：": "Start-menu shortcut: ",
    "已创建": "Created",
    "未创建": "Not created",
    "全局快捷键（一键开关系统代理，原生 RegisterHotKey）": "Global hotkey (toggle system proxy, native RegisterHotKey)",
    "禁用全局快捷键": "Disable global hotkey",
    " · 快捷键 ": " · hotkey ",
    "本地代理": "Local Proxy",
    "HTTP 代理端口": "HTTP proxy port",
    "SOCKS5 代理端口": "SOCKS5 proxy port",
    "Stats API 端口 (127.0.0.1)": "Stats API port (127.0.0.1)",
    "HTTP 代理入口": "HTTP proxy entry",
    "SOCKS5 代理入口": "SOCKS5 proxy entry",
    "核心路径与引擎": "Core Paths & Engines",
    "Xray 核心路径": "Xray core path",
    "sing-box 核心路径": "sing-box core path",
    "留空默认 ./bin/jovqo-vpn-core.exe": "Blank = ./bin/jovqo-vpn-core.exe",
    "留空默认 ./bin/sing-box.exe（Hysteria2 / TUIC 所需）": "Blank = ./bin/sing-box.exe (for Hysteria2 / TUIC)",
    "浏览...": "Browse…",
    "打开 bin 目录": "Open bin folder",
    "打开 ": "Open ",
    "选择 jovqo-vpn-core.exe": "Select jovqo-vpn-core.exe",
    "选择 sing-box.exe": "Select sing-box.exe",
    "核心日志级别": "Core log level",
    "TUN 底层引擎": "TUN engine",
    "TUN 虚拟网卡名": "TUN adapter name",
    "测速与流量守护": "Speed Test & Traffic Guard",
    "延迟测试方式": "Latency test method",
    "TCP 握手测速（默认）": "TCP handshake (default)",
    "代理 HTTP 204 测速": "Proxied HTTP 204",
    "流量限额": "Traffic quota limit",
    " GB（0=关闭）": " GB (0 = off)",
    "提前预警": "Early warning",
    " % 预警": " % warning",
    "达到限额时": "Quota action",
    "保存并应用全部设置": "Save && Apply All Settings",
    "全部偏好设置已保存到本地。": "All settings saved locally.",
    "保存成功": "Saved",
    "保存失败": "Save failed",
    "关于 ": "About ",
    "温馨提示：JOVQO VPN 是一款纯净的网络工具，不附带任何服务器资源。请根据您的需要自行配置代理服务，并请遵守当地法律法规。": "Notice: JOVQO VPN is a clean network tool and does not include any server resources. Please configure your own proxy service as needed, and comply with local laws and regulations.",
    "资源目录：": "Resource dir: ",
    "引擎：": "Engine: ",
    "   • 管理员：": "   • Admin: ",
    "管理员重启": "Restart as admin",
    "普通用户": "Standard user",
    "需要管理员权限": "Admin required",
    # 托盘菜单
    "退出并关闭系统代理与 Kill Switch": "Exit (disable system proxy && Kill Switch)",
    "右键托盘图标「退出」将自动关闭系统代理与 Kill Switch。": "Tray “Exit” automatically disables the system proxy and Kill Switch.",
    # 通用按钮/状态
    "保存": "Save",
    "取消": "Cancel",
    "关闭": "Close",
    "完成": "Done",
    "启用": "Enable",
    "提示": "Notice",
    "失败": "Failed",
    "操作失败": "Operation failed",
    "启动失败": "Start failed",
    "已关闭": "Off",
    "已开启": "On",
    "已完成": "Completed",
    "从未": "Never",
    "手动": "Manual",
    "直连": "Direct",
    "直连 (DIRECT)": "Direct (DIRECT)",
    "代理 (PROXY)": "Proxy (PROXY)",
    "拦截 (REJECT)": "Reject (REJECT)",
    "命中策略": "Match policy",
    "方式": "Method",
    "上次更新": "Last updated",
    "更新全部": "Update all",
    "更新选中": "Update selected",
    "更新中...": "Updating…",
    "规则更新中...": "Updating rules…",
    # 节点编辑弹窗
    "编辑多协议节点": "Edit Multi-Protocol Node",
    "支持粘贴 vless:// / vmess:// / trojan:// / ss:// / hy2:// / tuic:// 链接离线解析填充": "Paste a vless:// / vmess:// / trojan:// / ss:// / hy2:// / tuic:// link to auto-fill offline",
    "粘贴任意支持协议的分享链接...": "Paste a supported share link…",
    "解析填充": "Parse && Fill",
    "节点名称": "Node name",
    "例如：东京节点-01": "e.g. Tokyo-01",
    "协议类型": "Protocol type",
    "服务器地址": "Server address",
    "传输层": "Transport",
    "流控 (Flow)": "Flow",
    "安全层": "Security",
    "uTLS 指纹": "uTLS fingerprint",
    "证书选项": "Certificate options",
    "跳过 TLS 证书校验（仅自签证书测试使用，生产不推荐）": "Skip TLS certificate verification (self-signed testing only, not for production)",
    "加密方式 (SS)": "Cipher (SS)",
    "密码 (Password)": "Password",
    "Hy2 混淆 (obfs)": "Hy2 obfuscation (obfs)",
    "Hy2 混淆密码": "Hy2 obfs password",
    "salamander（Hysteria2 可选）": "salamander (Hysteria2 optional)",
    "TUIC 拥塞控制": "TUIC congestion control",
    "保存节点": "Save node",
    "参数校验未通过": "Validation failed",
    "链接解析失败": "Link parse failed",
    "（可留空）": " (optional)",
    # 二维码弹窗
    "分享节点二维码 · ": "Share node QR · ",
    "二维码由本地离线算法生成，节点密钥绝不上传": "QR generated locally offline; node keys never uploaded",
    "保存 PNG": "Save PNG",
    "保存节点二维码": "Save node QR code",
    "二维码图片": "QR image",
    "PNG 图片 (*.png)": "PNG image (*.png)",
    "选择节点二维码图片": "Select node QR image",
    "图片文件 (*.png *.jpg *.jpeg *.bmp *.webp)": "Image files (*.png *.jpg *.jpeg *.bmp *.webp)",
    "所有文件 (*)": "All files (*)",
    "可执行文件 (*.exe);;所有文件 (*)": "Executables (*.exe);;All files (*)",
    "日志文件 (*.log *.txt)": "Log files (*.log *.txt)",
    # 订阅管理
    "节点订阅管理": "Node Subscription Manager",
    "添加节点订阅": "Add node subscription",
    "+ 添加订阅": "+ Add Subscription",
    "编辑节点订阅": "Edit node subscription",
    "订阅名称": "Subscription name",
    "例如：自建 VLESS-REALITY 订阅": "e.g. My VLESS-REALITY subscription",
    "订阅地址": "Subscription URL",
    "拉取方式": "Fetch method",
    "经代理": "Via proxy",
    "本机直连": "Direct",
    "更新时经本机运行中的 Xray 代理拉取": "Fetch via running local Xray proxy",
    "更新时经本机运行中的 Xray HTTP 代理拉取": "Fetch via running local Xray HTTP proxy",
    "更新订阅": "Update subscription",
    "订阅自动更新": "Subscription auto-update",
    "开启订阅自动更新（后台定时拉取全部订阅）": "Enable subscription auto-update (fetch all subscriptions in background)",
    "自动更新间隔": "Auto-update interval",
    "每 6 小时": "Every 6 hours",
    "每 12 小时": "Every 12 hours",
    "每 24 小时": "Every 24 hours",
    "上次自动更新": "Last auto-update",
    "从未": "Never",
    "订阅自动更新：开始拉取全部订阅。": "Subscription auto-update: fetching all subscriptions.",
    "订阅自动更新完成：成功 ": "Subscription auto-update done: ",
    " 份，失败 ": " succeeded, ",
    " 份（失败将在下个周期重试）。": " failed (will retry next cycle).",
    "暂无订阅": "No subscriptions",
    "尚未添加节点订阅。": "No node subscriptions yet.",
    "安全说明：手动点击「更新」或开启「订阅自动更新」时拉取链接（偏好设置可关闭）；仅导入合规 VLESS+REALITY 节点。": "Note: links are fetched when you click “Update” or when subscription auto-update is on (can be disabled in Settings).",
    # 规则订阅管理
    "规则订阅管理 (Rule-Providers)": "Rule Subscription Manager (Rule-Providers)",
    "添加规则订阅 (Rule-Provider)": "Add rule subscription (Rule-Provider)",
    "+ 添加规则订阅": "+ Add Rule Subscription",
    "编辑规则订阅": "Edit rule subscription",
    "规则集名称": "Rule set name",
    "例如：国内补充直连 / 广告拦截 / 流媒体代理": "e.g. Extra direct / Ad blocking / Streaming proxy",
    "规则订阅地址": "Rule subscription URL",
    "规则订阅链接": "Rule subscription link",
    "启用此规则集并注入 Xray 路由": "Enable this rule set and inject into Xray routing",
    "启用状态": "Enabled",
    "规则数(域/IP)": "Rules (domain/IP)",
    "暂无规则订阅": "No rule subscriptions",
    "尚未添加规则订阅": "No rule subscriptions yet",
    "尚未添加规则订阅。": "No rule subscriptions yet.",
    "支持格式：Surge / Shadowrocket / Clash Classical、Clash YAML payload、纯域名与 IP-CIDR 列表。": "Formats: Surge / Shadowrocket / Clash Classical, Clash YAML payload, plain domain & IP-CIDR lists.",
    "规则订阅兼容 Surge / Shadowrocket / Clash 常见规则列表；仅在你手动点击「更新规则」时拉取并缓存到本地 config/rules_cache/。": "Compatible with Surge / Shadowrocket / Clash rule lists; fetched and cached locally only when you click “Update rules”.",
    # 动态片段
    "检测中": "checking",
    "Geo 小包": "Slim Geo",
    "Geo 缺失": "Geo missing",
    "Wintun 就绪": "Wintun ready",
    "无 Wintun": "No Wintun",
    "就绪": "ready",
    "缺失": "missing",
    "停用": "Disabled",
    "管理员：": "Admin: ",
    "未放置": "Not placed",
    "未放置(可选)": "Not placed (optional)",
    "核心": "core",
    "秒": "s",
    "次": "times",
    "测速": "speed test",
    "失败：": "failed: ",
    "出口 IP": "Exit IP",
    "经代理出口": "via proxy exit",
    "已加密": "Encrypted",
    "完整性校验通过": "Integrity check passed",
    "校验失败": "Verification failed",
    "恢复成功": "Restore succeeded",
    "恢复失败": "Restore failed",
    "备份成功": "Backup succeeded",
    "导入成功": "Import succeeded",
    "创建成功": "Created successfully",
    "复制失败": "Copy failed",
    "加密失败": "Encryption failed",
    "剪贴板": "Clipboard",
    "剪贴板为空": "Clipboard is empty",
    "未识别到有效节点": "No valid node recognized",
    "未检测到二维码": "No QR code detected",
    "图片中未识别到有效二维码。": "No valid QR code found in the image.",
    "当前屏幕画面中未识别到清晰的节点二维码，请将二维码放大后重试。": "No clear node QR code on screen — enlarge it and try again.",
    "12 秒内未识别到节点二维码，摄像头已自动关闭。": "No node QR code recognized within 12s; camera closed automatically.",
    "正在开启本机摄像头扫描节点二维码（最长 12 秒，纯离线本地识别）...": "Opening camera to scan node QR (max 12s, fully offline)…",
    "截取当前主屏幕画面，在本地内存/临时文件离线解码二维码，用完立即销毁截图。": "Capture the main screen and decode the QR offline; the screenshot is destroyed immediately after use.",
    "图片扫码失败": "Image scan failed",
    "屏幕扫码失败": "Screen scan failed",
    "截屏失败": "Screenshot failed",
    "摄像头扫码超时": "Camera scan timeout",
    "摄像头扫码提示": "Camera scan",
    "选择预设...": "Select preset…",
    "确认恢复": "Confirm restore",
    "删除节点": "Delete node",
    "端口冲突": "Port conflict",
    "请先选中一个节点。": "Please select a node first.",
    "请先选中一条订阅。": "Please select a subscription first.",
    "请先选中一条规则订阅。": "Please select a rule subscription first.",
    "请先选中一条备份记录。": "Please select a backup first.",
    "请先连接核心": "Please connect the core first",
    "核心尚未运行，请先点击「连接」。": "Core is not running — click “Connect” first.",
    "暂无可用测速结果，请先点击「批量测速」。": "No speed-test results yet — click “Batch speed test” first.",
    "占位符节点不能加入均衡池。": "Placeholder nodes cannot join the pool.",
    "订阅名称不能为空。": "Subscription name cannot be empty.",
    "规则集名称不能为空。": "Rule set name cannot be empty.",
    "订阅链接必须以 http:// 或 https:// 开头。": "Subscription link must start with http:// or https://.",
    "规则链接必须以 http:// 或 https:// 开头。": "Rule link must start with http:// or https://.",
    "订阅地址仍为占位符": "Subscription URL is still a placeholder",
    "规则地址仍为占位符": "Rule URL is still a placeholder",
    "订阅更新失败": "Subscription update failed",
    "规则更新失败": "Rule update failed",
    "节点配置无效": "Invalid node config",
    "Kill Switch 提示": "Kill Switch Notice",
    "Kill Switch（防火墙断线锁死保护）": "Kill Switch (Firewall Lockdown Protection)",
    "防火墙断线锁死保护": "Firewall Lockdown Protection",
    "全局快捷键提示": "Global hotkey",
    "JOVQO VPN 快捷键": "JOVQO VPN Hotkey",
    "JOVQO VPN 流量预警": "JOVQO VPN Traffic Warning",
    "JOVQO VPN 流量限额提醒": "JOVQO VPN Traffic Quota Alert",
    "JOVQO VPN 节点自动切换": "JOVQO VPN Auto Node Switch",
    "UDP + 域名嗅探": "UDP + domain sniffing",
    "UDP + 流量嗅探": "UDP + traffic sniffing",
    "Job Object 托管": "Job Object managed",
    " · 退出必关": " · always off on exit",
    " · 退出自动关闭防断网": " · auto-off on exit",
    # 2026-12-19 补齐：EN 模式残留中文审计后新增
    '版本 4.0.1\n© 2026 JOVQO\n• 无遥测：不收集使用数据，不上传崩溃报告。\n• 开源内核：Xray-core 与 sing-box，遵循各自开源许可证。\n• 隐私保护：断线保护（Kill Switch）、DNS 防泄漏、配置加密存储。': 'Version 4.0.1\n© 2026 JOVQO\n• No telemetry: no usage data collected, no crash reports uploaded.\n• Open-source cores: Xray-core and sing-box, under their respective licenses.\n• Privacy: Kill Switch, DNS leak protection, encrypted config storage.',
    '请先复制 vless:// / vmess:// / trojan:// / ss:// / hy2:// / tuic:// 节点链接或订阅内容。': 'Please copy a vless:// / vmess:// / trojan:// / ss:// / hy2:// / tuic:// node link or subscription content first.',
    '请输入至少 6 位主密码（采用 PBKDF2-HMAC-SHA256 + AES-256-GCM 加密，请牢记）：': 'Enter a master password of at least 6 characters (PBKDF2-HMAC-SHA256 + AES-256-GCM; please remember it):',
    '多协议引擎：VLESS / VMess / Trojan / SS / Hy2 / TUIC': 'Multi-protocol engine: VLESS / VMess / Trojan / SS / Hy2 / TUIC',
    'HTTP、SOCKS5 与 Stats API 三个端口不能重复。': 'HTTP, SOCKS5 and Stats API ports must all be different.',
    'Kill Switch 防火墙保护仍处于激活状态，防止明文泄漏。': 'Kill Switch firewall protection is still active to prevent plaintext leaks.',
    '启用 TUN 虚拟网卡需要管理员权限，是否立即以管理员身份重启？': 'TUN adapter requires administrator rights. Restart as administrator now?',
    '\n\n请参考 bin/README.md 放置官方开源核心。': '\n\nSee bin/README.md for placing the official open-source core.',
    ' 个有效节点（可在节点页点击「★ 加入/移出均衡池」）': ' valid node(s) (use "★ Add/Remove from Pool" on the Nodes page)',
    '仅 Windows 支持管理员 UAC 提权重启。': 'Administrator UAC restart is only supported on Windows.',
    '切换界面语言 / Switch language': 'Switch language / 切换界面语言',
    ' 已被其他程序占用，请在「偏好设置」更换端口。': ' is already in use by another program. Change the port in Settings.',
    ' 恢复全部配置吗？（恢复前会自动创建安全快照）': ' and restore all settings? (A safety snapshot is created first)',
    ') · 手机/平板/主机可配置 HTTP ': ') · phones/tablets/consoles can use HTTP ',
    '已保存 DNS 防泄漏与局域网认证设置。': 'DNS anti-leak and LAN authentication settings saved.',
    '已达到流量上限，请先清零统计或提高限额。': 'Traffic limit reached. Reset stats or raise the limit first.',
    '主密码至少需要 6 位字符，已取消变更。': 'Master password needs at least 6 characters. Change cancelled.',
    '请先点击「管理规则订阅」添加规则链接。': 'Click "Manage rule subscriptions" to add a rule link first.',
    '请先在「节点与订阅」中添加或导入节点。': 'Add or import a node in "Nodes & Subscriptions" first.',
    'TUN 模式未就绪，已回退普通代理：': 'TUN mode not ready; fell back to normal proxy: ',
    '已清零本地累计流量。': 'Local cumulative traffic reset; quota protection re-armed.',
    '请先点击「节点订阅」添加订阅链接。': 'Click "Node Subscriptions" to add a subscription link first.',
    '未解析到支持的协议链接（跳过 ': 'No supported protocol links parsed (skipped ',
    '已创建开始菜单快捷方式：\n': 'Start-menu shortcut created:\n',
    '本地配置加密策略已更新：': 'Local config encryption policy updated: ',
    ' 个有效节点加入调度池。': ' valid node(s) added to the pool.',
    '）。系统代理已自动关闭；': '). System proxy has been turned off automatically; ',
    '」移出均衡/故障转移池。': '" removed from the balancing/failover pool.',
    '」加入均衡/故障转移池。': '" added to the balancing/failover pool.',
    '高延迟自动换节点 (>': 'Auto-switch on high latency (>',
    '已创建完整配置备份：\n': 'Full config backup created:\n',
    '核心意外退出（退出码 ': 'Core exited unexpectedly (exit code ',
    '已创建桌面快捷方式：\n': 'Desktop shortcut created:\n',
    '出口 IP 检测接口': 'Exit IP check API',
    '节点与订阅文件已按 ': 'Nodes and subscriptions file saved as ',
    ' 份规则订阅（启用 ': ' rule subscription(s) (enabled ',
    ' 条 IP-CIDR': ' IP-CIDR rule(s)',
    ' 核心，但未找到：\n': ' core, but not found:\n',
    '请查看实时日志排查。': 'Check Live Logs to troubleshoot.',
    '出站调度已切换为：': 'Outbound scheduling switched to: ',
    '已应用节点池调度：': 'Node pool scheduling applied: ',
    '断线自动重连：第 ': 'Auto-reconnect: attempt ',
    '设置配置加密主密码': 'Set config encryption master password',
    '未检测到可用屏幕。': 'No usable screen detected.',
    '[DNS检测] ': '[DNS Check] ',
    '已创建配置备份：': 'Config backup created: ',
    ' 个节点（跳过 ': ' node(s) (skipped ',
    ' 个节点，跳过 ': ' node(s), skipped ',
    ' 份），已缓存 ': '), cached ',
    ' 秒后重试...': 's, retrying...',
    ' 条域名 + ': ' domain rule(s) + ',
    '[自动切换] ': '[Auto-switch] ',
    '」的分享链接。': '" share link.',
    '确定删除节点「': 'Delete node "',
    ' 仍在后台运行': ' is still running in the background',
    '// 注意：\n': '// Note:\n',
    '加密解析策略': 'Encrypted DNS policy',
    ' 次连续超标': ' consecutive over-limit checks',
    '节点自动切换': 'Node auto-switch',
    '局域网共享已': 'LAN sharing ',
    ' 模式保存。': ' mode.',
    ' [占位符]': ' [placeholder]',
    '[快捷键] ': '[Hotkey] ',
    '已复制节点「': 'Copied node "',
    ' 个文件）': ' file(s))',
    '成功导入 ': 'Imported ',
    '已将全部 ': 'All ',
    '已通过 ': 'Connected via ',
    ' 项）。': ' item(s)).',
    '」导入 ': '" imported ',
    '确定从 ': 'Restore from ',
    '未找到 ': 'Not found: ',
    ' 需要 ': ' requires ',
    '正在经': 'Checking exit IP via ',
    '」失败：': '" failed: ',
    '订阅「': 'Subscription "',
    ' 项。': ' item(s).',
    '客户端': 'Client',
    '本地 ': 'local ',
    '已将「': '"',
    '」吗？': '"?',
    '启动 ': 'Starting ',
    '共 ': 'Total ',
    '配色': 'Theme',
    '检测接口': 'check API',
    '多协议': 'Multi-protocol',
    '从': 'From ',
    '前自动备份': ' auto-backup (before import)',
    # 对话框残留补齐（2026-12-19 第二轮审计 qr/subscription/widgets）
    '无法写入 PNG 文件，请检查路径权限。': 'Could not write the PNG file. Please check the path permissions.',
    '节点分享链接已复制到剪贴板。': 'Node share link copied to clipboard.',
    '二维码图片已保存至：\n': 'QR image saved to:\n',
    '二维码生成失败：\n': 'QR generation failed:\n',
    '节点数': 'Nodes',
    '实时 ': 'Live ',
    '单节点模式': 'Single-node mode',
    '协议：': 'Protocol: ',
    # 第三轮残留补齐（2026-12-19：下拉选项/小字后缀/日志/弹窗/core 错误）
    '浅色高级（默认）': 'Light Premium (Default)',
    '石板灰 · 紫点缀': 'Slate · Violet Accent',
    '深色高级': 'Dark Premium',
    '核心原生 TUN（Xray v25+ / sing-box + wintun.dll）': 'Native core TUN (Xray v25+ / sing-box + wintun.dll)',
    'tun2socks 引擎（bin/tun2socks.exe + wintun.dll）': 'tun2socks engine (bin/tun2socks.exe + wintun.dll)',
    '最低延迟优先 (leastPing)': 'Lowest latency first (leastPing)',
    '轮询分发 (roundRobin)': 'Round-robin (roundRobin)',
    '随机分发 (random)': 'Random (random)',
    '负载均衡（多节点并发）': 'Load balancing (multi-node)',
    '故障转移（主备高可用）': 'Failover (primary/backup HA)',
    '智能分流（国内直连）': 'Smart routing (direct domestic)',
    '仅弹窗与托盘警告提醒': 'Popup & tray warning only',
    '自动断开连接并关闭系统代理': 'Auto breaker: disconnect & disable system proxy',
    'ip-api (出口 IP + 国家/城市/ISP)': 'ip-api (exit IP + country/city/ISP)',
    'ipify (仅返回出口 IP，HTTPS)': 'ipify (exit IP only, HTTPS)',
    'ipinfo (出口 IP + 地区 + ASN)': 'ipinfo (exit IP + region + ASN)',
    ' 秒': ' s',
    ' 次': ' times',
    '恢复默认设置': 'Restore default settings',
    '恢复默认设置？': 'Restore default settings?',
    '将把语言、主题、端口、分流、TUN、快捷键等全部设置恢复为出厂默认。\n节点与订阅不会被删除，加密存储方式保持不变。\n确定恢复吗？': 'All settings (language, theme, ports, routing, TUN, hotkey, etc.) will return to factory defaults.\nYour nodes and subscriptions will NOT be deleted, and the encryption mode stays unchanged.\nRestore now?',
    '已恢复默认设置（节点与订阅已保留）。': 'Default settings restored (nodes & subscriptions kept).',
    '默认设置已恢复': 'Defaults restored',
    '确定': 'OK',
    '是': 'Yes',
    '否': 'No',
    '打开': 'Open',
    ' 已在运行': ' is already running',
    ' 已在后台运行，请查看系统托盘。': ' is already running in the background. Check the system tray.',
    ' 配置解锁': ' config unlock',
    '本地节点与订阅已使用 AES-256-GCM 加密，请输入主密码解锁：': 'Local nodes & subscriptions are AES-256-GCM encrypted. Enter the master password to unlock:',
    '解锁失败': 'Unlock failed',
    '启动时静默最小化到系统托盘': 'Start silently minimized to the system tray',
    '已注册全局快捷键：': 'Global hotkey registered: ',
    '（一键开关系统代理）': ' (toggle system proxy)',
    '已就绪': 'ready',
    '备选节点提速幅度未达到防抖阈值': 'Backup node gain below the debounce threshold',
    '处于切换冷却期内，暂不切换': 'In switch cooldown, not switching yet',
    ' ms，自动切换至「': ' ms, auto-switching to "',
    '暂无更优健康备选节点': 'No better healthy backup node',
    '当前节点延迟正常': 'Current node latency OK',
    '当前节点偏慢（': 'Current node is slow (',
    '），防抖计数 ': '), debounce count ',
    ' 超过阈值 ': ' over threshold ',
    '当前节点 ': 'Current node ',
    '当前为非 Windows 系统，已跳过开机自启注册表写入。': 'Not Windows; skipped autostart registry write.',
    '已开启 Windows 开机自启（静默入托盘）：': 'Windows autostart enabled (minimized to tray): ',
    '已关闭 Windows 开机自启。': 'Windows autostart disabled.',
    '缺少 manifest.json 校验清单': 'Missing manifest.json checksum manifest',
    'SHA-256 校验通过（共 ': 'SHA-256 verified (',
    '恢复前自动安全快照': 'Auto safety snapshot before restore',
    '文件校验和不一致：': 'File checksum mismatch: ',
    '检测到非法路径：': 'Illegal path detected: ',
    ' 个配置文件。': ' config file(s).',
    '备份文件不存在': 'Backup file does not exist',
    '无法恢复备份：': 'Cannot restore backup: ',
    ' 个配置文件）': ' config file(s))',
    '备份校验异常：': 'Backup verification error: ',
    '备份缺失文件：': 'Backup is missing file: ',
    ' 成功恢复 ': ' successfully restored ',
    '备份文件损坏': 'Backup file is corrupted',
    '手动备份': 'Manual backup',
    '已从 ': 'From ',
    'Windows DPAPI 仅支持 Windows 平台，请改用主密码 (AES-256-GCM) 模式。': 'Windows DPAPI is Windows-only. Use master-password (AES-256-GCM) mode instead.',
    'Windows DPAPI 解密失败（可能来自其他 Windows 账户或密文已损坏）': 'Windows DPAPI decryption failed (other Windows account or corrupted ciphertext)',
    'Windows DPAPI CryptProtectData 调用失败': 'Windows DPAPI CryptProtectData call failed',
    '主密码错误或加密配置已被篡改（AES-256-GCM 校验失败）': 'Wrong master password or tampered encrypted config (AES-256-GCM verification failed)',
    '当前系统不支持解密 Windows DPAPI 密文。': 'This system cannot decrypt Windows DPAPI ciphertext.',
    '配置已使用主密码加密，请先输入主密码解锁': 'Config is master-password encrypted; enter the master password to unlock',
    '配置文件 JSON 格式损坏': 'Config file JSON is corrupted',
    '主密码长度至少需要 6 位': 'Master password must be at least 6 characters',
    '未知的加密信封算法：': 'Unknown encryption envelope algorithm: ',
    '不支持的加密模式：': 'Unsupported encryption mode: ',
    '系统代理模式下部分命令行/非代理软件可能直连系统 DNS；如需全系统防泄漏建议开启 TUN 模式。': 'In system-proxy mode some CLI/non-proxy apps may use system DNS directly; enable TUN for system-wide leak protection.',
    '若本地宽带分配了公网 IPv6，建议勾选「抑制 IPv6 DNS 泄漏」以强制 UseIPv4。': 'If your ISP assigns public IPv6, enable "Suppress IPv6 DNS leaks" to force UseIPv4.',
    ' ms），但核心未启用 DNS 防泄漏策略，存在本地明文 DNS 泄漏风险。': ' ms), but the core DNS anti-leak policy is off; local plaintext DNS may leak.',
    '核心尚未连接，无法验证代理隧道 DoH 解析；请先连接节点后再运行检测。': 'Core not connected yet; cannot verify tunnel DoH. Connect a node first, then run the check.',
    '当前未开启核心内置「DNS 防泄漏 (DoH)」加固，建议立即开启。': 'Built-in DNS anti-leak (DoH) hardening is off; enabling it is strongly recommended.',
    'DNS 防泄漏正常：代理加密 DoH 解析成功（': 'DNS anti-leak OK: encrypted DoH via proxy succeeded (',
    '），请检查节点连通性或更换远端 DoH 地址。': '). Check node connectivity or change the remote DoH URL.',
    '经代理访问加密 DoH 失败（': 'Encrypted DoH via proxy failed (',
    '代理 DoH 链路可用（': 'Proxy DoH link OK (',
    '代理 DoH 验证失败：': 'Proxy DoH verification failed: ',
    '请先连接节点后重新检测。': 'Connect a node first, then re-check.',
    ' ms），返回 ': ' ms), returned ',
    '出口 IP 响应格式无效': 'Exit IP response format invalid',
    '响应中未包含 IP 字段': 'Response contains no IP field',
    '出口 IP 接口地址无效': 'Exit IP API URL invalid',
    '无法解析出口 IP 响应': 'Cannot parse exit IP response',
    '接口返回为空': 'API returned empty response',
    '全局快捷键至少需包含一个修饰键（Ctrl/Alt/Shift）与一个主键，例如 Ctrl+Alt+P': 'Global hotkey needs a modifier (Ctrl/Alt/Shift) plus a main key, e.g. Ctrl+Alt+P',
    '全局快捷键必须包含修饰键（Ctrl / Alt / Shift）': 'Global hotkey must include a modifier (Ctrl / Alt / Shift)',
    ' 注册失败（可能已被其他程序占用，请更换组合键）': ' registration failed (may be taken by another app; choose another combo)',
    '非 Windows 平台已记录快捷键配置：': 'Non-Windows: hotkey config recorded: ',
    '全局快捷键缺少主键（例如 P 或 F9）': 'Global hotkey is missing a main key (e.g. P or F9)',
    '（支持 A-Z、0-9、F1-F12）': ' (A-Z, 0-9, F1-F12 supported)',
    '快捷键包含多个主键：': 'Hotkey contains multiple main keys: ',
    '已禁用全局快捷键': 'Global hotkey disabled',
    '不支持的功能键：': 'Unsupported function key: ',
    '快捷键不能为空': 'Hotkey cannot be empty',
    '不支持的主键：': 'Unsupported main key: ',
    '全局快捷键 ': 'Global hotkey ',
    'Kill Switch 需要 Windows 管理员权限来配置防火墙规则，请以管理员身份重启 JOVQO VPN。': 'Kill Switch needs Windows admin rights for firewall rules. Restart JOVQO VPN as administrator.',
    '检测到上次异常退出残留的 Kill Switch 防火墙规则，已自动清除恢复网络。': 'Leftover Kill Switch firewall rules from an abnormal exit were cleared; network restored.',
    '非 Windows 平台模拟启用 Kill Switch（仅记录状态）': 'Non-Windows: Kill Switch simulated (state only)',
    '已解除 Kill Switch 防火墙规则。': 'Kill Switch firewall rules removed.',
    'Kill Switch 已激活：仅放行核心（': 'Kill Switch active: only the core (',
    '添加 Kill Switch 防火墙规则失败': 'Failed to add Kill Switch firewall rules',
    'Kill Switch 未处于激活状态。': 'Kill Switch is not active.',
    'Kill Switch 激活失败：': 'Kill Switch activation failed: ',
    '）、本机回环与局域网出站。': '), loopback and LAN outbound allowed.',
    '节点仍为占位符，请先填写真实服务器信息': 'Node is still a placeholder; fill in real server info first',
    '测速 URL 格式无效': 'Speed-test URL format invalid',
    '连接超时': 'Connection timed out',
    'VLESS encryption 仅支持 none 或 mlkem768x25519plus.*（VLESS Encryption）': 'VLESS encryption only supports none or mlkem768x25519plus.* (VLESS Encryption)',
    'xtls-rprx-vision 仅支持 tcp/raw 传输层，ws/grpc 请清空 flow': 'xtls-rprx-vision only supports tcp/raw transport; clear flow for ws/grpc',
    'VLESS+REALITY 传输层需为 tcp/raw/grpc/h2': 'VLESS+REALITY transport must be tcp/raw/grpc/h2',
    'REALITY SNI (serverName) 不能为空': 'REALITY SNI (serverName) cannot be empty',
    'REALITY PublicKey (pbk) 不能为空': 'REALITY PublicKey (pbk) cannot be empty',
    'shortId 需为最多 16 位十六进制字符（或留空）': 'shortId must be at most 16 hex characters (or empty)',
    'Shadowsocks 加密方式不能为空': 'Shadowsocks method cannot be empty',
    '端口必须在 1 ~ 65535 之间': 'Port must be between 1 and 65535',
    'Shadowsocks 密码不能为空': 'Shadowsocks password cannot be empty',
    'Hysteria2 认证密码不能为空': 'Hysteria2 auth password cannot be empty',
    ' 协议需要标准 36 位 UUID': ' protocol requires a standard 36-char UUID',
    '示例节点（请替换为真实配置）': 'Sample node (replace with real config)',
    'TUIC v5 密码不能为空': 'TUIC v5 password cannot be empty',
    'Trojan 密码不能为空': 'Trojan password cannot be empty',
    '示例直连规则集（请替换）': 'Sample direct rule set (replace me)',
    '不支持的 flow 值：': 'Unsupported flow value: ',
    '示例节点订阅（请替换）': 'Sample node subscription (replace me)',
    '服务器地址不能为空': 'Server address cannot be empty',
    '节点名称不能为空': 'Node name cannot be empty',
    '未命名规则集': 'Unnamed rule set',
    '未命名节点': 'Unnamed node',
    '未命名订阅': 'Unnamed subscription',
    '未安装本地扫码依赖，请运行 `pip install opencv-python-headless`（纯离线扫码，无需联网）。': 'Local QR dependency missing. Run `pip install opencv-python-headless` (fully offline).',
    '摄像头扫一扫需要安装 `opencv-python-headless`（或 `opencv-python`）。': 'Camera scan needs `opencv-python-headless` (or `opencv-python`).',
    '无法打开本地摄像头（请检查摄像头权限或改用「扫描屏幕二维码」/「从图片扫码」）。': 'Cannot open the camera (check permission, or scan screen/image QR instead).',
    '无法读取图片内容，请确认图片格式正确（PNG/JPG/BMP）': 'Cannot read the image; check the format (PNG/JPG/BMP)',
    '图片文件不存在：': 'Image file does not exist: ',
    '缺少离线二维码库 segno，请运行 `pip install -r requirements.txt` 安装。': 'Offline QR library segno missing. Run `pip install -r requirements.txt`.',
    '二维码内容不能为空': 'QR content cannot be empty',
    '规则订阅链接必须为合法的 http:// 或 https:// 地址': 'Rule subscription URL must be a valid http:// or https:// address',
    '规则文件超过 4 MB 安全上限，已中止': 'Rule file exceeds the 4 MB safety limit; aborted',
    '规则订阅拉取失败：HTTP ': 'Rule subscription fetch failed: HTTP ',
    ' 但缺少 Location': ' but Location header is missing',
    '规则订阅重定向次数过多': 'Too many rule subscription redirects',
    '规则订阅拉取失败：': 'Rule subscription fetch failed: ',
    '规则源返回 ': 'Rule source returned ',
    '订阅链接必须为合法的 http:// 或 https:// 地址': 'Subscription URL must be a valid http:// or https:// address',
    '订阅内容超过 2 MB 安全上限，已中止解析': 'Subscription exceeds the 2 MB safety limit; parsing aborted',
    '订阅请求失败：HTTP ': 'Subscription request failed: HTTP ',
    '订阅重定向次数过多': 'Too many subscription redirects',
    '订阅服务器返回 ': 'Subscription server returned ',
    '订阅请求失败：': 'Subscription request failed: ',
    'JOVQO VPN': 'JOVQO VPN',
    '快捷方式创建仅支持 Windows 平台': 'Shortcut creation is Windows-only',
    'PowerShell 创建快捷方式失败': 'PowerShell shortcut creation failed',
    'sing-box 不支持的协议：': 'Protocol not supported by sing-box: ',
    '非 Windows 平台模拟开启系统代理：': 'Non-Windows: simulated system proxy on: ',
    '已关闭系统代理（非 Windows 模拟）': 'System proxy off (non-Windows simulation)',
    '检测到上次异常退出残留的系统代理（': 'Leftover system proxy from an abnormal exit detected (',
    '系统代理已处于关闭状态': 'System proxy is already off',
    '），已自动关闭恢复。': '); automatically turned off and restored.',
    '已自动断开连接并关闭系统代理。': 'Automatically disconnected and system proxy disabled.',
    '流量已达到限额（': 'Traffic reached the breaker limit (',
    '流量预警：已使用 ': 'Traffic warning: used ',
    '），接近设定限额。': '), approaching the set quota.',
    '请注意控制用量。': 'Please watch your usage.',
    'TUN 虚拟网卡需要 Windows 管理员权限，请点击「以管理员身份重启」后再开启。': 'TUN adapter needs Windows admin rights. Click "Restart as administrator" first.',
    '；请放置 tun2socks.exe 或切换为 Xray 原生 TUN。': '; place tun2socks.exe or switch to native Xray TUN.',
    '，请参考 bin/README.md 放置官方 Wintun 驱动库。': '. See bin/README.md to place the official Wintun driver library.',
    '正在启动 tun2socks TUN 引擎（接口：': 'Starting tun2socks TUN engine (interface: ',
    '当前选择了 tun2socks 引擎，但未找到 ': 'tun2socks engine selected, but not found: ',
    '未找到 tun2socks 可执行文件：': 'tun2socks executable not found: ',
    'tun2socks 虚拟网卡进程已停止。': 'tun2socks TUN process stopped.',
    '未检测到 ': 'Not detected: ',
    '以管理员身份重启': 'Restart as administrator',
    '不支持的链接协议（支持 vless/vmess/trojan/ss/hy2/tuic）': 'Unsupported link protocol (vless/vmess/trojan/ss/hy2/tuic supported)',
    'Shadowsocks 链接缺少 method:password': 'Shadowsocks link is missing method:password',
    'Shadowsocks 链接缺少服务器地址或端口': 'Shadowsocks link is missing server address or port',
    'TUIC 链接缺少 UUID、密码或服务器地址': 'TUIC link is missing UUID, password or server address',
    'Hysteria2 链接缺少密码或服务器地址': 'Hysteria2 link is missing password or server address',
    'Shadowsocks 链接缺少 @ 分隔符': 'Shadowsocks link is missing the @ separator',
    'VLESS 链接缺少 UUID、主机或端口': 'VLESS link is missing UUID, host or port',
    'Trojan 链接缺少密码、主机或端口': 'Trojan link is missing password, host or port',
    'VMess JSON 解析失败': 'VMess JSON parse failed',
    'VMess 配置格式无效': 'VMess config format invalid',
    'Base64 解码失败': 'Base64 decode failed',
    '无法序列化协议：': 'Cannot serialize protocol: ',
    '链接不能为空': 'Link cannot be empty',
    '仅支持 vless:// 开头的标准链接': 'Only standard vless:// links are supported',
    '未检测到 bin/geosite.dat，国内域名分流已降级为 .cn 规则。': 'bin/geosite.dat not detected; domestic domain routing degraded to .cn rules.',
    '未检测到 bin/geoip.dat，暂无法按国内 IP 段分流。': 'bin/geoip.dat not detected; cannot route by domestic IP ranges yet.',
    '未找到 geosite.dat，已跳过广告拦截规则。': 'geosite.dat not found; ad-block rules skipped.',
    'Xray-core 不直接支持 ': 'Xray-core does not directly support ',
    '，请使用 sing-box 引擎': '; use the sing-box engine',
    '\n请参考 bin/README.md 从官方 GitHub Releases 下载并放入 bin 目录。': '\nSee bin/README.md; download from official GitHub Releases into the bin folder.',
    ' 核心文件：': ' core file: ',
    '正在启动 ': 'Starting ',
}

# 按中文长度降序，长词优先，避免「连接」抢先替换「断开连接」
_ZH_KEYS = sorted(ZH_EN.keys(), key=len, reverse=True)
# 单趟正则替换：替换结果不再被扫描，杜绝一次调用内套娃
import re as _re

_ZH_RE = _re.compile("|".join(_re.escape(k) for k in _ZH_KEYS))


def translate(text: str, lang: str) -> str:
    """把原始中文界面文本翻译到目标语言。zh 直接返回原文（不做反向替换）。"""
    if not text or lang != "en":
        return text
    if text in ZH_EN:
        return ZH_EN[text]
    return _ZH_RE.sub(lambda m: ZH_EN[m.group(0)], text)


def _state(obj) -> dict:
    """取/建挂在控件上的 i18n 状态：{属性名: (原始中文, 上次设置值)}。"""
    st = getattr(obj, "_jovqo_i18n_state", None)
    if st is None:
        st = {}
        try:
            obj._jovqo_i18n_state = st
        except Exception:
            pass
    return st


def _convert(obj, prop: str, current: str, lang: str, escape_amp: bool = False) -> str:
    """从保存的原文翻译；current 与上次设置值不同说明程序动态改了文本，
    把新文本登记为新原文。永远不对译文再替换，保证幂等不增长。"""
    st = _state(obj)
    prev = st.get(prop)
    if prev is None or prev[1] != current:
        original = current
    else:
        original = prev[0]
    new = translate(original, lang)
    if escape_amp and lang == "en":
        new = _re.sub(r"(?<!&)&(?!&)", "&&", new)
    st[prop] = (original, new)
    return new


def _apply(widget: QWidget, lang: str) -> None:
    title = widget.windowTitle()
    if title:
        new = _convert(widget, "windowTitle", title, lang)
        if new != title:
            widget.setWindowTitle(new)
    tip = widget.toolTip()
    if tip:
        new = _convert(widget, "toolTip", tip, lang)
        if new != tip:
            widget.setToolTip(new)

    if isinstance(widget, (QLabel, QPushButton, QCheckBox, QRadioButton)):
        text = widget.text()
        new = _convert(widget, "text", text, lang,
                       escape_amp=isinstance(widget, (QPushButton, QCheckBox, QRadioButton)))
        if new != text:
            widget.setText(new)
    elif isinstance(widget, QGroupBox):
        text = widget.title()
        new = _convert(widget, "title", text, lang)
        if new != text:
            widget.setTitle(new)
    elif isinstance(widget, QComboBox):
        for i in range(widget.count()):
            text = widget.itemText(i)
            new = _convert(widget, f"combo:{i}", text, lang)
            if new != text:
                widget.setItemText(i, new)
    elif isinstance(widget, QAbstractSpinBox):
        # 数字框小字后缀/前缀（如「60 秒」「2 次连续超标」）也要翻译
        suffix = widget.suffix()
        if suffix:
            new = _convert(widget, "suffix", suffix, lang)
            if new != suffix:
                widget.setSuffix(new)
        prefix = widget.prefix()
        if prefix:
            new = _convert(widget, "prefix", prefix, lang)
            if new != prefix:
                widget.setPrefix(new)
    elif isinstance(widget, QProgressBar):
        fmt = widget.format()
        if fmt:
            new = _convert(widget, "format", fmt, lang)
            if new != fmt:
                widget.setFormat(new)
    elif isinstance(widget, QListWidget):
        for i in range(widget.count()):
            item = widget.item(i)
            if item is not None:
                new = _convert(widget, f"list:{i}", item.text(), lang)
                if new != item.text():
                    item.setText(new)
                tip = item.toolTip()
                if tip:
                    new_tip = _convert(widget, f"list-tip:{i}", tip, lang)
                    if new_tip != tip:
                        item.setToolTip(new_tip)
    elif isinstance(widget, QTreeWidget):
        def _walk_tree(item, path: str) -> None:
            for col in range(widget.columnCount()):
                new = _convert(widget, f"tree:{path}:{col}", item.text(col), lang)
                if new != item.text(col):
                    item.setText(col, new)
            for i in range(item.childCount()):
                _walk_tree(item.child(i), f"{path}.{i}")

        for i in range(widget.topLevelItemCount()):
            _walk_tree(widget.topLevelItem(i), str(i))
    elif isinstance(widget, QTableWidget):
        for col in range(widget.columnCount()):
            item = widget.horizontalHeaderItem(col)
            if item is not None:
                new = _convert(widget, f"header:{col}", item.text(), lang)
                if new != item.text():
                    item.setText(new)
                tip = item.toolTip()
                if tip:
                    new_tip = _convert(widget, f"header-tip:{col}", tip, lang)
                    if new_tip != tip:
                        item.setToolTip(new_tip)
        for row in range(widget.rowCount()):
            for col in range(widget.columnCount()):
                item = widget.item(row, col)
                if item is not None:
                    new = _convert(widget, f"cell:{row}:{col}", item.text(), lang)
                    if new != item.text():
                        item.setText(new)
                    tip = item.toolTip()
                    if tip:
                        new_tip = _convert(widget, f"cell-tip:{row}:{col}", tip, lang)
                        if new_tip != tip:
                            item.setToolTip(new_tip)
    elif isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit)):
        ph = widget.placeholderText()
        if ph:
            new = _convert(widget, "placeholder", ph, lang)
            if new != ph:
                widget.setPlaceholderText(new)
    elif isinstance(widget, QTabWidget):
        for i in range(widget.count()):
            text = widget.tabText(i)
            new = _convert(widget, f"tab:{i}", text, lang)
            if new != text:
                widget.setTabText(i, new)
    elif isinstance(widget, QMenu):
        text = widget.title()
        new = _convert(widget, "title", text, lang)
        if new != text:
            widget.setTitle(new)

    for action in widget.actions():
        _apply_action(action, lang)


def _apply_action(action: QAction, lang: str) -> None:
    text = action.text()
    if text:
        new = _convert(action, "text", text, lang, escape_amp=True)
        if new != text:
            action.setText(new)
    tip = action.toolTip()
    if tip and tip != text:
        new_tip = _convert(action, "toolTip", tip, lang)
        if new_tip != tip:
            action.setToolTip(new_tip)
    menu = action.menu()
    if menu is not None:
        _apply(menu, lang)
        for child in menu.findChildren(QWidget):
            _apply(child, lang)


def retranslate(root: QWidget, lang: str) -> None:
    """遍历 root 及其全部子控件，把界面文本切换到目标语言（幂等）。"""
    _apply(root, lang)
    for child in root.findChildren(QWidget):
        _apply(child, lang)
