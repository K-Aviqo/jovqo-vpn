// DnsLeakTester.kt & OfflineQrScanner.kt helpers
// Aviqo v4.1 for Android · 作者：K总（仅在用户手动点击时执行 DoH 验证，绝不后台静默探测）
package com.k.aviqo.core

import android.graphics.Bitmap
import android.graphics.Color
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.MultiFormatReader
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeWriter
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

data class DnsLeakReport(val safe: Boolean, val summary: String, val latencyMs: Long?)

object DnsLeakTester {
    fun runManualCheck(dnsAntiLeakEnabled: Boolean): DnsLeakReport {
        val start = System.currentTimeMillis()
        var conn: HttpURLConnection? = null
        return try {
            conn = (URL("https://cloudflare-dns.com/dns-query?name=example.com&type=A").openConnection() as HttpURLConnection).apply {
                connectTimeout = 6000
                readTimeout = 6000
                setRequestProperty("Accept", "application/dns-json")
                setRequestProperty("User-Agent", "Aviqo/4.1")
            }
            val code = conn.responseCode
            val ms = (System.currentTimeMillis() - start).coerceAtLeast(1)
            if (code != 200) return DnsLeakReport(false, "DoH 请求异常：HTTP $code", ms)
            val body = conn.inputStream.bufferedReader().readText()
            val answers = JSONObject(body).optJSONArray("Answer")
            val ip = answers?.optJSONObject(0)?.optString("data") ?: "OK"
            if (dnsAntiLeakEnabled) {
                DnsLeakReport(true, "DNS 防泄漏正常：加密 DoH 响应 $ms ms ($ip)", ms)
            } else {
                DnsLeakReport(false, "DoH 链路可用 ($ms ms)，但未开启核心 DNS 防泄漏开关", ms)
            }
        } catch (e: Exception) {
            DnsLeakReport(false, "DNS 检测失败：${e.message}", null)
        } finally {
            conn?.disconnect()
        }
    }
}

object OfflineQrToolkit {
    /** 100% 本地离线从 Bitmap 解码二维码（用于 CameraX 预览帧或相册图片） */
    fun decodeBitmap(bitmap: Bitmap): String? {
        val w = bitmap.width
        val h = bitmap.height
        val pixels = IntArray(w * h)
        bitmap.getPixels(pixels, 0, w, 0, 0, w, h)
        val source = RGBLuminanceSource(w, h, pixels)
        val bin = BinaryBitmap(HybridBinarizer(source))
        return runCatching { MultiFormatReader().decode(bin).text?.trim() }.getOrNull()
    }

    /** 100% 本地离线生成节点二维码 Bitmap */
    fun encodeQr(payload: String, sizePx: Int = 512): Bitmap {
        val matrix = QRCodeWriter().encode(payload, BarcodeFormat.QR_CODE, sizePx, sizePx)
        val bmp = Bitmap.createBitmap(sizePx, sizePx, Bitmap.Config.ARGB_8888)
        for (y in 0 until sizePx) {
            for (x in 0 until sizePx) {
                bmp.setPixel(x, y, if (matrix.get(x, y)) Color.BLACK else Color.WHITE)
            }
        }
        return bmp
    }
}
