# Aviqo v4.0 · 苹果液态玻璃全协议可审计旗舰客户端

> **作者：K总** · 开源双核心（Xray-core + sing-box）· 零联网上报 · 零自创加密 · 全代码可审计

---

## v4.0 全方位升级总览

### 1. 苹果液态玻璃视觉体验（Apple Liquid Glass）
- Windows 11 原生 DWM Acrylic 毛玻璃、圆角窗口与沉浸式标题栏（`ui/glass_effects.py`）。
- 三套国际化专业配色（**Obsidian 深空曜石** / **Porcelain 苹果冰瓷** / **Midnight 午夜靛蓝**，致敬 Surge / Shadowrocket / Clash Verge）。
- 顶缘高光折射玻璃卡片、呼吸光晕状态球、胶囊状态徽章、流畅页面淡入过渡动画、7 档超采样多尺寸 `.ico` 图标。

### 2. 多协议双核心引擎 + 高可用调度
- **6 大标准协议全支持**：`VLESS (REALITY+Vision / TLS)`、`VMess`、`Trojan`、`Shadowsocks`（由开源 **Xray-core** 驱动）以及 `Hysteria2`、`TUIC v5`（自动切换开源 **sing-box** 驱动）。
- **负载均衡 & 故障转移**：内置 `单节点` / `负载均衡 (leastPing / roundRobin / random)` / `故障转移（主备高可用）` 三种出站池策略，结合 Xray `balancers` + `observatory` / sing-box `urltest` 主动健康探测。
- **高延迟自动切换 & 断线指数退避自动重连**：双层守护确保长连接稳定不掉线。

### 3. 安全、隐私与防泄漏全链路加固
- **Kill Switch 防火墙锁死保护**：通过 `Aviqo_KillSwitch_*` 专属出站规则在异常断线时阻止明文流量泄漏；正常退出、崩溃或重启脏恢复时必定自动清除规则恢复网络。
- **DNS 防泄漏加固与一键检测**：核心内置加密 DoH 远端解析 + 国内直连 DNS 拆分 + 可选 IPv6 防泄漏 (`UseIPv4`)，并在「安全与备份」页提供一键 DNS 防泄漏体检。
- **配置加密存储**：支持 **Windows DPAPI**（绑定本机 Windows 账户）与跨平台 **PBKDF2-HMAC-SHA256 (60万次迭代) + AES-256-GCM** 主密码加密落盘（严格工业标准，绝不自创加密）。
- **自动备份与 SHA-256 一键恢复**：破坏性操作前自动创建带 `manifest.json` SHA-256 完整性清单的滚动快照，防 Zip-Slip 穿越安全还原。
- **局域网共享（LAN Sharing）+ 访问认证**：默认严格绑定 `127.0.0.1`；按需开启后自动检测本机局域网 IPv4 并支持 HTTP/SOCKS5 账户密码鉴权防蹭网。

### 4. 极速导入与全套专业工具
- **扫一扫导入节点二维码（100% 本地离线）**：支持 **屏幕截屏扫一扫** + **图片文件扫码** + **本机摄像头扫一扫**。
- **剪贴板智能批量导入**：自动识别多行混合协议链接与 Base64 订阅串并去重。
- **节点订阅 + 规则订阅 (Rule-Providers)** + 批量测速排序 + 离线二维码分享 + 流量统计（上传/下载/总计）+ 流量熔断提醒 + 一键测出口 IP + 连接时长 + 开机自启 + 原生 `RegisterHotKey` 全局快捷键 + 桌面与开始菜单快捷方式。

### 5. 跨平台移植方案
- 详见 [`docs/PORTING_MACOS_ANDROID.md`](docs/PORTING_MACOS_ANDROID.md)（包含 **macOS 版 SwiftUI + NetworkExtension + Keychain** 与 **Android 版 Kotlin/Compose + VpnService + GoMobile AAR** 完整工程与三端加密备份互通规范）。

---

## Windows 单文件 EXE 打包命令

```powershell
# 方式一：一键打包脚本（推荐，自动跑测试与零上报审计并输出 SHA-256）
powershell -ExecutionPolicy Bypass -File .\build\build_exe.ps1

# 方式二：手动 PyInstaller 单文件打包
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt pyinstaller
pyinstaller build/Aviqo.spec --clean --noconfirm
```

运行测试与静态安全审计：
```powershell
python -m unittest discover -s tests -v
```
