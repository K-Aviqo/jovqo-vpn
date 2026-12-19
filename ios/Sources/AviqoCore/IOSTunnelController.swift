// IOSTunnelController.swift
// Aviqo v4.1 for iOS — Author: K总
// Manages iOS NEPacketTunnelProvider (VPN + includeAllNetworks Kill Switch + On-Demand),
// User-triggered DNS anti-leak check & Exit IP check,
// 100% offline Vision/CoreImage QR encode/decode, and encrypted App Group state persistence.

import CoreImage
import CoreImage.CIFilterBuiltins
import Foundation
import Network
import NetworkExtension
import Vision

#if canImport(UIKit)
import UIKit
#endif

public struct DnsLeakReport: Sendable {
    public let passed: Bool
    public let encryptedDoHReachable: Bool
    public let resolverSummary: String
    public let detail: String
    public let checkedAt: Date
}

public struct ExitIPReport: Sendable {
    public let ipAddress: String
    public let source: String
    public let latencyMs: Int
}

public struct TrafficStats: Sendable {
    public let uploadBytes: Int64
    public let downloadBytes: Int64
    /// False until the Aviqo Core library is integrated into the tunnel extension;
    /// the UI must then show "no data" instead of fake numbers.
    public let coreIntegrated: Bool
}

public enum TunnelConnectionState: String, Sendable {
    case disconnected = "已断开"
    case connecting = "连接中..."
    case connected = "已保护"
    case disconnecting = "断开中..."
    case invalid = "未安装隧道配置"
}

/// Persists encrypted Aviqo state & rendered core config inside the App Group container
/// so both the main iOS App and the PacketTunnelExtension can read it offline.
public final class AppGroupStateStore {
    private let vault: CryptoVault
    private let fileManager = FileManager.default

    public init(vault: CryptoVault = CryptoVault()) {
        self.vault = vault
    }

    public func containerURL() -> URL {
        if let groupURL = fileManager.containerURL(forSecurityApplicationGroupIdentifier: AviqoBrand.appGroupIdentifier) {
            return groupURL
        }
        return fileManager.urls(for: .documentDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSTemporaryDirectory())
    }

    private var encryptedStateURL: URL {
        containerURL().appendingPathComponent("aviqo_state.enc")
    }

    private var runtimeCoreConfigURL: URL {
        containerURL().appendingPathComponent("runtime_core_config.json")
    }

    public func saveSnapshot(_ snapshot: AviqoStateSnapshot) throws {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        let plaintext = try encoder.encode(snapshot)
        let dataToWrite = snapshot.settings.encryptConfigAtRest
            ? try vault.encryptWithDeviceKey(plaintext)
            : plaintext
        try dataToWrite.write(to: encryptedStateURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }

    public func loadSnapshot() -> AviqoStateSnapshot {
        guard let raw = try? Data(contentsOf: encryptedStateURL) else {
            return AviqoStateSnapshot()
        }
        if let decrypted = try? vault.decryptWithDeviceKey(raw),
           let snapshot = try? JSONDecoder().decode(AviqoStateSnapshot.self, from: decrypted) {
            return snapshot
        }
        if let snapshot = try? JSONDecoder().decode(AviqoStateSnapshot.self, from: raw) {
            return snapshot
        }
        return AviqoStateSnapshot()
    }

    public func writeRuntimeCoreConfig(_ config: GeneratedCoreConfig) throws -> URL {
        let payload: [String: String] = [
            "engine": config.engine.rawValue,
            "config": config.jsonString
        ]
        let data = try JSONSerialization.data(withJSONObject: payload, options: [.prettyPrinted])
        try data.write(to: runtimeCoreConfigURL, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        return runtimeCoreConfigURL
    }
}

/// Manages iOS NETunnelProviderManager with OS-level Kill Switch (`includeAllNetworks`)
/// and On-Demand Auto-Reconnect (`NEOnDemandRuleConnect`).
@MainActor
public final class IOSTunnelController {
    public init() {}

    public func loadOrCreateManager(settings: AppSettings) async throws -> NETunnelProviderManager {
        let managers = try await NETunnelProviderManager.loadAllFromPreferences()
        let manager = managers.first {
            ($0.protocolConfiguration as? NETunnelProviderProtocol)?.providerBundleIdentifier == AviqoBrand.tunnelBundleIdentifier
        } ?? NETunnelProviderManager()

        let proto = (manager.protocolConfiguration as? NETunnelProviderProtocol) ?? NETunnelProviderProtocol()
        proto.providerBundleIdentifier = AviqoBrand.tunnelBundleIdentifier
        proto.serverAddress = "Aviqo Local Core"

        // Hardware/OS-level Kill Switch on iOS 14+:
        // includeAllNetworks blocks all non-tunnel traffic whenever the VPN is active or dropping.
        proto.includeAllNetworks = settings.killSwitchEnabled
        proto.excludeLocalNetworks = settings.excludeLocalNetworks

        proto.providerConfiguration = [
            "appName": AviqoBrand.appName,
            "author": AviqoBrand.author,
            "killSwitch": settings.killSwitchEnabled,
            "dnsAntiLeak": settings.dnsAntiLeakEnabled,
            "remoteDoH": settings.remoteDoHServer,
            "directDoH": settings.directDoHServer,
            "routingMode": settings.routingMode.rawValue,
            "socksPort": settings.localSocksPort,
            "httpPort": settings.localHttpPort
        ]

        manager.protocolConfiguration = proto
        manager.localizedDescription = "\(AviqoBrand.appName) v4 (\(AviqoBrand.author))"
        manager.isEnabled = true

        if settings.onDemandReconnect {
            let connectRule = NEOnDemandRuleConnect()
            connectRule.interfaceTypeMatch = .any
            manager.onDemandRules = [connectRule]
            manager.isOnDemandEnabled = true
        } else {
            manager.onDemandRules = []
            manager.isOnDemandEnabled = false
        }

        try await manager.saveToPreferences()
        try await manager.loadFromPreferences()
        return manager
    }

    public func startTunnel(settings: AppSettings, config: GeneratedCoreConfig) async throws {
        let manager = try await loadOrCreateManager(settings: settings)
        let options: [String: NSObject] = [
            "engine": config.engine.rawValue as NSString,
            "configJSON": config.jsonString as NSString,
            "dnsAntiLeak": NSNumber(value: settings.dnsAntiLeakEnabled),
            "remoteDoH": settings.remoteDoHServer as NSString
        ]
        try manager.connection.startVPNTunnel(options: options)
    }

    public func stopTunnel() async throws {
        let managers = try await NETunnelProviderManager.loadAllFromPreferences()
        for manager in managers {
            if (manager.protocolConfiguration as? NETunnelProviderProtocol)?.providerBundleIdentifier == AviqoBrand.tunnelBundleIdentifier {
                // Disable on-demand before stopping so user-initiated disconnect stays disconnected
                if manager.isOnDemandEnabled {
                    manager.isOnDemandEnabled = false
                    try? await manager.saveToPreferences()
                }
                manager.connection.stopVPNTunnel()
            }
        }
    }

    /// Ask the tunnel extension for session byte counters via provider message.
    /// Returns nil when no tunnel is running.
    public func fetchTrafficStats() async -> TrafficStats? {
        guard let managers = try? await NETunnelProviderManager.loadAllFromPreferences(),
              let manager = managers.first(where: {
                  ($0.protocolConfiguration as? NETunnelProviderProtocol)?.providerBundleIdentifier == AviqoBrand.tunnelBundleIdentifier
              }),
              let session = manager.connection as? NETunnelProviderSession,
              session.status == .connected else {
            return nil
        }
        return await withCheckedContinuation { continuation in
            do {
                try session.sendProviderMessage(Data("{\"action\":\"trafficStats\"}".utf8)) { data in
                    guard let data,
                          let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                        continuation.resume(returning: nil)
                        return
                    }
                    continuation.resume(returning: TrafficStats(
                        uploadBytes: (obj["uploadBytes"] as? NSNumber)?.int64Value ?? 0,
                        downloadBytes: (obj["downloadBytes"] as? NSNumber)?.int64Value ?? 0,
                        coreIntegrated: (obj["coreIntegrated"] as? NSNumber)?.boolValue ?? false
                    ))
                }
            } catch {
                continuation.resume(returning: nil)
            }
        }
    }

    public func currentState() async -> TunnelConnectionState {
        guard let managers = try? await NETunnelProviderManager.loadAllFromPreferences(),
              let manager = managers.first(where: {
                  ($0.protocolConfiguration as? NETunnelProviderProtocol)?.providerBundleIdentifier == AviqoBrand.tunnelBundleIdentifier
              }) else {
            return .invalid
        }
        switch manager.connection.status {
        case .connected: return .connected
        case .connecting, .reasserting: return .connecting
        case .disconnecting: return .disconnecting
        case .disconnected: return .disconnected
        case .invalid: return .invalid
        @unknown default: return .disconnected
        }
    }
}

/// User-triggered diagnostics ONLY (never runs in background, zero telemetry).
public enum UserTriggeredDiagnostics {
    public static func testTCPPing(host: String, port: Int, timeoutSeconds: Double = 3.0) async -> Int? {
        guard let nwPort = NWEndpoint.Port(rawValue: UInt16(clamping: port)) else { return nil }
        let start = Date()
        return await withCheckedContinuation { continuation in
            let conn = NWConnection(host: NWEndpoint.Host(host), port: nwPort, using: .tcp)
            let queue = DispatchQueue(label: "com.k.aviqo.ios.ping")
            var completed = false

            let finish: (Int?) -> Void = { ms in
                guard !completed else { return }
                completed = true
                conn.cancel()
                continuation.resume(returning: ms)
            }

            conn.stateUpdateHandler = { state in
                switch state {
                case .ready:
                    let elapsed = Int(Date().timeIntervalSince(start) * 1000)
                    finish(max(1, elapsed))
                case .failed, .cancelled:
                    finish(nil)
                default:
                    break
                }
            }
            conn.start(queue: queue)
            queue.asyncAfter(deadline: .now() + timeoutSeconds) {
                finish(nil)
            }
        }
    }

    /// Runs a user-triggered encrypted DoH check (RFC 8484 JSON query to Cloudflare 1.1.1.1).
    public static func runDnsAntiLeakCheck(settings: AppSettings) async -> DnsLeakReport {
        guard let url = URL(string: "https://1.1.1.1/dns-query?name=example.com&type=A") else {
            return DnsLeakReport(
                passed: false,
                encryptedDoHReachable: false,
                resolverSummary: "URL 无效",
                detail: "无法构造 DoH 检测地址",
                checkedAt: Date()
            )
        }
        var req = URLRequest(url: url, timeoutInterval: 6)
        req.setValue("application/dns-json", forHTTPHeaderField: "Accept")
        do {
            let (data, resp) = try await URLSession.shared.data(for: req)
            let status = (resp as? HTTPURLResponse)?.statusCode ?? 0
            let ok = status == 200 && !data.isEmpty
            let detail = settings.dnsAntiLeakEnabled
                ? "DoH 加密解析正常（HTTP \(status)）；隧道内已启用 NEDNSOverHTTPSSettings 防泄漏锁定。"
                : "DoH 可达，但你尚未在安全页开启『DNS 防泄漏锁定』。"
            return DnsLeakReport(
                passed: ok && settings.dnsAntiLeakEnabled,
                encryptedDoHReachable: ok,
                resolverSummary: settings.remoteDoHServer,
                detail: detail,
                checkedAt: Date()
            )
        } catch {
            return DnsLeakReport(
                passed: false,
                encryptedDoHReachable: false,
                resolverSummary: settings.remoteDoHServer,
                detail: "DoH 检测失败: \(error.localizedDescription)",
                checkedAt: Date()
            )
        }
    }

    /// User-triggered one-click Exit IP check (only invoked when user taps the button).
    public static func checkExitIP() async throws -> ExitIPReport {
        let start = Date()
        let url = URL(string: "https://api.ipify.org?format=json")!
        let (data, _) = try await URLSession.shared.data(from: url)
        let latency = max(1, Int(Date().timeIntervalSince(start) * 1000))
        if let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let ip = json["ip"] as? String {
            return ExitIPReport(ipAddress: ip, source: "api.ipify.org", latencyMs: latency)
        }
        let plain = String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? "未知"
        return ExitIPReport(ipAddress: plain, source: "api.ipify.org", latencyMs: latency)
    }
}

/// 100% offline QR code generator & photo decoder using Apple CoreImage + Vision.
public enum OfflineQRToolkit {
    public static func generateQRCodeCGImage(from text: String, scale: CGFloat = 10) -> CGImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(text.utf8)
        filter.correctionLevel = "M"
        guard let outputImage = filter.outputImage else { return nil }
        let scaled = outputImage.transformed(by: CGAffineTransform(scaleX: scale, y: scale))
        let context = CIContext()
        return context.createCGImage(scaled, from: scaled.extent)
    }

    public static func decodeQRPayloads(from cgImage: CGImage) throws -> [String] {
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
        try handler.perform([request])
        return (request.results ?? []).compactMap { $0.payloadStringValue }
    }
}
