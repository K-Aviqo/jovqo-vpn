<#
.SYNOPSIS
    一键将 JOVQO VPN v4.0（作者：JOVQO）打包为单个 Windows 可执行文件 (dist\JOVQO VPN.exe)。
#>
param(
    [switch]$CleanVenv
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $ProjectRoot

Write-Host "==> [1/4] 准备 Python 打包环境..." -ForegroundColor Cyan
$VenvDir = Join-Path $ProjectRoot ".venv-build"
if ($CleanVenv -and (Test-Path $VenvDir)) {
    Remove-Item -Recurse -Force $VenvDir
}
if (-not (Test-Path $VenvDir)) {
    python -m venv $VenvDir
}

$PythonExe = Join-Path $VenvDir "Scripts\python.exe"
$PyInstallerExe = Join-Path $VenvDir "Scripts\pyinstaller.exe"

& $PythonExe -m pip install --upgrade pip
& $PythonExe -m pip install -r (Join-Path $ProjectRoot "requirements.txt") pyinstaller

Write-Host "==> [2/4] 运行全部单元测试与静态零上报安全审计..." -ForegroundColor Cyan
& $PythonExe -m unittest discover -s tests -v

Write-Host "==> [3/4] 使用 PyInstaller 打包单文件 JOVQO VPN.exe (v4.0)..." -ForegroundColor Cyan
& $PyInstallerExe (Join-Path $ProjectRoot "build\JOVQO VPN.spec") --clean --noconfirm

Write-Host "==> [4/4] 整理发布目录 dist\ ..." -ForegroundColor Cyan
$DistBin = Join-Path $ProjectRoot "dist\bin"
New-Item -ItemType Directory -Force -Path $DistBin | Out-Null
Copy-Item -Force (Join-Path $ProjectRoot "bin\README.md") (Join-Path $DistBin "README.md")

foreach ($f in @("xray.exe", "sing-box.exe", "geoip.dat", "geosite.dat", "wintun.dll", "tun2socks.exe")) {
    $src = Join-Path $ProjectRoot "bin\$f"
    if (Test-Path $src) {
        Copy-Item -Force $src (Join-Path $DistBin $f)
        Write-Host "    已复制 bin\$f -> dist\bin\$f" -ForegroundColor Green
    }
}

$ExePath = Join-Path $ProjectRoot "dist\JOVQO VPN.exe"
$Hash = (Get-FileHash $ExePath -Algorithm SHA256).Hash
$SizeMB = [Math]::Round((Get-Item $ExePath).Length / 1MB, 2)

Write-Host ""
Write-Host "JOVQO VPN v4.0（作者：JOVQO）打包完成！" -ForegroundColor Green
Write-Host "EXE 路径 : $ExePath ($SizeMB MB)"
Write-Host "SHA-256  : $Hash"
