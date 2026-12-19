// AviqoIOSViewModel.swift
// Aviqo v4.1 for iOS — Author: K总
// Observable state controller connecting Liquid Glass SwiftUI views to AviqoCore,
// encrypted App Group vault, NetworkExtension tunnel, offline QR import, DNS check, and local crash logs.

import AviqoCore
import Foundation
import SwiftUI

#if canImport(UIKit)
import UIKit
#endif

@MainActor
public final class AviqoIOSViewModel: ObservableObject {
    @Published public var settings: AppSettings
    @Published public var nodes: [ProxyNode]
    @Published public var tunnelState: TunnelConnectionState = .disconnected
    @Published public var statusBanner: String = "零遥测 · 零上报 · 本地加密存储"
    @Published public var isBusy: Bool = false
    @Published public var dnsReport: DnsLeakReport?
    @Published public var exitIPReport: ExitIPReport?
    @Published public var crashReports: [CrashLogEntry] = []
    @Published public var selectedCrashContent: String = ""
    @Published public var lastGeneratedConfigPreview: String = ""
    @Published public var connectedSince: Date?
    @Published public var trafficStats: TrafficStats?

    private let store = AppGroupStateStore()
    private let tunnelController = IOSTunnelController()
    private let vault = CryptoVault()

    public init() {
        let snapshot = store.loadSnapshot()
        self.settings = snapshot.settings
        self.nodes = snapshot.nodes.isEmpty ? ProxyNode.samplePlaceholders() : snapshot.nodes
        if self.settings.activeNodeId == nil {
            self.settings.activeNodeId = self.nodes.first?.id
        }
        refreshCrashReports()
        Task { await refreshTunnelState() }
    }

    public var activeNode: ProxyNode? {
        nodes.first { $0.id == settings.activeNodeId } ?? nodes.first
    }

    public func persistState() {
        let snapshot = AviqoStateSnapshot(
            settings: settings,
            nodes: nodes
        )
        do {
            try store.saveSnapshot(snapshot)
        } catch {
            statusBanner = "本地加密保存失败: \(error.localizedDescription)"
        }
    }

    public func refreshTunnelState() async {
        tunnelState = await tunnelController.currentState()
        if tunnelState == .connected && connectedSince == nil {
            connectedSince = Date()
        } else if tunnelState == .disconnected {
            connectedSince = nil
        }
    }

    public func toggleConnection() async {
        if tunnelState == .connected || tunnelState == .connecting {
            await disconnect()
        } else {
            await connect()
        }
    }

    public func connect() async {
        guard let node = activeNode else {
            statusBanner = "请先导入或选择一个可用节点"
            return
        }
        let issues = node.validate()
        if !issues.isEmpty {
            statusBanner = "节点校验失败: \(issues.joined(separator: "；"))"
            return
        }
        if node.isPlaceholder {
            statusBanner = "当前为示例占位节点，请先扫码或剪贴板导入你自己的真实节点"
            return
        }

        isBusy = true
        defer { isBusy = false }
        do {
            let generated = try CoreConfigGenerator.generate(
                activeNode: node,
                allNodes: nodes,
                settings: settings
            )
            lastGeneratedConfigPreview = generated.jsonString
            _ = try store.writeRuntimeCoreConfig(generated)
            persistState()
            try await tunnelController.startTunnel(settings: settings, config: generated)
            await refreshTunnelState()
            statusBanner = "已启动 \(generated.engine.rawValue) 隧道 · Kill Switch \(settings.killSwitchEnabled ? "开" : "关")"
        } catch {
            statusBanner = "启动隧道失败: \(error.localizedDescription)"
            _ = LocalCrashLogger.shared.recordDiagnosticNote("StartTunnel failed: \(error.localizedDescription)")
            refreshCrashReports()
        }
    }

    public func disconnect() async {
        isBusy = true
        defer { isBusy = false }
        do {
            try await tunnelController.stopTunnel()
            connectedSince = nil
            trafficStats = nil
            await refreshTunnelState()
            statusBanner = "已断开隧道连接"
        } catch {
            statusBanner = "断开失败: \(error.localizedDescription)"
        }
    }

    public func toggleLanguage() {
        settings.language = settings.language == .zh ? .en : .zh
        persistState()
    }

    /// User-triggered subscription fetch only. The URL may contain credentials;
    /// it is persisted inside the encrypted state snapshot, never uploaded elsewhere.
    public func updateSubscription() async {
        let raw = settings.subscriptionURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: raw), url.scheme == "https" || url.scheme == "http" else {
            statusBanner = settings.language == .zh ? "订阅链接无效" : "Invalid subscription URL"
            return
        }
        isBusy = true
        defer { isBusy = false }
        do {
            var req = URLRequest(url: url, timeoutInterval: 20)
            req.setValue("Aviqo/\(AviqoBrand.version)", forHTTPHeaderField: "User-Agent")
            let (data, _) = try await URLSession.shared.data(for: req)
            let text = String(data: data, encoding: .utf8) ?? ""
            let result = ProxyURIParser.parseBatch(text)
            guard !result.nodes.isEmpty else {
                statusBanner = settings.language == .zh ? "订阅内容未识别到节点" : "No nodes found in subscription"
                return
            }
            // Replace previous subscription nodes, keep manually added ones.
            let manual = nodes.filter { !$0.id.hasPrefix("sub-") && !$0.isPlaceholder }
            let fresh = result.nodes.map { node -> ProxyNode in
                var n = node
                n.id = "sub-" + node.id
                return n
            }
            nodes = manual + fresh
            if activeNode == nil || activeNode?.isPlaceholder == true {
                settings.activeNodeId = fresh.first?.id
            }
            persistState()
            statusBanner = settings.language == .zh
                ? "订阅更新成功：\(fresh.count) 个节点"
                : "Subscription updated: \(fresh.count) nodes"
        } catch {
            statusBanner = settings.language == .zh
                ? "订阅拉取失败: \(error.localizedDescription)"
                : "Subscription fetch failed: \(error.localizedDescription)"
        }
    }

    public func refreshTrafficStats() async {
        trafficStats = await tunnelController.fetchTrafficStats()
    }

    public func selectNode(_ node: ProxyNode) {
        settings.activeNodeId = node.id
        persistState()
        statusBanner = "已切换节点: \(node.name)"
    }

    public func deleteNode(_ node: ProxyNode) {
        nodes.removeAll { $0.id == node.id }
        if settings.activeNodeId == node.id {
            settings.activeNodeId = nodes.first?.id
        }
        persistState()
    }

    public func importFromRawText(_ text: String, sourceLabel: String) {
        let result = ProxyURIParser.parseBatch(text)
        if !result.nodes.isEmpty {
            nodes.append(contentsOf: result.nodes)
            if activeNode?.isPlaceholder == true, let firstReal = result.nodes.first {
                settings.activeNodeId = firstReal.id
            }
            persistState()
            statusBanner = "从\(sourceLabel)成功导入 \(result.nodes.count) 个节点"
        } else {
            let reason = result.errors.first ?? "未发现有效节点链接"
            statusBanner = "\(sourceLabel)导入失败: \(reason)"
        }
    }

    public func importFromClipboard() {
        #if canImport(UIKit)
        let text = UIPasteboard.general.string ?? ""
        #else
        let text = ""
        #endif
        importFromRawText(text, sourceLabel: "剪贴板")
    }

    public func importFromQRCodeImageData(_ data: Data) {
        #if canImport(UIKit)
        guard let image = UIImage(data: data), let cgImage = image.cgImage else {
            statusBanner = "无法读取所选图片"
            return
        }
        do {
            let payloads = try OfflineQRToolkit.decodeQRPayloads(from: cgImage)
            if payloads.isEmpty {
                statusBanner = "图片中未识别到二维码"
            } else {
                importFromRawText(payloads.joined(separator: "\n"), sourceLabel: "相册二维码")
            }
        } catch {
            statusBanner = "离线二维码识别失败: \(error.localizedDescription)"
        }
        #endif
    }

    public func testAllNodesLatency() async {
        isBusy = true
        defer { isBusy = false }
        for idx in nodes.indices {
            if nodes[idx].isPlaceholder {
                nodes[idx].latencyMs = nil
                continue
            }
            let ms = await UserTriggeredDiagnostics.testTCPPing(
                host: nodes[idx].server,
                port: nodes[idx].port
            )
            nodes[idx].latencyMs = ms
        }
        nodes.sort { ($0.latencyMs ?? 999_999) < ($1.latencyMs ?? 999_999) }
        persistState()
        statusBanner = "批量 TCP 测速完成并按延迟排序"
    }

    public func runDnsAntiLeakCheck() async {
        isBusy = true
        defer { isBusy = false }
        let report = await UserTriggeredDiagnostics.runDnsAntiLeakCheck(settings: settings)
        dnsReport = report
        statusBanner = report.passed ? "DNS 防泄漏检测通过" : "DNS 防泄漏检测发现风险"
    }

    public func runExitIPCheck() async {
        isBusy = true
        defer { isBusy = false }
        do {
            let report = try await UserTriggeredDiagnostics.checkExitIP()
            exitIPReport = report
            statusBanner = "当前出口 IP: \(report.ipAddress) (\(report.latencyMs) ms)"
        } catch {
            statusBanner = "出口 IP 检测失败: \(error.localizedDescription)"
        }
    }

    public func exportEncryptedBackup(passphrase: String) -> String? {
        guard passphrase.count >= 6 else {
            statusBanner = "备份口令至少需要 6 位字符"
            return nil
        }
        do {
            let snapshot = AviqoStateSnapshot(settings: settings, nodes: nodes)
            let plaintext = try JSONEncoder().encode(snapshot)
            let encrypted = try vault.encryptBackup(plaintext: plaintext, passphrase: passphrase)
            statusBanner = "已生成跨平台 AES-256-GCM 加密备份（可导入 Win/Mac/Android）"
            return String(data: encrypted, encoding: .utf8)
        } catch {
            statusBanner = "加密备份失败: \(error.localizedDescription)"
            return nil
        }
    }

    public func restoreEncryptedBackup(jsonText: String, passphrase: String) {
        guard let data = jsonText.data(using: .utf8) else { return }
        do {
            let plaintext = try vault.decryptBackup(envelopeData: data, passphrase: passphrase)
            let snapshot = try JSONDecoder().decode(AviqoStateSnapshot.self, from: plaintext)
            self.settings = snapshot.settings
            self.nodes = snapshot.nodes
            persistState()
            statusBanner = "已从跨平台加密备份恢复 \(snapshot.nodes.count) 个节点"
        } catch {
            statusBanner = "恢复失败: \(error.localizedDescription)"
        }
    }

    public func refreshCrashReports() {
        crashReports = LocalCrashLogger.shared.listReports()
    }

    public func openCrashReport(_ entry: CrashLogEntry) {
        selectedCrashContent = LocalCrashLogger.shared.readReport(entry)
    }

    public func writeTestDiagnosticLog() {
        _ = LocalCrashLogger.shared.recordDiagnosticNote(
            "用户手动写入本地诊断快照（节点数: \(nodes.count)，KillSwitch: \(settings.killSwitchEnabled)）"
        )
        refreshCrashReports()
        statusBanner = "已写入本地诊断日志（绝不上传）"
    }

    public func clearCrashReports() {
        LocalCrashLogger.shared.clearAllReports()
        selectedCrashContent = ""
        refreshCrashReports()
        statusBanner = "已清空全部本地崩溃日志"
    }
}
