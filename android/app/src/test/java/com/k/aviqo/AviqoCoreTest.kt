// AviqoCoreTest.kt
// Aviqo v4.0 for Android 单元测试（ML-KEM-768 VLESS、多协议与 AES-256-GCM 加解密）
package com.k.aviqo

import com.k.aviqo.core.AppSettings
import com.k.aviqo.core.CoreConfigGenerator
import com.k.aviqo.core.CryptoVault
import com.k.aviqo.core.ProxyProtocol
import com.k.aviqo.core.ProxyUriParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AviqoCoreTest {
    @Test
    fun testMlkemVlessAndConfigGeneration() {
        val uri = "vless://00000000-0000-0000-0000-000000000000@pq.example.net:443" +
            "?encryption=mlkem768x256plus.native.600s.PLACEHOLDER_KEY&flow=xtls-rprx-vision" +
            "&security=reality&type=tcp&sni=www.example-sni.com&fp=chrome&pbk=PLACEHOLDER_PBK&sid=aa11&pqv=PLACEHOLDER_PQV#PQ-Node"
        val node = ProxyUriParser.parse(uri)
        assertEquals(ProxyProtocol.VLESS, node.protocol)
        assertTrue(node.isPostQuantumMlkem)

        val cfg = CoreConfigGenerator.generateXrayConfig(node, AppSettings())
        assertTrue(cfg.contains("mlkem768x256plus.native.600s.PLACEHOLDER_KEY"))
        assertTrue(cfg.contains("mldsa65Verify"))
    }

    @Test
    fun testCrossPlatformAes256GcmEnvelope() {
        val plain = """{"node":"demo"}"""
        val enc = CryptoVault.encryptWithPassword(plain, "StrongPass!4")
        assertTrue(enc.contains("AES-256-GCM"))
        val dec = CryptoVault.decryptWithPassword(enc, "StrongPass!4")
        assertEquals(plain, dec)
    }
}
