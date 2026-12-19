// Prefs.kt
// Aviqo v4.1 for Android · 作者：K总 · 本地持久化（节点/设置/语言，纯本地不上传）
package com.k.aviqo.core

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

object Prefs {
    private const val NAME = "aviqo_prefs"

    fun loadLanguage(ctx: Context): AppLanguage {
        val code = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getString("language", "zh")
        return if (code == "en") AppLanguage.EN else AppLanguage.ZH
    }

    fun saveLanguage(ctx: Context, lang: AppLanguage) {
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).edit()
            .putString("language", lang.code).apply()
    }

    fun saveState(ctx: Context, nodes: List<ProxyNode>, settings: AppSettings, selectedId: String) {
        val arr = JSONArray()
        nodes.forEach { arr.put(nodeToJson(it)) }
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).edit()
            .putString("nodes", arr.toString())
            .putString("selected_id", selectedId)
            .putString("theme", settings.theme.name)
            .putBoolean("dns_anti_leak", settings.dnsAntiLeak)
            .putBoolean("encrypt", settings.encryptConfigEnabled)
            .putBoolean("autostart", settings.autostartEnabled)
            .putString("subscription_url", settings.subscriptionUrl)
            .putString("routing", settings.routingMode.name)
            .apply()
    }

    fun loadNodes(ctx: Context): List<ProxyNode> {
        val raw = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getString("nodes", null)
            ?: return emptyList()
        return runCatching {
            val arr = JSONArray(raw)
            (0 until arr.length()).map { nodeFromJson(arr.getJSONObject(it)) }
        }.getOrDefault(emptyList())
    }

    fun loadSelectedId(ctx: Context): String =
        ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE).getString("selected_id", "") ?: ""

    fun loadSettings(ctx: Context): AppSettings {
        val p = ctx.getSharedPreferences(NAME, Context.MODE_PRIVATE)
        val base = AppSettings()
        return base.copy(
            theme = runCatching { GlassTheme.valueOf(p.getString("theme", base.theme.name)!!) }
                .getOrDefault(base.theme),
            dnsAntiLeak = p.getBoolean("dns_anti_leak", base.dnsAntiLeak),
            encryptConfigEnabled = p.getBoolean("encrypt", base.encryptConfigEnabled),
            autostartEnabled = p.getBoolean("autostart", false),
            subscriptionUrl = p.getString("subscription_url", "") ?: "",
            routingMode = runCatching { RoutingMode.valueOf(p.getString("routing", base.routingMode.name)!!) }
                .getOrDefault(base.routingMode)
        )
    }

    private fun nodeToJson(n: ProxyNode): JSONObject = JSONObject()
        .put("id", n.id).put("name", n.name).put("protocol", n.protocol.name)
        .put("address", n.address).put("port", n.port).put("uuid", n.uuid)
        .put("password", n.password).put("method", n.method).put("alterId", n.alterId)
        .put("vmessSecurity", n.vmessSecurity).put("flow", n.flow)
        .put("encryption", n.encryption).put("pqv", n.pqv).put("network", n.network)
        .put("security", n.security).put("serverName", n.serverName)
        .put("fingerprint", n.fingerprint).put("publicKey", n.publicKey)
        .put("shortId", n.shortId).put("spiderX", n.spiderX).put("alpn", n.alpn)
        .put("wsPath", n.wsPath).put("wsHost", n.wsHost)
        .put("allowInsecure", n.allowInsecure).put("obfs", n.obfs)
        .put("obfsPassword", n.obfsPassword)
        .put("congestionControl", n.congestionControl).put("udpRelayMode", n.udpRelayMode)
        .put("upMbps", n.upMbps).put("downMbps", n.downMbps)

    private fun nodeFromJson(o: JSONObject): ProxyNode = ProxyNode(
        id = o.optString("id").ifBlank { java.util.UUID.randomUUID().toString() },
        name = o.optString("name", "Node"),
        protocol = runCatching { ProxyProtocol.valueOf(o.optString("protocol")) }
            .getOrDefault(ProxyProtocol.VLESS),
        address = o.optString("address"), port = o.optInt("port", 443),
        uuid = o.optString("uuid"), password = o.optString("password"),
        method = o.optString("method", "2022-blake3-aes-128-gcm"),
        alterId = o.optInt("alterId", 0), vmessSecurity = o.optString("vmessSecurity", "auto"),
        flow = o.optString("flow"), encryption = o.optString("encryption", "none"),
        pqv = o.optString("pqv"), network = o.optString("network", "tcp"),
        security = o.optString("security", "reality"),
        serverName = o.optString("serverName"), fingerprint = o.optString("fingerprint", "chrome"),
        publicKey = o.optString("publicKey"), shortId = o.optString("shortId"),
        spiderX = o.optString("spiderX", "/"), alpn = o.optString("alpn"),
        wsPath = o.optString("wsPath", "/"), wsHost = o.optString("wsHost"),
        allowInsecure = o.optBoolean("allowInsecure", false),
        obfs = o.optString("obfs"), obfsPassword = o.optString("obfsPassword"),
        congestionControl = o.optString("congestionControl", "bbr"),
        udpRelayMode = o.optString("udpRelayMode", "native"),
        upMbps = o.optInt("upMbps", 100), downMbps = o.optInt("downMbps", 100)
    )
}
