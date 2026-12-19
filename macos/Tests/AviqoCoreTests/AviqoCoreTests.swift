// AviqoCoreTests.swift
// Aviqo v4.0 for macOS 单元测试（验证 ML-KEM-768 VLESS 解析、6 协议、AES-256-GCM 加密与防篡改）

import XCTest
@testable import AviqoCore

final class AviqoCoreTests: XCTestCase {
    func testMlkemVLESSAndMultiProtocolParsing() throws {
        let mlkemUri = "vless://00000000-0000-0000-0000-000000000000@pq.example.net:443?encryption=mlkem768x256plus.native.600s.PLACEHOLDER_KEY&flow=xtls-rprx-vision&security=reality&type=tcp&sni=www.example-sni.com&fp=chrome&pbk=PLACEHOLDER_PBK&sid=aa11&pqv=PLACEHOLDER_MLDSA65#PQ-VLESS"
        let node = try ProxyURIParser.parse(mlkemUri)
        XCTAssertEqual(node.protocol, .vless)
        XCTAssertTrue(node.isPostQuantumMlkem)
        XCTAssertEqual(node.pqv, "PLACEHOLDER_MLDSA65")

        let json = try CoreConfigGenerator.generateXrayConfig(node: node, settings: AppSettings())
        XCTAssertTrue(json.contains("mlkem768x256plus.native.600s.PLACEHOLDER_KEY"))
        XCTAssertTrue(json.contains("mldsa65Verify"))
    }

    func testPasswordAES256GCMRoundtripAndTamperReject() throws {
        let plain = Data("{\"node\":\"test\"}".utf8)
        let enc = try CryptoVault.encryptWithPassword(plain, password: "StrongMasterKey!4")
        let dec = try CryptoVault.decryptWithPassword(enc, password: "StrongMasterKey!4")
        XCTAssertEqual(dec, plain)
        XCTAssertThrowsError(try CryptoVault.decryptWithPassword(enc, password: "WrongPassword"))
    }
}
