@echo off
chcp 65001 >nul
title KGlass Hardware ^& Driver — Build Windows EXE (Author: K总)
cd /d "%~dp0"

where node >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Node.js 18+ is required. Please install Node.js LTS from https://nodejs.org/
    pause
    exit /b 1
)

if not exist "node_modules\electron-builder" (
    echo [KGlass] Installing dependencies...
    call npm install
    if %errorlevel% neq 0 (
        echo [ERROR] npm install failed.
        pause
        exit /b 1
    )
)

echo [KGlass] Building Windows Portable EXE and NSIS Installer...
call npm run build:win
if %errorlevel% neq 0 (
    echo [ERROR] Build failed.
    pause
    exit /b 1
)

echo.
echo [KGlass] Build complete! Output files are in the "dist" folder.
pause
