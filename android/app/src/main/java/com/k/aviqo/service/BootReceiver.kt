// BootReceiver.kt
// Aviqo v4.1 for Android · 作者：K总 · 开机自启（用户开启且已授权 VPN 时才启动）
package com.k.aviqo.service

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.net.VpnService
import com.k.aviqo.core.CoreConfigGenerator
import com.k.aviqo.core.Prefs

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return
        val settings = Prefs.loadSettings(context)
        if (!settings.autostartEnabled) return
        val nodes = Prefs.loadNodes(context).filter { !it.isPlaceholder }
        val node = nodes.firstOrNull { it.id == Prefs.loadSelectedId(context) }
            ?: nodes.firstOrNull() ?: return
        if (node.protocol.requiredCore != "xray") return
        // 未授权过 VPN 时 prepare() 非空，无法自启，静默跳过等用户手动连接
        if (VpnService.prepare(context) != null) return
        val cfg = CoreConfigGenerator.generateXrayConfig(node, settings, nodes)
        val i = Intent(context, AviqoVpnService::class.java).apply {
            action = AviqoVpnService.ACTION_START
            putExtra(AviqoVpnService.EXTRA_CONFIG_JSON, cfg)
            putExtra(AviqoVpnService.EXTRA_DNS_ANTI_LEAK, settings.dnsAntiLeak)
            putExtra(AviqoVpnService.EXTRA_BLOCK_IPV6, settings.blockIpv6Leak)
        }
        runCatching { context.startForegroundService(i) }
    }
}
