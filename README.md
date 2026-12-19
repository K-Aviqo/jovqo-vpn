# Aviqo

**Aviqo** = **Avi**（飞行 / flight）+ **qo**（独创后缀 / a coined suffix）——自由飞的连接。
Aviqo = *Avi* (flight) + *qo* (a coined suffix) — a connection that flies free.

> K总 · Aviqo 作者。致敬马斯克——代码开放，连接自由。我们的征途是星辰大海。
>
> K · Author of Aviqo. In tribute to Elon Musk — open code, free connection. Our journey is to the stars and the sea.

液态玻璃（Liquid Glass）风格的跨平台代理客户端，零遥测、零联网上报：所有联网只在你主动点击时发生（订阅更新、延迟测试、出口 IP / DNS 检测）。
A Liquid-Glass cross-platform proxy client with zero telemetry: network activity only happens when you explicitly trigger it (subscription update, latency test, exit-IP / DNS checks).

## 平台状态 / Platform status

| 平台 Platform | 状态 Status | 说明 Notes |
|---|---|---|
| Windows (`windows/`) | ✅ 真连接 Real connection | Python + PySide6，系统代理 / TUN，v4.1 |
| macOS (`macos/`) | ✅ 真连接 Real connection | SwiftUI，Intel + Apple Silicon 内核，系统代理模式；TUN 待 NetworkExtension 签名 |
| Android (`android/`) | ✅ 真连接 Real connection | Kotlin + Compose，VpnService + arm64 内核 |
| iOS (`ios/`) | ⏳ 待签名 Awaiting signing | 功能齐全，真隧道需 Apple Developer NetworkExtension 签名（免费自签无隧道权限） |
| 内核 Core (`core/`) | ✅ Aviqo Core | 基于 Xray-core 的 fork，见下 |
| KGlass (`kglass/`) | 🧪 硬件/驱动工具 | Windows 硬件检测 + 驱动安装，建议独立仓库发布（见 `kglass/README.md`） |

## 功能 / Features

- 多协议：VLESS（含 ML-KEM-768 后量子 + REALITY + Vision）、VMess、Trojan、Shadowsocks（含 2022-blake3）；Hysteria2 / TUIC 需 sing-box 内核（未内置，界面会明确提示，不假连接）
- 节点导入：剪贴板、二维码（相机/图片离线识别）、订阅链接；节点删除、延迟测试、二维码分享
- 分流（国内直连/全局）、负载均衡/故障转移（Windows）、Kill Switch、DNS 防泄漏（DoH）、流量统计、连接时长
- 配置加密存储、崩溃日志（纯本地）、开机自启、恢复默认设置
- 中英双语界面，一键切换（🌐 中文 · EN），默认中文
- 零遥测：无统计 SDK、无后台上报，代码可审计

## 内核与许可证 / Core & licensing

- 客户端代码：MIT License，作者 K总（见 `LICENSE`）
- **Aviqo Core**（`core/`）是 [XTLS/Xray-core](https://github.com/XTLS/Xray-core) 的衍生 fork，遵循 **Mozilla Public License 2.0**：保留上游版权声明与 `core/LICENSE`、`core/NOTICE`，修改部分源码随本仓库开放。关于页亦标注「基于 Xray」。
- geoip/geosite 数据来自 Loyalsoldier/v2ray-rules-dat，Release 包内附带，源码仓库不含二进制。

## 构建 / Build

- **Windows**：Python 3.11+，`pip install -r windows/requirements.txt`，运行 `python windows/main.py`；打包 `pyinstaller windows/build/Aviqo.spec`。内核二进制放 `windows/bin/`（Release 提供）。
- **macOS**：macOS 14+ / Xcode 16+，`cd macos && swift run AviqoMac`。内核二进制放 `macos/../bin/`（Release 提供 Intel/Apple Silicon 双版）。
- **Android**：Android Studio 打开 `android/` 构建；arm64 内核 `libaviqo-core.so` 与 geo 数据放 `app/src/main/jniLibs/arm64-v8a/` 与 `assets/`（Release 提供）。
- **iOS**：Xcode 打开 `ios/`，需 Apple Developer 账号签名 NetworkExtension 才能真连隧道。
- **Core**：Go 工具链，`cd core && go build ./main`（交叉编译 `GOOS/GOARCH` 按目标平台）。

## 免责声明 / Disclaimer

本软件仅供学习与合法用途，使用者须遵守所在国家/地区法律法规。作者不提供任何节点服务。
For study and lawful use only. Users must comply with local laws. No proxy service is provided.
