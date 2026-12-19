// MainActivity.kt
// Aviqo v4.1 for Android · 作者：K总 · 液态玻璃主界面（中英双语）
package com.k.aviqo.ui

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.BitmapFactory
import android.net.TrafficStats
import android.net.VpnService
import android.os.Bundle
import android.os.Process
import android.provider.Settings
import android.util.Base64
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import com.google.zxing.BinaryBitmap
import com.google.zxing.MultiFormatReader
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.HybridBinarizer
import com.k.aviqo.core.AppLanguage
import com.k.aviqo.core.AppSettings
import com.k.aviqo.core.AviqoMeta
import com.k.aviqo.core.CoreConfigGenerator
import com.k.aviqo.core.DnsLeakTester
import com.k.aviqo.core.GlassTheme
import com.k.aviqo.core.I18n
import com.k.aviqo.core.LocalCrashLogger
import com.k.aviqo.core.OfflineQrToolkit
import com.k.aviqo.core.Prefs
import com.k.aviqo.core.ProxyNode
import com.k.aviqo.core.ProxyUriParser
import com.k.aviqo.service.AviqoVpnService
import java.io.File
import java.net.HttpURLConnection
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URL
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                AviqoAndroidScreen()
            }
        }
    }
}

private fun fmtDuration(sec: Long): String {
    val h = sec / 3600; val m = (sec % 3600) / 60; val s = sec % 60
    return "%02d:%02d:%02d".format(h, m, s)
}

private fun fmtBytes(b: Long): String = when {
    b < 1024 -> "$b B"
    b < 1024 * 1024 -> "%.1f KB".format(b / 1024.0)
    b < 1024L * 1024 * 1024 -> "%.1f MB".format(b / 1048576.0)
    else -> "%.2f GB".format(b / 1073741824.0)
}

@Composable
private fun AviqoAndroidScreen() {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()

    var lang by remember { mutableStateOf(Prefs.loadLanguage(ctx)) }
    fun t(key: String) = I18n.t(lang, key)

    var tab by remember { mutableIntStateOf(0) }
    var settings by remember { mutableStateOf(Prefs.loadSettings(ctx)) }
    var nodes by remember {
        val saved = Prefs.loadNodes(ctx)
        mutableStateOf(if (saved.isEmpty()) listOf(ProxyNode()) else saved)
    }
    var selectedId by remember {
        val saved = Prefs.loadSelectedId(ctx)
        mutableStateOf(if (nodes.any { it.id == saved }) saved else nodes.first().id)
    }
    var isConnected by remember { mutableStateOf(false) }
    var connectedAt by remember { mutableLongStateOf(0L) }
    var uptimeSec by remember { mutableLongStateOf(0L) }
    var trafficText by remember { mutableStateOf("↑ 0 B  ↓ 0 B") }
    var statusText by remember {
        mutableStateOf("Aviqo v${AviqoMeta.VERSION} · 作者：${AviqoMeta.AUTHOR} · 零联网上报")
    }
    var dnsReport by remember { mutableStateOf("") }
    var exitIpText by remember { mutableStateOf("") }
    var subUrl by remember { mutableStateOf(settings.subscriptionUrl) }
    val latencyMap = remember { mutableStateMapOf<String, String>() }
    var qrShareNode by remember { mutableStateOf<ProxyNode?>(null) }
    var showCamera by remember { mutableStateOf(false) }

    val selectedNode = nodes.firstOrNull { it.id == selectedId } ?: nodes.first()

    fun persist() = Prefs.saveState(ctx, nodes, settings, selectedId)

    fun importParsed(parsed: List<ProxyNode>, skipped: Int) {
        if (parsed.isEmpty()) {
            statusText = t("import_fail")
            return
        }
        nodes = if (nodes.size == 1 && nodes[0].isPlaceholder) parsed else nodes + parsed
        selectedId = parsed.first().id
        statusText = t("imported").format(parsed.size) +
            if (skipped > 0) "（跳过 $skipped）" else ""
        persist()
    }

    fun startVpn() {
        if (selectedNode.protocol.requiredCore != "xray") {
            statusText = t("singbox_note")
            return
        }
        val core = File(ctx.applicationInfo.nativeLibraryDir, "libaviqo-core.so")
        if (!core.exists()) {
            statusText = t("core_missing")
            return
        }
        val cfg = CoreConfigGenerator.generateXrayConfig(selectedNode, settings, nodes)
        val i = Intent(ctx, AviqoVpnService::class.java).apply {
            action = AviqoVpnService.ACTION_START
            putExtra(AviqoVpnService.EXTRA_CONFIG_JSON, cfg)
            putExtra(AviqoVpnService.EXTRA_DNS_ANTI_LEAK, settings.dnsAntiLeak)
            putExtra(AviqoVpnService.EXTRA_BLOCK_IPV6, settings.blockIpv6Leak)
        }
        ctx.startForegroundService(i)
        isConnected = true
        connectedAt = System.currentTimeMillis()
        statusText = "${t("started")}：[${selectedNode.protocol.badge}] ${selectedNode.name}"
    }

    val vpnLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { res ->
        if (res.resultCode == android.app.Activity.RESULT_OK) startVpn()
    }

    val qrPicker = rememberLauncherForActivityResult(
        ActivityResultContracts.GetContent()
    ) { uri ->
        if (uri != null) {
            runCatching {
                val bmp = ctx.contentResolver.openInputStream(uri)?.use {
                    BitmapFactory.decodeStream(it)
                }
                val decoded = bmp?.let { OfflineQrToolkit.decodeBitmap(it) }
                if (!decoded.isNullOrBlank()) {
                    val (parsed, skipped) = ProxyUriParser.parseBatch(decoded)
                    importParsed(parsed, skipped)
                } else {
                    statusText = t("qr_fail")
                }
            }.onFailure { statusText = "${t("qr_fail")}：${it.message}" }
        }
    }

    val cameraPermLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted -> if (granted) showCamera = true }

    // 连接时长 + 本应用流量（TrafficStats 真实计数，非假数据）
    LaunchedEffect(isConnected) {
        if (!isConnected) {
            uptimeSec = 0
            trafficText = "↑ 0 B  ↓ 0 B"
            return@LaunchedEffect
        }
        val uid = Process.myUid()
        val baseRx = TrafficStats.getUidRxBytes(uid)
        val baseTx = TrafficStats.getUidTxBytes(uid)
        while (true) {
            uptimeSec = (System.currentTimeMillis() - connectedAt) / 1000
            val rx = TrafficStats.getUidRxBytes(uid)
            val tx = TrafficStats.getUidTxBytes(uid)
            if (rx >= 0 && tx >= 0 && baseRx >= 0 && baseTx >= 0) {
                trafficText = "↑ ${fmtBytes(tx - baseTx)}  ↓ ${fmtBytes(rx - baseRx)}"
            }
            delay(1000)
        }
    }

    val fg = LiquidGlassPalette.textPrimary(settings.theme)
    val subFg = LiquidGlassPalette.textSecondary(settings.theme)

    Scaffold(
        containerColor = Color.Transparent,
        bottomBar = {
            NavigationBar {
                listOf("control", "nodes", "security", "about", "logs")
                    .forEachIndexed { i, key ->
                        NavigationBarItem(
                            selected = tab == i,
                            onClick = { tab = i },
                            icon = { Text(listOf("◉", "◈", "🛡", "ⓘ", "▤")[i]) },
                            label = { Text(t(key), fontSize = 12.5.sp) }
                        )
                    }
            }
        }
    ) { pad ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .background(LiquidGlassPalette.bgBrush(settings.theme))
                .padding(pad)
                .padding(16.dp)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Row(
                Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text(
                    "Aviqo v${AviqoMeta.VERSION}",
                    color = fg, fontSize = 24.sp, fontWeight = FontWeight.Bold
                )
                OutlinedButton(onClick = {
                    lang = if (lang == AppLanguage.ZH) AppLanguage.EN else AppLanguage.ZH
                    Prefs.saveLanguage(ctx, lang)
                }) { Text("🌐 中文 · EN") }
            }
            Text(
                "作者：${AviqoMeta.AUTHOR} · Apple Liquid Glass · ${t("zero_telemetry")}",
                color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium
            )

            when (tab) {
                0 -> {
                    LiquidGlassCard(settings.theme) {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(
                                if (isConnected) t("connected") else t("disconnected"),
                                color = fg, fontSize = 19.sp, fontWeight = FontWeight.Bold
                            )
                            Text(
                                "[${selectedNode.protocol.badge}] ${selectedNode.name} " +
                                    "(${selectedNode.address}:${selectedNode.port})" +
                                    if (selectedNode.isPostQuantumMlkem) " · ML-KEM-768" else "",
                                color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium
                            )
                            if (isConnected) {
                                Text(
                                    "${t("duration")} ${fmtDuration(uptimeSec)} · " +
                                        "${t("traffic")} $trafficText",
                                    color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium
                                )
                            }
                            Text(statusText, color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
                            Button(
                                onClick = {
                                    if (isConnected) {
                                        ctx.startService(
                                            Intent(ctx, AviqoVpnService::class.java).apply {
                                                action = AviqoVpnService.ACTION_STOP
                                            }
                                        )
                                        isConnected = false
                                        statusText = t("stopped")
                                    } else if (selectedNode.isPlaceholder) {
                                        statusText = t("placeholder_warn")
                                    } else {
                                        val prep = VpnService.prepare(ctx)
                                        if (prep != null) vpnLauncher.launch(prep) else startVpn()
                                    }
                                },
                                modifier = Modifier.fillMaxWidth()
                            ) {
                                Text(if (isConnected) t("disconnect") else t("connect"))
                            }
                        }
                    }

                    LiquidGlassCard(settings.theme) {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Row(
                                Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween
                            ) {
                                Text("${t("theme")}：${settings.theme.title}", color = fg, fontSize = 14.sp, fontWeight = FontWeight.Medium)
                                OutlinedButton(onClick = {
                                    val all = GlassTheme.entries
                                    settings = settings.copy(
                                        theme = all[(all.indexOf(settings.theme) + 1) % all.size]
                                    )
                                    persist()
                                }) { Text(t("switch")) }
                            }
                            Row(
                                Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween
                            ) {
                                Text(t("exit_ip"), color = fg, fontSize = 14.sp, fontWeight = FontWeight.Medium)
                                OutlinedButton(onClick = {
                                    exitIpText = t("checking")
                                    scope.launch {
                                        exitIpText = withContext(Dispatchers.IO) {
                                            runCatching {
                                                val conn = URL(settings.exitIpUrl)
                                                    .openConnection() as HttpURLConnection
                                                conn.connectTimeout = 8000
                                                conn.readTimeout = 8000
                                                val body = conn.inputStream.bufferedReader().readText()
                                                conn.disconnect()
                                                body.trim()
                                            }.getOrElse { "失败：${it.message}" }
                                        }
                                    }
                                }) { Text(t("check")) }
                            }
                            if (exitIpText.isNotBlank()) {
                                Text(exitIpText, color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
                            }
                        }
                    }
                }

                1 -> {
                    Text(t("node_title"), color = fg, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = {
                            val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                            val clip = cm.primaryClip?.getItemAt(0)?.coerceToText(ctx)
                                ?.toString().orEmpty()
                            val (parsed, skipped) = ProxyUriParser.parseBatch(clip)
                            importParsed(parsed, skipped)
                        }) { Text(t("clipboard_import")) }
                        OutlinedButton(onClick = { qrPicker.launch("image/*") }) {
                            Text(t("scan_image"))
                        }
                        OutlinedButton(onClick = {
                            if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.CAMERA)
                                == PackageManager.PERMISSION_GRANTED
                            ) showCamera = true
                            else cameraPermLauncher.launch(Manifest.permission.CAMERA)
                        }) { Text(t("scan_camera")) }
                    }
                    LiquidGlassCard(settings.theme) {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(t("subscription"), color = fg, fontWeight = FontWeight.SemiBold)
                            OutlinedTextField(
                                value = subUrl,
                                onValueChange = { subUrl = it },
                                label = { Text(t("sub_hint")) },
                                modifier = Modifier.fillMaxWidth(),
                                singleLine = true
                            )
                            Button(
                                onClick = {
                                    val url = subUrl.trim()
                                    if (!url.startsWith("http")) {
                                        statusText = t("sub_fail")
                                        return@Button
                                    }
                                    statusText = t("checking")
                                    scope.launch {
                                        val result = withContext(Dispatchers.IO) {
                                            runCatching {
                                                val conn = URL(url)
                                                    .openConnection() as HttpURLConnection
                                                conn.connectTimeout = 15000
                                                conn.readTimeout = 15000
                                                conn.setRequestProperty("User-Agent", "Aviqo/4.1")
                                                val body = conn.inputStream.bufferedReader().readText()
                                                conn.disconnect()
                                                val decoded = runCatching {
                                                    String(
                                                        Base64.decode(
                                                            body.trim().replace("\n", ""),
                                                            Base64.DEFAULT
                                                        )
                                                    )
                                                }.getOrDefault(body)
                                                ProxyUriParser.parseBatch(
                                                    if (decoded.contains("://")) decoded else body
                                                )
                                            }
                                        }
                                        result.onSuccess { (parsed, skipped) ->
                                            settings = settings.copy(subscriptionUrl = url)
                                            importParsed(parsed, skipped)
                                        }.onFailure {
                                            statusText = "${t("sub_fail")}：${it.message}"
                                        }
                                    }
                                },
                                modifier = Modifier.fillMaxWidth()
                            ) { Text(t("update_sub")) }
                        }
                    }
                    nodes.forEach { n ->
                        LiquidGlassCard(settings.theme) {
                            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                Row(
                                    Modifier.fillMaxWidth(),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween
                                ) {
                                    Column(Modifier.weight(1f)) {
                                        Text(
                                            "[${n.protocol.badge}] ${n.name}" +
                                                if (n.isPostQuantumMlkem) " · ML-KEM" else "",
                                            color = fg, fontWeight = FontWeight.SemiBold
                                        )
                                        Text(
                                            "${n.address}:${n.port}" +
                                                (latencyMap[n.id]?.let { " · $it" } ?: ""),
                                            color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium
                                        )
                                    }
                                    OutlinedButton(onClick = {
                                        selectedId = n.id
                                        persist()
                                    }) {
                                        Text(if (selectedId == n.id) t("current") else t("use"))
                                    }
                                }
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    OutlinedButton(onClick = {
                                        latencyMap[n.id] = t("testing")
                                        scope.launch {
                                            latencyMap[n.id] = withContext(Dispatchers.IO) {
                                                val start = System.currentTimeMillis()
                                                runCatching {
                                                    Socket().use { sock ->
                                                        sock.connect(
                                                            InetSocketAddress(n.address, n.port),
                                                            5000
                                                        )
                                                    }
                                                    "${System.currentTimeMillis() - start} ms"
                                                }.getOrElse { "超时/失败" }
                                            }
                                        }
                                    }) { Text(t("latency")) }
                                    OutlinedButton(onClick = { qrShareNode = n }) {
                                        Text(t("share_qr"))
                                    }
                                    OutlinedButton(onClick = {
                                        if (nodes.size > 1) {
                                            nodes = nodes.filter { it.id != n.id }
                                            if (selectedId == n.id) {
                                                selectedId = nodes.first().id
                                            }
                                            statusText = t("deleted")
                                            persist()
                                        }
                                    }) { Text(t("delete")) }
                                }
                            }
                        }
                    }
                }

                2 -> {
                    Text(t("security_title"), color = fg, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                    LiquidGlassCard(settings.theme) {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Row(
                                Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween
                            ) {
                                Text(t("doh"), color = fg)
                                Switch(
                                    checked = settings.dnsAntiLeak,
                                    onCheckedChange = {
                                        settings = settings.copy(dnsAntiLeak = it); persist()
                                    }
                                )
                            }
                            Row(
                                Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween
                            ) {
                                Text(t("keystore"), color = fg)
                                Switch(
                                    checked = settings.encryptConfigEnabled,
                                    onCheckedChange = {
                                        settings = settings.copy(encryptConfigEnabled = it); persist()
                                    }
                                )
                            }
                            Row(
                                Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween
                            ) {
                                Text(t("autostart"), color = fg)
                                Switch(
                                    checked = settings.autostartEnabled,
                                    onCheckedChange = {
                                        settings = settings.copy(autostartEnabled = it); persist()
                                    }
                                )
                            }
                            Button(
                                onClick = {
                                    ctx.startActivity(Intent(Settings.ACTION_VPN_SETTINGS))
                                },
                                modifier = Modifier.fillMaxWidth()
                            ) { Text(t("kill_switch")) }
                            OutlinedButton(
                                onClick = {
                                    dnsReport = t("checking")
                                    scope.launch {
                                        val r = withContext(Dispatchers.IO) {
                                            DnsLeakTester.runManualCheck(settings.dnsAntiLeak)
                                        }
                                        dnsReport = r.summary
                                    }
                                },
                                modifier = Modifier.fillMaxWidth()
                            ) { Text(t("dns_check")) }
                            if (dnsReport.isNotBlank()) {
                                Text(dnsReport, color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
                            }
                        }
                    }
                }

                3 -> {
                    Text(t("about_title"), color = fg, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                    LiquidGlassCard(settings.theme) {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Text(I18n.ABOUT_ZH, color = fg, fontSize = 15.sp)
                            Text(I18n.ABOUT_EN, color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
                            Text(
                                "${t("version")} v${AviqoMeta.VERSION} · Android",
                                color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium
                            )
                            Text(t("core_note"), color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
                            Text(t("zero_telemetry"), color = subFg, fontSize = 13.5.sp, fontWeight = FontWeight.Medium)
                        }
                    }
                }

                4 -> {
                    Text(t("logs_title"), color = fg, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                    val logs = LocalCrashLogger.listLogs()
                    OutlinedButton(onClick = {
                        LocalCrashLogger.clearAll()
                        statusText = t("clear_logs")
                    }) { Text(t("clear_logs")) }
                    LiquidGlassCard(settings.theme) {
                        if (logs.isEmpty()) {
                            Text(t("no_logs"), color = subFg)
                        } else {
                            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                logs.take(5).forEach { f ->
                                    Text(f.name, color = fg, fontWeight = FontWeight.SemiBold)
                                    Text(
                                        f.readText().take(600),
                                        color = subFg, fontSize = 12.5.sp,
                                        fontFamily = FontFamily.Monospace
                                    )
                                }
                            }
                        }
                    }
                }
            }
            Spacer(Modifier.height(12.dp))
        }
    }

    qrShareNode?.let { n ->
        val link = remember(n.id) { ProxyUriParser.buildUri(n) }
        AlertDialog(
            onDismissRequest = { qrShareNode = null },
            title = { Text("${t("share_qr")} · ${n.name}") },
            text = {
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    val bmp = remember(n.id) { OfflineQrToolkit.encodeQr(link) }
                    Image(
                        bitmap = bmp.asImageBitmap(),
                        contentDescription = "QR",
                        modifier = Modifier.size(220.dp)
                    )
                    Text(link, fontSize = 12.sp, fontFamily = FontFamily.Monospace)
                }
            },
            confirmButton = {
                Button(onClick = {
                    val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    cm.setPrimaryClip(ClipData.newPlainText("aviqo-node", link))
                    qrShareNode = null
                }) { Text(t("copy_link")) }
            },
            dismissButton = {
                OutlinedButton(onClick = { qrShareNode = null }) { Text(t("close")) }
            }
        )
    }

    if (showCamera) {
        AlertDialog(
            onDismissRequest = { showCamera = false },
            title = { Text(t("scan_camera")) },
            text = {
                CameraScanner { decoded ->
                    showCamera = false
                    val (parsed, skipped) = ProxyUriParser.parseBatch(decoded)
                    importParsed(parsed, skipped)
                }
            },
            confirmButton = {},
            dismissButton = {
                OutlinedButton(onClick = { showCamera = false }) { Text(t("close")) }
            }
        )
    }
}

@Composable
private fun CameraScanner(onDecoded: (String) -> Unit) {
    val ctx = LocalContext.current
    val lifecycleOwner = ctx as androidx.lifecycle.LifecycleOwner
    val previewView = remember { PreviewView(ctx) }
    DisposableEffect(Unit) {
        val future = ProcessCameraProvider.getInstance(ctx)
        future.addListener({
            val provider = runCatching { future.get() }.getOrNull() ?: return@addListener
            val preview = Preview.Builder().build().also {
                it.setSurfaceProvider(previewView.surfaceProvider)
            }
            val analysis = ImageAnalysis.Builder()
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .build()
            var done = false
            analysis.setAnalyzer(ContextCompat.getMainExecutor(ctx)) { proxy ->
                if (!done) {
                    val text = decodeImageProxy(proxy)
                    if (!text.isNullOrBlank()) {
                        done = true
                        onDecoded(text)
                    }
                }
                proxy.close()
            }
            runCatching {
                provider.unbindAll()
                provider.bindToLifecycle(
                    lifecycleOwner,
                    CameraSelector.DEFAULT_BACK_CAMERA,
                    preview,
                    analysis
                )
            }
        }, ContextCompat.getMainExecutor(ctx))
        onDispose {
            runCatching { ProcessCameraProvider.getInstance(ctx).get().unbindAll() }
        }
    }
    AndroidView(factory = { previewView }, modifier = Modifier.fillMaxWidth().height(320.dp))
}

private fun decodeImageProxy(proxy: ImageProxy): String? {
    return runCatching {
        val plane = proxy.planes[0]
        val buffer = plane.buffer
        val bytes = ByteArray(buffer.remaining())
        buffer.get(bytes)
        val source = PlanarYUVLuminanceSource(
            bytes, plane.rowStride, proxy.height,
            0, 0, proxy.width, proxy.height, false
        )
        val binary = BinaryBitmap(HybridBinarizer(source))
        MultiFormatReader().decode(binary).text?.trim()
    }.getOrNull()
}
