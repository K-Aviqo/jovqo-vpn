// CryptoVault.swift
// Aviqo v4.1 for iOS — Author: K总
// Standard OS/NIST cryptography ONLY (zero custom encryption):
// 1) Local config at rest: iOS Keychain (kSecAttrAccessibleWhenUnlockedThisDeviceOnly) + CryptoKit AES-256-GCM
// 2) Cross-platform encrypted backup (interoperable with Windows / macOS / Android Aviqo v4):
//    PBKDF2-HMAC-SHA256 (600,000 iterations) + AES-256-GCM with AAD = "Aviqo-v4-Config"

import CommonCrypto
import CryptoKit
import Foundation
import Security

public enum CryptoVaultError: LocalizedError {
    case keychainFailure(OSStatus)
    case pbkdf2Failure(Int32)
    case invalidEnvelope
    case decryptionFailed

    public var errorDescription: String? {
        switch self {
        case .keychainFailure(let s): return "iOS Keychain 密钥读写失败 (OSStatus: \(s))"
        case .pbkdf2Failure(let c): return "PBKDF2 密钥派生失败 (code: \(c))"
        case .invalidEnvelope: return "加密备份格式损坏或版本不兼容"
        case .decryptionFailed: return "解密失败：密码错误或配置已被篡改"
        }
    }
}

public struct EncryptedBackupEnvelope: Codable, Sendable {
    public let format: String
    public let kdf: String
    public let iterations: Int
    public let saltB64: String
    public let nonceB64: String
    public let ciphertextB64: String
    public let tagB64: String
}

public final class CryptoVault: Sendable {
    private let keychainService: String
    private let keychainAccount: String
    private let aadData = Data(AviqoBrand.vaultAAD.utf8)
    public static let pbkdf2Iterations: UInt32 = 600_000

    public init(
        service: String = AviqoBrand.bundleIdentifier + ".vault",
        account: String = "master-aes256-key"
    ) {
        self.keychainService = service
        self.keychainAccount = account
    }

    // MARK: - Device Keychain AES-256-GCM (Local Config Storage)

    public func encryptWithDeviceKey(_ plaintext: Data) throws -> Data {
        let key = try loadOrCreateDeviceKey()
        let sealed = try AES.GCM.seal(plaintext, using: key, authenticating: aadData)
        guard let combined = sealed.combined else {
            throw CryptoVaultError.invalidEnvelope
        }
        return combined
    }

    public func decryptWithDeviceKey(_ combinedCiphertext: Data) throws -> Data {
        let key = try loadOrCreateDeviceKey()
        let box = try AES.GCM.SealedBox(combined: combinedCiphertext)
        do {
            return try AES.GCM.open(box, using: key, authenticating: aadData)
        } catch {
            throw CryptoVaultError.decryptionFailed
        }
    }

    private func loadOrCreateDeviceKey() throws -> SymmetricKey {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: keychainService,
            kSecAttrAccount as String: keychainAccount,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne
        ]
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        if status == errSecSuccess, let keyData = result as? Data, keyData.count == 32 {
            return SymmetricKey(data: keyData)
        }

        let newKey = SymmetricKey(size: .bits256)
        let keyData = newKey.withUnsafeBytes { Data($0) }
        let addQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: keychainService,
            kSecAttrAccount as String: keychainAccount,
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
            kSecValueData as String: keyData
        ]
        let addStatus = SecItemAdd(addQuery as CFDictionary, nil)
        guard addStatus == errSecSuccess else {
            throw CryptoVaultError.keychainFailure(addStatus)
        }
        return newKey
    }

    // MARK: - Cross-Platform Password Backup (Windows / macOS / Android / iOS)

    public func encryptBackup(plaintext: Data, passphrase: String) throws -> Data {
        let salt = randomBytes(count: 16)
        let key = try deriveKeyPBKDF2(passphrase: passphrase, salt: salt, iterations: Self.pbkdf2Iterations)
        let nonce = AES.GCM.Nonce()
        let sealed = try AES.GCM.seal(plaintext, using: key, nonce: nonce, authenticating: aadData)

        let envelope = EncryptedBackupEnvelope(
            format: "aviqo-v4-aes256gcm",
            kdf: "PBKDF2-HMAC-SHA256",
            iterations: Int(Self.pbkdf2Iterations),
            saltB64: salt.base64EncodedString(),
            nonceB64: Data(nonce).base64EncodedString(),
            ciphertextB64: sealed.ciphertext.base64EncodedString(),
            tagB64: sealed.tag.base64EncodedString()
        )
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        return try encoder.encode(envelope)
    }

    public func decryptBackup(envelopeData: Data, passphrase: String) throws -> Data {
        guard let envelope = try? JSONDecoder().decode(EncryptedBackupEnvelope.self, from: envelopeData),
              envelope.format == "aviqo-v4-aes256gcm",
              envelope.iterations >= 100_000,
              let salt = Data(base64Encoded: envelope.saltB64),
              let nonceData = Data(base64Encoded: envelope.nonceB64),
              let ciphertext = Data(base64Encoded: envelope.ciphertextB64),
              let tag = Data(base64Encoded: envelope.tagB64) else {
            throw CryptoVaultError.invalidEnvelope
        }
        let key = try deriveKeyPBKDF2(passphrase: passphrase, salt: salt, iterations: UInt32(envelope.iterations))
        let nonce = try AES.GCM.Nonce(data: nonceData)
        let box = try AES.GCM.SealedBox(nonce: nonce, ciphertext: ciphertext, tag: tag)
        do {
            return try AES.GCM.open(box, using: key, authenticating: aadData)
        } catch {
            throw CryptoVaultError.decryptionFailed
        }
    }

    public func deriveKeyPBKDF2(passphrase: String, salt: Data, iterations: UInt32) throws -> SymmetricKey {
        let passwordData = Data(passphrase.utf8)
        var derived = Data(count: 32)
        let status = derived.withUnsafeMutableBytes { derivedBytes in
            salt.withUnsafeBytes { saltBytes in
                passwordData.withUnsafeBytes { passBytes in
                    CCKeyDerivationPBKDF(
                        CCPBKDFAlgorithm(kCCPBKDF2),
                        passBytes.baseAddress?.assumingMemoryBound(to: Int8.self),
                        passwordData.count,
                        saltBytes.baseAddress?.assumingMemoryBound(to: UInt8.self),
                        salt.count,
                        CCPseudoRandomAlgorithm(kCCPRFHmacAlgSHA256),
                        iterations,
                        derivedBytes.baseAddress?.assumingMemoryBound(to: UInt8.self),
                        32
                    )
                }
            }
        }
        guard status == kCCSuccess else {
            throw CryptoVaultError.pbkdf2Failure(status)
        }
        return SymmetricKey(data: derived)
    }

    private func randomBytes(count: Int) -> Data {
        var bytes = [UInt8](repeating: 0, count: count)
        _ = SecRandomCopyBytes(kSecRandomDefault, count, &bytes)
        return Data(bytes)
    }
}
