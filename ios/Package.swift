// swift-tools-version: 5.9
// Aviqo v4.1 for iOS — Author: K总
// Zero-telemetry, zero-third-party-SDK Swift Package for AviqoCore + unit tests.
// Open in Xcode 16+ alongside PacketTunnelExtension and AppConfig/ entitlements.

import PackageDescription

let package = Package(
    name: "AviqoIOS",
    platforms: [
        .iOS(.v17),
        .macOS(.v14) // Allows running AviqoCoreTests on macOS via `swift test`
    ],
    products: [
        .library(
            name: "AviqoCore",
            targets: ["AviqoCore"]
        )
    ],
    dependencies: [
        // Intentionally empty: zero third-party SDKs, zero analytics, zero crash uploaders.
        // Uses Apple first-party frameworks only (CryptoKit, CommonCrypto, Security,
        // NetworkExtension, AVFoundation, Vision, CoreImage, SwiftUI).
    ],
    targets: [
        .target(
            name: "AviqoCore",
            dependencies: [],
            path: "Sources/AviqoCore"
        ),
        .testTarget(
            name: "AviqoCoreTests",
            dependencies: ["AviqoCore"],
            path: "Tests/AviqoCoreTests"
        )
    ]
)
