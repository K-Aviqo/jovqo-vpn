// AviqoCoreTests.swift
// Aviqo v4.1 for iOS — Author: K总
// Unit tests for ML-KEM-768 VLESS URI parsing, 6-protocol config generation,
// cross-platform PBKDF2 + AES-256-GCM encryption, and local-only crash logging.

import XCTest
@testable import AviqoCore

final class AviqoCoreTests: XCTestCase {
    func testParseAndSerializeMLKEM768VLESS() throws {
        let uri = "vless://00000000-0000-0000-0000-000000000000@node.example.com:443?encryption=mlkem768x256plus.native.600s.REPLACE_WITH_MLKEM768_CLIENT_KEY&flow=xtls-rprx-vision&security=reality&sni=www.apple.com&fp=chrome&pbk=REPLACE_WITH_REALITY_PUBLIC_KEY&sid=0123456789abcdef&pqv=REPLACE_WITH_MLDSA65_VERIFY_KEY&type=tcp#PQ-Node"
        let node = try ProxyURIParser.parseSingle(uri)
        XCTAssertEqual(node.proto, .vless)
        XCTAssertTrue(node.isPostQuantumMLKEM)
        XCTAssertEqual(node.vlessEncryption, "mlkem768x256plus.native.600s.REPLACE_WITH_MLKEM768_CLIENT_KEY")
        XCTAssertEqual(node.pqv, "REPLACE_WITH_MLDSA65_VERIFY_KEY")
        XCTAssertTrue(node.isPlaceholder)

        let generated = try CoreConfigGenerator.generate(
            activeNode: node,
            allNodes: [node],
            settings: AppSettings()
        )
        XCTAssertEqual(generated.engine, .xray)
        XCTAssertTrue(generated.jsonString.contains("mlkem768x256plus.native.600s.REPLACE_WITH_MLKEM768_CLIENT_KEY"))
        XCTAssertTrue(generated.jsonString.contains("mldsa65Verify"))
        XCTAssertTrue(generated.jsonString.contains("https://1.1.1.1/dns-query"))
    }

    func testParseHysteria2AndTUICGenerateSingBox() throws {
        let hy2 = try ProxyURIParser.parseSingle("hy2://REPLACE_WITH_HY2_PASSWORD@hy2.example.com:8443?sni=hy2.example.com#Hy2Test")
        let tuic = try ProxyURIParser.parseSingle("tuic://00000000-0000-0000-0000-000000000000:REPLACE_WITH_TUIC_PASSWORD@tuic.example.com:8444?sni=tuic.example.com&alpn=h3#TUICTest")

        let hy2Config = try CoreConfigGenerator.generate(activeNode: hy2, allNodes: [hy2], settings: AppSettings())
        XCTAssertEqual(hy2Config.engine, .singBox)
        XCTAssertTrue(hy2Config.jsonString.contains("\"type\" : \"hysteria2\""))

        let tuicConfig = try CoreConfigGenerator.generate(activeNode: tuic, allNodes: [tuic], settings: AppSettings())
        XCTAssertEqual(tuicConfig.engine, .singBox)
        XCTAssertTrue(tuicConfig.jsonString.contains("\"type\" : \"tuic\""))
    }

    func testCrossPlatformEncryptedBackupRoundTrip() throws {
        let vault = CryptoVault()
        let sample = Data("{\"brand\":\"Aviqo\",\"author\":\"K总\"}".utf8)
        let encrypted = try vault.encryptBackup(plaintext: sample, passphrase: "CorrectHorseBatteryStaple!")
        let decrypted = try vault.decryptBackup(envelopeData: encrypted, passphrase: "CorrectHorseBatteryStaple!")
        XCTAssertEqual(decrypted, sample)

        XCTAssertThrowsError(try vault.decryptBackup(envelopeData: encrypted, passphrase: "WrongPassword"))
    }
}
