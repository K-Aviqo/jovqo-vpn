// Models.kt
// Aviqo v4.1 for Android · 作者：K总
// 多协议节点模型（含后量子 ML-KEM-768 VLESS Encryption + mldsa65Verify + 6 大标准协议）
package com.k.aviqo.core

import java.util.UUID

object AviqoMeta {
    const val APP_NAME = "Aviqo"
    const val VERSION = "4.1.0"
    const val AUTHOR = "K总"

    const val PLACEHOLDER_UUID = "00000000-0000-0000-0000-000000000000"
    const val PLACEHOLDER_SERVER = "node.example.com"
    const val PLACEHOLDER_PBK = "REPLACE_WITH_REALITY_PUBLIC_KEY"
    const val PLACEHOLDER_SID = "REPLACE_WITH_SHORT_ID"
    const val PLACEHOLDER_SNI = "www.example-sni.com"
    const val PLACEHOLDER_PASS = "REPLACE_WITH_PASSWORD"
}

enum class ProxyProtocol(val badge: String, val requiredCore: String) {
    VLESS("VLESS", "xray"),
    VMESS("VMess", "xray"),
    TROJAN("Trojan", "xray"),
    SHADOWSOCKS("SS", "xray"),
    HYSTERIA2("Hy2", "sing-box"),
    TUIC("TUIC", "sing-box")
}

enum class RoutingMode(val title: String) {
    BYPASS_CN("国内直连"),
    GLOBAL("全局代理"),
    DIRECT("全部直连")
}

enum class PoolStrategy(val title: String) {
    SINGLE("单节点"),
    LOAD_BALANCE("负载均衡"),
    FAILOVER("故障转移")
}

enum class GlassTheme(val title: String) {
    OBSIDIAN("深空曜石 · Liquid Glass"),
    PORCELAIN("苹果冰瓷 · Liquid Glass"),
    MIDNIGHT("午夜靛蓝 · Liquid Glass")
}

data class ProxyNode(
    val id: String = UUID.randomUUID().toString(),
    val name: String = "示例节点（请替换为真实配置）",
    val protocol: ProxyProtocol = ProxyProtocol.VLESS,
    val address: String = AviqoMeta.PLACEHOLDER_SERVER,
    val port: Int = 443,
    val uuid: String = AviqoMeta.PLACEHOLDER_UUID,
    val password: String = "",
    val method: String = "2022-blake3-aes-128-gcm",
    val alterId: Int = 0,
    val vmessSecurity: String = "auto",
    val flow: String = "xtls-rprx-vision",
    val encryption: String = "none", // "none" 或 Xray v25+ 标准 "mlkem768x256plus.*"
    val pqv: String = "",            // REALITY mldsa65Verify
    val network: String = "tcp",
    val security: String = "reality",
    val serverName: String = AviqoMeta.PLACEHOLDER_SNI,
    val fingerprint: String = "chrome",
    val publicKey: String = AviqoMeta.PLACEHOLDER_PBK,
    val shortId: String = AviqoMeta.PLACEHOLDER_SID,
    val spiderX: String = "/",
    val alpn: String = "",
    val wsPath: String = "/",
    val wsHost: String = "",
    val allowInsecure: Boolean = false,
    val obfs: String = "",
    val obfsPassword: String = "",
    val congestionControl: String = "bbr",
    val udpRelayMode: String = "native",
    val upMbps: Int = 100,
    val downMbps: Int = 100
) {
    val isPostQuantumMlkem: Boolean
        get() = protocol == ProxyProtocol.VLESS && encryption.lowercase().startsWith("mlkem")

    val isPlaceholder: Boolean
        get() {
            val addr = address.trim().lowercase()
            if (addr.isEmpty() || addr == AviqoMeta.PLACEHOLDER_SERVER || addr == "example.com") return true
            if (protocol in setOf(ProxyProtocol.VLESS, ProxyProtocol.VMESS, ProxyProtocol.TUIC) &&
                uuid.lowercase() == AviqoMeta.PLACEHOLDER_UUID) return true
            if (protocol == ProxyProtocol.VLESS && security == "reality" && publicKey == AviqoMeta.PLACEHOLDER_PBK) return true
            if (protocol == ProxyProtocol.VLESS && encryption.contains("REPLACE_WITH_")) return true
            if (protocol in setOf(ProxyProtocol.TROJAN, ProxyProtocol.SHADOWSOCKS, ProxyProtocol.HYSTERIA2) &&
                (password.isEmpty() || password == AviqoMeta.PLACEHOLDER_PASS)) return true
            return false
        }

    fun validate(): List<String> {
        val errors = mutableListOf<String>()
        if (name.isBlank()) errors += "节点名称不能为空"
        if (address.isBlank()) errors += "服务器地址不能为空"
        if (port !in 1..65535) errors += "端口必须在 1~65535 之间"
        if (protocol in setOf(ProxyProtocol.VLESS, ProxyProtocol.VMESS, ProxyProtocol.TUIC)) {
            runCatching { UUID.fromString(uuid) }.onFailure { errors += "${protocol.badge} 需要标准 36 位 UUID" }
        }
        if (protocol == ProxyProtocol.VLESS) {
            val enc = encryption.trim()
            if (enc != "none" && !enc.lowercase().startsWith("mlkem768")) {
                errors += "VLESS encryption 仅支持 none 或标准 Xray mlkem768* 后量子加密"
            }
        }
        if (protocol in setOf(ProxyProtocol.TROJAN, ProxyProtocol.SHADOWSOCKS, ProxyProtocol.HYSTERIA2, ProxyProtocol.TUIC) && password.isBlank()) {
            errors += "${protocol.badge} 密码不能为空"
        }
        return errors
    }
}

data class AppSettings(
    val selectedNodeId: String = "",
    val routingMode: RoutingMode = RoutingMode.BYPASS_CN,
    val poolStrategy: PoolStrategy = PoolStrategy.SINGLE,
    val balancerMode: String = "leastPing",
    val theme: GlassTheme = GlassTheme.OBSIDIAN,
    val httpPort: Int = 10809,
    val socksPort: Int = 10808,
    val lanShareEnabled: Boolean = false,
    val killSwitchEnabled: Boolean = true,
    val dnsAntiLeak: Boolean = true,
    val remoteDohUrl: String = "https://1.1.1.1/dns-query",
    val directDnsServer: String = "223.5.5.5",
    val blockIpv6Leak: Boolean = false,
    val encryptConfigEnabled: Boolean = true,
    val bypassDomesticApps: Boolean = true,
    val exitIpUrl: String = "https://api.ipify.org?format=json",
    val autostartEnabled: Boolean = false,
    val subscriptionUrl: String = ""
)
