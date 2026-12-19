// ProxyUriParser.kt
// Aviqo v4.1 for Android · 作者：K总
// 100% 本地离线解析 6 大协议链接（含 Xray v25+ 后量子 ML-KEM-768 VLESS encryption 与 pqv）
package com.k.aviqo.core

import org.json.JSONObject
import java.net.URI
import java.net.URLDecoder
import java.net.URLEncoder
import java.nio.charset.StandardCharsets
import java.util.Base64

object ProxyUriParser {
    private val schemes = listOf("vless://", "vmess://", "trojan://", "ss://", "hy2://", "hysteria2://", "tuic://")

    fun parse(rawUri: String): ProxyNode {
        val uri = rawUri.trim()
        require(uri.isNotEmpty()) { "链接不能为空" }
        val low = uri.lowercase()
        return when {
            low.startsWith("vless://") -> parseVless(uri)
            low.startsWith("vmess://") -> parseVmess(uri)
            low.startsWith("trojan://") -> parseTrojan(uri)
            low.startsWith("ss://") -> parseShadowsocks(uri)
            low.startsWith("hy2://") || low.startsWith("hysteria2://") -> parseHysteria2(uri)
            low.startsWith("tuic://") -> parseTuic(uri)
            else -> throw IllegalArgumentException("不支持的协议链接（支持 vless/vmess/trojan/ss/hy2/tuic）")
        }
    }

    fun parseBatch(rawText: String): Pair<List<ProxyNode>, Int> {
        var text = rawText.trim()
        if (schemes.none { text.lowercase().contains(it) }) {
            val decoded = runCatching { decodeBase64(text) }.getOrNull()
            if (decoded != null && schemes.any { decoded.lowercase().contains(it) }) {
                text = decoded
            }
        }
        val nodes = mutableListOf<ProxyNode>()
        val seen = HashSet<String>()
        var skipped = 0
        for (line in text.lines()) {
            val t = line.trim()
            if (t.isEmpty() || t.startsWith("#")) continue
            runCatching { parse(t) }
                .onSuccess { node ->
                    val key = "${node.protocol}|${node.address.lowercase()}|${node.port}|${node.uuid}|${node.password}|${node.encryption}"
                    if (seen.add(key)) nodes += node
                }
                .onFailure { skipped++ }
        }
        return nodes to skipped
    }

    fun buildUri(node: ProxyNode): String {
        val host = if (node.address.contains(":") && !node.address.startsWith("[")) "[${node.address}]" else node.address
        val frag = urlEncode(node.name.ifBlank { "${node.address}:${node.port}" })
        return when (node.protocol) {
            ProxyProtocol.VLESS -> {
                val params = mutableListOf(
                    "encryption=${urlEncode(node.encryption.ifBlank { "none" })}",
                    "security=${urlEncode(node.security.ifBlank { "reality" })}",
                    "type=${urlEncode(node.network.ifBlank { "tcp" })}"
                )
                if (node.flow.isNotBlank()) params += "flow=${urlEncode(node.flow)}"
                if (node.serverName.isNotBlank()) params += "sni=${urlEncode(node.serverName)}"
                if (node.fingerprint.isNotBlank()) params += "fp=${urlEncode(node.fingerprint)}"
                if (node.security == "reality") {
                    params += "pbk=${urlEncode(node.publicKey)}"
                    if (node.shortId.isNotBlank()) params += "sid=${urlEncode(node.shortId)}"
                    if (node.spiderX.isNotBlank()) params += "spx=${urlEncode(node.spiderX)}"
                    if (node.pqv.isNotBlank()) params += "pqv=${urlEncode(node.pqv)}"
                }
                "vless://${node.uuid}@$host:${node.port}?${params.joinToString("&")}#$frag"
            }
            ProxyProtocol.VMESS -> {
                val obj = JSONObject()
                    .put("v", "2").put("ps", node.name).put("add", node.address).put("port", node.port.toString())
                    .put("id", node.uuid).put("aid", node.alterId.toString()).put("scy", node.vmessSecurity)
                    .put("net", node.network).put("host", node.wsHost).put("path", node.wsPath)
                    .put("tls", if (node.security == "tls") "tls" else "").put("sni", node.serverName)
                "vmess://" + Base64.getEncoder().encodeToString(obj.toString().toByteArray(StandardCharsets.UTF_8))
            }
            ProxyProtocol.TROJAN ->
                "trojan://${urlEncode(node.password)}@$host:${node.port}?security=${node.security}&type=${node.network}&sni=${urlEncode(node.serverName)}#$frag"
            ProxyProtocol.SHADOWSOCKS -> {
                val cred = Base64.getUrlEncoder().withoutPadding()
                    .encodeToString("${node.method}:${node.password}".toByteArray(StandardCharsets.UTF_8))
                "ss://$cred@$host:${node.port}#$frag"
            }
            ProxyProtocol.HYSTERIA2 -> {
                val q = buildList {
                    if (node.serverName.isNotBlank()) add("sni=${urlEncode(node.serverName)}")
                    if (node.obfs.isNotBlank()) add("obfs=${urlEncode(node.obfs)}")
                    if (node.obfsPassword.isNotBlank()) add("obfs-password=${urlEncode(node.obfsPassword)}")
                }.joinToString("&")
                "hy2://${urlEncode(node.password)}@$host:${node.port}?$q#$frag"
            }
            ProxyProtocol.TUIC ->
                "tuic://${node.uuid}:${urlEncode(node.password)}@$host:${node.port}?sni=${urlEncode(node.serverName)}&congestion_control=${node.congestionControl}&alpn=${node.alpn.ifBlank { "h3" }}#$frag"
        }
    }

    private fun parseVless(raw: String): ProxyNode {
        val u = URI(raw)
        val uuid = urlDecode(u.rawUserInfo ?: "")
        val host = u.host ?: throw IllegalArgumentException("VLESS 缺少主机")
        val port = if (u.port > 0) u.port else throw IllegalArgumentException("VLESS 缺少端口")
        val q = parseQuery(u.rawQuery)
        val remark = urlDecode(u.rawFragment ?: "").ifBlank { "$host:$port" }
        val node = ProxyNode(
            name = remark,
            protocol = ProxyProtocol.VLESS,
            address = host,
            port = port,
            uuid = uuid,
            flow = q["flow"] ?: "xtls-rprx-vision",
            encryption = q["encryption"] ?: "none", // 原生兼容 none 与 mlkem768x256plus.*
            pqv = q["pqv"] ?: "",
            network = (q["type"] ?: "tcp").lowercase(),
            security = (q["security"] ?: "reality").lowercase(),
            serverName = q["sni"] ?: "",
            fingerprint = (q["fp"] ?: "chrome").lowercase(),
            publicKey = q["pbk"] ?: "",
            shortId = q["sid"] ?: "",
            spiderX = q["spx"] ?: "/",
            alpn = q["alpn"] ?: "",
            wsPath = q["path"] ?: "/",
            wsHost = q["host"] ?: ""
        )
        val errs = node.validate()
        require(errs.isEmpty()) { errs.joinToString("；") }
        return node
    }

    private fun parseVmess(raw: String): ProxyNode {
        val obj = JSONObject(decodeBase64(raw.removePrefix("vmess://")))
        val host = obj.optString("add")
        val port = obj.optString("port", "443").toIntOrNull() ?: 443
        val node = ProxyNode(
            name = obj.optString("ps").ifBlank { "$host:$port" },
            protocol = ProxyProtocol.VMESS,
            address = host,
            port = port,
            uuid = obj.optString("id"),
            alterId = obj.optString("aid", "0").toIntOrNull() ?: 0,
            vmessSecurity = obj.optString("scy", "auto"),
            flow = "",
            encryption = "none",
            network = obj.optString("net", "tcp").lowercase(),
            security = obj.optString("tls", "none").ifBlank { "none" }.lowercase(),
            serverName = obj.optString("sni").ifBlank { obj.optString("host") },
            publicKey = "",
            shortId = "",
            wsPath = obj.optString("path", "/"),
            wsHost = obj.optString("host")
        )
        val errs = node.validate()
        require(errs.isEmpty()) { errs.joinToString("；") }
        return node
    }

    private fun parseTrojan(raw: String): ProxyNode {
        val u = URI(raw)
        val pass = urlDecode(u.rawUserInfo ?: "")
        val host = u.host ?: throw IllegalArgumentException("Trojan 缺少主机")
        val port = if (u.port > 0) u.port else 443
        val q = parseQuery(u.rawQuery)
        val node = ProxyNode(
            name = urlDecode(u.rawFragment ?: "").ifBlank { "$host:$port" },
            protocol = ProxyProtocol.TROJAN,
            address = host,
            port = port,
            uuid = "",
            password = pass,
            flow = "",
            network = (q["type"] ?: "tcp").lowercase(),
            security = (q["security"] ?: "tls").lowercase(),
            serverName = q["sni"] ?: host,
            publicKey = "",
            shortId = "",
            allowInsecure = q["allowInsecure"] == "1"
        )
        val errs = node.validate()
        require(errs.isEmpty()) { errs.joinToString("；") }
        return node
    }

    private fun parseShadowsocks(raw: String): ProxyNode {
        var body = raw.removePrefix("ss://")
        var remark = ""
        if ("#" in body) {
            val parts = body.split("#", limit = 2)
            body = parts[0]
            remark = urlDecode(parts[1])
        }
        body = body.substringBefore("?")
        val (userInfo, hostPort) = if ("@" in body) {
            val idx = body.lastIndexOf('@')
            val rawUser = body.substring(0, idx)
            val decodedUser = if (":" in rawUser) rawUser else decodeBase64(rawUser)
            decodedUser to body.substring(idx + 1)
        } else {
            val decoded = decodeBase64(body)
            val idx = decoded.lastIndexOf('@')
            require(idx > 0) { "Shadowsocks 缺少 @" }
            decoded.substring(0, idx) to decoded.substring(idx + 1)
        }
        val colon = userInfo.indexOf(':')
        require(colon > 0) { "Shadowsocks 缺少 method:password" }
        val hp = URI("ss://$hostPort")
        val host = hp.host ?: throw IllegalArgumentException("Shadowsocks 缺少主机")
        val port = if (hp.port > 0) hp.port else throw IllegalArgumentException("Shadowsocks 缺少端口")
        return ProxyNode(
            name = remark.ifBlank { "$host:$port" },
            protocol = ProxyProtocol.SHADOWSOCKS,
            address = host,
            port = port,
            uuid = "",
            password = userInfo.substring(colon + 1),
            method = userInfo.substring(0, colon),
            flow = "",
            network = "tcp",
            security = "none",
            serverName = "",
            publicKey = "",
            shortId = ""
        )
    }

    private fun parseHysteria2(raw: String): ProxyNode {
        val normalized = "hysteria2://" + raw.substringAfter("://")
        val u = URI(normalized)
        val pass = urlDecode(u.rawUserInfo ?: "")
        val host = u.host ?: throw IllegalArgumentException("Hysteria2 缺少主机")
        val port = if (u.port > 0) u.port else 443
        val q = parseQuery(u.rawQuery)
        return ProxyNode(
            name = urlDecode(u.rawFragment ?: "").ifBlank { "$host:$port" },
            protocol = ProxyProtocol.HYSTERIA2,
            address = host,
            port = port,
            uuid = "",
            password = pass,
            flow = "",
            network = "udp",
            security = "tls",
            serverName = q["sni"] ?: host,
            publicKey = "",
            shortId = "",
            obfs = q["obfs"] ?: "",
            obfsPassword = q["obfs-password"] ?: "",
            allowInsecure = q["insecure"] == "1"
        )
    }

    private fun parseTuic(raw: String): ProxyNode {
        val u = URI(raw)
        val ui = u.rawUserInfo ?: throw IllegalArgumentException("TUIC 缺少认证信息")
        val colon = ui.indexOf(':')
        require(colon > 0) { "TUIC 需包含 uuid:password" }
        val uuid = urlDecode(ui.substring(0, colon))
        val pass = urlDecode(ui.substring(colon + 1))
        val host = u.host ?: throw IllegalArgumentException("TUIC 缺少主机")
        val port = if (u.port > 0) u.port else 443
        val q = parseQuery(u.rawQuery)
        val node = ProxyNode(
            name = urlDecode(u.rawFragment ?: "").ifBlank { "$host:$port" },
            protocol = ProxyProtocol.TUIC,
            address = host,
            port = port,
            uuid = uuid,
            password = pass,
            flow = "",
            network = "udp",
            security = "tls",
            serverName = q["sni"] ?: host,
            publicKey = "",
            shortId = "",
            alpn = q["alpn"] ?: "h3",
            congestionControl = q["congestion_control"] ?: "bbr",
            udpRelayMode = q["udp_relay_mode"] ?: "native",
            allowInsecure = q["allow_insecure"] == "1"
        )
        val errs = node.validate()
        require(errs.isEmpty()) { errs.joinToString("；") }
        return node
    }

    private fun parseQuery(rawQuery: String?): Map<String, String> {
        if (rawQuery.isNullOrBlank()) return emptyMap()
        return rawQuery.split("&").mapNotNull { pair ->
            val idx = pair.indexOf('=')
            if (idx <= 0) null
            else urlDecode(pair.substring(0, idx)) to urlDecode(pair.substring(idx + 1))
        }.toMap()
    }

    private fun decodeBase64(raw: String): String {
        val clean = raw.replace("-", "+").replace("_", "/").replace("\\s".toRegex(), "")
        val pad = (4 - clean.length % 4) % 4
        val bytes = Base64.getDecoder().decode(clean + "=".repeat(pad))
        return String(bytes, StandardCharsets.UTF_8)
    }

    private fun urlDecode(s: String): String =
        runCatching { URLDecoder.decode(s, "UTF-8") }.getOrDefault(s)

    private fun urlEncode(s: String): String =
        URLEncoder.encode(s, "UTF-8").replace("+", "%20")
}
