// swift-tools-version: 5.9
// Aviqo v4.1 for macOS · 作者：K总 · 零联网上报 · 纯原生苹果框架（零第三方遥测依赖）

import PackageDescription

let package = Package(
    name: "AviqoMac",
    defaultLocalization: "zh-Hans",
    platforms: [
        .macOS(.v14)
    ],
    products: [
        .executable(name: "AviqoMac", targets: ["AviqoApp"]),
        .library(name: "AviqoCore", targets: ["AviqoCore"]),
    ],
    dependencies: [
        // 严格零第三方依赖：UI(SwiftUI)、加密(CryptoKit/Security)、扫码(Vision/AVFoundation)、
        // 隧道(NetworkExtension)、开机自启(ServiceManagement) 全部采用苹果原生系统框架，100% 可审计。
    ],
    targets: [
        .target(
            name: "AviqoCore",
            path: "Sources/AviqoCore"
        ),
        .executableTarget(
            name: "AviqoApp",
            dependencies: ["AviqoCore"],
            path: "Sources/AviqoApp"
        ),
        .testTarget(
            name: "AviqoCoreTests",
            dependencies: ["AviqoCore"],
            path: "Tests/AviqoCoreTests"
        ),
    ]
)
