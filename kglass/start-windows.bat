@echo off
chcp 65001 >nul
title KGlass Hardware ^& Driver — Launch (Author: K总)
cd /d "%~dp0"

where node >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Node.js 18+ is required. Please install Node.js LTS from https://nodejs.org/
    pause
    exit /b 1
)

if not exist "node_modules\electron" (
    echo [KGlass] Installing Electron dependencies...
    call npm install
    if %errorlevel% neq 0 (
        echo [ERROR] npm install failed.
        pause
        exit /b 1
    )
)

echo [KGlass] Starting KGlass Hardware ^& Driver (Liquid Glass UI)...
call npm start
