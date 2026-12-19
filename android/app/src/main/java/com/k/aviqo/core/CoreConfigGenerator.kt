// CoreConfigGenerator.kt
// Aviqo v4.1 for Android · 作者：K总
// 生成标准 Xray-core（含 VLESS ML-KEM-768 / mldsa65Verify / 负载均衡 / 故障转移）与 sing-box JSON 配置
package com.k.aviqo.core

import org.json.JSONArray
import org.json.JSONObject

object CoreConfigGenerator {
    fun generateXrayConfig(node: ProxyNode, settings: AppSettings, poolNodes: List<ProxyNode> = emptyList()): String {
        val validPool = if (settings.poolStrategy != PoolStrategy.SINGLE) {
            (listOf(node) + poolNodes).distinctBy { it.id }.filter { !it.isPlaceholder && it.protocol.requiredCore == "xray" }
        } else listOf(node)
        val useBalancer = validPool.size >= 2 && settings.routingMode != RoutingMode.DIRECT

        val outbounds = JSONArray()
        if (useBalancer) {
            validPool.forEachIndexed { idx, pn -> outbounds.put(buildXrayOutbound(pn, "proxy-$idx")) }
        } else {
            outbounds.put(buildXrayOutbound(node, "proxy"))
        }
        outbounds.put(
            JSONObject()
                .put("tag", "direct")
                .put("protocol", "freedom")
                .put("settings", JSONObject().put("domainStrategy", if (settings.blockIpv6Leak) "UseIPv4" else "UseIP"))
        )
        outbounds.put(JSONObject().put("tag", "block").put("protocol", "blackhole"))
        outbounds.put(JSONObject().put("tag", "dns-out").put("protocol", "dns"))

        val listen = if (settings.lanShareEnabled) "0.0.0.0" else "127.0.0.1"
        val inbounds = JSONArray()
            .put(
                // Android TUN：fd 由 VpnService 经环境变量 xray.tun.fd 交给内核
                JSONObject()
                    .put("tag", "tun-in").put("protocol", "tun")
                    .put("settings", JSONObject().put("name", "aviqo0").put("MTU", 1500))
                    .put("sniffing", JSONObject().put("enabled", true).put("destOverride", JSONArray(listOf("http", "tls", "quic"))).put("routeOnly", true))
            )
            .put(
                JSONObject()
                    .put("tag", "socks-in").put("listen", listen).put("port", settings.socksPort)
                    .put("protocol", "socks").put("settings", JSONObject().put("auth", "noauth").put("udp", true))
                    .put("sniffing", JSONObject().put("enabled", true).put("destOverride", JSONArray(listOf("http", "tls", "quic"))).put("routeOnly", true))
            )
            .put(
                JSONObject()
                    .put("tag", "http-in").put("listen", listen).put("port", settings.httpPort)
                    .put("protocol", "http")
                    .put("sniffing", JSONObject().put("enabled", true).put("destOverride", JSONArray(listOf("http", "tls", "quic"))).put("routeOnly", true))
            )

        val rules = JSONArray()
            .put(JSONObject().put("type", "field").put("inboundTag", JSONArray(listOf("tun-in"))).put("port", 53).put("outboundTag", "dns-out"))
            .put(JSONObject().put("type", "field").put("ip", JSONArray(listOf("geoip:private"))).put("outboundTag", "direct"))
        if (settings.routingMode == RoutingMode.BYPASS_CN) {
            rules.put(JSONObject().put("type", "field").put("domain", JSONArray(listOf("geosite:cn"))).put("outboundTag", "direct"))
            rules.put(JSONObject().put("type", "field").put("ip", JSONArray(listOf("geoip:cn"))).put("outboundTag", "direct"))
        }
        if (useBalancer) {
            rules.put(JSONObject().put("type", "field").put("network", "tcp,udp").put("balancerTag", "proxy-pool"))
        }

        val routing = JSONObject().put("domainStrategy", "IPIfNonMatch").put("rules", rules)
        val root = JSONObject()
            .put("log", JSONObject().put("loglevel", "warning"))
            .put("inbounds", inbounds)
            .put("outbounds", outbounds)
            .put("routing", routing)

        if (useBalancer) {
            val strat = if (settings.poolStrategy == PoolStrategy.FAILOVER) "leastPing" else settings.balancerMode
            routing.put(
                "balancers",
                JSONArray().put(
                    JSONObject()
                        .put("tag", "proxy-pool")
                        .put("selector", JSONArray(listOf("proxy-")))
                        .put("fallbackTag", "proxy-0")
                        .put("strategy", JSONObject().put("type", strat))
                )
            )
            root.put(
                "observatory",
                JSONObject()
                    .put("subjectSelector", JSONArray(listOf("proxy-")))
                    .put("probeURL", "https://www.gstatic.com/generate_204")
                    .put("probeInterval", "30s")
            )
        }

        if (settings.dnsAntiLeak) {
            val servers = JSONArray().put(settings.remoteDohUrl.replace("https://", "https+local://"))
            if (settings.routingMode == RoutingMode.BYPASS_CN) {
                servers.put(
                    JSONObject()
                        .put("address", settings.directDnsServer).put("port", 53)
                        .put("domains", JSONArray(listOf("geosite:cn", "geosite:private")))
                        .put("expectIPs", JSONArray(listOf("geoip:cn")))
                )
            }
            root.put(
                "dns",
                JSONObject()
                    .put("servers", servers)
                    .put("queryStrategy", if (settings.blockIpv6Leak) "UseIPv4" else "UseIP")
            )
        }
        return root.toString(2)
    }

    private fun buildXrayOutbound(node: ProxyNode, tag: String): JSONObject {
        // Aviqo Core 新版已移除 legacy vnext/servers 嵌套格式，统一扁平 settings
        return when (node.protocol) {
            ProxyProtocol.VLESS -> {
                val settings = JSONObject()
                    .put("address", node.address).put("port", node.port)
                    .put("id", node.uuid)
                    .put("encryption", node.encryption.ifBlank { "none" })
                if (node.flow.isNotBlank() && node.network == "tcp") settings.put("flow", node.flow)
                JSONObject().put("tag", tag).put("protocol", "vless")
                    .put("settings", settings).put("streamSettings", buildStream(node))
            }
            ProxyProtocol.VMESS -> JSONObject()
                .put("tag", tag).put("protocol", "vmess")
                .put("settings", JSONObject()
                    .put("address", node.address).put("port", node.port)
                    .put("id", node.uuid).put("security", node.vmessSecurity))
                .put("streamSettings", buildStream(node))
            ProxyProtocol.TROJAN -> JSONObject()
                .put("tag", tag).put("protocol", "trojan")
                .put("settings", JSONObject()
                    .put("address", node.address).put("port", node.port)
                    .put("password", node.password))
                .put("streamSettings", buildStream(node))
            ProxyProtocol.SHADOWSOCKS -> JSONObject()
                .put("tag", tag).put("protocol", "shadowsocks")
                .put("settings", JSONObject()
                    .put("address", node.address).put("port", node.port)
                    .put("method", node.method).put("password", node.password))
            else -> JSONObject().put("tag", tag).put("protocol", "freedom")
        }
    }

    private fun buildStream(node: ProxyNode): JSONObject {
        val stream = JSONObject().put("network", node.network).put("security", node.security)
        if (node.security == "reality") {
            val reality = JSONObject()
                .put("show", false).put("fingerprint", node.fingerprint)
                .put("serverName", node.serverName).put("publicKey", node.publicKey)
                .put("shortId", node.shortId).put("spiderX", node.spiderX)
            if (node.pqv.isNotBlank()) reality.put("mldsa65Verify", node.pqv)
            stream.put("realitySettings", reality)
        } else if (node.security == "tls") {
            stream.put(
                "tlsSettings",
                JSONObject().put("serverName", node.serverName.ifBlank { node.address })
                    .put("fingerprint", node.fingerprint).put("allowInsecure", node.allowInsecure)
            )
        }
        if (node.network == "ws") {
            val ws = JSONObject().put("path", node.wsPath.ifBlank { "/" })
            if (node.wsHost.isNotBlank()) {
                ws.put("headers", JSONObject().put("Host", node.wsHost))
            }
            stream.put("wsSettings", ws)
        }
        return stream
    }

    fun generateSingBoxConfig(node: ProxyNode, settings: AppSettings): String {
        val outbound = if (node.protocol == ProxyProtocol.HYSTERIA2) {
            JSONObject()
                .put("type", "hysteria2").put("tag", "proxy")
                .put("server", node.address).put("server_port", node.port)
                .put("password", node.password).put("up_mbps", node.upMbps).put("down_mbps", node.downMbps)
                .put("tls", JSONObject().put("enabled", true).put("server_name", node.serverName.ifBlank { node.address }).put("insecure", node.allowInsecure))
        } else {
            JSONObject()
                .put("type", "tuic").put("tag", "proxy")
                .put("server", node.address).put("server_port", node.port)
                .put("uuid", node.uuid).put("password", node.password)
                .put("congestion_control", node.congestionControl).put("udp_relay_mode", node.udpRelayMode)
                .put("tls", JSONObject().put("enabled", true).put("server_name", node.serverName.ifBlank { node.address }).put("alpn", JSONArray(listOf("h3"))).put("insecure", node.allowInsecure))
        }
        return JSONObject()
            .put("log", JSONObject().put("level", "warn"))
            .put("outbounds", JSONArray().put(outbound).put(JSONObject().put("type", "direct").put("tag", "direct")))
            .put("dns", JSONObject().put("servers", JSONArray()
                .put(JSONObject().put("tag", "remote-doh").put("address", settings.remoteDohUrl).put("detour", "proxy"))
                .put(JSONObject().put("tag", "local-cn").put("address", settings.directDnsServer).put("detour", "direct"))
            ).put("final", "remote-doh"))
            .toString(2)
    }
}
