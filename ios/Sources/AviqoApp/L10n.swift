// L10n.swift
// Aviqo v4.1 for iOS — Author: K总
// 中英双语界面文案（默认中文，设置中持久化切换）。

import AviqoCore
import Foundation

struct L10n {
    let lang: AppLanguage
    init(_ lang: AppLanguage) { self.lang = lang }
    private func t(_ zh: String, _ en: String) -> String { lang == .zh ? zh : en }

    var tabDashboard: String { t("控制中心", "Dashboard") }
    var tabNodes: String { t("节点扫码", "Nodes") }
    var tabSecurity: String { t("安全防漏", "Security") }
    var tabLogs: String { t("崩溃日志", "Logs") }
    var tabAbout: String { t("关于", "About") }

    var authorLine: String { t("作者: K总 · iOS 液态玻璃 · 零遥测", "Author: K · iOS Liquid Glass · Zero telemetry") }
    var tapDisconnect: String { t("点击断开", "Tap to disconnect") }
    var oneTapConnect: String { t("一键连接", "Connect") }
    var routingBalancer: String { t("分流与负载均衡", "Routing & Balancer") }
    var routingMode: String { t("路由模式", "Routing mode") }
    var balancerStrategy: String { t("调度策略", "Balancer") }
    var exitIPTitle: String { t("一键测出口 IP（仅手动触发）", "Exit IP check (manual only)") }
    var detect: String { t("检测", "Check") }
    var exitIPIdle: String { t("未触发检测。Aviqo 绝不在后台主动联网上报。", "Not checked yet. Aviqo never reports in the background.") }
    var themeTitle: String { t("液态玻璃主题配色", "Liquid Glass theme") }
    var theme: String { t("主题", "Theme") }
    var connectedFor: String { t("已连接时长", "Connected for") }
    var trafficTitle: String { t("本次流量", "Session traffic") }
    var trafficUnavailable: String {
        t("内核未集成，暂无流量数据（不显示假数据）",
          "Core not integrated yet — no traffic data (no fake numbers)")
    }
    var upload: String { t("上行", "Up") }
    var download: String { t("下行", "Down") }

    var scan: String { t("扫一扫", "Scan QR") }
    var photoQR: String { t("相册码", "Photo QR") }
    var clipboardImport: String { t("剪贴板导入", "Clipboard") }
    var batchSpeedTest: String { t("批量测速排序", "Speed test") }
    var placeholderBadge: String { t("占位示例", "Placeholder") }
    func nodesTitle(_ count: Int) -> String { t("多协议节点 (\(count))", "Nodes (\(count))") }
    var subscriptionTitle: String { t("订阅导入 / 更新", "Subscription") }
    var subscriptionPlaceholder: String { t("粘贴订阅链接 https://…", "Paste subscription URL https://…") }
    var subscriptionUpdate: String { t("拉取订阅", "Fetch") }
    var subscriptionNote: String {
        t("仅点击时拉取；订阅链接含凭据，与节点一起加密保存在本机。",
          "Fetched only on tap. The URL contains credentials and is stored encrypted on-device.")
    }

    var securityTitle: String { t("安全与加密", "Security") }
    var dnsCheckTitle: String { t("DNS 防泄漏检测", "DNS leak check") }
    var checkNow: String { t("立即检测", "Check now") }
    var logsTitle: String { t("本地崩溃日志", "Local crash logs") }

    var aboutTitle: String { t("关于 Aviqo", "About Aviqo") }
    var versionLine: String { t("版本 v\(AviqoBrand.version)", "Version v\(AviqoBrand.version)") }
    var zeroTelemetry: String {
        t("零联网上报 · 零第三方 SDK · 崩溃日志仅存本机",
          "Zero telemetry · No third-party SDKs · Crash logs stay on-device")
    }
    var coreStatusTitle: String { t("内核与真连接状态", "Core & connection status") }
    var coreStatusBody: String {
        t("iOS 真隧道需要 Apple Developer 账号的 NetworkExtension 签名，并集成 Aviqo Core 内核库。两者就绪前，点击连接会明确报错，不会假装连上。",
          "A real iOS tunnel requires NetworkExtension signing with an Apple Developer account plus the Aviqo Core library. Until both are ready, Connect fails with a clear error — never a fake connection.")
    }
    var languageTitle: String { t("界面语言", "Language") }
}
