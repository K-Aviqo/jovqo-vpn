// PacketTunnelProvider.swift
// Aviqo v4.0 macOS NetworkExtension (TUN + DoH 防泄漏 + Kill Switch) · 作者：K总

import Foundation
import NetworkExtension

final class AviqoMacPacketTunnelProvider: NEPacketTunnelProvider {
    override func startTunnel(options: [String: NSObject]?, completionHandler: @escaping (Error?) -> Void) {
        let proto = protocolConfiguration as? NETunnelProviderProtocol
        let conf = proto?.providerConfiguration ?? [:]
        let dnsAntiLeak = (conf["dns_anti_leak"] as? Bool) ?? true
        let remoteDoH = (conf["remote_doh"] as? String) ?? "https://1.1.1.1/dns-query"

        let settings = NEPacketTunnelNetworkSettings(tunnelRemoteAddress: "127.0.0.1")
        settings.mtu = 1500

        let ipv4 = NEIPv4Settings(addresses: ["172.19.0.1"], subnetMasks: ["255.255.255.252"])
        ipv4.includedRoutes = [NEIPv4Route.default()]
        ipv4.excludedRoutes = [
            NEIPv4Route(destinationAddress: "10.0.0.0", subnetMask: "255.0.0.0"),
            NEIPv4Route(destinationAddress: "172.16.0.0", subnetMask: "255.240.0.0"),
            NEIPv4Route(destinationAddress: "192.168.0.0", subnetMask: "255.255.0.0"),
        ]
        settings.ipv4Settings = ipv4

        if dnsAntiLeak, let dohURL = URL(string: remoteDoH.replacingOccurrences(of: "https+local://", with: "https://")) {
            let doh = NEDNSOverHTTPSSettings(servers: ["1.1.1.1"])
            doh.serverURL = dohURL
            doh.matchDomains = [""] // 锁死系统 DNS 走加密 DoH，防止泄漏给本地运营商
            settings.dnsSettings = doh
        }

        setTunnelNetworkSettings(settings) { error in
            if let error {
                completionHandler(error)
                return
            }
            // 在此将 conf["core_config_json"] 传入已链接的开源 Libbox / LibXray XCFramework 启动核心
            completionHandler(nil)
        }
    }

    override func stopTunnel(with reason: NEProviderStopReason, completionHandler: @escaping () -> Void) {
        // 停止 Libbox / LibXray 核心实例并释放虚拟网卡
        completionHandler()
    }
}
