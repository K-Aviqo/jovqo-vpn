# KGlass Hardware & Driver（液态玻璃硬件检测与驱动工具）

**作者 / Author:** K总  
**协议 / License:** MIT  
**隐私承诺 / Privacy:** 100% 无广告 · 无上报 · 无后台驻留 · 零第三方驱动源（Zero Ads · Zero Telemetry · Official Sources Only）

---

## 核心功能 / Key Features

- **液态玻璃界面（Liquid Glass UI）**：支持「冰川玻璃（浅色）」与「深海玻璃（深色）」双主题，Windows 11 原生 Acrylic 半透明窗体与光学高光折射材质。
- **中英双语实时切换（Bilingual zh-CN / en-US）**：标题栏一键切换中文与英文，无需重启。
- **六大核心硬件深度检测**：
  1. **处理器 (CPU)**：型号、核心/线程、最大与当前频率、L2/L3 缓存、接口插槽、虚拟化、负载。
  2. **显卡 (GPU)**：双显/独显识别、通过注册表 `qwMemorySize` 突破 WMI 4GB 限制准确读取 8GB/16GB/24GB 显存、驱动版本与日期、分辨率与刷新率、PCI 硬件 ID。
  3. **内存 (RAM)**：总容量/已用/可用、插槽占用（如 2/4）、每条内存的厂商、料号、DDR4/DDR5 代数、频率与形态。
  4. **硬盘 (Storage)**：NVMe/SATA/SSD 物理硬盘型号、总线、健康状态、SMART 温度/损耗度/通电时长、固件版本，以及各逻辑分区占用。
  5. **主板与 BIOS (Motherboard)**：主板厂商/型号/版本、BIOS 厂商/版本/日期、UEFI 安全启动状态。
  6. **网卡 (Network)**：Wi-Fi / 有线网卡状态、协商速率、MAC、IPv4/IPv6、DHCP、驱动提供方与版本。
- **双引擎官方驱动管理**：
  - **Windows Update 官方驱动库一键安装**：直接调用微软原生 `Microsoft.Update.Session` (WUA COM API) 扫描、下载并静默一键安装单个或全部可用驱动，需要管理员权限时自动弹出标准 Windows UAC 提权并实时回报进度。
  - **硬件厂商官网驱动直达**：依据 PCI `VEN_XXXX` 硬件 ID 与型号自动匹配 NVIDIA、AMD、Intel、Realtek、MediaTek、Qualcomm、Samsung、WD/SanDisk、Crucial、Kingston、SK hynix、KIOXIA、ASUS、MSI、GIGABYTE、ASRock、Lenovo、Dell、HP、Acer、Surface 等**官方 HTTPS 下载页**，内置严格域名白名单校验。
  - **实用工具**：支持 `pnputil` 一键备份本机第三方驱动、一键导出 Markdown 硬件检测报告、识别异常/缺失驱动设备（`ConfigManagerErrorCode != 0`）。

---

## Windows 运行与打包指南 / Build & Run on Windows

### 环境要求 / Prerequisites
- Windows 10 (1903+) 或 Windows 11 (x64)
- [Node.js 18+ LTS](https://nodejs.org/)（无需 Visual Studio C++ 编译环境，无原生 C++ 依赖）

### 1. 直接运行桌面版 / Run Desktop App
双击根目录的 **`start-windows.bat`**，或在终端执行：
```powershell
npm install
npm start
```

### 2. 打包为 Windows 独立 `.exe` 与安装包 / Build Standalone `.exe`
双击根目录的 **`build-windows-exe.bat`**，或在终端执行：
```powershell
npm install
npm run build:win
```
打包产物将生成在 `dist/` 目录中（含便携版 Portable `.exe` 与 NSIS 安装包）。

### 3. 运行单元测试 / Run Tests
```powershell
npm test
```

---

## 零上报与安全审计说明 / Zero-Telemetry Architecture

1. **严格 CSP 策略**：Electron 主进程注入 `connect-src 'none'`，渲染层（UI）在技术上无法向任何外部地址发起网络请求，且不加载任何在线字体或统计脚本。
2. **纯本地硬件采集**：`scripts/ps/detect-hardware.ps1` 仅调用本机 CIM/WMI 与注册表，不联网、不上传硬件序列号。
3. **仅官方驱动源**：
   - `scripts/ps/scan-wu-drivers.ps1` 与 `scripts/ps/install-wu-drivers.ps1` 仅调用微软官方 `Microsoft.Update.Session`（`ServerSelection = 2`）。
   - `src/shared/vendor-db.js` 维护严格 `ALLOWED_HOSTS` 白名单，主进程 `shell.openExternal` 拒绝打开任何非白名单或非 HTTPS 链接。

---

## 项目目录 / Project Structure

```text
KGlass-Hardware/
├── assets/icon.svg                  # 应用矢量图标
├── scripts/ps/
│   ├── detect-hardware.ps1          # 本地 6 大硬件 + 驱动 CIM/WMI 检测脚本
│   ├── scan-wu-drivers.ps1          # Windows Update 驱动库扫描脚本 (WUA COM)
│   ├── install-wu-drivers.ps1       # Windows Update 一键静默安装脚本 (支持 UAC 与进度流)
│   └── backup-drivers.ps1           # pnputil 驱动本地备份脚本
├── src/
│   ├── main/
│   │   ├── main.js                  # Electron 主进程（Acrylic 玻璃窗体 + 严格 CSP + IPC）
│   │   ├── preload.js               # contextIsolation 安全桥接
│   │   └── windows-bridge.js        # PowerShell / UAC 提权与进度流管理
│   ├── renderer/
│   │   ├── index.html               # 液态玻璃主界面结构
│   │   ├── app.js                   # 交互控制器
│   │   ├── i18n.js                  # 中英双语词典
│   │   └── styles/liquid-glass.css  # 液态玻璃双主题样式系统
│   └── shared/
│       ├── vendor-db.js             # 厂商官网驱动匹配库与 HTTPS 白名单
│       └── hardware-utils.js        # 硬件数据标准化与 Markdown 报告生成
├── tests/kglass.test.js             # 自动化单元测试
├── tools/preview-server.js          # 本地零依赖 UI 预览服务
├── start-windows.bat                # Windows 一键启动脚本
├── build-windows-exe.bat            # Windows 一键打包 .exe 脚本
├── package.json
├── LICENSE
└── README.md
```
