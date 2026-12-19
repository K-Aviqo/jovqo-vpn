Aviqo v4.1 for macOS（作者：K总）
================================


1. 解压本 zip，保持 aviqo-macos 文件夹和 bin 文件夹同级，不要只拷走其中一个。
2. 打开「终端」，cd 进 aviqo-macos 文件夹，运行：
swift run AviqoMac
3. 界面打开后，从剪贴板导入真实节点，点「立即连接」。
本版是系统代理模式真连接：程序会自动启动 bin 里的 Aviqo Core 内核，
内核就绪后开启系统代理；点「断开连接」会关系统代理并停内核。


内核是未签名二进制，macOS 可能拦截。先在终端对解压目录执行一次：
xattr -dr com.apple.quarantine.
（在解压后的根目录里执行），再重新 swift run AviqoMac。
或在「系统设置 → 隐私与安全性」里点「仍要打开」。


- TUN 全局接管需要 Apple 签名工程，本版没有；打开 TUN 开关连接会明确提示
并自动回退系统代理模式真连，不会假装 TUN 已生效。
- Hysteria2 / TUIC 需要 sing-box 内核，本版未内置，选中会明确报错。
- VLESS（含 ML-KEM-768）/ VMess / Trojan / Shadowsocks 走包内 Aviqo Core 真连。
- 内核：Aviqo Core，基于 XTLS/Xray-core（MPL-2.0），LICENSE / NOTICE 在 bin 里。
- bin/aviqo-core 是 Intel (x86_64) 版，bin/aviqo-core-arm64 是 Apple 芯片版，
程序按 CPU 自动选。geoip.dat / geosite.dat 为分流规则数据（Loyalsoldier 规则库）。
- 零联网上报：无遥测无广告；网络请求只在你点订阅/延迟/出口 IP/DNS 检测时发生。
- 左下角「🌐 中文 · EN」切换中英文；「关于」页有作者文案。

K总 · Aviqo 作者。致敬马斯克——代码开放，连接自由。我们的征途是星辰大海。
K · Author of Aviqo. In tribute to Elon Musk — open code, free connection.
Our journey is to the stars and the sea.

字体清晰度优化（2026-12-19 与 Windows 版同步）：小字加大加粗、次要文字高对比、卡片底色加不透明。
