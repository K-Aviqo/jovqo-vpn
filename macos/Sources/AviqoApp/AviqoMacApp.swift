// AviqoMacApp.swift
// Aviqo v4.1 for macOS · 作者：K总
// 应用退出钩子确保退出时必定关闭 macOS 系统代理

import AppKit
import AviqoCore
import SwiftUI

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationWillTerminate(_ notification: Notification) {
        MacSystemProxyController.disableAll()
        CoreProcessManager.shared.stop()
    }
}

@main
struct AviqoMacApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var appDelegate
    @StateObject private var vm = AviqoViewModel()

    var body: some Scene {
        WindowGroup {
            ContentView(vm: vm)
                .frame(minWidth: 920, minHeight: 620)
        }
        .windowStyle(.hiddenTitleBar)

        MenuBarExtra("Aviqo", systemImage: vm.isConnected ? "shield.checkered" : "shield") {
            Text("Aviqo v\(AviqoMeta.version) · 作者：\(AviqoMeta.author)")
            Divider()
            Button(vm.isConnected ? vm.t("断开连接", "Disconnect") : vm.t("连接", "Connect")) { vm.toggleConnection() }
            Button(vm.t("一键测出口 IP", "Exit IP Check")) { vm.runExitIpCheck() }
            Button(vm.t("从剪贴板导入节点", "Import from Clipboard")) { vm.importFromClipboard() }
            Divider()
            Button(vm.t("退出并关闭系统代理", "Quit & Disable System Proxy")) {
                vm.disconnect()
                NSApplication.shared.terminate(nil)
            }
        }
    }
}
