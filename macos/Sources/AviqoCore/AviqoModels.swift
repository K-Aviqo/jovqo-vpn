// AviqoModels.swift
// Aviqo v4.1 for macOS · 作者：K总
// 多协议模型（支持 VLESS+REALITY+Vision+ML-KEM-768 / VMess / Trojan / Shadowsocks / Hysteria2 / TUIC）

import Foundation

public enum AviqoMeta {
    public static let appName = "Aviqo"
    public static let version = "4.1.0"
    public static let author = "K总"
    public static let appGroup = "group.com.k.aviqo"
    public static let bundleId = "com.k.aviqo.macos"
    public static let tunnelBundleId = "com.k.aviqo.macos.tunnel"

    public static let placeholderUUID = "00000000-0000-0000-0000-000000000000"
    public static let placeholderServer = "node.example.com"
    public static let placeholderPublicKey = "REPLACE_WITH_REALITY_PUBLIC_KEY"
    public static let placeholderShortId = "REPLACE_WITH_SHORT_ID"
    public static let placeholderSNI = "www.example-sni.com"
    public static let placeholderPassword = "REPLACE_WITH_PASSWORD"
    public static let placeholderMlkemEncryption = "mlkem768x256plus.native.600s.REPLACE_WITH_MLKEM768_CLIENT_KEY"
}

public enum ProxyProtocol: String, Codable, CaseIterable, Identifiable {
    case vless
    case vmess
    case trojan
    case shadowsocks
    case hysteria2
    case tuic

    public var id: String { rawValue }

    public var badge: String {
        switch self {
        case .vless: return "VLESS"
        case .vmess: return "VMess"
        case .trojan: return "Trojan"
        case .shadowsocks: return "SS"
        case .hysteria2: return "Hy2"
        case .tuic: return "TUIC"
        }
    }

    public var requiredCore: String {
        switch self {
        case .hysteria2, .tuic: return "sing-box"
        default: return "xray"
        }
    }
}

public enum RoutingMode: String, Codable, CaseIterable {
    case bypassCN = "bypass_cn"
    case global = "global"
    case direct = "direct"

    public var title: String {
        switch self {
        case .bypassCN: return "国内直连"
        case .global: return "全局代理"
        case .direct: return "全部直连"
        }
    }

    public var titleEN: String {
        switch self {
        case .bypassCN: return "Bypass CN"
        case .global: return "Global Proxy"
        case .direct: return "Direct All"
        }
    }
}

public enum PoolStrategy: String, Codable, CaseIterable {
    case single = "single"
    case loadBalance = "load_balance"
    case failover = "failover"

    public var title: String {
        switch self {
        case .single: return "单节点"
        case .loadBalance: return "负载均衡"
        case .failover: return "故障转移"
        }
    }

    public var titleEN: String {
        switch self {
        case .single: return "Single"
        case .loadBalance: return "Load Balance"
        case .failover: return "Failover"
        }
    }
}

public enum GlassTheme: String, Codable, CaseIterable {
    case obsidian = "obsidian"
    case porcelain = "porcelain"
    case midnight = "midnight"

    public var title: String {
        switch self {
        case .obsidian: return "深空曜石 · Liquid Glass"
        case .porcelain: return "苹果冰瓷 · Liquid Glass"
        case .midnight: return "午夜靛蓝 · Liquid Glass"
        }
    }

    public var titleEN: String {
        switch self {
        case .obsidian: return "Obsidian · Liquid Glass"
        case .porcelain: return "Porcelain · Liquid Glass"
        case .midnight: return "Midnight · Liquid Glass"
        }
    }
}

public struct ProxyNode: Codable, Identifiable, Equatable {
    public var id: String
    public var name: String
    public var `protocol`: ProxyProtocol
    public var address: String
    public var port: Int

    // 认证字段
    public var uuid: String
    public var password: String
    public var method: String
    public var alterId: Int
    public var vmessSecurity: String

    // VLESS REALITY + Vision + ML-KEM-768 后量子加密字段
    public var flow: String
    public var encryption: String       // "none" 或 Xray v25+ 标准 "mlkem768x256plus.*"
    public var pqv: String              // 可选 REALITY mldsa65Verify
    public var network: String
    public var security: String         // "reality" | "tls" | "none"
    public var serverName: String
    public var fingerprint: String
    public var publicKey: String
    public var shortId: String
    public var spiderX: String
    public var alpn: String
    public var wsPath: String
    public var wsHost: String
    public var grpcServiceName: String
    public var allowInsecure: Bool

    // Hysteria2 / TUIC
    public var obfs: String
    public var obfsPassword: String
    public var congestionControl: String
    public var udpRelayMode: String
    public var upMbps: Int
    public var downMbps: Int

    public var subscriptionId: String

    public init(
        id: String = UUID().uuidString,
        name: String = "示例节点（请替换为真实配置）",
        protocol proto: ProxyProtocol = .vless,
        address: String = AviqoMeta.placeholderServer,
        port: Int = 443,
        uuid: String = AviqoMeta.placeholderUUID,
        password: String = "",
        method: String = "2022-blake3-aes-128-gcm",
        alterId: Int = 0,
        vmessSecurity: String = "auto",
        flow: String = "xtls-rprx-vision",
        encryption: String = "none",
        pqv: String = "",
        network: String = "tcp",
        security: String = "reality",
        serverName: String = AviqoMeta.placeholderSNI,
        fingerprint: String = "chrome",
        publicKey: String = AviqoMeta.placeholderPublicKey,
        shortId: String = AviqoMeta.placeholderShortId,
        spiderX: String = "/",
        alpn: String = "",
        wsPath: String = "/",
        wsHost: String = "",
        grpcServiceName: String = "",
        allowInsecure: Bool = false,
        obfs: String = "",
        obfsPassword: String = "",
        congestionControl: String = "bbr",
        udpRelayMode: String = "native",
        upMbps: Int = 100,
        downMbps: Int = 100,
        subscriptionId: String = ""
    ) {
        self.id = id
        self.name = name
        self.`protocol` = proto
        self.address = address
        self.port = port
        self.uuid = uuid
        self.password = password
        self.method = method
        self.alterId = alterId
        self.vmessSecurity = vmessSecurity
        self.flow = flow
        self.encryption = encryption
        self.pqv = pqv
        self.network = network
        self.security = security
        self.serverName = serverName
        self.fingerprint = fingerprint
        self.publicKey = publicKey
        self.shortId = shortId
        self.spiderX = spiderX
        self.alpn = alpn
        self.wsPath = wsPath
        self.wsHost = wsHost
        self.grpcServiceName = grpcServiceName
        self.allowInsecure = allowInsecure
        self.obfs = obfs
        self.obfsPassword = obfsPassword
        self.congestionControl = congestionControl
        self.udpRelayMode = udpRelayMode
        self.upMbps = upMbps
        self.downMbps = downMbps
        self.subscriptionId = subscriptionId
    }

    /// 是否启用了 Xray 标准后量子 ML-KEM-768 VLESS Encryption
    public var isPostQuantumMlkem: Bool {
        `protocol` == .vless && encryption.lowercased().hasPrefix("mlkem")
    }

    public var isPlaceholder: Bool {
        let addr = address.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if addr.isEmpty || addr == AviqoMeta.placeholderServer || addr == "example.com" {
            return true
        }
        if [.vless, .vmess, .tuic].contains(`protocol`) && uuid.lowercased() == AviqoMeta.placeholderUUID {
            return true
        }
        if `protocol` == .vless && security == "reality" && publicKey == AviqoMeta.placeholderPublicKey {
            return true
        }
        if `protocol` == .vless && encryption.contains("REPLACE_WITH_") {
            return true
        }
        if [.trojan, .shadowsocks, .hysteria2].contains(`protocol`) && (password.isEmpty || password == AviqoMeta.placeholderPassword) {
            return true
        }
        return false
    }

    public func validate() -> [String] {
        var errors: [String] = []
        if name.trimmingCharacters(in: .whitespaces).isEmpty { errors.append("节点名称不能为空") }
        if address.trimmingCharacters(in: .whitespaces).isEmpty { errors.append("服务器地址不能为空") }
        if !(1...65535).contains(port) { errors.append("端口必须在 1 ~ 65535 之间") }
        if [.vless, .vmess, .tuic].contains(`protocol`) && UUID(uuidString: uuid) == nil {
            errors.append("\(`protocol`.badge) 需要标准 36 位 UUID")
        }
        if `protocol` == .vless {
            let enc = encryption.trimmingCharacters(in: .whitespaces)
            let validEnc = enc == "none" || enc.lowercased().hasPrefix("mlkem768")
            if !validEnc {
                errors.append("VLESS encryption 仅支持 none 或标准 Xray mlkem768* 后量子加密参数")
            }
            if security == "reality" && (serverName.isEmpty || publicKey.isEmpty) {
                errors.append("REALITY 模式需填写 SNI 与 PublicKey")
            }
        }
        if [.trojan, .shadowsocks, .hysteria2, .tuic].contains(`protocol`) && password.isEmpty {
            errors.append("\(`protocol`.badge) 密码不能为空")
        }
        return errors
    }
}

public struct AppSettings: Codable, Equatable {
    public var selectedNodeId: String = ""
    public var routingMode: RoutingMode = .bypassCN
    public var poolStrategy: PoolStrategy = .single
    public var balancerMode: String = "leastPing"
    public var poolNodeIds: [String] = []
    public var theme: GlassTheme = .obsidian

    public var httpPort: Int = 10809
    public var socksPort: Int = 10808
    public var apiPort: Int = 10810
    public var lanShareEnabled: Bool = false
    public var lanAuthUser: String = ""
    public var lanAuthPass: String = ""

    public var tunEnabled: Bool = false
    public var killSwitchEnabled: Bool = false
    public var dnsAntiLeak: Bool = true
    public var remoteDohUrl: String = "https+local://1.1.1.1/dns-query"
    public var directDnsServer: String = "223.5.5.5"
    public var blockIPv6Leak: Bool = false

    public var encryptConfigEnabled: Bool = true
    public var encryptMode: String = "keychain" // keychain | password
    public var autoBackupEnabled: Bool = true
    public var autoSwitchEnabled: Bool = false
    public var autoSwitchThresholdMs: Int = 350
    public var autoReconnectEnabled: Bool = true
    public var trafficQuotaGB: Double = 0.0
    public var exitIpUrl: String = "http://ip-api.com/json/?fields=status,country,city,isp,query"

    // v4.1 新增：界面语言（zh/en）、订阅地址、开机自启
    public var language: String = "zh"
    public var subscriptionUrl: String = ""
    public var autostartEnabled: Bool = false

    public init() {}

    enum CodingKeys: String, CodingKey {
        case selectedNodeId, routingMode, poolStrategy, balancerMode, poolNodeIds, theme
        case httpPort, socksPort, apiPort, lanShareEnabled, lanAuthUser, lanAuthPass
        case tunEnabled, killSwitchEnabled, dnsAntiLeak, remoteDohUrl, directDnsServer
        case blockIPv6Leak, encryptConfigEnabled, encryptMode, autoBackupEnabled
        case autoSwitchEnabled, autoSwitchThresholdMs, autoReconnectEnabled
        case trafficQuotaGB, exitIpUrl, language, subscriptionUrl, autostartEnabled
    }

    // 容错解码：旧版 settings.json 缺少新字段时用默认值，不丢设置
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let d = AppSettings()
        selectedNodeId = try c.decodeIfPresent(String.self, forKey: .selectedNodeId) ?? d.selectedNodeId
        routingMode = try c.decodeIfPresent(RoutingMode.self, forKey: .routingMode) ?? d.routingMode
        poolStrategy = try c.decodeIfPresent(PoolStrategy.self, forKey: .poolStrategy) ?? d.poolStrategy
        balancerMode = try c.decodeIfPresent(String.self, forKey: .balancerMode) ?? d.balancerMode
        poolNodeIds = try c.decodeIfPresent([String].self, forKey: .poolNodeIds) ?? d.poolNodeIds
        theme = try c.decodeIfPresent(GlassTheme.self, forKey: .theme) ?? d.theme
        httpPort = try c.decodeIfPresent(Int.self, forKey: .httpPort) ?? d.httpPort
        socksPort = try c.decodeIfPresent(Int.self, forKey: .socksPort) ?? d.socksPort
        apiPort = try c.decodeIfPresent(Int.self, forKey: .apiPort) ?? d.apiPort
        lanShareEnabled = try c.decodeIfPresent(Bool.self, forKey: .lanShareEnabled) ?? d.lanShareEnabled
        lanAuthUser = try c.decodeIfPresent(String.self, forKey: .lanAuthUser) ?? d.lanAuthUser
        lanAuthPass = try c.decodeIfPresent(String.self, forKey: .lanAuthPass) ?? d.lanAuthPass
        tunEnabled = try c.decodeIfPresent(Bool.self, forKey: .tunEnabled) ?? d.tunEnabled
        killSwitchEnabled = try c.decodeIfPresent(Bool.self, forKey: .killSwitchEnabled) ?? d.killSwitchEnabled
        dnsAntiLeak = try c.decodeIfPresent(Bool.self, forKey: .dnsAntiLeak) ?? d.dnsAntiLeak
        remoteDohUrl = try c.decodeIfPresent(String.self, forKey: .remoteDohUrl) ?? d.remoteDohUrl
        directDnsServer = try c.decodeIfPresent(String.self, forKey: .directDnsServer) ?? d.directDnsServer
        blockIPv6Leak = try c.decodeIfPresent(Bool.self, forKey: .blockIPv6Leak) ?? d.blockIPv6Leak
        encryptConfigEnabled = try c.decodeIfPresent(Bool.self, forKey: .encryptConfigEnabled) ?? d.encryptConfigEnabled
        encryptMode = try c.decodeIfPresent(String.self, forKey: .encryptMode) ?? d.encryptMode
        autoBackupEnabled = try c.decodeIfPresent(Bool.self, forKey: .autoBackupEnabled) ?? d.autoBackupEnabled
        autoSwitchEnabled = try c.decodeIfPresent(Bool.self, forKey: .autoSwitchEnabled) ?? d.autoSwitchEnabled
        autoSwitchThresholdMs = try c.decodeIfPresent(Int.self, forKey: .autoSwitchThresholdMs) ?? d.autoSwitchThresholdMs
        autoReconnectEnabled = try c.decodeIfPresent(Bool.self, forKey: .autoReconnectEnabled) ?? d.autoReconnectEnabled
        trafficQuotaGB = try c.decodeIfPresent(Double.self, forKey: .trafficQuotaGB) ?? d.trafficQuotaGB
        exitIpUrl = try c.decodeIfPresent(String.self, forKey: .exitIpUrl) ?? d.exitIpUrl
        language = try c.decodeIfPresent(String.self, forKey: .language) ?? d.language
        subscriptionUrl = try c.decodeIfPresent(String.self, forKey: .subscriptionUrl) ?? d.subscriptionUrl
        autostartEnabled = try c.decodeIfPresent(Bool.self, forKey: .autostartEnabled) ?? d.autostartEnabled
    }
}
