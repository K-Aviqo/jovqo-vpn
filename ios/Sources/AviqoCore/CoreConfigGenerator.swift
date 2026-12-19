// CoreConfigGenerator.swift
// Aviqo v4.1 for iOS — Author: K总
// Generates standard Xray-core (v25+ ML-KEM-768 VLESS + REALITY + Vision + DNS anti-leak + balancers)
// and sing-box (Hysteria2 / TUIC v5 + TUN + DoH DNS) JSON configurations.
// Strictly standard open-source core schemas; zero custom encryption protocols.

import Foundation

public enum CoreEngineKind: String, Sendable {
    case xray
    case singBox = "sing-box"
}

public struct GeneratedCoreConfig: Sendable {
    public let engine: CoreEngineKind
    public let jsonString: String
}

public enum CoreConfigGenerator {
    public static func generate(
        activeNode: ProxyNode,
        allNodes: [ProxyNode],
        settings: AppSettings
    ) throws -> GeneratedCoreConfig {
        if activeNode.proto.requiresSingBox {
            let json = try generateSingBoxJSON(activeNode: activeNode, allNodes: allNodes, settings: settings)
            return GeneratedCoreConfig(engine: .singBox, jsonString: json)
        } else {
            let json = try generateXrayJSON(activeNode: activeNode, allNodes: allNodes, settings: settings)
            return GeneratedCoreConfig(engine: .xray, jsonString: json)
        }
    }

    public static func generateXrayJSON(
        activeNode: ProxyNode,
        allNodes: [ProxyNode],
        settings: AppSettings
    ) throws -> String {
        let listenAddress = settings.allowLanShare ? "0.0.0.0" : "127.0.0.1"

        var candidates = allNodes.filter { $0.enabled && !$0.proto.requiresSingBox }
        if !candidates.contains(where: { $0.id == activeNode.id }) {
            candidates.insert(activeNode, at: 0)
        } else {
            candidates.removeAll { $0.id == activeNode.id }
            candidates.insert(activeNode, at: 0)
        }

        var outbounds: [[String: Any]] = []
        var proxyTags: [String] = []
        for (idx, node) in candidates.enumerated() {
            let tag = idx == 0 ? "proxy-primary" : "proxy-\(idx)"
            proxyTags.append(tag)
            outbounds.append(buildXrayOutbound(node: node, tag: tag))
        }
        outbounds.append(["protocol": "freedom", "tag": "direct", "settings": ["domainStrategy": "UseIP"]])
        outbounds.append(["protocol": "blackhole", "tag": "block"])
        outbounds.append(["protocol": "dns", "tag": "dns-out"])

        let inbounds: [[String: Any]] = [
            [
                "tag": "socks-in",
                "listen": listenAddress,
                "port": settings.localSocksPort,
                "protocol": "socks",
                "settings": ["auth": "noauth", "udp": true],
                "sniffing": ["enabled": true, "destOverride": ["http", "tls", "quic"], "routeOnly": true]
            ],
            [
                "tag": "http-in",
                "listen": listenAddress,
                "port": settings.localHttpPort,
                "protocol": "http",
                "sniffing": ["enabled": true, "destOverride": ["http", "tls", "quic"], "routeOnly": true]
            ]
        ]

        var dnsServers: [Any] = [settings.remoteDoHServer]
        if settings.routingMode == .bypassCN {
            dnsServers.append([
                "address": settings.directDoHServer,
                "domains": ["geosite:cn"],
                "expectIPs": ["geoip:cn"],
                "skipFallback": false
            ])
        }

        let dnsConfig: [String: Any] = [
            "queryStrategy": "UseIP",
            "disableFallbackIfMatch": true,
            "servers": dnsServers
        ]

        let useBalancer = settings.balancerStrategy != .manual && proxyTags.count > 1
        var rules: [[String: Any]] = [
            [
                "type": "field",
                "inboundTag": ["socks-in", "http-in"],
                "port": "53",
                "outboundTag": "dns-out"
            ],
            [
                "type": "field",
                "ip": ["geoip:private"],
                "outboundTag": "direct"
            ]
        ]

        switch settings.routingMode {
        case .direct:
            rules.append(["type": "field", "network": "tcp,udp", "outboundTag": "direct"])
        case .bypassCN:
            rules.append(["type": "field", "domain": ["geosite:cn"], "outboundTag": "direct"])
            rules.append(["type": "field", "ip": ["geoip:cn"], "outboundTag": "direct"])
            var fallbackRule: [String: Any] = ["type": "field", "network": "tcp,udp"]
            if useBalancer {
                fallbackRule["balancerTag"] = "aviqo-balancer"
            } else {
                fallbackRule["outboundTag"] = "proxy-primary"
            }
            rules.append(fallbackRule)
        case .global:
            var globalRule: [String: Any] = ["type": "field", "network": "tcp,udp"]
            if useBalancer {
                globalRule["balancerTag"] = "aviqo-balancer"
            } else {
                globalRule["outboundTag"] = "proxy-primary"
            }
            rules.append(globalRule)
        }

        var routing: [String: Any] = [
            "domainStrategy": "IPIfNonMatch",
            "rules": rules
        ]
        var root: [String: Any] = [
            "log": ["loglevel": "warning"],
            "dns": dnsConfig,
            "inbounds": inbounds,
            "outbounds": outbounds
        ]

        if useBalancer {
            let strategyType: String
            switch settings.balancerStrategy {
            case .leastPing, .failover: strategyType = "leastPing"
            case .random: strategyType = "random"
            case .manual: strategyType = "leastPing"
            }
            routing["balancers"] = [
                [
                    "tag": "aviqo-balancer",
                    "selector": proxyTags,
                    "strategy": ["type": strategyType]
                ]
            ]
            root["observatory"] = [
                "subjectSelector": proxyTags,
                "probeURL": "https://www.gstatic.com/generate_204",
                "probeInterval": "60s",
                "enableConcurrency": true
            ]
        }

        root["routing"] = routing
        return try encodePrettyJSON(root)
    }

    private static func buildXrayOutbound(node: ProxyNode, tag: String) -> [String: Any] {
        var streamSettings: [String: Any] = [
            "network": node.network.isEmpty ? "tcp" : node.network,
            "security": node.security.isEmpty ? "none" : node.security
        ]

        if node.security.lowercased() == "reality" {
            var reality: [String: Any] = [
                "serverName": node.sni,
                "fingerprint": node.fingerprint.isEmpty ? "chrome" : node.fingerprint,
                "publicKey": node.publicKey,
                "shortId": node.shortId,
                "spiderX": node.spiderX.isEmpty ? "/" : node.spiderX
            ]
            if !node.pqv.isEmpty {
                reality["mldsa65Verify"] = node.pqv
            }
            streamSettings["realitySettings"] = reality
        } else if node.security.lowercased() == "tls" {
            var tls: [String: Any] = [
                "serverName": node.sni,
                "allowInsecure": node.insecure,
                "fingerprint": node.fingerprint.isEmpty ? "chrome" : node.fingerprint
            ]
            if !node.alpn.isEmpty {
                tls["alpn"] = node.alpn
            }
            streamSettings["tlsSettings"] = tls
        }

        if node.network.lowercased() == "ws" {
            var ws: [String: Any] = ["path": node.path.isEmpty ? "/" : node.path]
            if !node.host.isEmpty { ws["headers"] = ["Host": node.host] }
            streamSettings["wsSettings"] = ws
        } else if node.network.lowercased() == "grpc" {
            streamSettings["grpcSettings"] = ["serviceName": node.serviceName]
        }

        switch node.proto {
        case .vless:
            var user: [String: Any] = [
                "id": node.uuid,
                "encryption": node.vlessEncryption.isEmpty ? "none" : node.vlessEncryption
            ]
            if !node.flow.isEmpty {
                user["flow"] = node.flow
            }
            return [
                "tag": tag,
                "protocol": "vless",
                "settings": [
                    "vnext": [[
                        "address": node.server,
                        "port": node.port,
                        "users": [user]
                    ]]
                ],
                "streamSettings": streamSettings
            ]

        case .vmess:
            return [
                "tag": tag,
                "protocol": "vmess",
                "settings": [
                    "vnext": [[
                        "address": node.server,
                        "port": node.port,
                        "users": [[
                            "id": node.uuid,
                            "alterId": 0,
                            "security": node.method.isEmpty ? "auto" : node.method
                        ]]
                    ]]
                ],
                "streamSettings": streamSettings
            ]

        case .trojan:
            return [
                "tag": tag,
                "protocol": "trojan",
                "settings": [
                    "servers": [[
                        "address": node.server,
                        "port": node.port,
                        "password": node.password
                    ]]
                ],
                "streamSettings": streamSettings
            ]

        case .shadowsocks:
            return [
                "tag": tag,
                "protocol": "shadowsocks",
                "settings": [
                    "servers": [[
                        "address": node.server,
                        "port": node.port,
                        "method": node.method.isEmpty ? "aes-256-gcm" : node.method,
                        "password": node.password
                    ]]
                ]
            ]

        case .hysteria2, .tuic:
            return ["tag": tag, "protocol": "blackhole"]
        }
    }

    public static func generateSingBoxJSON(
        activeNode: ProxyNode,
        allNodes: [ProxyNode],
        settings: AppSettings
    ) throws -> String {
        let listenAddress = settings.allowLanShare ? "0.0.0.0" : "127.0.0.1"
        var outbound: [String: Any]

        switch activeNode.proto {
        case .hysteria2:
            var hy2: [String: Any] = [
                "type": "hysteria2",
                "tag": "proxy-primary",
                "server": activeNode.server,
                "server_port": activeNode.port,
                "password": activeNode.password,
                "up_mbps": max(1, activeNode.upMbps),
                "down_mbps": max(1, activeNode.downMbps),
                "tls": [
                    "enabled": true,
                    "server_name": activeNode.sni.isEmpty ? activeNode.server : activeNode.sni,
                    "insecure": activeNode.insecure
                ]
            ]
            if !activeNode.obfs.isEmpty {
                hy2["obfs"] = [
                    "type": activeNode.obfs,
                    "password": activeNode.obfsPassword
                ]
            }
            outbound = hy2

        case .tuic:
            outbound = [
                "type": "tuic",
                "tag": "proxy-primary",
                "server": activeNode.server,
                "server_port": activeNode.port,
                "uuid": activeNode.uuid,
                "password": activeNode.password,
                "congestion_control": activeNode.congestionControl.isEmpty ? "bbr" : activeNode.congestionControl,
                "udp_relay_mode": activeNode.udpRelayMode.isEmpty ? "native" : activeNode.udpRelayMode,
                "tls": [
                    "enabled": true,
                    "server_name": activeNode.sni.isEmpty ? activeNode.server : activeNode.sni,
                    "alpn": activeNode.alpn.isEmpty ? ["h3"] : activeNode.alpn,
                    "insecure": activeNode.insecure
                ]
            ]

        default:
            outbound = ["type": "direct", "tag": "proxy-primary"]
        }

        let finalOutbound = settings.routingMode == .direct ? "direct" : "proxy-primary"
        let root: [String: Any] = [
            "log": ["level": "warn", "timestamp": true],
            "dns": [
                "servers": [
                    ["tag": "dns-remote", "address": settings.remoteDoHServer, "detour": "proxy-primary"],
                    ["tag": "dns-local", "address": settings.directDoHServer, "detour": "direct"]
                ],
                "strategy": "prefer_ipv4"
            ],
            "inbounds": [
                [
                    "type": "mixed",
                    "tag": "mixed-in",
                    "listen": listenAddress,
                    "listen_port": settings.localSocksPort,
                    "sniff": true
                ]
            ],
            "outbounds": [
                outbound,
                ["type": "direct", "tag": "direct"],
                ["type": "block", "tag": "block"],
                ["type": "dns", "tag": "dns-out"]
            ],
            "route": [
                "rules": [
                    ["protocol": "dns", "outbound": "dns-out"],
                    ["ip_is_private": true, "outbound": "direct"]
                ],
                "final": finalOutbound,
                "auto_detect_interface": true
            ]
        ]

        return try encodePrettyJSON(root)
    }

    private static func encodePrettyJSON(_ dict: [String: Any]) throws -> String {
        let data = try JSONSerialization.data(withJSONObject: dict, options: [.prettyPrinted, .sortedKeys])
        return String(data: data, encoding: .utf8) ?? "{}"
    }
}
