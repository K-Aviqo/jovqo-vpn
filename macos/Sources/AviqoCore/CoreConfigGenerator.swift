// CoreConfigGenerator.swift
// Aviqo v4.1 · 作者：K总
// 生成标准 Xray-core（含 VLESS ML-KEM-768 / REALITY+Vision / 负载均衡 / 故障转移 / DoH DNS 防泄漏）与 sing-box JSON

import Foundation

public enum CoreConfigGenerator {
    public static func generateXrayConfig(
        node: ProxyNode,
        settings: AppSettings,
        poolNodes: [ProxyNode] = []
    ) throws -> String {
        let validPool = buildPool(primary: node, candidates: poolNodes, core: "xray", strategy: settings.poolStrategy)
        let useBalancer = validPool.count >= 2 && settings.routingMode != .direct

        var outbounds: [[String: Any]] = []
        if useBalancer {
            for (idx, item) in validPool.enumerated() {
                outbounds.append(buildXrayOutbound(item, tag: "proxy-\(idx)"))
            }
        } else {
            outbounds.append(buildXrayOutbound(node, tag: "proxy"))
        }

        let directOutbound: [String: Any] = [
            "tag": "direct",
            "protocol": "freedom",
            "settings": ["domainStrategy": settings.blockIPv6Leak ? "UseIPv4" : "UseIP"],
        ]
        let blockOutbound: [String: Any] = [
            "tag": "block",
            "protocol": "blackhole",
            "settings": ["response": ["type": "http"]],
        ]

        if settings.routingMode == .direct {
            outbounds = [directOutbound] + outbounds + [blockOutbound]
        } else {
            outbounds.append(contentsOf: [directOutbound, blockOutbound])
        }

        let listen = settings.lanShareEnabled ? "0.0.0.0" : "127.0.0.1"
        let hasAuth = settings.lanShareEnabled && !settings.lanAuthUser.isEmpty && !settings.lanAuthPass.isEmpty
        var socksSettings: [String: Any] = ["auth": hasAuth ? "password" : "noauth", "udp": true]
        var httpSettings: [String: Any] = ["allowTransparent": false]
        if hasAuth {
            let accts = [["user": settings.lanAuthUser, "pass": settings.lanAuthPass]]
            socksSettings["accounts"] = accts
            httpSettings["accounts"] = accts
        }

        let inbounds: [[String: Any]] = [
            [
                "tag": "socks-in",
                "listen": listen,
                "port": settings.socksPort,
                "protocol": "socks",
                "settings": socksSettings,
                "sniffing": ["enabled": true, "destOverride": ["http", "tls", "quic"], "routeOnly": true],
            ],
            [
                "tag": "api-in",
                "listen": "127.0.0.1",
                "port": settings.apiPort,
                "protocol": "dokodemo-door",
                "settings": ["address": "127.0.0.1"],
            ],
            [
                "tag": "http-in",
                "listen": listen,
                "port": settings.httpPort,
                "protocol": "http",
                "settings": httpSettings,
                "sniffing": ["enabled": true, "destOverride": ["http", "tls", "quic"], "routeOnly": true],
            ],
        ]

        var rules: [[String: Any]] = [
            ["type": "field", "inboundTag": ["api-in"], "outboundTag": "api"],
            ["type": "field", "domain": ["domain:localhost", "geosite:private"], "outboundTag": "direct"],
            ["type": "field", "ip": ["geoip:private"], "outboundTag": "direct"],
        ]
        if settings.routingMode == .bypassCN {
            rules.append(["type": "field", "domain": ["geosite:cn"], "outboundTag": "direct"])
            rules.append(["type": "field", "ip": ["geoip:cn"], "outboundTag": "direct"])
        }
        if useBalancer {
            rules.append(["type": "field", "network": "tcp,udp", "balancerTag": "proxy-pool"])
        }

        var routing: [String: Any] = [
            "domainStrategy": "IPIfNonMatch",
            "rules": rules,
        ]

        var root: [String: Any] = [
            "log": ["loglevel": "warning"],
            "stats": [String: Any](),
            "api": ["tag": "api", "services": ["StatsService"]],
            "policy": ["system": [
                "statsInboundUplink": true, "statsInboundDownlink": true,
                "statsOutboundUplink": true, "statsOutboundDownlink": true,
            ]],
            "inbounds": inbounds,
            "outbounds": outbounds,
            "routing": routing,
        ]

        if useBalancer {
            let strategyType = settings.poolStrategy == .failover ? "leastPing" : settings.balancerMode
            routing["balancers"] = [[
                "tag": "proxy-pool",
                "selector": ["proxy-"],
                "fallbackTag": "proxy-0",
                "strategy": ["type": strategyType],
            ]]
            root["routing"] = routing
            root["observatory"] = [
                "subjectSelector": ["proxy-"],
                "probeURL": "https://www.gstatic.com/generate_204",
                "probeInterval": "30s",
                "enableConcurrency": true,
            ]
        }

        if settings.dnsAntiLeak {
            var servers: [Any] = [settings.remoteDohUrl]
            if settings.routingMode == .bypassCN {
                servers.append([
                    "address": settings.directDnsServer,
                    "port": 53,
                    "domains": ["geosite:cn", "geosite:private"],
                    "expectIPs": ["geoip:cn"],
                ])
            }
            root["dns"] = [
                "servers": servers,
                "queryStrategy": settings.blockIPv6Leak ? "UseIPv4" : "UseIP",
            ]
        }

        let data = try JSONSerialization.data(withJSONObject: root, options: [.prettyPrinted, .sortedKeys])
        return String(data: data, encoding: .utf8) ?? "{}"
    }

    private static func buildXrayOutbound(_ node: ProxyNode, tag: String) -> [String: Any] {
        // Aviqo Core 已移除旧版 vnext/servers 嵌套格式，统一用扁平 settings
        switch node.protocol {
        case .vless:
            // 原生支持经典 encryption="none" 与 Xray v25+ 后量子 encryption="mlkem768x256plus.*"
            var settings: [String: Any] = [
                "address": node.address,
                "port": node.port,
                "id": node.uuid,
                "encryption": node.encryption.isEmpty ? "none" : node.encryption,
            ]
            // Vision flow 只适用于 tcp+reality/tls，ws/grpc 带 flow 会连不上
            if !node.flow.isEmpty && (node.network == "tcp" || node.network.isEmpty) {
                settings["flow"] = node.flow
            }
            return [
                "tag": tag,
                "protocol": "vless",
                "settings": settings,
                "streamSettings": buildStreamSettings(node),
            ]
        case .vmess:
            return [
                "tag": tag,
                "protocol": "vmess",
                "settings": [
                    "address": node.address, "port": node.port,
                    "id": node.uuid, "security": node.vmessSecurity,
                ],
                "streamSettings": buildStreamSettings(node),
            ]
        case .trojan:
            return [
                "tag": tag,
                "protocol": "trojan",
                "settings": ["address": node.address, "port": node.port, "password": node.password],
                "streamSettings": buildStreamSettings(node),
            ]
        case .shadowsocks:
            return [
                "tag": tag,
                "protocol": "shadowsocks",
                "settings": [
                    "address": node.address, "port": node.port,
                    "method": node.method, "password": node.password,
                ],
            ]
        default:
            return ["tag": tag, "protocol": "freedom"]
        }
    }

    private static func buildStreamSettings(_ node: ProxyNode) -> [String: Any] {
        var stream: [String: Any] = ["network": node.network, "security": node.security]
        if node.security == "reality" {
            var reality: [String: Any] = [
                "show": false,
                "fingerprint": node.fingerprint,
                "serverName": node.serverName,
                "publicKey": node.publicKey,
                "shortId": node.shortId,
                "spiderX": node.spiderX,
            ]
            if !node.pqv.isEmpty {
                reality["mldsa65Verify"] = node.pqv
            }
            stream["realitySettings"] = reality
        } else if node.security == "tls" {
            stream["tlsSettings"] = [
                "serverName": node.serverName.isEmpty ? node.address : node.serverName,
                "fingerprint": node.fingerprint,
                "allowInsecure": node.allowInsecure,
            ]
        }
        if node.network == "ws" {
            var ws: [String: Any] = ["path": node.wsPath.isEmpty ? "/" : node.wsPath]
            if !node.wsHost.isEmpty {
                ws["headers"] = ["Host": node.wsHost]
            }
            stream["wsSettings"] = ws
        } else if node.network == "grpc" {
            stream["grpcSettings"] = ["serviceName": node.grpcServiceName]
        }
        return stream
    }

    public static func generateSingBoxConfig(node: ProxyNode, settings: AppSettings) throws -> String {
        var outbound: [String: Any]
        if node.protocol == .hysteria2 {
            outbound = [
                "type": "hysteria2", "tag": "proxy",
                "server": node.address, "server_port": node.port,
                "password": node.password, "up_mbps": node.upMbps, "down_mbps": node.downMbps,
                "tls": ["enabled": true, "server_name": node.serverName.isEmpty ? node.address : node.serverName, "insecure": node.allowInsecure],
            ]
            if !node.obfs.isEmpty {
                outbound["obfs"] = ["type": node.obfs, "password": node.obfsPassword]
            }
        } else {
            outbound = [
                "type": "tuic", "tag": "proxy",
                "server": node.address, "server_port": node.port,
                "uuid": node.uuid, "password": node.password,
                "congestion_control": node.congestionControl,
                "udp_relay_mode": node.udpRelayMode,
                "tls": ["enabled": true, "server_name": node.serverName.isEmpty ? node.address : node.serverName, "alpn": ["h3"], "insecure": node.allowInsecure],
            ]
        }

        let root: [String: Any] = [
            "log": ["level": "warn"],
            "inbounds": [
                ["type": "socks", "tag": "socks-in", "listen": settings.lanShareEnabled ? "0.0.0.0" : "127.0.0.1", "listen_port": settings.socksPort, "sniff": true],
                ["type": "http", "tag": "http-in", "listen": settings.lanShareEnabled ? "0.0.0.0" : "127.0.0.1", "listen_port": settings.httpPort, "sniff": true],
            ],
            "outbounds": [outbound, ["type": "direct", "tag": "direct"], ["type": "block", "tag": "block"]],
            "dns": [
                "servers": [
                    ["tag": "remote-doh", "address": settings.remoteDohUrl.replacingOccurrences(of: "https+local://", with: "https://"), "detour": "proxy"],
                    ["tag": "local-cn", "address": settings.directDnsServer, "detour": "direct"],
                ],
                "final": "remote-doh",
                "strategy": settings.blockIPv6Leak ? "ipv4_only" : "prefer_ipv4",
            ],
            "route": [
                "rules": [["ip_is_private": true, "outbound": "direct"]],
                "final": settings.routingMode == .direct ? "direct" : "proxy",
            ],
        ]
        let data = try JSONSerialization.data(withJSONObject: root, options: [.prettyPrinted, .sortedKeys])
        return String(data: data, encoding: .utf8) ?? "{}"
    }

    private static func buildPool(primary: ProxyNode, candidates: [ProxyNode], core: String, strategy: PoolStrategy) -> [ProxyNode] {
        guard strategy != .single else { return [primary] }
        var list: [ProxyNode] = []
        var seen = Set<String>()
        for n in [primary] + candidates {
            if !seen.contains(n.id) && !n.isPlaceholder && n.protocol.requiredCore == core {
                seen.insert(n.id)
                list.append(n)
            }
        }
        return list.isEmpty ? [primary] : list
    }
}
