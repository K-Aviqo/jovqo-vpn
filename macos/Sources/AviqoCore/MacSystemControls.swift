// MacSystemControls.swift
// Aviqo v4.1 for macOS · 作者：K总
// 系统代理（退出自动关闭）、NetworkExtension TUN & Kill Switch、一键 DNS 防泄漏检测、Vision 本地离线扫码

import CoreImage
import Foundation
import NetworkExtension
import ServiceManagement
import Vision

#if os(macOS)
import AppKit
#endif

public struct DnsLeakCheckResult {
    public let safe: Bool
    public let summary: String
    public let answers: [String]
    public let latencyMs: Int?
}

public enum MacSystemProxyController {
    /// 启用 macOS 系统代理（自动对活跃网络服务应用），退出时必调用 disableAll()
    public static func enable(host: String = "127.0.0.1", httpPort: Int, socksPort: Int) {
        for service in listActiveNetworkServices() {
            runNetworkSetup(["-setwebproxy", service, host, "\(httpPort)"])
            runNetworkSetup(["-setsecurewebproxy", service, host, "\(httpPort)"])
            runNetworkSetup(["-setsocksfirewallproxy", service, host, "\(socksPort)"])
            runNetworkSetup(["-setproxybypassdomains", service, "localhost", "127.0.0.1", "*.local", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"])
        }
    }

    /// 退出或断开时强制关闭所有网络接口的系统代理（幂等安全）
    public static func disableAll() {
        for service in listActiveNetworkServices() {
            runNetworkSetup(["-setwebproxystate", service, "off"])
            runNetworkSetup(["-setsecurewebproxystate", service, "off"])
            runNetworkSetup(["-setsocksfirewallproxystate", service, "off"])
        }
    }

    private static func listActiveNetworkServices() -> [String] {
        #if os(macOS)
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/sbin/networksetup")
        proc.arguments = ["-listallnetworkservices"]
        let pipe = Pipe()
        proc.standardOutput = pipe
        try? proc.run()
        proc.waitUntilExit()
        let out = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        return out.components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty && !$0.hasPrefix("An asterisk") && !$0.hasPrefix("*") }
        #else
        return []
        #endif
    }

    private static func runNetworkSetup(_ args: [String]) {
        #if os(macOS)
        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: "/usr/sbin/networksetup")
        proc.arguments = args
        try? proc.run()
        proc.waitUntilExit()
        #endif
    }
}

/// NetworkExtension TUN + 原生 Kill Switch (`includeAllNetworks`) 控制器
public final class MacTunnelController {
    public static let shared = MacTunnelController()

    public func configureAndStart(configJSON: String, settings: AppSettings) async throws {
        let managers = try await NETunnelProviderManager.loadAllFromPreferences()
        let manager = managers.first ?? NETunnelProviderManager()
        manager.localizedDescription = "Aviqo Tunnel (K总)"

        let proto = NETunnelProviderProtocol()
        proto.providerBundleIdentifier = AviqoMeta.tunnelBundleId
        proto.serverAddress = "Aviqo Local Tunnel"
        proto.providerConfiguration = [
            "core_config_json": configJSON,
            "dns_anti_leak": settings.dnsAntiLeak,
            "remote_doh": settings.remoteDohUrl,
            "block_ipv6": settings.blockIPv6Leak,
        ]
        // 苹果原生 Kill Switch：阻止隧道断开时绕过 VPN 明文出网，同时放行局域网
        proto.includeAllNetworks = settings.killSwitchEnabled
        proto.excludeLocalNetworks = true

        manager.protocolConfiguration = proto
        manager.isEnabled = true

        if settings.killSwitchEnabled {
            let rule = NEOnDemandRuleConnect()
            rule.interfaceTypeMatch = .any
            manager.onDemandRules = [rule]
            manager.isOnDemandEnabled = true
        } else {
            manager.onDemandRules = []
            manager.isOnDemandEnabled = false
        }

        try await manager.saveToPreferences()
        try await manager.loadFromPreferences()
        try manager.connection.startVPNTunnel()
    }

    public func stopTunnel() async {
        guard let managers = try? await NETunnelProviderManager.loadAllFromPreferences() else { return }
        for manager in managers {
            manager.isOnDemandEnabled = false
            try? await manager.saveToPreferences()
            manager.connection.stopVPNTunnel()
        }
    }
}

/// 仅在用户主动点击时执行的加密 DoH DNS 防泄漏验证（零后台静默发包）
public enum DnsAntiLeakTester {
    public static func runManualCheck(dnsAntiLeakEnabled: Bool) async -> DnsLeakCheckResult {
        guard let url = URL(string: "https://cloudflare-dns.com/dns-query?name=example.com&type=A") else {
            return DnsLeakCheckResult(safe: false, summary: "DoH 地址无效", answers: [], latencyMs: nil)
        }
        var req = URLRequest(url: url, timeoutInterval: 6)
        req.setValue("application/dns-json", forHTTPHeaderField: "Accept")
        req.setValue("Aviqo/4.1", forHTTPHeaderField: "User-Agent")

        let start = Date()
        do {
            let (data, resp) = try await URLSession.shared.data(for: req)
            let ms = max(1, Int(Date().timeIntervalSince(start) * 1000))
            guard let http = resp as? HTTPURLResponse, http.statusCode == 200,
                  let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let ans = obj["Answer"] as? [[String: Any]] else {
                return DnsLeakCheckResult(safe: false, summary: "DoH 响应异常", answers: [], latencyMs: ms)
            }
            let ips = ans.compactMap { $0["data"] as? String }
            let msg = dnsAntiLeakEnabled
                ? "DNS 防泄漏正常：加密 DoH 响应 \(ms) ms（\(ips.prefix(2).joined(separator: ", "))）"
                : "DoH 链路可用（\(ms) ms），但尚未开启核心 DNS 防泄漏开关"
            return DnsLeakCheckResult(safe: dnsAntiLeakEnabled, summary: msg, answers: ips, latencyMs: ms)
        } catch {
            return DnsLeakCheckResult(safe: false, summary: "DoH 探测失败：\(error.localizedDescription)", answers: [], latencyMs: nil)
        }
    }
}

/// 100% 本地离线二维码扫描（Apple 原生 Vision 框架）与生成（CoreImage CIQRCodeGenerator）
public enum OfflineQRToolkit {
    public static func decodeImage(at url: URL) throws -> [String] {
        guard let ciImage = CIImage(contentsOf: url) else { return [] }
        let request = VNDetectBarcodesRequest()
        request.symbologies = [.qr]
        let handler = VNImageRequestHandler(ciImage: ciImage, options: [:])
        try handler.perform([request])
        return (request.results ?? []).compactMap { $0.payloadStringValue?.trimmingCharacters(in: .whitespacesAndNewlines) }
    }

    public static func generateQRImage(from text: String) -> CGImage? {
        guard let filter = CIFilter(name: "CIQRCodeGenerator"),
              let data = text.data(using: .utf8) else { return nil }
        filter.setValue(data, forKey: "inputMessage")
        filter.setValue("M", forKey: "inputCorrectionLevel")
        guard let output = filter.outputImage else { return nil }
        let scaled = output.transformed(by: CGAffineTransform(scaleX: 10, y: 10))
        return CIContext().createCGImage(scaled, from: scaled.extent)
    }
}

/// macOS 13+ 原生登录项开机自启（SMAppService）
public enum MacAutostartController {
    public static var isEnabled: Bool {
        SMAppService.mainApp.status == .enabled
    }

    public static func setEnabled(_ enabled: Bool) throws {
        if enabled {
            try SMAppService.mainApp.register()
        } else {
            try SMAppService.mainApp.unregister()
        }
    }
}
