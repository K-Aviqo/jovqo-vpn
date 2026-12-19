// AviqoApplication.kt
// Aviqo v4.1 for Android · 作者：K总
package com.k.aviqo

import android.app.Application
import com.k.aviqo.core.LocalCrashLogger

class AviqoApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        // 启动即安装纯本地崩溃日志捕获器（仅写本地 filesDir/logs/crashes，绝不联网上报）
        LocalCrashLogger.install(this)
    }
}
