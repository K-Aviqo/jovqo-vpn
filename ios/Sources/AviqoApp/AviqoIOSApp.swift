// AviqoIOSApp.swift
// Aviqo v4.1 for iOS — Author: K总
// Main @main SwiftUI App entry point; installs local-only crash logger on startup.

#if os(iOS)
import AviqoCore
import SwiftUI

@main
public struct AviqoIOSApp: App {
    public init() {
        // Install local-only crash handler (writes strictly to local App Group Logs/crashes/)
        LocalCrashLogger.shared.install()
    }

    public var body: some Scene {
        WindowGroup {
            ContentView()
        }
    }
}
#endif
