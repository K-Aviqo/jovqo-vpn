// CryptoVault.kt
// Aviqo v4.1 for Android · 作者：K总
// 标准加密存储：Android Keystore 硬件安全芯片 AES-256-GCM + 跨平台互通 PBKDF2-HMAC-SHA256 (60万次) + AES-256-GCM
package com.k.aviqo.core

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import org.json.JSONObject
import java.nio.charset.StandardCharsets
import java.security.KeyStore
import java.security.SecureRandom
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.PBEKeySpec
import javax.crypto.spec.SecretKeySpec

object CryptoVault {
    private const val KEYSTORE_PROVIDER = "AndroidKeyStore"
    private const val KEY_ALIAS = "aviqo_v4_master_aes256"
    private const val PBKDF2_ITERATIONS = 600_000
    private val AAD = "Aviqo-v4-Config".toByteArray(StandardCharsets.UTF_8)

    /** 本机硬件 Keystore 加密（免输主密码，绑定本机硬件芯片） */
    fun encryptWithKeystore(plainJson: String): String {
        val key = getOrCreateKeystoreKey()
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key)
        cipher.updateAAD(AAD)
        val ct = cipher.doFinal(plainJson.toByteArray(StandardCharsets.UTF_8))
        return JSONObject()
            .put("aviqo_encrypted", true)
            .put("version", 4)
            .put("alg", "ANDROID-KEYSTORE-AES-256-GCM")
            .put("nonce", Base64.getEncoder().encodeToString(cipher.iv))
            .put("ciphertext", Base64.getEncoder().encodeToString(ct))
            .toString(2)
    }

    fun decryptWithKeystore(envelopeJson: String): String {
        val env = JSONObject(envelopeJson)
        require(env.optBoolean("aviqo_encrypted")) { "非加密信封" }
        val key = getOrCreateKeystoreKey()
        val iv = Base64.getDecoder().decode(env.getString("nonce"))
        val ct = Base64.getDecoder().decode(env.getString("ciphertext"))
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, iv))
        cipher.updateAAD(AAD)
        return String(cipher.doFinal(ct), StandardCharsets.UTF_8)
    }

    /** 跨平台互通主密码模式（与 Windows / macOS / iOS 备份完全互通） */
    fun encryptWithPassword(plainJson: String, password: String): String {
        require(password.length >= 6) { "主密码至少需要 6 位" }
        val rng = SecureRandom()
        val salt = ByteArray(16).also { rng.nextBytes(it) }
        val nonce = ByteArray(12).also { rng.nextBytes(it) }
        val key = deriveKey(password, salt, PBKDF2_ITERATIONS)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key, GCMParameterSpec(128, nonce))
        cipher.updateAAD(AAD)
        val ct = cipher.doFinal(plainJson.toByteArray(StandardCharsets.UTF_8))
        return JSONObject()
            .put("aviqo_encrypted", true)
            .put("version", 4)
            .put("alg", "AES-256-GCM")
            .put("kdf", "PBKDF2-HMAC-SHA256")
            .put("iterations", PBKDF2_ITERATIONS)
            .put("salt", Base64.getEncoder().encodeToString(salt))
            .put("nonce", Base64.getEncoder().encodeToString(nonce))
            .put("ciphertext", Base64.getEncoder().encodeToString(ct))
            .toString(2)
    }

    fun decryptWithPassword(envelopeJson: String, password: String): String {
        val env = JSONObject(envelopeJson)
        require(env.optBoolean("aviqo_encrypted") && env.optString("alg") == "AES-256-GCM") { "无效加密信封" }
        val salt = Base64.getDecoder().decode(env.getString("salt"))
        val nonce = Base64.getDecoder().decode(env.getString("nonce"))
        val ct = Base64.getDecoder().decode(env.getString("ciphertext"))
        val iter = env.optInt("iterations", PBKDF2_ITERATIONS)
        val key = deriveKey(password, salt, iter)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, nonce))
        cipher.updateAAD(AAD)
        return String(cipher.doFinal(ct), StandardCharsets.UTF_8)
    }

    private fun deriveKey(password: String, salt: ByteArray, iterations: Int): SecretKey {
        val spec = PBEKeySpec(password.toCharArray(), salt, iterations, 256)
        val factory = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
        return SecretKeySpec(factory.generateSecret(spec).encoded, "AES")
    }

    private fun getOrCreateKeystoreKey(): SecretKey {
        val ks = KeyStore.getInstance(KEYSTORE_PROVIDER).apply { load(null) }
        (ks.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE_PROVIDER)
        gen.init(
            KeyGenParameterSpec.Builder(KEY_ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build()
        )
        return gen.generateKey()
    }
}
