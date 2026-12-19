// AviqoModels.swift
// Aviqo v4.1 for iOS — Author: K总
// Data models for multi-protocol nodes (including Xray v25+ Post-Quantum ML-KEM-768 VLESS),
// Liquid Glass themes, DNS anti-leak, Kill Switch, and local-only settings.

import Foundation

public enum AviqoBrand {
    public static let appName = "Aviqo"
    public static let version = "4.1.0"
    public static let author = "K总"
    public static let bundleIdentifier = "com.k.aviqo.ios"
    public static let tunnelBundleIdentifier = "com.k.aviqo.ios.tunnel"
    public static let appGroupIdentifier = "group.com.k.aviqo"
    public static let vaultAAD = "Aviqo-v4-Config"
    public static let aboutAuthorZH = "K总 · Aviqo 作者。致敬马斯克——代码开放，连接自由。我们的征途是星辰大海。"
    public static let aboutAuthorEN = "K · Author of Aviqo. In tribute to Elon Musk — open code, free connection. Our journey is to the stars and the sea."
    public static let coreCreditZH = "Aviqo Core 基于 Xray（MPL-2.0 开源协议）"
    public static let coreCreditEN = "Aviqo Core is based on Xray (MPL-2.0)"
}

public enum AppLanguage: String, Codable, CaseIterable, Identifiable, Sendable {
    case zh
    case en
    public var id: String { rawValue }
    public var toggleLabel: String { self == .zh ? "🌐 中文 · EN" : "🌐 EN · 中文" }
}

public enum ProxyProtocol: String, Codable, CaseIterable, Identifiable, Sendable {
    case vless
    case vmess
    case trojan
    case shadowsocks
    case hysteria2
    case tuic

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .vless: return "VLESS"
        case .vmess: return "VMess"
        case .trojan: return "Trojan"
        case .shadowsocks: return "Shadowsocks"
        case .hysteria2: return "Hysteria2"
        case .tuic: return "TUIC v5"
        }
    }

    public var requiresSingBox: Bool {
        self == .hysteria2 || self == .tuic
    }
}

public enum RoutingMode: String, Codable, CaseIterable, Identifiable, Sendable {
    case bypassCN = "bypass_cn"
    case global = "global"
    case direct = "direct"

    public var id: String { rawValue }

    public var label: String {
        switch self {
        case .bypassCN: return "国内直连分流"
        case .global: return "全局代理"
        case .direct: return "全部直连"
        }
    }
}

public enum BalancerStrategy: String, Codable, CaseIterable, Identifiable, Sendable {
    case manual
    case failover
    case leastPing = "least_ping"
    case random

    public var id: String { rawValue }

    public var label: String {
        switch self {
        case .manual: return "手动选节点"
        case .failover: return "故障转移"
        case .leastPing: return "最低延迟负载均衡"
        case .random: return "随机负载均衡"
        }
    }
}

public enum GlassTheme: String, Codable, CaseIterable, Identifiable, Sendable {
    case obsidian
    case porcelain
    case midnight

    public var id: String { rawValue }

    public var label: String {
        switch self {
        case .obsidian: return "黑曜玻璃 Obsidian"
        case .porcelain: return "瓷白玻璃 Porcelain"
        case .midnight: return "午夜深蓝 Midnight"
        }
    }
}

public struct ProxyNode: Codable, Identifiable, Equatable, Hashable, Sendable {
    public var id: String
    public var name: String
    public var proto: ProxyProtocol
    public var server: String
    public var port: Int

    // Authentication / credentials (placeholders only in templates)
    public var uuid: String
    public var password: String
    public var method: String

    // VLESS Vision + Post-Quantum ML-KEM-768 (Xray-core v25+)
    public var flow: String
    /// Standard VLESS encryption field, e.g. "none" or "mlkem768x256plus.native.600s.<clientKey>"
    public var vlessEncryption: String
    /// Optional REALITY post-quantum ML-DSA-65 verification key (`pqv` URI query / `mldsa65Verify`)
    public var pqv: String

    // Transport & TLS / REALITY
    public var security: String
    public var sni: String
    public var fingerprint: String
    public var publicKey: String
    public var shortId: String
    public var spiderX: String
    public var network: String
    public var path: String
    public var host: String
    public var serviceName: String
    public var alpn: [String]
    public var insecure: Bool

    // Hysteria2 / TUIC specific
    public var obfs: String
    public var obfsPassword: String
    public var upMbps: Int
    public var downMbps: Int
    public var congestionControl: String
    public var udpRelayMode: String

    // Local runtime metadata (never uploaded)
    public var latencyMs: Int?
    public var enabled: Bool

    public init(
        id: String = UUID().uuidString,
        name: String,
        proto: ProxyProtocol = .vless,
        server: String,
        port: Int = 443,
        uuid: String = "",
        password: String = "",
        method: String = "aes-256-gcm",
        flow: String = "xtls-rprx-vision",
        vlessEncryption: String = "none",
        pqv: String = "",
        security: String = "reality",
        sni: String = "www.apple.com",
        fingerprint: String = "chrome",
        publicKey: String = "",
        shortId: String = "",
        spiderX: String = "/",
        network: String = "tcp",
        path: String = "",
        host: String = "",
        serviceName: String = "",
        alpn: [String] = [],
        insecure: Bool = false,
        obfs: String = "",
        obfsPassword: String = "",
        upMbps: Int = 50,
        downMbps: Int = 200,
        congestionControl: String = "bbr",
        udpRelayMode: String = "native",
        latencyMs: Int? = nil,
        enabled: Bool = true
    ) {
        self.id = id
        self.name = name
        self.proto = proto
        self.server = server
        self.port = port
        self.uuid = uuid
        self.password = password
        self.method = method
        self.flow = flow
        self.vlessEncryption = vlessEncryption
        self.pqv = pqv
        self.security = security
        self.sni = sni
        self.fingerprint = fingerprint
        self.publicKey = publicKey
        self.shortId = shortId
        self.spiderX = spiderX
        self.network = network
        self.path = path
        self.host = host
        self.serviceName = serviceName
        self.alpn = alpn
        self.insecure = insecure
        self.obfs = obfs
        self.obfsPassword = obfsPassword
        self.upMbps = upMbps
        self.downMbps = downMbps
        self.congestionControl = congestionControl
        self.udpRelayMode = udpRelayMode
        self.latencyMs = latencyMs
        self.enabled = enabled
    }

    public var isPostQuantumMLKEM: Bool {
        let enc = vlessEncryption.lowercased()
        return proto == .vless && (enc.contains("mlkem768") || !pqv.isEmpty)
    }

    public var isPlaceholder: Bool {
        let joined = "\(server) \(uuid) \(password) \(publicKey) \(vlessEncryption) \(pqv)".lowercased()
        return joined.contains("example.com")
            || joined.contains("replace_with")
            || joined.contains("00000000-0000-0000-0000-000000000000")
            || server.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    public func validate() -> [String] {
        var issues: [String] = []
        if server.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            issues.append("服务器地址不能为空")
        }
        if !(1...65535).contains(port) {
            issues.append("端口必须在 1-65535 之间")
        }
        switch proto {
        case .vless, .vmess:
            if uuid.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                issues.append("\(proto.displayName) 节点缺少 UUID")
            }
        case .trojan, .shadowsocks, .hysteria2:
            if password.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                issues.append("\(proto.displayName) 节点缺少密码")
            }
        case .tuic:
            if uuid.isEmpty || password.isEmpty {
                issues.append("TUIC v5 节点需要同时提供 UUID 和密码")
            }
        }
        if proto == .vless && security.lowercased() == "reality" && publicKey.isEmpty {
            issues.append("REALITY 节点缺少 pbk 公钥")
        }
        return issues
    }

    public static func samplePlaceholders() -> [ProxyNode] {
        [
            ProxyNode(
                id: "sample-vless-mlkem-reality",
                name: "示例 · VLESS + ML-KEM-768 + REALITY (占位)",
                proto: .vless,
                server: "node.example.com",
                port: 443,
                uuid: "00000000-0000-0000-0000-000000000000",
                flow: "xtls-rprx-vision",
                vlessEncryption: "mlkem768x256plus.native.600s.REPLACE_WITH_MLKEM768_CLIENT_KEY",
                pqv: "REPLACE_WITH_MLDSA65_VERIFY_KEY",
                security: "reality",
                sni: "www.apple.com",
                fingerprint: "chrome",
                publicKey: "REPLACE_WITH_REALITY_PUBLIC_KEY",
                shortId: "0123456789abcdef",
                spiderX: "/"
            ),
            ProxyNode(
                id: "sample-hy2",
                name: "示例 · Hysteria2 QUIC (占位)",
                proto: .hysteria2,
                server: "hy2.example.com",
                port: 8443,
                password: "REPLACE_WITH_HY2_PASSWORD",
                security: "tls",
                sni: "hy2.example.com",
                upMbps: 50,
                downMbps: 200
            ),
            ProxyNode(
                id: "sample-tuic",
                name: "示例 · TUIC v5 (占位)",
                proto: .tuic,
                server: "tuic.example.com",
                port: 8444,
                uuid: "00000000-0000-0000-0000-000000000000",
                password: "REPLACE_WITH_TUIC_PASSWORD",
                security: "tls",
                sni: "tuic.example.com",
                alpn: ["h3"],
                congestionControl: "bbr",
                udpRelayMode: "native"
            )
        ]
    }
}

public struct AppSettings: Codable, Equatable, Sendable {
    public var theme: GlassTheme
    public var routingMode: RoutingMode
    public var balancerStrategy: BalancerStrategy
    public var killSwitchEnabled: Bool
    public var onDemandReconnect: Bool
    public var excludeLocalNetworks: Bool
    public var dnsAntiLeakEnabled: Bool
    public var remoteDoHServer: String
    public var directDoHServer: String
    public var localSocksPort: Int
    public var localHttpPort: Int
    public var allowLanShare: Bool
    public var activeNodeId: String?
    public var autoFailoverThresholdMs: Int
    public var trafficFuseGb: Double
    public var encryptConfigAtRest: Bool
    public var language: AppLanguage
    public var subscriptionURL: String

    public init(
        theme: GlassTheme = .obsidian,
        routingMode: RoutingMode = .bypassCN,
        balancerStrategy: BalancerStrategy = .failover,
        killSwitchEnabled: Bool = true,
        onDemandReconnect: Bool = true,
        excludeLocalNetworks: Bool = true,
        dnsAntiLeakEnabled: Bool = true,
        remoteDoHServer: String = "https://1.1.1.1/dns-query",
        directDoHServer: String = "https://223.5.5.5/dns-query",
        localSocksPort: Int = 10808,
        localHttpPort: Int = 10809,
        allowLanShare: Bool = false,
        activeNodeId: String? = "sample-vless-mlkem-reality",
        autoFailoverThresholdMs: Int = 450,
        trafficFuseGb: Double = 0,
        encryptConfigAtRest: Bool = true,
        language: AppLanguage = .zh,
        subscriptionURL: String = ""
    ) {
        self.theme = theme
        self.routingMode = routingMode
        self.balancerStrategy = balancerStrategy
        self.killSwitchEnabled = killSwitchEnabled
        self.onDemandReconnect = onDemandReconnect
        self.excludeLocalNetworks = excludeLocalNetworks
        self.dnsAntiLeakEnabled = dnsAntiLeakEnabled
        self.remoteDoHServer = remoteDoHServer
        self.directDoHServer = directDoHServer
        self.localSocksPort = localSocksPort
        self.localHttpPort = localHttpPort
        self.allowLanShare = allowLanShare
        self.activeNodeId = activeNodeId
        self.autoFailoverThresholdMs = autoFailoverThresholdMs
        self.trafficFuseGb = trafficFuseGb
        self.encryptConfigAtRest = encryptConfigAtRest
        self.language = language
        self.subscriptionURL = subscriptionURL
    }

    private enum CodingKeys: String, CodingKey {
        case theme, routingMode, balancerStrategy, killSwitchEnabled, onDemandReconnect
        case excludeLocalNetworks, dnsAntiLeakEnabled, remoteDoHServer, directDoHServer
        case localSocksPort, localHttpPort, allowLanShare, activeNodeId
        case autoFailoverThresholdMs, trafficFuseGb, encryptConfigAtRest, language, subscriptionURL
    }

    // Tolerant decoding so v4.0 snapshots (without language/subscriptionURL) still load.
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let d = AppSettings()
        theme = try c.decodeIfPresent(GlassTheme.self, forKey: .theme) ?? d.theme
        routingMode = try c.decodeIfPresent(RoutingMode.self, forKey: .routingMode) ?? d.routingMode
        balancerStrategy = try c.decodeIfPresent(BalancerStrategy.self, forKey: .balancerStrategy) ?? d.balancerStrategy
        killSwitchEnabled = try c.decodeIfPresent(Bool.self, forKey: .killSwitchEnabled) ?? d.killSwitchEnabled
        onDemandReconnect = try c.decodeIfPresent(Bool.self, forKey: .onDemandReconnect) ?? d.onDemandReconnect
        excludeLocalNetworks = try c.decodeIfPresent(Bool.self, forKey: .excludeLocalNetworks) ?? d.excludeLocalNetworks
        dnsAntiLeakEnabled = try c.decodeIfPresent(Bool.self, forKey: .dnsAntiLeakEnabled) ?? d.dnsAntiLeakEnabled
        remoteDoHServer = try c.decodeIfPresent(String.self, forKey: .remoteDoHServer) ?? d.remoteDoHServer
        directDoHServer = try c.decodeIfPresent(String.self, forKey: .directDoHServer) ?? d.directDoHServer
        localSocksPort = try c.decodeIfPresent(Int.self, forKey: .localSocksPort) ?? d.localSocksPort
        localHttpPort = try c.decodeIfPresent(Int.self, forKey: .localHttpPort) ?? d.localHttpPort
        allowLanShare = try c.decodeIfPresent(Bool.self, forKey: .allowLanShare) ?? d.allowLanShare
        activeNodeId = try c.decodeIfPresent(String.self, forKey: .activeNodeId) ?? d.activeNodeId
        autoFailoverThresholdMs = try c.decodeIfPresent(Int.self, forKey: .autoFailoverThresholdMs) ?? d.autoFailoverThresholdMs
        trafficFuseGb = try c.decodeIfPresent(Double.self, forKey: .trafficFuseGb) ?? d.trafficFuseGb
        encryptConfigAtRest = try c.decodeIfPresent(Bool.self, forKey: .encryptConfigAtRest) ?? d.encryptConfigAtRest
        language = try c.decodeIfPresent(AppLanguage.self, forKey: .language) ?? d.language
        subscriptionURL = try c.decodeIfPresent(String.self, forKey: .subscriptionURL) ?? d.subscriptionURL
    }
}

public struct AviqoStateSnapshot: Codable, Equatable, Sendable {
    public var schemaVersion: Int
    public var appName: String
    public var author: String
    public var savedAtISO8601: String
    public var settings: AppSettings
    public var nodes: [ProxyNode]

    public init(
        schemaVersion: Int = 4,
        appName: String = AviqoBrand.appName,
        author: String = AviqoBrand.author,
        savedAtISO8601: String = ISO8601DateFormatter().string(from: Date()),
        settings: AppSettings = AppSettings(),
        nodes: [ProxyNode] = ProxyNode.samplePlaceholders()
    ) {
        self.schemaVersion = schemaVersion
        self.appName = appName
        self.author = author
        self.savedAtISO8601 = savedAtISO8601
        self.settings = settings
        self.nodes = nodes
    }
}
