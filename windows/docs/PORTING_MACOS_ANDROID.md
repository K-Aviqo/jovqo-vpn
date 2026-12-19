# Aviqo v4.0 跨平台移植架构方案（macOS 版 & Android 版）

> **作者：K总** · 坚持「零联网上报、零自创加密、苹果液态玻璃体验、全代码可审计」四大铁律。

---

## 一、跨平台共享架构总览

Aviqo v4 在设计之初已将 **核心业务逻辑（URI 解析、规则订阅解析、Xray/sing-box JSON 配置生成、负载均衡/故障转移策略、自动切换与流量熔断状态机）** 与 **操作系统适配层** 彻底解耦：

```text
┌──────────────────────────────────────────────────────────────────────┐
│                         跨平台统一核心契约                              │
│  • 统一节点 Schema (VLESS/VMess/Trojan/SS/Hysteria2/TUIC)             │
│  • 统一加密备份信封 (AES-256-GCM + PBKDF2-HMAC-SHA256 + SHA-256 清单)  │
│  • 统一配置生成器 (标准 Xray-core JSON / sing-box JSON)                │
│  • 统一规则订阅解析 (Surge / Shadowrocket / Clash YAML / CIDR)         │
└───────────────┬───────────────────────────────┬──────────────────────┘
                │                               │
                ▼                               ▼
┌──────────────────────────────┐  ┌────────────────────────────────────┐
│      macOS 版 (SwiftUI)      │  │      Android 版 (Kotlin/Compose)   │
│  • Apple Liquid Glass 原生    │  │  • Jetpack Compose 玻璃态暗黑 UI    │
│  • NetworkExtension (TUN)    │  │  • Android VpnService (TUN)        │
│  • libbox / Xray XCFramework │  │  • libbox / libxray GoMobile AAR   │
│  • macOS Keychain 加密存储    │  │  • Android Keystore + AES-GCM      │
│  • PF (Packet Filter) 熔断   │  │  • Always-On + Block Without VPN   │
└──────────────────────────────┘  └────────────────────────────────────┘
```

---

## 二、macOS 版移植方案（Aviqo for macOS）

### 1. 技术栈与最低系统要求
- **UI 层**：Swift 6 + **SwiftUI**（macOS 14+，在 macOS 26 Tahoe 自动启用原生 `.glassEffect()` 液态玻璃材质，macOS 14/15 平滑回退至 `NSVisualEffectView(.hudWindow)`）。
- **状态栏常驻**：`MenuBarExtra` 菜单栏图标（实时显示上下行网速、一键开关代理/TUN、一键测出口 IP、快速切换节点）。
- **双核心集成**：
  - 方案 A（推荐，App Store / Developer ID 签名友好）：通过 `gomobile` / `cgo` 将开源 `sing-box`（`libbox.xcframework`）直接静态编译进 **Network Extension**，单核心统一覆盖 VLESS+REALITY+Vision / VMess / Trojan / SS / Hysteria2 / TUIC 全部 6 种协议！
  - 方案 B（独立分发 DMG）：在 `Aviqo.app/Contents/Helpers/` 内置 `xray` 与 `sing-box` 通用二进制（Universal `arm64 + x86_64`），以子进程托管。

### 2. 系统特性逐项映射（Windows → macOS）

| Aviqo Windows 模块 | macOS 原生移植实现 |
| :--- | :--- |
| `core/system_proxy.py` (WinINet) | 调用 `networksetup -setwebproxy / -setsecurewebproxy / -setsocksfirewallproxy` 或 `SystemConfiguration` (`SCPreferences`)，退出时在 `applicationWillTerminate` 与 `SIGTERM` 中自动恢复关闭。 |
| `core/tun_mode.py` (Wintun) | **苹果官方 `NEPacketTunnelProvider`**（App Group 共享配置），通过 `NEPacketTunnelNetworkSettings` 接管系统路由、DNS 与全量 TCP/UDP，无需频繁输管理员密码。 |
| `core/kill_switch.py` (netsh) | 两种方式：① NetworkExtension 原生 `includeAllNetworks = true`（Apple 级 Kill Switch）；② 非 NE 模式下写入 `/etc/pf.anchors/com.aviqo.killswitch` 并由 `pfctl` 挂载，退出时 `pfctl -a com.aviqo.killswitch -F all` 强制清空。 |
| `core/dns_leak.py` | 在 `NEPacketTunnelNetworkSettings.dnsSettings` 注入 `NEDNSOverHTTPSSettings`（DoH）并将 `matchDomains = [""]` 锁死系统 DNS 不回退到本地 ISP。 |
| `core/crypto_store.py` (DPAPI) | **macOS Keychain Services** (`SecItemAdd` / `SecItemCopyMatching`，启用 `kSecAttrAccessibleWhenUnlockedThisDeviceOnly`），同时保持与 Windows 版 `AES-256-GCM` 主密码备份 `.zip` 100% 互通！ |
| `core/autostart.py` | Apple 官方 `SMAppService.mainApp.register()`（无需旧版 LoginItems 辅助进程）。 |
| `core/hotkey.py` | Carbon `RegisterEventHotKey` 或开源 `KeyboardShortcuts`（纯事件注册，不请求辅助功能键盘监听权限）。 |
| `core/qr_scanner.py` | Apple 原生 **Vision 框架 (`VNDetectBarcodesRequest`)** + `ScreenCaptureKit` 屏幕扫一扫 + `AVFoundation` 摄像头扫码，零第三方 C++ 依赖、100% 本地离线！ |

### 3. macOS 编译与签名发布流程
```bash
# 1. 构建 Universal sing-box / Xray XCFramework
gomobile bind -target=macos -o Frameworks/Libbox.xcframework github.com/sagernet/sing-box/experimental/libbox

# 2. Xcode Archive + Developer ID 签名与 Apple 公证（Notarization）
xcodebuild -scheme Aviqo -configuration Release -archivePath build/Aviqo.xcarchive archive
xcrun notarytool submit dist/Aviqo-4.0.0.dmg --keychain-profile "Aviqo-Notary" --wait
xcrun stapler staple dist/Aviqo-4.0.0.dmg
```

---

## 三、Android 版移植方案（Aviqo for Android）

### 1. 技术栈与架构设计
- **UI 层**：Kotlin 2.0 + **Jetpack Compose**（Material 3 + 自定义液态玻璃暗黑 Surface、`RenderEffect.createBlurEffect` Android 12+ 原生毛玻璃卡片、共享元素平滑过渡动画）。
- **核心引擎**：通过 `gomobile bind -target=android` 编译开源 **`libbox.aar`（sing-box 原生支持 VLESS+REALITY+Vision / VMess / Trojan / SS / Hysteria2 / TUIC + `urltest` 负载均衡/故障转移 + DoH 防泄漏 + 分流）**，打包为 `arm64-v8a` 与 `armeabi-v7a` ABI 分包（体积仅 ~18 MB）。
- **核心运行进程隔离**：将 `AviqoVpnService` 放入独立进程 `android:process=":bg"`，降低 OOM 杀死概率，前台常驻通知栏实时展示上传/下载速率与连接时长。

### 2. 系统特性逐项映射（Windows → Android）

| Aviqo Windows 模块 | Android 原生移植实现 |
| :--- | :--- |
| `core/tun_mode.py` + `system_proxy.py` | **`android.net.VpnService.Builder`**：创建虚拟 TUN fd (`tunFd = builder.establish().detachFd()`) 直接交给 `libbox`；支持 **分应用代理（Per-App Split Tunneling）**（`addDisallowedApplication` 绕过微信/支付宝/银行等国内 App）。 |
| `core/kill_switch.py` | 引导开启 Android 8.0+ 系统原生 **「始终开启的 VPN + 阻止未使用 VPN 的连接」**（内核级 Kill Switch，零 Root 需求且永不死锁）。 |
| `core/dns_leak.py` | `VpnService.Builder.addDnsServer("172.19.0.2")` 劫持全机 DNS 进入 `libbox` 内置加密 DoH，并设置 `allowBypass()` 为 `false` 杜绝明文 DNS 泄漏。 |
| `core/crypto_store.py` | **Android Keystore (StrongBox / TEE 硬件安全芯片)** + `Jetpack Security` AES-256-GCM 加密本地 Room 数据库；支持直接导入/导出 Windows 版加密备份 `.zip`（跨端主密码互通）。 |
| `core/qr_scanner.py` | **CameraX + 开源离线 ZXing / ML Kit Bundled**（严禁使用云端扫码），支持摄像头扫一扫与相册图片导入。 |
| `core/lan_share.py` | 开启局域网共享开关后监听 `0.0.0.0:10809`，通过 `WifiManager` 获取热点/Wi-Fi 局域网 IP，方便同网段 Switch/PC/电视共享。 |
| `core/autostart.py` | `BOOT_COMPLETED` 广播接收器 + 系统「始终开启 VPN」自动拉起。 |
| `core/hotkey.py` | **Android 快捷设置磁贴 (`TileService`)** + 桌面微件（Glance Widget），下拉状态栏一键开关代理与查看出口 IP。 |

### 3. Android 工程目录与打包命令
```text
aviqo-android/
├── app/
│   ├── libs/libbox.aar                 # 开源 sing-box GoMobile 核心
│   ├── src/main/java/com/k/aviqo/
│   │   ├── core/                       # 复用统一节点模型、URI解析、规则订阅、熔断与自动备份
│   │   ├── service/AviqoVpnService.kt
│   │   ├── tile/AviqoTileService.kt
│   │   ├── crypto/KeystoreVault.kt
│   │   └── ui/                         # Jetpack Compose 液态玻璃三主题界面
└── gradlew
```

```bash
# 编译 arm64-v8a 签名正式版 APK（纯离线可复现构建）
./gradlew :app:assembleRelease
apksigner verify --print-certs app/build/outputs/apk/release/app-arm64-v8a-release.apk
```

---

## 四、三端配置与加密备份无缝互通规范
1. **统一节点 JSON Schema**：Windows / macOS / Android 共用 `ProxyNode` 字段定义与 `vless://` / `vmess://` / `trojan://` / `ss://` / `hy2://` / `tuic://` 编解码器。
2. **统一加密信封**：主密码模式三端均采用 **`PBKDF2-HMAC-SHA256 (600,000 iterations) + AES-256-GCM` + AAD `"Aviqo-v4-Config"`**，你在 Windows 导出的备份 `.zip` 可直接导入 macOS 与 Android 端一键恢复。
3. **统一零上报审计红线**：三端均禁用 Firebase Analytics / Crashlytics / Sentry / 友盟等一切第三方遥测 SDK，网络权限仅用于代理通道与用户手动点击的功能按钮。
