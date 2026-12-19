/**
 * KGlass Hardware & Driver - Electron Main Process
 * Author: K总
 *
 * Zero ads, zero telemetry, strict Content-Security-Policy (connect-src 'none').
 */

'use strict';

const fs = require('fs');
const path = require('path');
const { app, BrowserWindow, ipcMain, shell, dialog, session } = require('electron');
const { isAllowedOfficialUrl } = require('../shared/vendor-db');
const { generateMarkdownReport } = require('../shared/hardware-utils');
const {
  detectHardware,
  scanWindowsUpdateDrivers,
  installWindowsUpdateDrivers,
  backupDrivers
} = require('./windows-bridge');
const pkg = require('../../package.json');

let mainWindow = null;

function createMainWindow() {
  const isWindows = process.platform === 'win32';
  const isDev = process.argv.includes('--dev');

  const windowOptions = {
    width: 1240,
    height: 820,
    minWidth: 960,
    minHeight: 660,
    frame: false,
    transparent: false,
    backgroundColor: '#0e1726',
    title: 'KGlass Hardware & Driver — K总',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      devTools: isDev
    }
  };

  // Native Windows 11 Acrylic translucency when supported by Electron on win32
  if (isWindows) {
    windowOptions.backgroundMaterial = 'acrylic';
    windowOptions.backgroundColor = '#00000000';
  }

  mainWindow = new BrowserWindow(windowOptions);

  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
  });

  // Prevent navigation to any external URL inside the app window
  mainWindow.webContents.on('will-navigate', (event) => {
    event.preventDefault();
  });
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));

  mainWindow.loadFile(path.join(__dirname, '..', 'renderer', 'index.html'));

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

function installStrictCsp() {
  session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
    callback({
      responseHeaders: {
        ...details.responseHeaders,
        'Content-Security-Policy': [
          "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'self';"
        ]
      }
    });
  });
}

function registerIpcHandlers() {
  ipcMain.handle('app:meta', () => ({
    name: pkg.productName,
    version: pkg.version,
    author: pkg.author,
    platform: process.platform,
    license: pkg.license,
    privacy: {
      ads: false,
      telemetry: false,
      networkPolicy: 'Windows Update Agent COM API & explicit user-clicked official vendor portals only'
    }
  }));

  ipcMain.handle('hw:detect', async () => {
    return detectHardware();
  });

  ipcMain.handle('drivers:scan-wu', async () => {
    return scanWindowsUpdateDrivers();
  });

  ipcMain.handle('drivers:install-wu', async (_event, payload) => {
    return installWindowsUpdateDrivers(payload || {}, (progressEvent) => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send('drivers:progress', progressEvent);
      }
    });
  });

  ipcMain.handle('drivers:backup', async () => {
    if (!mainWindow) return { ok: false, error: 'Window unavailable.' };
    const result = await dialog.showOpenDialog(mainWindow, {
      title: 'Select Driver Backup Folder / 选择驱动备份目录',
      properties: ['openDirectory', 'createDirectory']
    });
    if (result.canceled || !result.filePaths || result.filePaths.length === 0) {
      return { ok: false, canceled: true };
    }
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
    const targetDir = path.join(result.filePaths[0], `KGlass-DriverBackup-${stamp}`);
    return backupDrivers(targetDir);
  });

  ipcMain.handle('report:export', async (_event, { hardware, wuDrivers, lang, format }) => {
    if (!mainWindow) return { ok: false, error: 'Window unavailable.' };
    const ext = format === 'json' ? 'json' : 'md';
    const defaultName = `KGlass-Hardware-Report-${new Date().toISOString().slice(0, 10)}.${ext}`;
    const save = await dialog.showSaveDialog(mainWindow, {
      title: lang === 'en' ? 'Export Hardware Report' : '导出硬件检测报告',
      defaultPath: defaultName,
      filters:
        ext === 'json'
          ? [{ name: 'JSON', extensions: ['json'] }]
          : [{ name: 'Markdown', extensions: ['md'] }]
    });
    if (save.canceled || !save.filePath) {
      return { ok: false, canceled: true };
    }
    const content =
      ext === 'json'
        ? JSON.stringify({ generatedBy: 'KGlass Hardware & Driver (K总)', hardware, wuDrivers }, null, 2)
        : generateMarkdownReport(hardware, wuDrivers, lang);
    fs.writeFileSync(save.filePath, content, 'utf8');
    return { ok: true, filePath: save.filePath };
  });

  ipcMain.handle('shell:open-official-url', async (_event, rawUrl) => {
    if (!isAllowedOfficialUrl(rawUrl)) {
      return {
        ok: false,
        error: 'Blocked non-official URL by KGlass security allowlist.'
      };
    }
    await shell.openExternal(rawUrl);
    return { ok: true };
  });

  ipcMain.handle('window:control', (_event, action) => {
    if (!mainWindow || mainWindow.isDestroyed()) return false;
    switch (action) {
      case 'minimize':
        mainWindow.minimize();
        return true;
      case 'maximize':
        if (mainWindow.isMaximized()) mainWindow.unmaximize();
        else mainWindow.maximize();
        return true;
      case 'close':
        mainWindow.close();
        return true;
      default:
        return false;
    }
  });
}

app.whenReady().then(() => {
  installStrictCsp();
  registerIpcHandlers();
  createMainWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow();
    }
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
