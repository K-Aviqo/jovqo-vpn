# JOVQO VPN

**JOVQO VPN** 是一款跨平台网络工具客户端，支持 Windows / macOS / Android / iOS。

JOVQO VPN is a cross-platform network tool client for Windows, macOS, Android, and iOS.

零遥测、零联网上报：所有联网只在你主动点击时发生（订阅更新、延迟测试、出口 IP / DNS 检测）。

Zero telemetry: network activity only happens when you explicitly trigger it (subscription update, latency test, exit-IP / DNS checks).

## 平台状态 / Platform status

| 平台 Platform | 状态 Status | 说明 Notes |
|---|---|---|
| Windows (`windows/`) | ✅ 真连接 Real connection | Python + PySide6，系统代理 / TUN，v4.1 |
| macOS (`macos/`) | ✅ 真连接 Real connection | SwiftUI，Intel + Apple Silicon 内核，系统代理模式；TUN 待 NetworkExtension 签名 |
| Android (`android/`) | ✅ 真连接 Real connection | Kotlin + Compose，VpnService + arm64 内核 |
| iOS (`ios/`) | ⏳ 待签名 Awaiting signing | 功能齐全，真隧道需 Apple Developer NetworkExtension 签名（免费自签无隧道权限） |
| 内核 Core (`core/`) | ✅ JOVQO Core | 基于 Xray-core 的 fork，见下 |
| KGlass (`kglass/`) | 🧪 硬件/驱动工具 | Windows 硬件检测 + 驱动安装，建议独立仓库发布（见 `kglass/README.md`） |

## 功能 / Features

- 多协议：VLESS（含 ML-KEM-768 后量子 + REALITY + Vision）、VMess、Trojan、Shadowsocks（含 2022-blake3）；Hysteria2 / TUIC 需 sing-box 内核（未内置，界面会明确提示，不假连接）
- 节点导入：剪贴板、二维码（相机/图片离线识别）、订阅链接；节点删除、延迟测试、二维码分享
- 分流（国内直连/全局）、负载均衡/故障转移（Windows）、Kill Switch、DNS 防泄漏（DoH）、流量统计、连接时长
- 配置加密存储、崩溃日志（纯本地）、开机自启、恢复默认设置
- 中英双语界面，一键切换（🌐 中文 · EN），默认中文
- 零遥测：无统计 SDK、无后台上报，代码可审计

## 内核与许可证 / Core & licensing

- 客户端代码：MIT License（见 `LICENSE`）
- **JOVQO Core**（`core/`）是 [XTLS/Xray-core](https://github.com/XTLS/Xray-core) 的衍生 fork，遵循 **Mozilla Public License 2.0**；上游版权与许可文本保留在 `core/` 内。
- geoip/geosite 数据来自 Loyalsoldier/v2ray-rules-dat，Release 包内附带，源码仓库不含二进制。

## 构建 / Build

- **Windows**：Python 3.11+，`pip install -r windows/requirements.txt`，运行 `python windows/main.py`；打包 `pyinstaller windows/JOVQO.spec`。
- **macOS**：macOS 14+ / Xcode 16+，`cd macos && swift run`。内核二进制放 `macos/../bin/`（Release 提供 Intel/Apple Silicon 版）。
- **Android**：Android Studio 打开 `android/` 构建；arm64 内核 `.so` 与 geo 数据放 `app/src/main/jniLibs/arm64-v8a/` 与 `assets/`（见 `android/README.md`）。
- **iOS**：Xcode 打开 `ios/`，需 Apple Developer 账号签名 NetworkExtension 才能真连隧道。
- **Core**：Go 工具链，`cd core && go build ./main`（交叉编译 `GOOS/GOARCH` 按目标平台）。

## 免责声明 / Disclaimer

JOVQO VPN 是一款干净的网络工具（clean network tool）。本项目不提供、不运营任何服务器资源，也不提供任何节点或代理服务；所有服务器与连接配置均须由使用者自行准备、自行配置（configure yourself）。使用者须遵守所在国家/地区的法律法规（obey local laws），并自行承担使用本软件的全部责任。

JOVQO VPN is a clean network tool. This project does not provide or operate any server resources, nodes, or proxy services; users must prepare and configure their own servers and connections themselves. Users must obey local laws and regulations and bear full responsibility for their use of this software.
