// LocalCrashLogger.kt
// Aviqo v4.1 for Android · 作者：K总
// 纯本地崩溃日志（不收集 IMEI/AndroidID/IP，绝不联网上传，严禁接入 Crashlytics/Bugly）
package com.k.aviqo.core

import android.content.Context
import android.os.Build
import java.io.File
import java.io.PrintWriter
import java.io.StringWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

object LocalCrashLogger {
    private var crashDir: File? = null

    fun install(context: Context) {
        val dir = File(context.filesDir, "logs/crashes").apply { mkdirs() }
        crashDir = dir
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
            writeCrash(thread.name, throwable)
            previous?.uncaughtException(thread, throwable)
        }
    }

    fun recordHandled(context: String, throwable: Throwable) {
        writeCrash(context, throwable)
    }

    fun listLogs(): List<File> =
        crashDir?.listFiles { f -> f.isFile && f.name.endsWith(".log") }
            ?.sortedByDescending { it.lastModified() }
            ?: emptyList()

    fun clearAll() {
        listLogs().forEach { runCatching { it.delete() } }
    }

    private fun writeCrash(tag: String, throwable: Throwable) {
        val dir = crashDir ?: return
        val sw = StringWriter()
        throwable.printStackTrace(PrintWriter(sw))
        val ts = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).format(Date())
        val content = buildString {
            appendLine("=== Aviqo v${AviqoMeta.VERSION} Android 本地崩溃日志（作者：${AviqoMeta.AUTHOR}） ===")
            appendLine("时间: $ts")
            appendLine("Android API: ${Build.VERSION.SDK_INT} (${Build.SUPPORTED_ABIS.firstOrNull() ?: "unknown"})")
            appendLine("模块/线程: $tag")
            appendLine("隐私声明: 仅保存于设备私有目录，绝不向任何外部服务器上报。")
            appendLine()
            appendLine(sw.toString())
        }
        runCatching { File(dir, "aviqo-crash-$ts.log").writeText(content) }
    }
}
