// I18n.kt
// Aviqo v4.1 for Android · 作者：K总 · 中英双语（默认中文）
package com.k.aviqo.core

enum class AppLanguage(val code: String) { ZH("zh"), EN("en") }

object I18n {
    private val zh = mapOf(
        "control" to "控制中心", "nodes" to "节点", "security" to "安全防漏",
        "about" to "关于", "logs" to "崩溃日志",
        "connected" to "● 已安全连接", "disconnected" to "○ 未连接",
        "connect" to "立即连接", "disconnect" to "断开连接",
        "theme" to "液态玻璃配色", "switch" to "切换",
        "duration" to "连接时长", "traffic" to "本次流量（本应用）",
        "exit_ip" to "出口 IP 检测", "check" to "检测",
        "placeholder_warn" to "当前为占位符节点，请先扫码或从剪贴板导入真实节点",
        "node_title" to "多协议节点（含 ML-KEM-768 VLESS）",
        "clipboard_import" to "剪贴板导入", "scan_image" to "扫码（图片）",
        "scan_camera" to "扫码（相机）", "subscription" to "订阅导入",
        "sub_hint" to "粘贴订阅链接 https://…", "update_sub" to "更新订阅",
        "use" to "选用", "current" to "● 当前", "delete" to "删除",
        "latency" to "测延迟", "share_qr" to "二维码分享", "close" to "关闭",
        "copy_link" to "复制链接",
        "security_title" to "安全、Kill Switch 与 DNS 防泄漏",
        "doh" to "启用加密 DoH DNS 防泄漏",
        "keystore" to "Android Keystore 加密存储节点",
        "autostart" to "开机自启（需已授权 VPN）",
        "kill_switch" to "打开系统 VPN 设置启用内核级 Kill Switch（阻止未使用 VPN 的连接）",
        "dns_check" to "一键 DNS 防泄漏检测",
        "logs_title" to "本地崩溃日志（绝不上传）",
        "clear_logs" to "清空全部日志", "no_logs" to "暂无本地崩溃记录（路径：filesDir/logs/crashes/）",
        "about_title" to "关于 Aviqo",
        "zero_telemetry" to "零联网上报 · 纯本地运行",
        "core_note" to "Aviqo Core 基于 Xray（MPL-2.0 开源协议）",
        "version" to "版本",
        "checking" to "检测中…", "testing" to "测速中…",
        "imported" to "导入 %d 个节点", "import_fail" to "未识别到支持的节点链接",
        "qr_fail" to "图片中未识别到二维码",
        "sub_fail" to "订阅获取失败", "deleted" to "已删除节点",
        "started" to "已启动 TUN 隧道", "stopped" to "已断开 TUN 隧道",
        "core_missing" to "内核缺失，无法真连接（见 README）",
        "singbox_note" to "Hysteria2/TUIC 需 sing-box 内核，本版未内置，已拒绝假连接"
    )
    private val en = mapOf(
        "control" to "Control", "nodes" to "Nodes", "security" to "Security",
        "about" to "About", "logs" to "Crash Logs",
        "connected" to "● Connected", "disconnected" to "○ Disconnected",
        "connect" to "Connect", "disconnect" to "Disconnect",
        "theme" to "Liquid Glass theme", "switch" to "Switch",
        "duration" to "Uptime", "traffic" to "Session traffic (this app)",
        "exit_ip" to "Exit IP check", "check" to "Check",
        "placeholder_warn" to "Placeholder node — import a real node first",
        "node_title" to "Nodes (incl. ML-KEM-768 VLESS)",
        "clipboard_import" to "Clipboard", "scan_image" to "Scan (image)",
        "scan_camera" to "Scan (camera)", "subscription" to "Subscription",
        "sub_hint" to "Paste subscription URL https://…", "update_sub" to "Update",
        "use" to "Use", "current" to "● Current", "delete" to "Delete",
        "latency" to "Latency", "share_qr" to "Share QR", "close" to "Close",
        "copy_link" to "Copy link",
        "security_title" to "Security, Kill Switch & DNS",
        "doh" to "Encrypted DoH DNS anti-leak",
        "keystore" to "Encrypt nodes with Android Keystore",
        "autostart" to "Start on boot (VPN consent required)",
        "kill_switch" to "Open system VPN settings for Kill Switch (block non-VPN traffic)",
        "dns_check" to "DNS leak check",
        "logs_title" to "Local crash logs (never uploaded)",
        "clear_logs" to "Clear logs", "no_logs" to "No crash logs yet (filesDir/logs/crashes/)",
        "about_title" to "About Aviqo",
        "zero_telemetry" to "Zero telemetry · fully local",
        "core_note" to "Aviqo Core is based on Xray (MPL-2.0)",
        "version" to "Version",
        "checking" to "Checking…", "testing" to "Testing…",
        "imported" to "Imported %d nodes", "import_fail" to "No supported node link found",
        "qr_fail" to "No QR code found in image",
        "sub_fail" to "Subscription fetch failed", "deleted" to "Node deleted",
        "started" to "TUN tunnel started", "stopped" to "TUN tunnel stopped",
        "core_missing" to "Core binary missing — cannot connect (see README)",
        "singbox_note" to "Hysteria2/TUIC need sing-box core (not bundled); refusing fake connection"
    )

    fun t(lang: AppLanguage, key: String): String =
        (if (lang == AppLanguage.EN) en else zh)[key] ?: zh[key] ?: key

    const val ABOUT_ZH = "K总 · Aviqo 作者。致敬马斯克——代码开放，连接自由。我们的征途是星辰大海。"
    const val ABOUT_EN = "K · Author of Aviqo. In tribute to Elon Musk — open code, free connection. Our journey is to the stars and the sea."
}
