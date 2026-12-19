# Aviqo v4.1 for Android（作者：K总）

K总 · Aviqo 作者。致敬马斯克——代码开放，连接自由。我们的征途是星辰大海。
K · Author of Aviqo. In tribute to Elon Musk — open code, free connection. Our journey is to the stars and the sea.

原生 Kotlin 2.0 + Jetpack Compose 苹果液态玻璃界面，中英双语（默认中文，右上角 🌐 切换），
零 Firebase / Crashlytics / Bugly / 友盟等任何联网上报 SDK，纯本地运行。

## 功能（与 Windows 版对齐）
- 关于作者页（中英双语）、中英语言切换并持久化
- 节点导入：剪贴板 / 相机扫码 / 图片扫码 / 订阅链接更新
- 节点列表：选用、删除、TCP 延迟测试、二维码分享（可复制链接）
- 协议：VLESS（含 ML-KEM-768 后量子 + REALITY + Vision）、VMess、Trojan、Shadowsocks
  （Hysteria2 / TUIC 需 sing-box 内核，本版未内置，点连接会明确拒绝，不假连接）
- 出口 IP 检测、DNS 防泄漏检测（加密 DoH）、连接时长、本应用流量统计（系统 TrafficStats）
- 液态玻璃三套主题切换、开机自启开关（需先手动授权过 VPN）
- 节点与设置本地持久化，重启不丢

## 内核与真连接状态
- 内核：Aviqo Core（基于 Xray，MPL-2.0，见 CORE-LICENSE.txt / CORE-NOTICE.txt），
  已交叉编译为 Android arm64-v8a 的 `libaviqo-core.so`（真机主流架构；x86_64 模拟器需 NDK cgo 链接，本版未带），
  放在 `app/src/main/jniLibs/<abi>/`，随 APK 解压到 nativeLibraryDir 后作为进程运行。
- 连接方式：VpnService 建立 TUN，把 fd 经环境变量 `xray.tun.fd` 交给内核 TUN 入站真转发；
  本应用自身排除出 TUN 防回环；DNS 劫持到隧道内 DoH；geoip/geosite 数据在 assets 里，
  首次连接解到 filesDir 供分流规则使用。
- 内核缺失或启动失败时应用会明确报错并停止，不会假装已连接。
- 注意：本包未在真机编译/运行验证（交付环境无 Android SDK 与真机），
  首次在 Android Studio 编译如有报错，把报错发回即可修。

## 如何运行
1. 用 Android Studio 打开本文件夹（aviqo-android），等 Gradle 同步完成
   （需要 JDK 17、Android SDK 35；项目未带 gradlew，Studio 会自动处理）。
2. 连接安卓手机（开启 USB 调试）或启动模拟器，点 ▶ Run。
3. 首次连接系统会弹 VPN 授权，同意后导入真实节点即可连接。
4. 打包 APK：Build → Build App Bundle(s) / APK(s) → Build APK(s)。

命令行（装好 SDK 后）：`gradle :app:assembleDebug`

## v4.1 编译验证（2026-12-19）
- 已真编译出 `Aviqo-debug.apk`（debug 签名，可直接安装到 arm64 真机；包内含 Aviqo Core 内核）。
- 编译时修复一处源码错误：MainActivity 中 `ComponentActivity.RESULT_OK` 改为 `android.app.Activity.RESULT_OK`。
- 内核真连接需 arm64 真机验证；x86_64 模拟器无 arm64 内核，点连接会走明确报错路径。

字体清晰度优化（2026-12-19 与 Windows 版同步）：小字加大加粗、次要文字高对比、卡片底色加不透明；Aviqo-debug.apk 已按优化后源码重编。
