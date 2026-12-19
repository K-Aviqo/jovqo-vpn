// ContentView.swift
// Aviqo v4.1 for macOS · 作者：K总 · 苹果液态玻璃主界面

import AppKit
import AviqoCore
import SwiftUI
import UniformTypeIdentifiers

enum MacTab: String, CaseIterable, Identifiable {
    case dashboard = "控制中心"
    case nodes = "节点与扫码"
    case security = "安全与防泄漏"
    case crashes = "本地崩溃日志"
    case about = "关于"

    var id: String { rawValue }
    var titleEN: String {
        switch self {
        case .dashboard: return "Dashboard"
        case .nodes: return "Nodes & QR"
        case .security: return "Security"
        case .crashes: return "Crash Logs"
        case .about: return "About"
        }
    }
    var icon: String {
        switch self {
        case .dashboard: return "sparkles"
        case .nodes: return "network"
        case .security: return "shield.lefthalf.filled"
        case .crashes: return "doc.text.magnifyingglass"
        case .about: return "info.circle"
        }
    }
}

struct ContentView: View {
    @ObservedObject var vm: AviqoViewModel
    @State private var activeTab: MacTab = .dashboard
    @State private var showFileImporter = false
    @State private var selectedCrashText = ""
    @State private var subscriptionInput = ""

    var body: some View {
        ZStack {
            LiquidGlassBackground(theme: vm.settings.theme)

            NavigationSplitView {
                List(MacTab.allCases, selection: $activeTab) { tab in
                    Label(vm.t(tab.rawValue, tab.titleEN), systemImage: tab.icon)
                        .tag(tab)
                }
                .listStyle(.sidebar)
                .navigationTitle("Aviqo v\(AviqoMeta.version)")
                .safeAreaInset(edge: .bottom) {
                    VStack(alignment: .leading, spacing: 6) {
                        Button("🌐 中文 · EN") { vm.toggleLanguage() }
                            .buttonStyle(.bordered)
                            .controlSize(.regular)
                        Text(vm.t("作者：\(AviqoMeta.author)", "Author: \(AviqoMeta.author)"))
                            .font(.system(size: 13, weight: .semibold))
                        Text(vm.t("✓ 零联网上报 · 纯原生框架", "✓ Zero telemetry · Native frameworks"))
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(12)
                }
            } detail: {
                ScrollView {
                    VStack(spacing: 16) {
                        switch activeTab {
                        case .dashboard: dashboardSection
                        case .nodes: nodesSection
                        case .security: securitySection
                        case .crashes: crashLogsSection
                        case .about: aboutSection
                        }
                    }
                    .padding(24)
                }
            }
        }
        .preferredColorScheme(vm.settings.theme == .porcelain ? .light : .dark)
        .font(.system(size: 14, weight: .medium))
        .fileImporter(isPresented: $showFileImporter, allowedContentTypes: [.png, .jpeg, .image]) { result in
            if case .success(let url) = result {
                vm.importFromQRImage(url: url)
            }
        }
        .sheet(item: $vm.qrShareNode) { node in
            qrShareSheet(node)
        }
        .onAppear {
            subscriptionInput = vm.settings.subscriptionUrl
        }
    }

    private var dashboardSection: some View {
        VStack(spacing: 16) {
            HStack {
                Text(vm.t("控制中心", "Dashboard")).font(.largeTitle.bold())
                GlassPillBadge(text: "TUN", active: vm.settings.tunEnabled, tint: .cyan)
                GlassPillBadge(text: "KILL SWITCH", active: vm.settings.killSwitchEnabled, tint: .red)
                GlassPillBadge(text: "DNS SHIELD", active: vm.settings.dnsAntiLeak, tint: .green)
                if vm.selectedNode?.isPostQuantumMlkem == true {
                    GlassPillBadge(text: "ML-KEM-768", active: true, tint: .purple)
                }
                Spacer()
                Text(formatDuration(vm.uptimeSeconds))
                    .font(.system(.callout, design: .monospaced))
                    .foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
            }

            LiquidGlassCard(theme: vm.settings.theme) {
                HStack(spacing: 16) {
                    Circle()
                        .fill(vm.isConnected ? Color.green : Color.gray)
                        .frame(width: 14, height: 14)
                        .shadow(color: vm.isConnected ? .green : .clear, radius: 8)
                    VStack(alignment: .leading, spacing: 4) {
                        Text(vm.isConnected ? vm.t("已安全连接", "Connected") : vm.t("未连接", "Disconnected"))
                            .font(.title2.bold())
                        Text(vm.selectedNode.map { "[\($0.protocol.badge)] \($0.name) · \($0.address):\($0.port)" }
                             ?? vm.t("未选择节点", "No node selected"))
                            .foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
                        Text(vm.statusBanner).font(.system(size: 12.5, weight: .medium)).foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
                    }
                    Spacer()
                    Button(vm.isConnected ? vm.t("断开连接", "Disconnect") : vm.t("立即连接", "Connect")) {
                        vm.toggleConnection()
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                }
            }

            HStack(spacing: 14) {
                LiquidGlassCard(theme: vm.settings.theme) {
                    VStack(alignment: .leading, spacing: 10) {
                        Text(vm.t("分流与调度策略", "Routing & Pool")).font(.headline)
                        Picker(vm.t("分流", "Routing"), selection: $vm.settings.routingMode) {
                            ForEach(RoutingMode.allCases, id: \.self) {
                                Text(vm.isEnglish ? $0.titleEN : $0.title).tag($0)
                            }
                        }.pickerStyle(.segmented)
                        Picker(vm.t("调度池", "Pool"), selection: $vm.settings.poolStrategy) {
                            ForEach(PoolStrategy.allCases, id: \.self) {
                                Text(vm.isEnglish ? $0.titleEN : $0.title).tag($0)
                            }
                        }.pickerStyle(.segmented)
                        HStack {
                            Text(vm.t("流量统计", "Traffic")).font(.headline)
                            Spacer()
                            Text(vm.trafficText)
                                .font(.system(.callout, design: .monospaced))
                                .foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
                        }
                    }
                }

                LiquidGlassCard(theme: vm.settings.theme) {
                    VStack(alignment: .leading, spacing: 10) {
                        HStack {
                            Text(vm.t("一键测出口 IP", "Exit IP Check")).font(.headline)
                            Spacer()
                            Button(vm.t("检测", "Check")) { vm.runExitIpCheck() }
                        }
                        Text(vm.exitIpText).font(.system(size: 12.5, weight: .medium)).foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
                        Picker(vm.t("液态玻璃主题", "Liquid Glass Theme"), selection: $vm.settings.theme) {
                            ForEach(GlassTheme.allCases, id: \.self) {
                                Text(vm.isEnglish ? $0.titleEN : $0.title).tag($0)
                            }
                        }
                    }
                }
            }
        }
    }

    private var nodesSection: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text(vm.t("多协议节点（含 ML-KEM-768 VLESS）", "Nodes (incl. ML-KEM-768 VLESS)"))
                    .font(.title2.bold())
                Spacer()
                Button(vm.t("测全部延迟", "Test All Latency")) { vm.testAllLatency() }
                Button(vm.t("剪贴板批量导入", "Import from Clipboard")) { vm.importFromClipboard() }
                Button(vm.t("离线扫一扫(图片)", "Scan QR Image")) { showFileImporter = true }
            }

            LiquidGlassCard(theme: vm.settings.theme) {
                VStack(alignment: .leading, spacing: 8) {
                    Text(vm.t("订阅导入 / 更新", "Subscription")).font(.headline)
                    HStack {
                        TextField("https://…", text: $subscriptionInput)
                            .textFieldStyle(.roundedBorder)
                        Button(vm.t("导入订阅", "Import")) { vm.importSubscription(urlString: subscriptionInput) }
                        Button(vm.t("更新订阅", "Update")) { vm.updateSubscription() }
                    }
                    HStack {
                        Button(vm.t("导出配置备份", "Export Backup")) { vm.exportBackup() }
                        Button(vm.t("导入配置备份", "Import Backup")) { vm.importBackup() }
                    }
                }
            }

            ForEach(vm.nodes) { node in
                LiquidGlassCard(theme: vm.settings.theme) {
                    HStack {
                        VStack(alignment: .leading, spacing: 4) {
                            HStack(spacing: 8) {
                                GlassPillBadge(text: node.protocol.badge, active: true, tint: .cyan)
                                if node.isPostQuantumMlkem {
                                    GlassPillBadge(text: "ML-KEM-768", active: true, tint: .purple)
                                }
                                Text(node.name).font(.headline)
                                if let ms = vm.latencyMs[node.id] {
                                    Text(latencyLabel(ms))
                                        .font(.system(size: 13, weight: .semibold))
                                        .foregroundStyle(latencyColor(ms))
                                }
                            }
                            Text("\(node.address):\(node.port) · Core: \(node.protocol.requiredCore)")
                                .font(.system(size: 12.5, weight: .medium))
                                .foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
                        }
                        Spacer()
                        Button(vm.t("延迟", "Ping")) { vm.testLatency(node) }
                        Button(vm.t("分享", "Share")) { vm.qrShareNode = node }
                        Button(vm.t("删除", "Delete"), role: .destructive) { vm.deleteNode(node) }
                        Button(vm.settings.selectedNodeId == node.id ? vm.t("● 当前", "● Active") : vm.t("选用", "Use")) {
                            vm.settings.selectedNodeId = node.id
                            vm.saveLocalData()
                            vm.refreshAuditJSON()
                        }
                    }
                }
            }

            LiquidGlassCard(theme: vm.settings.theme) {
                VStack(alignment: .leading, spacing: 8) {
                    Text(vm.t("运行时核心配置 JSON（可审计预览）", "Core Config JSON (auditable preview)"))
                        .font(.headline)
                    ScrollView {
                        Text(vm.auditJSON)
                            .font(.system(size: 12.5, design: .monospaced))
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(height: 180)
                }
            }
        }
    }

    private func latencyLabel(_ ms: Int) -> String {
        if ms == -1 { return vm.t("测试中…", "Testing…") }
        if ms == -2 { return vm.t("超时", "Timeout") }
        return "\(ms) ms"
    }

    private func latencyColor(_ ms: Int) -> Color {
        if ms < 0 { return Color.aviqoSecondary(vm.settings.theme) }
        if ms < 200 { return .green }
        if ms < 500 { return .orange }
        return .red
    }

    private func qrShareSheet(_ node: ProxyNode) -> some View {
        VStack(spacing: 14) {
            Text(vm.t("二维码分享 · \(node.name)", "QR Share · \(node.name)"))
                .font(.title3.bold())
            if let cgImage = OfflineQRToolkit.generateQRImage(from: vm.shareNodeURI(node)) {
                Image(nsImage: NSImage(cgImage: cgImage, size: NSSize(width: 240, height: 240)))
                    .resizable()
                    .interpolation(.none)
                    .frame(width: 240, height: 240)
                    .background(Color.white)
                    .cornerRadius(8)
            } else {
                Text(vm.t("二维码生成失败", "Failed to generate QR code"))
                    .foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
            }
            Text(vm.shareNodeURI(node))
                .font(.system(size: 12, design: .monospaced))
                .textSelection(.enabled)
                .lineLimit(4)
            HStack {
                Button(vm.t("复制链接", "Copy Link")) { vm.copyNodeURI(node) }
                Button(vm.t("关闭", "Close")) { vm.qrShareNode = nil }
                    .buttonStyle(.borderedProminent)
            }
        }
        .padding(24)
        .frame(width: 360)
    }

    private var securitySection: some View {
        VStack(spacing: 14) {
            LiquidGlassCard(theme: vm.settings.theme) {
                VStack(alignment: .leading, spacing: 12) {
                    Text(vm.t("安全、隐私与防泄漏", "Security, Privacy & Anti-Leak"))
                        .font(.title2.bold())
                    Toggle(vm.t("启用 TUN 全局接管（需签名工程，本版回退系统代理）",
                                "TUN mode (needs signed extension; falls back to system proxy)"),
                           isOn: $vm.settings.tunEnabled)
                    Toggle(vm.t("启用 Kill Switch（断线锁死防明文泄漏）",
                                "Kill Switch (block traffic if tunnel drops)"),
                           isOn: $vm.settings.killSwitchEnabled)
                    Toggle(vm.t("启用加密 DoH DNS 防泄漏", "Encrypted DoH DNS anti-leak"),
                           isOn: $vm.settings.dnsAntiLeak)
                    Toggle(vm.t("抑制 IPv6 DNS 泄漏（UseIPv4）", "Suppress IPv6 DNS leak (UseIPv4)"),
                           isOn: $vm.settings.blockIPv6Leak)
                    Toggle(vm.t("使用 macOS Keychain (AES-256-GCM) 加密保存本地节点",
                                "Encrypt saved nodes with macOS Keychain (AES-256-GCM)"),
                           isOn: $vm.settings.encryptConfigEnabled)
                    Toggle(vm.t("开启局域网共享（0.0.0.0）", "LAN sharing (0.0.0.0)"),
                           isOn: $vm.settings.lanShareEnabled)
                    Toggle(vm.t("开机自启", "Launch at login"),
                           isOn: Binding(
                            get: { vm.settings.autostartEnabled },
                            set: { vm.setAutostart($0) }))

                    HStack {
                        Button(vm.t("一键 DNS 防泄漏检测", "DNS Leak Check")) { vm.runDnsLeakCheck() }
                            .buttonStyle(.borderedProminent)
                        Button(vm.t("保存设置", "Save Settings")) {
                            vm.saveLocalData()
                            vm.refreshAuditJSON()
                            vm.statusBanner = vm.t("安全设置已保存至本地", "Settings saved locally")
                        }
                    }
                    Text(vm.dnsReportText).font(.system(size: 12.5, weight: .medium)).foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
                }
            }
        }
    }

    private var crashLogsSection: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text(vm.t("本地崩溃与异常日志（绝不上传）", "Local Crash Logs (never uploaded)"))
                    .font(.title2.bold())
                Spacer()
                Button(vm.t("刷新", "Refresh")) { vm.refreshCrashLogs() }
                Button(vm.t("清空全部", "Clear All")) { vm.clearCrashLogs() }
            }

            LiquidGlassCard(theme: vm.settings.theme) {
                if vm.crashLogs.isEmpty {
                    Text(vm.t("暂无本地崩溃记录（日志保存在 ~/Library/Application Support/Aviqo/Logs/crashes/）",
                              "No crash logs yet (~/Library/Application Support/Aviqo/Logs/crashes/)"))
                        .foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
                        .frame(maxWidth: .infinity, alignment: .leading)
                } else {
                    VStack(alignment: .leading, spacing: 8) {
                        ForEach(vm.crashLogs) { file in
                            Button(file.filename) {
                                selectedCrashText = LocalCrashLogger.shared.readLog(file)
                            }
                        }
                        if !selectedCrashText.isEmpty {
                            Divider()
                            Text(selectedCrashText).font(.system(size: 12.5, design: .monospaced))
                        }
                    }
                }
            }
        }
    }

    private var aboutSection: some View {
        VStack(spacing: 16) {
            LiquidGlassCard(theme: vm.settings.theme) {
                VStack(alignment: .leading, spacing: 12) {
                    Text("Aviqo v\(AviqoMeta.version) for macOS")
                        .font(.largeTitle.bold())
                    Text("K总 · Aviqo 作者。致敬马斯克——代码开放，连接自由。我们的征途是星辰大海。")
                        .font(.title3)
                    Text("K · Author of Aviqo. In tribute to Elon Musk — open code, free connection. Our journey is to the stars and the sea.")
                        .font(.title3)
                        .foregroundStyle(Color.aviqoSecondary(vm.settings.theme))
                    Divider()
                    Text(vm.t("内核：Aviqo Core，基于 XTLS/Xray-core（MPL-2.0 开源协议），LICENSE / NOTICE 见包内 bin 文件夹。",
                              "Core: Aviqo Core, based on XTLS/Xray-core (MPL-2.0). See LICENSE / NOTICE in the bin folder."))
                    Text(vm.t("零联网上报：无遥测、无广告、无账号；网络请求只在你主动点击时发生（订阅、延迟、出口 IP、DNS 检测）。",
                              "Zero telemetry: no tracking, no ads, no account. Network requests happen only when you click (subscription, latency, exit IP, DNS check)."))
                    Text(vm.t("本版为系统代理模式真连接；TUN 全局接管需 Apple 签名工程，后续版本补上。Hysteria2 / TUIC 需 sing-box 内核，本版未内置。",
                              "This build connects via system proxy. TUN needs an Apple-signed extension (coming later). Hysteria2 / TUIC need sing-box, not bundled yet."))
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    private func formatDuration(_ sec: Int) -> String {
        String(format: "%02d:%02d:%02d", sec / 3600, (sec % 3600) / 60, sec % 60)
    }
}
