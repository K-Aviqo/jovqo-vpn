// CryptoVault.swift
// Aviqo v4.1 · 作者：K总
// 标准加密配置存储：Apple Keychain（本机硬件隔离） + PBKDF2-HMAC-SHA256(600,000次) + CryptoKit AES-256-GCM
// 与 Windows/Android 端采用完全一致的加密信封格式，支持三端配置加密备份互通（绝不自创加密算法）

import CommonCrypto
import CryptoKit
import Foundation
import Security

public enum CryptoVaultError: LocalizedError {
    case keychainFailure(OSStatus)
    case invalidPassword
    case corruptedEnvelope(String)

    public var errorDescription: String? {
        switch self {
        case .keychainFailure(let status): return "macOS Keychain 读写失败 (OSStatus \(status))"
        case .invalidPassword: return "主密码长度至少需要 6 位"
        case .corruptedEnvelope(let msg): return msg
        }
    }
}

public struct EncryptedEnvelope: Codable {
    public let aviqo_encrypted: Bool
    public let version: Int
    public let alg: String
    public let kdf: String?
    public let iterations: Int?
    public let salt: String?
    public let nonce: String
    public let ciphertext: String
}

public enum CryptoVault {
    private static let serviceName = "com.k.aviqo.vault"
    private static let keyAccount = "local-master-key-v4"
    private static let aad = Data("Aviqo-v4-Config".utf8)
    public static let pbkdf2Iterations = 600_000

    /// 使用 macOS Keychain 管理的 256-bit 对称密钥加密（绑定当前设备且仅解锁态可访问）
    public static func encryptWithKeychain(_ plaintext: Data) throws -> Data {
        let key = try getOrCreateKeychainKey()
        let sealed = try AES.GCM.seal(plaintext, using: key, authenticating: aad)
        let nonceData = Data(sealed.nonce)
        let combined = sealed.ciphertext + sealed.tag
        let env = EncryptedEnvelope(
            aviqo_encrypted: true,
            version: 4,
            alg: "APPLE-KEYCHAIN-AES-256-GCM",
            kdf: nil,
            iterations: nil,
            salt: nil,
            nonce: nonceData.base64EncodedString(),
            ciphertext: combined.base64EncodedString()
        )
        return try JSONEncoder().encode(env)
    }

    public static func decryptWithKeychain(_ envelopeData: Data) throws -> Data {
        let env = try JSONDecoder().decode(EncryptedEnvelope.self, from: envelopeData)
        guard env.aviqo_encrypted, env.alg == "APPLE-KEYCHAIN-AES-256-GCM" else {
            throw CryptoVaultError.corruptedEnvelope("非 Keychain 加密信封")
        }
        let key = try getOrCreateKeychainKey()
        return try openGCM(nonceB64: env.nonce, cipherB64: env.ciphertext, key: key)
    }

    /// 跨平台互通主密码模式：PBKDF2-HMAC-SHA256 (600,000次) + AES-256-GCM
    public static func encryptWithPassword(_ plaintext: Data, password: String) throws -> Data {
        guard password.count >= 6 else { throw CryptoVaultError.invalidPassword }
        var saltBytes = [UInt8](repeating: 0, count: 16)
        _ = SecRandomCopyBytes(kSecRandomDefault, saltBytes.count, &saltBytes)
        let salt = Data(saltBytes)
        let key = try deriveKey(password: password, salt: salt, iterations: pbkdf2Iterations)
        let sealed = try AES.GCM.seal(plaintext, using: key, authenticating: aad)
        let env = EncryptedEnvelope(
            aviqo_encrypted: true,
            version: 4,
            alg: "AES-256-GCM",
            kdf: "PBKDF2-HMAC-SHA256",
            iterations: pbkdf2Iterations,
            salt: salt.base64EncodedString(),
            nonce: Data(sealed.nonce).base64EncodedString(),
            ciphertext: (sealed.ciphertext + sealed.tag).base64EncodedString()
        )
        return try JSONEncoder().encode(env)
    }

    public static func decryptWithPassword(_ envelopeData: Data, password: String) throws -> Data {
        let env = try JSONDecoder().decode(EncryptedEnvelope.self, from: envelopeData)
        guard env.aviqo_encrypted, env.alg == "AES-256-GCM",
              let saltB64 = env.salt, let salt = Data(base64Encoded: saltB64) else {
            throw CryptoVaultError.corruptedEnvelope("无效的 AES-256-GCM 信封")
        }
        let key = try deriveKey(password: password, salt: salt, iterations: env.iterations ?? pbkdf2Iterations)
        return try openGCM(nonceB64: env.nonce, cipherB64: env.ciphertext, key: key)
    }

    private static func openGCM(nonceB64: String, cipherB64: String, key: SymmetricKey) throws -> Data {
        guard let nonceData = Data(base64Encoded: nonceB64),
              let combined = Data(base64Encoded: cipherB64),
              combined.count > 16 else {
            throw CryptoVaultError.corruptedEnvelope("密文或 Nonce 格式损坏")
        }
        let nonce = try AES.GCM.Nonce(data: nonceData)
        let ct = combined.dropLast(16)
        let tag = combined.suffix(16)
        let box = try AES.GCM.SealedBox(nonce: nonce, ciphertext: ct, tag: tag)
        do {
            return try AES.GCM.open(box, using: key, authenticating: aad)
        } catch {
            throw CryptoVaultError.corruptedEnvelope("主密码错误或密文被篡改（AES-GCM 认证失败）")
        }
    }

    private static func deriveKey(password: String, salt: Data, iterations: Int) throws -> SymmetricKey {
        let passData = Data(password.utf8)
        var derived = [UInt8](repeating: 0, count: 32)
        let status = derived.withUnsafeMutableBytes { outBuf in
            salt.withUnsafeBytes { saltBuf in
                passData.withUnsafeBytes { passBuf in
                    CCKeyDerivationPBKDF(
                        CCPBKDFAlgorithm(kCCPBKDF2),
                        passBuf.baseAddress?.assumingMemoryBound(to: Int8.self),
                        passData.count,
                        saltBuf.baseAddress?.assumingMemoryBound(to: UInt8.self),
                        salt.count,
                        CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256),
                        UInt32(iterations),
                        outBuf.baseAddress?.assumingMemoryBound(to: UInt8.self),
                        32
                    )
                }
            }
        }
        guard status == kCCSuccess else {
            throw CryptoVaultError.corruptedEnvelope("PBKDF2 密钥派生失败")
        }
        return SymmetricKey(data: Data(derived))
    }

    private static func getOrCreateKeychainKey() throws -> SymmetricKey {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: serviceName,
            kSecAttrAccount as String: keyAccount,
            kSecReturnData as String: true,
        ]
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        if status == errSecSuccess, let data = result as? Data, data.count == 32 {
            return SymmetricKey(data: data)
        }

        let newKey = SymmetricKey(size: .bits256)
        let keyData = newKey.withUnsafeBytes { Data($0) }
        let addQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: serviceName,
            kSecAttrAccount as String: keyAccount,
            kSecValueData as String: keyData,
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
        ]
        let addStatus = SecItemAdd(addQuery as CFDictionary, nil)
        guard addStatus == errSecSuccess else {
            throw CryptoVaultError.keychainFailure(addStatus)
        }
        return newKey
    }
}
