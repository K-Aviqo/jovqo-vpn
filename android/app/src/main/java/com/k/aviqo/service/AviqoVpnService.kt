// AviqoVpnService.kt
// Aviqo v4.1 for Android · 作者：K总
// VpnService 建立 TUN，把 fd 经环境变量 xray.tun.fd 交给 Aviqo Core 内核进程真转发；
// 内核缺失或启动失败时明确报错停止，绝不假装连接。
package com.k.aviqo.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Intent
import android.net.VpnService
import android.os.Build
import android.os.ParcelFileDescriptor
import com.k.aviqo.core.AviqoMeta
import com.k.aviqo.core.LocalCrashLogger
import java.io.File
import kotlin.concurrent.thread

class AviqoVpnService : VpnService() {
    companion object {
        const val ACTION_START = "com.k.aviqo.START_VPN"
        const val ACTION_STOP = "com.k.aviqo.STOP_VPN"
        const val EXTRA_CONFIG_JSON = "config_json"
        const val EXTRA_DNS_ANTI_LEAK = "dns_anti_leak"
        const val EXTRA_BLOCK_IPV6 = "block_ipv6"
        private const val CHANNEL_ID = "aviqo_vpn_channel"
        private const val NOTIF_ID = 4001
    }

    private var tunInterface: ParcelFileDescriptor? = null
    private var coreProcess: Process? = null
    @Volatile private var stopping = false

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopVpnTunnel()
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_START -> {
                val configJson = intent.getStringExtra(EXTRA_CONFIG_JSON).orEmpty()
                val dnsAntiLeak = intent.getBooleanExtra(EXTRA_DNS_ANTI_LEAK, true)
                val blockIpv6 = intent.getBooleanExtra(EXTRA_BLOCK_IPV6, false)
                startForeground(NOTIF_ID, buildNotification("正在启动 Aviqo Core 内核…"))
                thread(name = "aviqo-core-start") {
                    startVpnTunnel(configJson, dnsAntiLeak, blockIpv6)
                }
            }
        }
        return START_STICKY
    }

    private fun coreBinary(): File =
        File(applicationInfo.nativeLibraryDir, "libaviqo-core.so")

    private fun startVpnTunnel(configJson: String, dnsAntiLeak: Boolean, blockIpv6: Boolean) {
        stopVpnTunnel()
        stopping = false
        try {
            val core = coreBinary()
            check(core.exists()) { "内核缺失：${core.absolutePath} 不存在，无法真连接" }
            check(configJson.isNotBlank()) { "配置为空" }

            val builder = Builder()
                .setSession("${AviqoMeta.APP_NAME} v${AviqoMeta.VERSION}")
                .setMtu(1500)
                .addAddress("172.19.0.1", 30)
                .addRoute("0.0.0.0", 0)
            if (!blockIpv6) {
                builder.addAddress("fdfe:dcba:9876::1", 126)
                builder.addRoute("::", 0)
            }
            if (dnsAntiLeak) builder.addDnsServer("172.19.0.2")
            runCatching { builder.addDisallowedApplication(packageName) }

            val pfd = builder.establish()
                ?: throw IllegalStateException("无法建立 Android TUN 虚拟网卡")
            tunInterface = pfd

            val assetDir = File(filesDir, "geo").apply { mkdirs() }
            listOf("geoip.dat", "geosite.dat").forEach { name ->
                val dst = File(assetDir, name)
                if (!dst.exists() || dst.length() == 0L) {
                    runCatching {
                        assets.open(name).use { input ->
                            dst.outputStream().use { input.copyTo(it) }
                        }
                    }
                }
            }

            val configFile = File(filesDir, "config.json")
            configFile.writeText(configJson)
            val logFile = File(filesDir, "core.log")

            val pb = ProcessBuilder(core.absolutePath, "run", "-c", configFile.absolutePath)
                .directory(filesDir)
                .redirectErrorStream(true)
                .redirectOutput(logFile)
            pb.environment()["xray.tun.fd"] = pfd.fd.toString()
            pb.environment()["XRAY_TUN_FD"] = pfd.fd.toString()
            pb.environment()["XRAY_LOCATION_ASSET"] = assetDir.absolutePath
            val proc = pb.start()
            coreProcess = proc

            thread(name = "aviqo-core-watch") {
                val code = runCatching { proc.waitFor() }.getOrDefault(-1)
                if (!stopping) {
                    val tail = runCatching { logFile.readText().takeLast(400) }.getOrDefault("")
                    LocalCrashLogger.recordHandled(
                        "AviqoVpnService.coreExit",
                        IllegalStateException("core exit=$code $tail")
                    )
                    val nm = getSystemService(NotificationManager::class.java)
                    nm.notify(NOTIF_ID, buildNotification("内核已退出（code=$code），连接已断开"))
                    stopVpnTunnel()
                    stopSelf()
                }
            }
            val nm = getSystemService(NotificationManager::class.java)
            nm.notify(NOTIF_ID, buildNotification("已开启 TUN 加密隧道 · Aviqo Core"))
        } catch (t: Throwable) {
            LocalCrashLogger.recordHandled("AviqoVpnService.start", t)
            val nm = getSystemService(NotificationManager::class.java)
            nm.notify(NOTIF_ID, buildNotification("连接失败：${t.message}"))
            stopVpnTunnel()
            stopSelf()
        }
    }

    private fun stopVpnTunnel() {
        stopping = true
        runCatching { coreProcess?.destroy() }
        coreProcess = null
        runCatching { tunInterface?.close() }
        tunInterface = null
    }

    override fun onRevoke() {
        stopVpnTunnel()
        stopSelf()
        super.onRevoke()
    }

    override fun onDestroy() {
        stopVpnTunnel()
        super.onDestroy()
    }

    private fun buildNotification(content: String): Notification {
        val nm = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL_ID, "Aviqo 隧道状态", NotificationManager.IMPORTANCE_LOW)
            )
        }
        val b = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION") Notification.Builder(this)
        }
        return b
            .setContentTitle("${AviqoMeta.APP_NAME} v${AviqoMeta.VERSION} · 作者：${AviqoMeta.AUTHOR}")
            .setContentText(content)
            .setOngoing(true)
            .setSmallIcon(android.R.drawable.ic_lock_lock)
            .build()
    }
}
