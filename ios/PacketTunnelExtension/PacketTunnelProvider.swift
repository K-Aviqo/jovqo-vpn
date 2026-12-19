// PacketTunnelProvider.swift
// Aviqo v4.1 for iOS — Author: K总
// NEPacketTunnelProvider extension supporting:
// - Full-device TUN routing + iOS includeAllNetworks Kill Switch
// - NEDNSOverHTTPSSettings encrypted DoH DNS anti-leak lock
// - App Group shared core config (LibXray / Libbox XCFramework integration hook)
// - Local-only crash logging, ZERO telemetry.

import Foundation
import NetworkExtension
import os.log

public final class PacketTunnelProvider: NEPacketTunnelProvider {
    private let logger = Logger(subsystem: "com.k.aviqo.ios.tunnel", category: "PacketTunnel")
    private var activeEngine: String = "xray"

    public override func startTunnel(
        options: [String: NSObject]?,
        completionHandler: @escaping (Error?) -> Void
    ) {
        let providerConfig = (protocolConfiguration as? NETunnelProviderProtocol)?.providerConfiguration ?? [:]
        let dnsAntiLeak = (options?["dnsAntiLeak"] as? NSNumber)?.boolValue
            ?? (providerConfig["dnsAntiLeak"] as? Bool) ?? true
        let remoteDoH = (options?["remoteDoH"] as? String)
            ?? (providerConfig["remoteDoH"] as? String)
            ?? "https://1.1.1.1/dns-query"
        let socksPort = (providerConfig["socksPort"] as? Int) ?? 10808
        _ = socksPort // used by core inbound once AviqoCoreLib is integrated
        let httpPort = (providerConfig["httpPort"] as? Int) ?? 10809
        activeEngine = (options?["engine"] as? String) ?? "xray"

        let settings = NEPacketTunnelNetworkSettings(tunnelRemoteAddress: "198.18.0.1")
        settings.mtu = 1400

        // IPv4 TUN address & default route
        let ipv4 = NEIPv4Settings(addresses: ["198.18.0.2"], subnetMasks: ["255.255.255.0"])
        ipv4.includedRoutes = [NEIPv4Route.default()]
        // Exclude RFC1918 local networks so AirDrop / LAN printers remain reachable when enabled
        ipv4.excludedRoutes = [
            NEIPv4Route(destinationAddress: "127.0.0.0", subnetMask: "255.0.0.0"),
            NEIPv4Route(destinationAddress: "10.0.0.0", subnetMask: "255.0.0.0"),
            NEIPv4Route(destinationAddress: "172.16.0.0", subnetMask: "255.240.0.0"),
            NEIPv4Route(destinationAddress: "192.168.0.0", subnetMask: "255.255.0.0")
        ]
        settings.ipv4Settings = ipv4

        // DNS Anti-Leak: bind encrypted DoH inside the tunnel with matchDomains = [""]
        // so iOS sends ALL DNS queries strictly through the encrypted tunnel resolver.
        if dnsAntiLeak, let dohURL = URL(string: remoteDoH) {
            let dohSettings = NEDNSOverHTTPSSettings(servers: ["1.1.1.1", "1.0.0.1"])
            dohSettings.serverURL = dohURL
            dohSettings.matchDomains = [""]
            settings.dnsSettings = dohSettings
        } else {
            let dns = NEDNSSettings(servers: ["198.18.0.1"])
            dns.matchDomains = [""]
            settings.dnsSettings = dns
        }

        // Also expose local HTTP/SOCKS proxy settings inside the tunnel for apps honoring NEProxySettings
        let proxySettings = NEProxySettings()
        proxySettings.httpEnabled = true
        proxySettings.httpServer = NEProxyServer(address: "127.0.0.1", port: httpPort)
        proxySettings.httpsEnabled = true
        proxySettings.httpsServer = NEProxyServer(address: "127.0.0.1", port: httpPort)
        proxySettings.excludeSimpleHostnames = true
        proxySettings.exceptionList = ["localhost", "127.0.0.1", "*.local"]
        settings.proxySettings = proxySettings

        setTunnelNetworkSettings(settings) { [weak self] error in
            guard let self else {
                completionHandler(error)
                return
            }
            if let error {
                self.logger.error("Aviqo setTunnelNetworkSettings failed: \(error.localizedDescription)")
                completionHandler(error)
                return
            }

            // Load rendered core config from options or App Group container
            let configJSON = (options?["configJSON"] as? String) ?? self.loadConfigFromAppGroup()
            guard let configJSON, !configJSON.isEmpty else {
                let missingErr = NSError(
                    domain: "com.k.aviqo.ios.tunnel",
                    code: 1001,
                    userInfo: [NSLocalizedDescriptionKey: "未找到内核配置文件，请回到 Aviqo 主程序重新连接"]
                )
                completionHandler(missingErr)
                return
            }

            // Aviqo Core integration point:
            // Link `AviqoCore.xcframework` (Aviqo Core, based on Xray MPL-2.0; sing-box
            // for Hysteria2/TUIC) here and start it with `configJSON` + TUN fd.
            // Keep extension memory below iOS's 50 MB NetworkExtension Jetsam ceiling
            // (GOGC=20 / GOMEMLIMIT=30MiB).
            #if canImport(AviqoCoreLib)
            // TODO(core): start Aviqo Core with configJSON, then completionHandler(nil)
            // only after the core reports it is actually forwarding traffic.
            let notWired = NSError(
                domain: "com.k.aviqo.ios.tunnel",
                code: 1003,
                userInfo: [NSLocalizedDescriptionKey: "Aviqo Core 内核库已链接但启动代码未接通"]
            )
            completionHandler(notWired)
            #else
            // Honest failure: without the core library there is no real tunnel.
            // Never report success here — a fake "connected" state is worse than an error.
            self.logger.error("Aviqo Core library not integrated; refusing fake tunnel start")
            let noCore = NSError(
                domain: "com.k.aviqo.ios.tunnel",
                code: 1002,
                userInfo: [NSLocalizedDescriptionKey: "Aviqo Core 内核未集成：需 Apple Developer NetworkExtension 签名 + 内核库，暂不能真连接"]
            )
            completionHandler(noCore)
            #endif
        }
    }

    public override func stopTunnel(
        with reason: NEProviderStopReason,
        completionHandler: @escaping () -> Void
    ) {
        logger.notice("Aviqo iOS tunnel stopping, reason=\(reason.rawValue)")
        // Stop LibXray / Libbox core cleanly here before calling completionHandler()
        completionHandler()
    }

    public override func handleAppMessage(
        _ messageData: Data,
        completionHandler: ((Data?) -> Void)?
    ) {
        // Traffic counters come from the core once integrated; until then report
        // coreIntegrated=false with zero bytes so the UI shows "no data", not fakes.
        let reply = Data("{\"status\":\"ok\",\"engine\":\"\(activeEngine)\",\"uploadBytes\":0,\"downloadBytes\":0,\"coreIntegrated\":false}".utf8)
        completionHandler?(reply)
    }

    private func loadConfigFromAppGroup() -> String? {
        guard let groupURL = FileManager.default.containerURL(
            forSecurityApplicationGroupIdentifier: "group.com.k.aviqo"
        ) else {
            return nil
        }
        let fileURL = groupURL.appendingPathComponent("runtime_core_config.json")
        guard let data = try? Data(contentsOf: fileURL),
              let dict = try? JSONSerialization.jsonObject(with: data) as? [String: String] else {
            return nil
        }
        if let eng = dict["engine"] {
            activeEngine = eng
        }
        return dict["config"]
    }
}
