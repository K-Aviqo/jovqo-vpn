// ContentView.swift
// Aviqo v4.1 for iOS — Author: K总
// 4-tab Apple Liquid Glass interface:
// 1) 控制中心 (Connect orb, routing, balancer, Exit IP, theme switcher)
// 2) 节点扫码 (Multi-protocol list w/ ML-KEM-768 badge, camera QR scan, photo QR import, clipboard import, QR share)
// 3) 安全防漏 (iOS Kill Switch includeAllNetworks, On-Demand, DNS anti-leak DoH test, Keychain + cross-platform backup)
// 4) 崩溃日志 (Local-only crash & diagnostic log viewer, zero telemetry)

#if os(iOS)
import AviqoCore
import PhotosUI
import SwiftUI
import UIKit

public struct ContentView: View {
    @StateObject private var vm = AviqoIOSViewModel()
    @State private var showCameraScanner = false
    @State private var selectedPhotoItem: PhotosPickerItem?
    @State private var shareQRNode: ProxyNode?
    @State private var backupPassphrase: String = ""
    @State private var backupTextBuffer: String = ""

    public init() {}

    private var l: L10n { L10n(vm.settings.language) }

    private var palette: LiquidGlassPalette {
        LiquidGlassPalette.palette(for: vm.settings.theme)
    }

    public var body: some View {
        ZStack {
            LiquidGlassBackground(palette: palette)

            TabView {
                dashboardTab
                    .tabItem { Label(l.tabDashboard, systemImage: "shield.lefthalf.filled") }

                nodesTab
                    .tabItem { Label(l.tabNodes, systemImage: "qrcode.viewfinder") }

                securityTab
                    .tabItem { Label(l.tabSecurity, systemImage: "lock.shield") }

                logsTab
                    .tabItem { Label(l.tabLogs, systemImage: "doc.text.magnifyingglass") }

                aboutTab
                    .tabItem { Label(l.tabAbout, systemImage: "person.crop.circle") }
            }
            .tint(palette.accent)
        }
        .preferredColorScheme(palette.preferredColorScheme)
        .sheet(isPresented: $showCameraScanner) {
            OfflineCameraQRScannerView { scanned in
                vm.importFromRawText(scanned, sourceLabel: "相机扫码")
            }
        }
        .sheet(item: $shareQRNode) { node in
            QRCodeShareSheet(node: node, palette: palette)
        }
        .onChange(of: selectedPhotoItem) { _, newItem in
            guard let newItem else { return }
            Task {
                if let data = try? await newItem.loadTransferable(type: Data.self) {
                    vm.importFromQRCodeImageData(data)
                }
            }
        }
    }

    // MARK: - Tab 1: Dashboard

    private var dashboardTab: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 16) {
                    LiquidGlassCard(palette: palette) {
                        VStack(spacing: 16) {
                            HStack {
                                VStack(alignment: .leading, spacing: 4) {
                                    Text("\(AviqoBrand.appName) v\(AviqoBrand.version)")
                                        .font(.title2.bold())
                                        .foregroundStyle(palette.primaryText)
                                    Text(l.authorLine)
                                        .font(.system(size: 13, weight: .medium))
                                        .foregroundStyle(palette.secondaryText)
                                }
                                Spacer()
                                GlassBadge(
                                    text: vm.tunnelState.rawValue,
                                    tint: vm.tunnelState == .connected ? palette.success : palette.accent
                                )
                            }

                            Button {
                                Task { await vm.toggleConnection() }
                            } label: {
                                ZStack {
                                    Circle()
                                        .fill(
                                            LinearGradient(
                                                colors: vm.tunnelState == .connected
                                                    ? [palette.success, palette.accent]
                                                    : [palette.accent, palette.accentSecondary],
                                                startPoint: .topLeading,
                                                endPoint: .bottomTrailing
                                            )
                                        )
                                        .frame(width: 126, height: 126)
                                        .shadow(color: palette.accent.opacity(0.45), radius: 20)

                                    VStack(spacing: 6) {
                                        Image(systemName: vm.tunnelState == .connected ? "power.circle.fill" : "bolt.shield.fill")
                                            .font(.system(size: 36))
                                        Text(vm.tunnelState == .connected ? l.tapDisconnect : l.oneTapConnect)
                                            .font(.subheadline.bold())
                                    }
                                    .foregroundStyle(.white)
                                }
                            }
                            .disabled(vm.isBusy)

                            if let node = vm.activeNode {
                                HStack {
                                    VStack(alignment: .leading, spacing: 2) {
                                        Text(node.name)
                                            .font(.subheadline.weight(.semibold))
                                            .foregroundStyle(palette.primaryText)
                                        Text("\(node.proto.displayName) · \(node.server):\(node.port)")
                                            .font(.system(size: 13, weight: .medium))
                                            .foregroundStyle(palette.secondaryText)
                                    }
                                    Spacer()
                                    if node.isPostQuantumMLKEM {
                                        GlassBadge(text: "ML-KEM-768", tint: palette.success)
                                    }
                                }
                            }

                            Text(vm.statusBanner)
                                .font(.system(size: 13, weight: .medium))
                                .foregroundStyle(palette.secondaryText)
                                .frame(maxWidth: .infinity, alignment: .leading)
                        }
                    }

                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 12) {
                            Text(l.routingBalancer)
                                .font(.headline)
                                .foregroundStyle(palette.primaryText)

                            Picker(l.routingMode, selection: $vm.settings.routingMode) {
                                ForEach(RoutingMode.allCases) { mode in
                                    Text(mode.label).tag(mode)
                                }
                            }
                            .pickerStyle(.segmented)
                            .onChange(of: vm.settings.routingMode) { _, _ in vm.persistState() }

                            Picker(l.balancerStrategy, selection: $vm.settings.balancerStrategy) {
                                ForEach(BalancerStrategy.allCases) { s in
                                    Text(s.label).tag(s)
                                }
                            }
                            .onChange(of: vm.settings.balancerStrategy) { _, _ in vm.persistState() }
                        }
                    }

                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 12) {
                            HStack {
                                Text(l.exitIPTitle)
                                    .font(.headline)
                                    .foregroundStyle(palette.primaryText)
                                Spacer()
                                Button("检测") {
                                    Task { await vm.runExitIPCheck() }
                                }
                                .buttonStyle(.borderedProminent)
                                .controlSize(.small)
                            }
                            if let report = vm.exitIPReport {
                                Text("IP: \(report.ipAddress) · 延迟 \(report.latencyMs) ms (\(report.source))")
                                    .font(.subheadline.monospaced())
                                    .foregroundStyle(palette.success)
                            } else {
                                Text(l.exitIPIdle)
                                    .font(.system(size: 13, weight: .medium))
                                    .foregroundStyle(palette.secondaryText)
                            }
                        }
                    }

                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 10) {
                            Text(l.themeTitle)
                                .font(.headline)
                                .foregroundStyle(palette.primaryText)
                            Picker(l.theme, selection: $vm.settings.theme) {
                                ForEach(GlassTheme.allCases) { t in
                                    Text(t.label).tag(t)
                                }
                            }
                            .pickerStyle(.segmented)
                            .onChange(of: vm.settings.theme) { _, _ in vm.persistState() }
                        }
                    }

                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 10) {
                            HStack {
                                Text(l.trafficTitle)
                                    .font(.headline)
                                    .foregroundStyle(palette.primaryText)
                                Spacer()
                                Button(vm.settings.language.toggleLabel) {
                                    vm.toggleLanguage()
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                            }
                            if let since = vm.connectedSince {
                                TimelineView(.periodic(from: since, by: 1)) { context in
                                    Text("\(l.connectedFor) \(Self.formatDuration(context.date.timeIntervalSince(since)))")
                                        .font(.subheadline.monospaced())
                                        .foregroundStyle(palette.success)
                                }
                            }
                            if let stats = vm.trafficStats, stats.coreIntegrated {
                                Text("\(l.upload) \(Self.formatBytes(stats.uploadBytes)) · \(l.download) \(Self.formatBytes(stats.downloadBytes))")
                                    .font(.subheadline.monospaced())
                                    .foregroundStyle(palette.primaryText)
                            } else {
                                Text(l.trafficUnavailable)
                                    .font(.system(size: 13, weight: .medium))
                                    .foregroundStyle(palette.secondaryText)
                            }
                        }
                    }
                    .task {
                        await vm.refreshTrafficStats()
                    }
                }
                .padding()
            }
            .scrollContentBackground(.hidden)
            .navigationTitle("Aviqo")
        }
    }

    // MARK: - Tab 2: Nodes & Offline QR

    private var nodesTab: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    LiquidGlassCard(palette: palette) {
                        VStack(spacing: 10) {
                            HStack(spacing: 10) {
                                Button {
                                    showCameraScanner = true
                                } label: {
                                    Label(l.scan, systemImage: "qrcode.viewfinder")
                                        .frame(maxWidth: .infinity)
                                }
                                .buttonStyle(.borderedProminent)

                                PhotosPicker(selection: $selectedPhotoItem, matching: .images) {
                                    Label(l.photoQR, systemImage: "photo.on.rectangle")
                                        .frame(maxWidth: .infinity)
                                }
                                .buttonStyle(.bordered)
                            }

                            HStack(spacing: 10) {
                                Button {
                                    vm.importFromClipboard()
                                } label: {
                                    Label(l.clipboardImport, systemImage: "doc.on.clipboard")
                                        .frame(maxWidth: .infinity)
                                }
                                .buttonStyle(.bordered)

                                Button {
                                    Task { await vm.testAllNodesLatency() }
                                } label: {
                                    Label(l.batchSpeedTest, systemImage: "speedometer")
                                        .frame(maxWidth: .infinity)
                                }
                                .buttonStyle(.bordered)
                                .disabled(vm.isBusy)
                            }
                        }
                    }

                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 10) {
                            Text(l.subscriptionTitle)
                                .font(.headline)
                                .foregroundStyle(palette.primaryText)
                            HStack(spacing: 10) {
                                TextField(l.subscriptionPlaceholder, text: $vm.settings.subscriptionURL)
                                    .textFieldStyle(.roundedBorder)
                                    .autocorrectionDisabled()
                                    .textInputAutocapitalization(.never)
                                Button(l.subscriptionUpdate) {
                                    Task { await vm.updateSubscription() }
                                }
                                .buttonStyle(.borderedProminent)
                                .disabled(vm.isBusy)
                            }
                            Text(l.subscriptionNote)
                                .font(.system(size: 13, weight: .medium))
                                .foregroundStyle(palette.secondaryText)
                        }
                    }

                    ForEach(vm.nodes) { node in
                        LiquidGlassCard(palette: palette, cornerRadius: 20) {
                            VStack(alignment: .leading, spacing: 8) {
                                HStack {
                                    Image(systemName: vm.settings.activeNodeId == node.id ? "checkmark.circle.fill" : "circle")
                                        .foregroundStyle(vm.settings.activeNodeId == node.id ? palette.success : palette.secondaryText)
                                    Text(node.name)
                                        .font(.headline)
                                        .foregroundStyle(palette.primaryText)
                                        .lineLimit(1)
                                    Spacer()
                                    if let ms = node.latencyMs {
                                        GlassBadge(text: "\(ms) ms", tint: ms < 250 ? palette.success : palette.warning)
                                    }
                                }

                                HStack(spacing: 6) {
                                    GlassBadge(text: node.proto.displayName, tint: palette.accent)
                                    if node.isPostQuantumMLKEM {
                                        GlassBadge(text: "ML-KEM-768 PQ", tint: palette.success)
                                    }
                                    if node.isPlaceholder {
                                        GlassBadge(text: l.placeholderBadge, tint: palette.warning)
                                    }
                                    Spacer()
                                    Button {
                                        shareQRNode = node
                                    } label: {
                                        Image(systemName: "qrcode")
                                    }
                                    Button(role: .destructive) {
                                        vm.deleteNode(node)
                                    } label: {
                                        Image(systemName: "trash")
                                    }
                                }

                                Text("\(node.server):\(node.port)")
                                    .font(.system(size: 13, weight: .medium, design: .monospaced))
                                    .foregroundStyle(palette.secondaryText)
                            }
                            .contentShape(Rectangle())
                            .onTapGesture {
                                vm.selectNode(node)
                            }
                        }
                    }
                }
                .padding()
            }
            .scrollContentBackground(.hidden)
            .navigationTitle(l.nodesTitle(vm.nodes.count))
        }
    }

    // MARK: - Tab 3: Security, Kill Switch, DNS Anti-Leak & Encrypted Backup

    private var securityTab: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 12) {
                            Text("iOS 隧道级 Kill Switch & 防泄漏")
                                .font(.headline)
                                .foregroundStyle(palette.primaryText)

                            Toggle("Kill Switch (includeAllNetworks 断网保护)", isOn: $vm.settings.killSwitchEnabled)
                                .onChange(of: vm.settings.killSwitchEnabled) { _, _ in vm.persistState() }

                            Toggle("允许局域网设备直连 (excludeLocalNetworks)", isOn: $vm.settings.excludeLocalNetworks)
                                .onChange(of: vm.settings.excludeLocalNetworks) { _, _ in vm.persistState() }

                            Toggle("断线自动按需重连 (NEOnDemandRuleConnect)", isOn: $vm.settings.onDemandReconnect)
                                .onChange(of: vm.settings.onDemandReconnect) { _, _ in vm.persistState() }

                            Toggle("DNS 防泄漏锁定 (NEDNSOverHTTPSSettings)", isOn: $vm.settings.dnsAntiLeakEnabled)
                                .onChange(of: vm.settings.dnsAntiLeakEnabled) { _, _ in vm.persistState() }

                            Toggle("iOS Keychain AES-256-GCM 静态加密配置", isOn: $vm.settings.encryptConfigAtRest)
                                .onChange(of: vm.settings.encryptConfigAtRest) { _, _ in vm.persistState() }
                        }
                    }

                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 10) {
                            HStack {
                                Text(l.dnsCheckTitle)
                                    .font(.headline)
                                    .foregroundStyle(palette.primaryText)
                                Spacer()
                                Button(l.checkNow) {
                                    Task { await vm.runDnsAntiLeakCheck() }
                                }
                                .buttonStyle(.borderedProminent)
                                .controlSize(.small)
                            }
                            if let report = vm.dnsReport {
                                GlassBadge(
                                    text: report.passed ? "通过 · 已防泄漏" : "注意 · 请检查配置",
                                    tint: report.passed ? palette.success : palette.warning
                                )
                                Text(report.detail)
                                    .font(.system(size: 13, weight: .medium))
                                    .foregroundStyle(palette.secondaryText)
                            } else {
                                Text("远程 DoH: \(vm.settings.remoteDoHServer)")
                                    .font(.system(size: 13, weight: .medium, design: .monospaced))
                                    .foregroundStyle(palette.secondaryText)
                            }
                        }
                    }

                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 10) {
                            Text("跨平台加密备份 (Win/Mac/Android/iOS 互通)")
                                .font(.headline)
                                .foregroundStyle(palette.primaryText)
                            Text("PBKDF2-HMAC-SHA256 (600,000次) + AES-256-GCM")
                                .font(.system(size: 13, weight: .medium))
                                .foregroundStyle(palette.secondaryText)

                            SecureField("输入备份口令（至少 6 位）", text: $backupPassphrase)
                                .textFieldStyle(.roundedBorder)

                            HStack {
                                Button("生成加密备份") {
                                    if let out = vm.exportEncryptedBackup(passphrase: backupPassphrase) {
                                        backupTextBuffer = out
                                        UIPasteboard.general.string = out
                                    }
                                }
                                .buttonStyle(.borderedProminent)

                                Button("从剪贴板恢复") {
                                    let clip = UIPasteboard.general.string ?? backupTextBuffer
                                    vm.restoreEncryptedBackup(jsonText: clip, passphrase: backupPassphrase)
                                }
                                .buttonStyle(.bordered)
                            }
                        }
                    }
                }
                .padding()
            }
            .scrollContentBackground(.hidden)
            .navigationTitle(l.securityTitle)
        }
    }

    // MARK: - Tab 4: Local-Only Crash Logs

    private var logsTab: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 10) {
                            Text("本地崩溃与诊断日志（绝不联网上传）")
                                .font(.headline)
                                .foregroundStyle(palette.primaryText)
                            Text("所有异常堆栈仅保存在本机 App Group 沙盒目录 Logs/crashes/，未集成任何 Sentry / Crashlytics / Firebase SDK。")
                                .font(.system(size: 13, weight: .medium))
                                .foregroundStyle(palette.secondaryText)
                            HStack {
                                Button("写入诊断快照") { vm.writeTestDiagnosticLog() }
                                    .buttonStyle(.borderedProminent)
                                Button("刷新") { vm.refreshCrashReports() }
                                    .buttonStyle(.bordered)
                                Button("清空", role: .destructive) { vm.clearCrashReports() }
                                    .buttonStyle(.bordered)
                            }
                        }
                    }

                    if vm.crashReports.isEmpty {
                        LiquidGlassCard(palette: palette) {
                            Text("暂无崩溃记录 — 运行稳定")
                                .font(.subheadline)
                                .foregroundStyle(palette.success)
                                .frame(maxWidth: .infinity, alignment: .center)
                        }
                    } else {
                        ForEach(vm.crashReports) { entry in
                            LiquidGlassCard(palette: palette, cornerRadius: 16) {
                                HStack {
                                    VStack(alignment: .leading, spacing: 4) {
                                        Text(entry.fileName)
                                            .font(.subheadline.monospaced())
                                            .foregroundStyle(palette.primaryText)
                                        Text("\(entry.sizeBytes) B · \(entry.modifiedAt.formatted())")
                                            .font(.system(size: 12.5, weight: .semibold))
                                            .foregroundStyle(palette.secondaryText)
                                    }
                                    Spacer()
                                    Button("查看") {
                                        vm.openCrashReport(entry)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                }
                            }
                        }
                    }

                    if !vm.selectedCrashContent.isEmpty {
                        LiquidGlassCard(palette: palette) {
                            VStack(alignment: .leading, spacing: 8) {
                                HStack {
                                    Text("日志详情")
                                        .font(.headline)
                                    Spacer()
                                    Button("复制") {
                                        UIPasteboard.general.string = vm.selectedCrashContent
                                    }
                                    .controlSize(.small)
                                }
                                Text(vm.selectedCrashContent)
                                    .font(.system(size: 12.5, weight: .medium, design: .monospaced))
                                    .foregroundStyle(palette.secondaryText)
                                    .textSelection(.enabled)
                            }
                        }
                    }
                }
                .padding()
            }
            .scrollContentBackground(.hidden)
            .navigationTitle(l.logsTitle)
        }
    }
}

extension ContentView {
    // MARK: - Tab 5: About / 关于作者

    fileprivate var aboutTab: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 14) {
                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 12) {
                            Text("Aviqo")
                                .font(.largeTitle.bold())
                                .foregroundStyle(palette.primaryText)
                            Text(l.versionLine)
                                .font(.subheadline)
                                .foregroundStyle(palette.secondaryText)
                            Text(AviqoBrand.aboutAuthorZH)
                                .font(.body)
                                .foregroundStyle(palette.primaryText)
                            Text(AviqoBrand.aboutAuthorEN)
                                .font(.body)
                                .foregroundStyle(palette.secondaryText)
                        }
                    }

                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 10) {
                            Text(AviqoBrand.coreCreditZH)
                                .font(.subheadline)
                                .foregroundStyle(palette.primaryText)
                            Text(AviqoBrand.coreCreditEN)
                                .font(.system(size: 13, weight: .medium))
                                .foregroundStyle(palette.secondaryText)
                            Text(l.zeroTelemetry)
                                .font(.system(size: 13, weight: .medium))
                                .foregroundStyle(palette.secondaryText)
                        }
                    }

                    LiquidGlassCard(palette: palette) {
                        VStack(alignment: .leading, spacing: 10) {
                            Text(l.coreStatusTitle)
                                .font(.headline)
                                .foregroundStyle(palette.primaryText)
                            Text(l.coreStatusBody)
                                .font(.system(size: 13, weight: .medium))
                                .foregroundStyle(palette.secondaryText)
                        }
                    }

                    LiquidGlassCard(palette: palette) {
                        HStack {
                            Text(l.languageTitle)
                                .font(.headline)
                                .foregroundStyle(palette.primaryText)
                            Spacer()
                            Button(vm.settings.language.toggleLabel) {
                                vm.toggleLanguage()
                            }
                            .buttonStyle(.borderedProminent)
                        }
                    }
                }
                .padding()
            }
            .scrollContentBackground(.hidden)
            .navigationTitle(l.aboutTitle)
        }
    }

    fileprivate static func formatDuration(_ seconds: TimeInterval) -> String {
        let total = max(0, Int(seconds))
        return String(format: "%02d:%02d:%02d", total / 3600, (total % 3600) / 60, total % 60)
    }

    fileprivate static func formatBytes(_ bytes: Int64) -> String {
        let units = ["B", "KB", "MB", "GB", "TB"]
        var value = Double(max(0, bytes))
        var idx = 0
        while value >= 1024 && idx < units.count - 1 {
            value /= 1024
            idx += 1
        }
        return idx == 0 ? "\(bytes) B" : String(format: "%.1f %@", value, units[idx])
    }
}

private struct QRCodeShareSheet: View {
    let node: ProxyNode
    let palette: LiquidGlassPalette
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        let uri = ProxyURIParser.toShareURI(node)
        VStack(spacing: 18) {
            Text(node.name)
                .font(.headline)
            if let cg = OfflineQRToolkit.generateQRCodeCGImage(from: uri) {
                Image(uiImage: UIImage(cgImage: cg))
                    .interpolation(.none)
                    .resizable()
                    .scaledToFit()
                    .frame(width: 240, height: 240)
                    .padding(14)
                    .background(Color.white, in: RoundedRectangle(cornerRadius: 20))
            }
            Text("离线 CoreImage 生成 · 不经过任何第三方服务器")
                .font(.system(size: 13, weight: .medium))
                .foregroundStyle(palette.secondaryText)
            HStack {
                Button("复制分享链接") {
                    UIPasteboard.general.string = uri
                }
                .buttonStyle(.borderedProminent)
                Button("关闭") { dismiss() }
                    .buttonStyle(.bordered)
            }
        }
        .padding(24)
    }
}
#endif
