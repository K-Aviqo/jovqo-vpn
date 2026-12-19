// AviqoViewModel.swift
// Aviqo v4.1 for macOS · 作者：K总

import AppKit
import AviqoCore
import Foundation
import Network
import SwiftUI
import UniformTypeIdentifiers

@MainActor
final class AviqoViewModel: ObservableObject {
    @Published var nodes: [ProxyNode] = [ProxyNode()]
    @Published var settings: AppSettings = AppSettings()
    @Published var isConnected: Bool = false
    @Published var systemProxyEnabled: Bool = false
    @Published var uptimeSeconds: Int = 0
    @Published var dnsReportText: String = "未检测 · 点击「一键 DNS 防泄漏检测」手动验证"
    @Published var exitIpText: String = "未检测 · 点击「一键测出口 IP」手动验证"
    @Published var auditJSON: String = ""
    @Published var crashLogs: [CrashLogFile] = []
    @Published var statusBanner: String = "Aviqo v4.1 · 作者：K总 · 零联网上报"
    @Published var latencyMs: [String: Int] = [:]
    @Published var trafficText: String = "↑ 0 B · ↓ 0 B"
    @Published var qrShareNode: ProxyNode?

    private var timer: Timer?
    private var trafficTimer: Timer?

    private var storageURL: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("Aviqo", isDirectory: true)
    }

    // MARK: - 中英双语

    var isEnglish: Bool { settings.language == "en" }

    func t(_ zh: String, _ en: String) -> String {
        isEnglish ? en : zh
    }

    func toggleLanguage() {
        settings.language = isEnglish ? "zh" : "en"
        saveLocalData()
        statusBanner = t("已切换为中文", "Switched to English")
    }

    init() {
        LocalCrashLogger.shared.install()
        loadLocalData()
        refreshAuditJSON()
        refreshCrashLogs()
        CoreProcessManager.shared.onUnexpectedExit = { [weak self] tail in
            Task { @MainActor in
                guard let self = self, self.isConnected else { return }
                self.handleCoreUnexpectedExit(tail: tail)
            }
        }
    }

    var selectedNode: ProxyNode? {
        nodes.first(where: { $0.id == settings.selectedNodeId }) ?? nodes.first
    }

    func toggleConnection() {
        if isConnected {
            disconnect()
        } else {
            connect()
        }
    }

    func connect() {
        guard let node = selectedNode else {
            statusBanner = t("请先添加或导入节点", "Please add or import a node first")
            return
        }
        guard !node.isPlaceholder else {
            statusBanner = t("当前为示例占位符节点，请先扫码或从剪贴板导入真实节点",
                             "This is a placeholder node. Import a real node via QR or clipboard first")
            return
        }
        if node.protocol.requiredCore == "sing-box" {
            statusBanner = t("\(node.protocol.badge) 需要 sing-box 内核，本版未内置，无法连接（不假装连上）",
                             "\(node.protocol.badge) needs the sing-box core, not bundled in this build")
            return
        }
        refreshAuditJSON()
        let configJSON = auditJSON
        let useTun = settings.tunEnabled
        let socksPort = settings.socksPort
        let httpPort = settings.httpPort
        statusBanner = t("正在启动内核连接…", "Starting core…")
        Task {
            var tunNote = ""
            if useTun {
                do {
                    try await MacTunnelController.shared.configureAndStart(configJSON: configJSON, settings: settings)
                    isConnected = true
                    uptimeSeconds = 0
                    startUptimeTimer()
                    statusBanner = t("已连接（TUN）[\(node.protocol.badge)] \(node.name)",
                                     "Connected (TUN) [\(node.protocol.badge)] \(node.name)")
                    return
                } catch {
                    // TUN 需要 NetworkExtension 签名工程，本版没有；明确提示并回退系统代理真连
                    tunNote = t("TUN 需签名工程（本版未含），已回退系统代理模式。",
                                "TUN needs a signed NetworkExtension (not in this build); fell back to system proxy. ")
                }
            }
            do {
                try FileManager.default.createDirectory(at: storageURL, withIntermediateDirectories: true)
                let configURL = storageURL.appendingPathComponent("config.json")
                try configJSON.write(to: configURL, atomically: true, encoding: .utf8)
                try await CoreProcessManager.shared.start(configURL: configURL, socksPort: socksPort)
                MacSystemProxyController.enable(httpPort: httpPort, socksPort: socksPort)
                systemProxyEnabled = true
                isConnected = true
                uptimeSeconds = 0
                trafficText = "↑ 0 B · ↓ 0 B"
                startUptimeTimer()
                startTrafficTimer()
                statusBanner = tunNote + t("已连接 [\(node.protocol.badge)] \(node.name)",
                                           "Connected [\(node.protocol.badge)] \(node.name)")
                    + (node.isPostQuantumMlkem ? " · ML-KEM-768" : "")
            } catch {
                LocalCrashLogger.shared.recordHandledError(context: "connect", error: error)
                CoreProcessManager.shared.stop()
                statusBanner = tunNote + t("连接失败：", "Connection failed: ") + error.localizedDescription
            }
        }
    }

    func disconnect() {
        timer?.invalidate()
        timer = nil
        trafficTimer?.invalidate()
        trafficTimer = nil
        uptimeSeconds = 0
        isConnected = false
        if systemProxyEnabled {
            MacSystemProxyController.disableAll()
            systemProxyEnabled = false
        }
        CoreProcessManager.shared.stop()
        Task {
            await MacTunnelController.shared.stopTunnel()
        }
        statusBanner = t("已安全断开并关闭系统代理", "Disconnected; system proxy off")
    }

    private func handleCoreUnexpectedExit(tail: String) {
        timer?.invalidate()
        timer = nil
        trafficTimer?.invalidate()
        trafficTimer = nil
        isConnected = false
        uptimeSeconds = 0
        if systemProxyEnabled {
            MacSystemProxyController.disableAll()
            systemProxyEnabled = false
        }
        let lines = tail.components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
        let last = lines.suffix(2).joined(separator: " | ")
        statusBanner = t("内核已退出，连接断开：\(last)", "Core exited, disconnected: \(last)")
    }

    // MARK: - 节点管理

    func deleteNode(_ node: ProxyNode) {
        nodes.removeAll { $0.id == node.id }
        latencyMs[node.id] = nil
        if nodes.isEmpty {
            nodes = [ProxyNode()]
        }
        if settings.selectedNodeId == node.id {
            settings.selectedNodeId = nodes.first?.id ?? ""
        }
        saveLocalData()
        refreshAuditJSON()
        statusBanner = t("已删除节点 \(node.name)", "Deleted node \(node.name)")
    }

    func testLatency(_ node: ProxyNode) {
        guard !node.isPlaceholder else {
            statusBanner = t("示例节点不测延迟", "Placeholder node: latency test skipped")
            return
        }
        latencyMs[node.id] = -1
        Task {
            let ms = await AviqoViewModel.tcpLatencyMs(host: node.address, port: node.port)
            if let ms = ms {
                latencyMs[node.id] = ms
            } else {
                latencyMs[node.id] = -2
            }
        }
    }

    func testAllLatency() {
        for node in nodes where !node.isPlaceholder {
            testLatency(node)
        }
    }

    /// TCP 建连延迟（毫秒），超时 5 秒返回 nil
    nonisolated static func tcpLatencyMs(host: String, port: Int) async -> Int? {
        await withCheckedContinuation { continuation in
            let start = Date()
            let connection = NWConnection(
                host: NWEndpoint.Host(host),
                port: NWEndpoint.Port(rawValue: UInt16(port)) ?? 443,
                using: .tcp)
            let queue = DispatchQueue(label: "aviqo.latency")
            var finished = false
            let finish: (Int?) -> Void = { value in
                queue.async {
                    guard !finished else { return }
                    finished = true
                    connection.cancel()
                    continuation.resume(returning: value)
                }
            }
            connection.stateUpdateHandler = { state in
                switch state {
                case .ready:
                    finish(max(1, Int(Date().timeIntervalSince(start) * 1000)))
                case .failed, .cancelled:
                    finish(nil)
                default:
                    break
                }
            }
            connection.start(queue: queue)
            queue.asyncAfter(deadline: .now() + 5) {
                finish(nil)
            }
        }
    }

    // MARK: - 导入 / 订阅 / 分享 / 备份

    func importFromClipboard() {
        let text = NSPasteboard.general.string(forType: .string) ?? ""
        let (parsed, skipped) = ProxyURIParser.parseBatch(text)
        guard !parsed.isEmpty else {
            statusBanner = t("剪贴板未识别到支持的协议链接（跳过 \(skipped) 条）",
                             "No supported links found in clipboard (\(skipped) skipped)")
            return
        }
        if nodes.count == 1 && nodes[0].isPlaceholder {
            nodes = parsed
        } else {
            nodes.append(contentsOf: parsed)
        }
        settings.selectedNodeId = parsed[0].id
        saveLocalData()
        refreshAuditJSON()
        statusBanner = t("已从剪贴板导入 \(parsed.count) 个节点（含 ML-KEM VLESS / 多协议）",
                         "Imported \(parsed.count) node(s) from clipboard")
    }

    func importFromQRImage(url: URL) {
        do {
            let texts = try OfflineQRToolkit.decodeImage(at: url)
            let (parsed, _) = ProxyURIParser.parseBatch(texts.joined(separator: "\n"))
            guard !parsed.isEmpty else {
                statusBanner = t("图片中未识别到有效节点二维码", "No valid node QR code found in image")
                return
            }
            if nodes.count == 1 && nodes[0].isPlaceholder {
                nodes = parsed
            } else {
                nodes.append(contentsOf: parsed)
            }
            settings.selectedNodeId = parsed[0].id
            saveLocalData()
            refreshAuditJSON()
            statusBanner = t("离线扫码成功导入 \(parsed.count) 个节点",
                             "Imported \(parsed.count) node(s) from QR image")
        } catch {
            LocalCrashLogger.shared.recordHandledError(context: "qr_scan", error: error)
            statusBanner = t("扫码失败：", "QR scan failed: ") + error.localizedDescription
        }
    }

    func importSubscription(urlString: String) {
        let trimmed = urlString.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: trimmed), url.scheme == "http" || url.scheme == "https" else {
            statusBanner = t("订阅地址无效，需 http/https 开头", "Invalid subscription URL (http/https required)")
            return
        }
        statusBanner = t("正在拉取订阅…", "Fetching subscription…")
        Task {
            do {
                var req = URLRequest(url: url, timeoutInterval: 20)
                req.setValue("Aviqo/4.1", forHTTPHeaderField: "User-Agent")
                let (data, _) = try await URLSession.shared.data(for: req)
                let text = String(data: data, encoding: .utf8) ?? ""
                let (parsed, _) = ProxyURIParser.parseBatch(text, subscriptionId: "subscription")
                guard !parsed.isEmpty else {
                    statusBanner = t("订阅内容未识别到节点", "No nodes found in subscription")
                    return
                }
                // 替换旧订阅节点，保留手动导入的节点
                nodes.removeAll { $0.subscriptionId == "subscription" || $0.isPlaceholder }
                nodes.append(contentsOf: parsed)
                settings.subscriptionUrl = trimmed
                settings.selectedNodeId = parsed[0].id
                saveLocalData()
                refreshAuditJSON()
                statusBanner = t("订阅导入成功：\(parsed.count) 个节点",
                                 "Subscription imported: \(parsed.count) node(s)")
            } catch {
                statusBanner = t("订阅拉取失败：", "Subscription fetch failed: ") + error.localizedDescription
            }
        }
    }

    func updateSubscription() {
        guard !settings.subscriptionUrl.isEmpty else {
            statusBanner = t("还没有保存订阅地址", "No saved subscription URL yet")
            return
        }
        importSubscription(urlString: settings.subscriptionUrl)
    }

    func shareNodeURI(_ node: ProxyNode) -> String {
        ProxyURIParser.buildURI(node)
    }

    func copyNodeURI(_ node: ProxyNode) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(shareNodeURI(node), forType: .string)
        statusBanner = t("节点链接已复制到剪贴板", "Node link copied to clipboard")
    }

    private struct BackupFile: Codable {
        var nodes: [ProxyNode]
        var settings: AppSettings
    }

    func exportBackup() {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "Aviqo-backup.json"
        panel.allowedContentTypes = [.json]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            let backup = BackupFile(nodes: nodes, settings: settings)
            let encoder = JSONEncoder()
            encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
            try encoder.encode(backup).write(to: url)
            statusBanner = t("备份已导出：\(url.lastPathComponent)",
                             "Backup exported: \(url.lastPathComponent)")
        } catch {
            statusBanner = t("备份导出失败：", "Backup export failed: ") + error.localizedDescription
        }
    }

    func importBackup() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        panel.allowsMultipleSelection = false
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            let data = try Data(contentsOf: url)
            let backup = try JSONDecoder().decode(BackupFile.self, from: data)
            guard !backup.nodes.isEmpty else {
                statusBanner = t("备份文件里没有节点", "No nodes in backup file")
                return
            }
            nodes = backup.nodes
            settings = backup.settings
            saveLocalData()
            refreshAuditJSON()
            statusBanner = t("备份导入成功：\(nodes.count) 个节点",
                             "Backup imported: \(nodes.count) node(s)")
        } catch {
            statusBanner = t("备份导入失败：", "Backup import failed: ") + error.localizedDescription
        }
    }

    func setAutostart(_ enabled: Bool) {
        do {
            try MacAutostartController.setEnabled(enabled)
            settings.autostartEnabled = enabled
            saveLocalData()
            statusBanner = enabled
                ? t("开机自启已开启", "Launch at login enabled")
                : t("开机自启已关闭", "Launch at login disabled")
        } catch {
            settings.autostartEnabled = MacAutostartController.isEnabled
            statusBanner = t("开机自启设置失败（swift run 方式无 App 包时无法注册，打包成 App 后可用）：",
                             "Launch-at-login failed (needs a real .app bundle): ")
                + error.localizedDescription
        }
    }

    // MARK: - 检测

    func runDnsLeakCheck() {
        dnsReportText = t("正在验证加密 DoH...", "Checking encrypted DoH...")
        Task {
            let res = await DnsAntiLeakTester.runManualCheck(dnsAntiLeakEnabled: settings.dnsAntiLeak)
            dnsReportText = res.summary
        }
    }

    func runExitIpCheck() {
        guard let url = URL(string: settings.exitIpUrl) else { return }
        exitIpText = t("正在检测出口 IP...", "Checking exit IP...")
        Task {
            do {
                let (data, _) = try await URLSession.shared.data(from: url)
                let body = String(data: data, encoding: .utf8) ?? ""
                exitIpText = body.trimmingCharacters(in: .whitespacesAndNewlines)
            } catch {
                exitIpText = t("出口 IP 查询失败：", "Exit IP check failed: ") + error.localizedDescription
            }
        }
    }

    func refreshAuditJSON() {
        let node = selectedNode ?? ProxyNode()
        let pool = nodes.filter { settings.poolNodeIds.contains($0.id) }
        do {
            if node.protocol.requiredCore == "sing-box" {
                auditJSON = try CoreConfigGenerator.generateSingBoxConfig(node: node, settings: settings)
            } else {
                auditJSON = try CoreConfigGenerator.generateXrayConfig(node: node, settings: settings, poolNodes: pool)
            }
        } catch {
            auditJSON = "// 配置生成异常：\(error.localizedDescription)"
        }
    }

    func refreshCrashLogs() {
        crashLogs = LocalCrashLogger.shared.listCrashLogs()
    }

    func clearCrashLogs() {
        LocalCrashLogger.shared.clearAll()
        refreshCrashLogs()
        statusBanner = t("已清空全部本地崩溃日志", "All local crash logs cleared")
    }

    func saveLocalData() {
        try? FileManager.default.createDirectory(at: storageURL, withIntermediateDirectories: true)
        let nodesFile = storageURL.appendingPathComponent("nodes.json")
        let settingsFile = storageURL.appendingPathComponent("settings.json")
        if let rawNodes = try? JSONEncoder().encode(nodes) {
            if settings.encryptConfigEnabled && settings.encryptMode == "keychain",
               let enc = try? CryptoVault.encryptWithKeychain(rawNodes) {
                try? enc.write(to: nodesFile)
            } else {
                try? rawNodes.write(to: nodesFile)
            }
        }
        if let rawSettings = try? JSONEncoder().encode(settings) {
            try? rawSettings.write(to: settingsFile)
        }
    }

    private func loadLocalData() {
        let settingsFile = storageURL.appendingPathComponent("settings.json")
        if let sData = try? Data(contentsOf: settingsFile),
           let loadedSettings = try? JSONDecoder().decode(AppSettings.self, from: sData) {
            settings = loadedSettings
        }
        let nodesFile = storageURL.appendingPathComponent("nodes.json")
        guard let raw = try? Data(contentsOf: nodesFile) else { return }
        if let dec = try? CryptoVault.decryptWithKeychain(raw),
           let list = try? JSONDecoder().decode([ProxyNode].self, from: dec), !list.isEmpty {
            nodes = list
        } else if let list = try? JSONDecoder().decode([ProxyNode].self, from: raw), !list.isEmpty {
            nodes = list
        }
    }

    private func startUptimeTimer() {
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.uptimeSeconds += 1 }
        }
    }

    private func startTrafficTimer() {
        trafficTimer?.invalidate()
        let apiPort = settings.apiPort
        trafficTimer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            Task.detached(priority: .utility) {
                let result = CoreProcessManager.shared.queryTraffic(apiPort: apiPort)
                await MainActor.run {
                    guard let self = self, let result = result else { return }
                    self.trafficText = "↑ \(AviqoViewModel.formatBytes(result.uplink)) · ↓ \(AviqoViewModel.formatBytes(result.downlink))"
                }
            }
        }
    }

    nonisolated static func formatBytes(_ bytes: Int64) -> String {
        let units = ["B", "KB", "MB", "GB", "TB"]
        var value = Double(bytes)
        var idx = 0
        while value >= 1024 && idx < units.count - 1 {
            value /= 1024
            idx += 1
        }
        if idx == 0 {
            return "\(bytes) B"
        }
        return String(format: "%.2f %@", value, units[idx])
    }
}
