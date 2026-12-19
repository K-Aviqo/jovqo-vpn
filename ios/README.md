# Aviqo v4.1 for iOS

- **作者**：K总
- **关于作者**：K总 · Aviqo 作者。致敬马斯克——代码开放，连接自由。我们的征途是星辰大海。
  K · Author of Aviqo. In tribute to Elon Musk — open code, free connection. Our journey is to the stars and the sea.
- **内核**：Aviqo Core 基于 Xray（MPL-2.0 开源协议）
- **最低系统要求**：iOS 17.0+
- **隐私承诺**：零联网上报、零第三方 SDK、零 IDFA；崩溃日志仅存本机。

## ⚠️ 当前真连接状态（先读）

**本包还不能真连接。** iOS 真隧道必须同时具备：

1. **Apple Developer 账号（$99/年）** 的 NetworkExtension（Packet Tunnel）签名权限——免费个人签名没有这个权限；
2. **Aviqo Core 内核库**（xcframework）集成进 PacketTunnelExtension 并接通启动代码。

两者就绪前，App 界面、节点导入/订阅/测速/扫码/二维码分享/出口 IP/DNS 检测等功能可正常使用；
点击「一键连接」会**明确报错**（内核未集成），不会假装连上。流量统计在内核接入前显示「暂无数据」，不显示假数字。

## v4.1 功能（对齐 Windows 版）

- 关于作者页面（中英双语定稿文案、版本号、内核署名、零联网上报声明）
- 中英语言切换（🌐 中文 · EN，默认中文，持久化保存）
- 节点导入：剪贴板 / 相机扫码 / 相册二维码 / **订阅链接拉取更新**（仅点击时拉取，链接加密存本机）
- 节点列表选择、删除、批量延迟测试排序
- 出口 IP 检测、DNS 防泄漏检测（均仅手动触发）
- 连接时长显示、流量统计（内核接入后显示真实上下行字节）
- 二维码分享（离线生成）、液态玻璃主题切换
- 多协议：VLESS（含 ML-KEM-768 后量子）/ VMess / Trojan / Shadowsocks / Hysteria2 / TUIC v5
- Kill Switch（includeAllNetworks）、断线按需重连、Keychain AES-256-GCM 加密存储、跨平台加密备份
- 本地崩溃日志查看/清空，绝不上传

## Xcode 打开运行方法

1. 在 Mac（黑苹果亦可）装 Xcode 16+，新建 iOS App 工程，Bundle ID `com.k.aviqo.ios`；
2. 添加 **Network Extension (Packet Tunnel)** Target，Bundle ID `com.k.aviqo.ios.tunnel`；
3. 两个 Target 勾选 Capabilities：**App Groups** `group.com.k.aviqo`、**Network Extensions** `Packet Tunnel`
   （参考 `AppConfig/Info.plist` 与 `AppConfig/AviqoIOS.entitlements`）；
4. 把本包 `Package.swift` 作为本地包引入（AviqoCore），`Sources/AviqoApp/` 全部文件（含 `L10n.swift`）加入主 App Target，
   `PacketTunnelExtension/PacketTunnelProvider.swift` 加入 Tunnel Extension Target；
5. 签名：Signing & Capabilities 里选你的 Apple Developer 团队。没有付费开发者账号时，
   NetworkExtension 权限签不下来，只能看界面与测导入等功能，隧道起不来；
6. 内核集成（后续）：把 Aviqo Core 编译的 xcframework 链接进 Tunnel Extension，
   在 `PacketTunnelProvider.swift` 的 `#if canImport(AviqoCoreLib)` 分支接通启动代码
   （注意扩展 50MB 内存上限，设 GOGC=20 / GOMEMLIMIT=30MiB）；
7. 核心单元测试：`swift test`（macOS 上可跑 AviqoCoreTests）。

> **安全声明**：包内示例节点均为 `example.com` / 全零 UUID / `REPLACE_WITH_*` 占位符，不含任何真实节点或密钥。
> 订阅链接含凭据，导入后与节点一起加密保存在本机，不要把含真实订阅的备份发给别人。

## 内核 xcframework 编译（已验证到哪一步）

`KernelWrapper/` 是为 gomobile 写的绑定层（Version/Start/Stop/IsRunning，Start 传入配置 JSON + TUN fd），
已验证：内核 + wrapper 的 Go 代码对 `ios/arm64` 全部可编译，gobind 的 ObjC 头文件可正常生成。
但 `gomobile bind -target=ios` 硬性要求 Xcode（Apple SDK），Linux 上产不出 xcframework。

在黑苹果上编译：装 Go 1.27.5 + gomobile/gobind，把 Aviqo Core 源码解压为与 `aviqo-ios/` 同级的 `aviqo-core-src/`，
然后在 `KernelWrapper/` 里执行：
`gomobile bind -target=ios -o Aviqomobile.xcframework .`
产物链接进 Tunnel Extension 后，再接通 PacketTunnelProvider 的启动分支。

字体清晰度优化（2026-12-19 与 Windows 版同步）：小字加大加粗、次要文字高对比、卡片底色加不透明。
