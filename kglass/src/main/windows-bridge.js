/**
 * KGlass Hardware & Driver - Windows PowerShell / CIM / WUA Bridge
 * Author: K总
 *
 * On Windows (win32): executes local PowerShell scripts using native CIM/WMI
 * and official Microsoft Windows Update Agent (WUA) COM APIs.
 * On non-Windows (preview/testing): provides safe preview fixtures.
 */

'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { execFile, spawn } = require('child_process');
const {
  normalizeHardwarePayload,
  createPreviewHardwareData,
  createPreviewWuDrivers
} = require('../shared/hardware-utils');

const SAFE_ID_RE = /^[a-zA-Z0-9._-]{1,128}$/;

function resolveScriptPath(scriptName) {
  // Packaged Electron app (extraResources)
  if (process.resourcesPath) {
    const packagedPath = path.join(process.resourcesPath, 'scripts', 'ps', scriptName);
    if (fs.existsSync(packagedPath)) {
      return packagedPath;
    }
  }
  // Unpacked / source tree
  return path.join(__dirname, '..', '..', 'scripts', 'ps', scriptName);
}

function runPowerShellJson(scriptName, args = [], timeoutMs = 120000) {
  return new Promise((resolve, reject) => {
    const scriptPath = resolveScriptPath(scriptName);
    const psArgs = [
      '-NoProfile',
      '-NonInteractive',
      '-ExecutionPolicy',
      'Bypass',
      '-File',
      scriptPath,
      ...args
    ];

    execFile(
      'powershell.exe',
      psArgs,
      {
        encoding: 'utf8',
        windowsHide: true,
        timeout: timeoutMs,
        maxBuffer: 20 * 1024 * 1024
      },
      (err, stdout, stderr) => {
        const trimmed = (stdout || '').trim();
        if (!trimmed) {
          if (err) {
            return reject(new Error(stderr?.trim() || err.message));
          }
          return reject(new Error('Empty response from PowerShell script.'));
        }

        // Extract the last valid JSON object in case PowerShell emitted a warning line
        const lines = trimmed.split(/\r?\n/).filter((l) => l.trim().length > 0);
        for (let i = lines.length - 1; i >= 0; i--) {
          try {
            return resolve(JSON.parse(lines[i]));
          } catch {
            // Try parsing entire stdout below
          }
        }
        try {
          return resolve(JSON.parse(trimmed));
        } catch (parseErr) {
          return reject(new Error(`Invalid JSON from ${scriptName}: ${parseErr.message}`));
        }
      }
    );
  });
}

function checkWindowsAdmin() {
  if (process.platform !== 'win32') return Promise.resolve(true);
  return new Promise((resolve) => {
    execFile(
      'powershell.exe',
      [
        '-NoProfile',
        '-NonInteractive',
        '-Command',
        '([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)'
      ],
      { encoding: 'utf8', windowsHide: true, timeout: 10000 },
      (err, stdout) => {
        if (err) return resolve(false);
        resolve((stdout || '').trim().toLowerCase() === 'true');
      }
    );
  });
}

async function detectHardware() {
  if (process.platform !== 'win32') {
    return createPreviewHardwareData();
  }
  const raw = await runPowerShellJson('detect-hardware.ps1', [], 90000);
  return normalizeHardwarePayload(raw);
}

async function scanWindowsUpdateDrivers() {
  if (process.platform !== 'win32') {
    return createPreviewWuDrivers();
  }
  const raw = await runPowerShellJson('scan-wu-drivers.ps1', [], 180000);
  return {
    ok: Boolean(raw && raw.ok),
    isPreview: false,
    source: 'windows-update',
    wuServiceStatus: raw?.wuServiceStatus || 'Unknown',
    scannedAt: raw?.scannedAt || new Date().toISOString(),
    count: Array.isArray(raw?.drivers) ? raw.drivers.length : 0,
    drivers: Array.isArray(raw?.drivers) ? raw.drivers : [],
    error: raw?.error || '',
    hresult: raw?.hresult || ''
  };
}

/**
 * One-click install selected (or all) Windows Update drivers.
 * Automatically triggers Windows UAC elevation when the current process is not elevated.
 */
async function installWindowsUpdateDrivers({ updateIds = [], installAll = false }, onProgress = () => {}) {
  const cleanIds = (Array.isArray(updateIds) ? updateIds : [])
    .map((id) => String(id || '').trim())
    .filter((id) => SAFE_ID_RE.test(id));

  if (!installAll && cleanIds.length === 0) {
    return {
      ok: false,
      code: 'NO_UPDATES_SELECTED',
      message: 'No valid Windows Update driver IDs specified.'
    };
  }

  // Safe simulation when previewing on non-Windows OS
  if (process.platform !== 'win32') {
    const wait = (ms) => new Promise((r) => setTimeout(r, ms));
    const count = installAll ? 3 : cleanIds.length;
    onProgress({ type: 'progress', stage: 'searching', percent: 15, message: 'Querying Windows Update catalog (Preview)...' });
    await wait(550);
    onProgress({ type: 'progress', stage: 'downloading', percent: 48, count, message: `Downloading ${count} driver package(s)...` });
    await wait(700);
    onProgress({ type: 'progress', stage: 'installing', percent: 82, count, message: `Installing ${count} driver package(s)...` });
    await wait(650);
    const completeEvt = {
      type: 'complete',
      ok: true,
      isPreview: true,
      resultCode: 'Succeeded',
      rebootRequired: installAll || cleanIds.includes('wu-preview-intel-chipset'),
      installedCount: count,
      results: (installAll ? ['wu-preview-nvidia-57283', 'wu-preview-intel-be200', 'wu-preview-intel-chipset'] : cleanIds).map((id) => ({
        updateId: id,
        resultCode: 'Succeeded',
        hresult: '0x00000000',
        rebootRequired: id === 'wu-preview-intel-chipset'
      }))
    };
    onProgress(completeEvt);
    return completeEvt;
  }

  const isAdmin = await checkWindowsAdmin();
  const scriptPath = resolveScriptPath('install-wu-drivers.ps1');
  const progressFile = path.join(os.tmpdir(), `kglass-wu-${crypto.randomBytes(6).toString('hex')}.jsonl`);

  try {
    fs.writeFileSync(progressFile, '', 'utf8');
  } catch {
    // Proceed even if temp file creation fails when elevated directly
  }

  let lastLineCount = 0;
  let finalEvent = null;

  const readProgressFile = () => {
    try {
      if (!fs.existsSync(progressFile)) return;
      const text = fs.readFileSync(progressFile, 'utf8');
      const lines = text.split(/\r?\n/).filter((l) => l.trim().length > 0);
      for (let i = lastLineCount; i < lines.length; i++) {
        try {
          const evt = JSON.parse(lines[i]);
          onProgress(evt);
          if (evt.type === 'complete' || evt.type === 'error') {
            finalEvent = evt;
          }
        } catch {}
      }
      lastLineCount = lines.length;
    } catch {}
  };

  const pollTimer = setInterval(readProgressFile, 350);

  try {
    if (isAdmin) {
      const args = [
        '-NoProfile',
        '-NonInteractive',
        '-ExecutionPolicy',
        'Bypass',
        '-File',
        scriptPath,
        '-ProgressFile',
        progressFile
      ];
      if (installAll) {
        args.push('-InstallAll');
      } else {
        args.push('-UpdateIds', cleanIds.join(','));
      }

      await new Promise((resolve, reject) => {
        const child = spawn('powershell.exe', args, { windowsHide: true });
        let stderr = '';
        child.stderr.on('data', (chunk) => {
          stderr += chunk.toString('utf8');
        });
        child.on('error', reject);
        child.on('close', () => {
          readProgressFile();
          resolve(stderr);
        });
      });
    } else {
      // Elevate cleanly via Windows UAC (Start-Process -Verb RunAs)
      onProgress({
        type: 'progress',
        stage: 'uac',
        percent: 5,
        message: 'Waiting for Windows Administrator approval (UAC)...'
      });

      const innerArgs = [
        '-NoProfile',
        '-ExecutionPolicy', 'Bypass',
        '-File', `"${scriptPath.replace(/"/g, '""')}"`,
        '-ProgressFile', `"${progressFile.replace(/"/g, '""')}"`
      ];
      if (installAll) {
        innerArgs.push('-InstallAll');
      } else {
        innerArgs.push('-UpdateIds', cleanIds.join(','));
      }

      const argListEscaped = innerArgs.join(' ').replace(/'/g, "''");
      const elevateCmd = `Start-Process -FilePath 'powershell.exe' -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList '${argListEscaped}'`;

      await new Promise((resolve, reject) => {
        execFile(
          'powershell.exe',
          ['-NoProfile', '-NonInteractive', '-Command', elevateCmd],
          { encoding: 'utf8', windowsHide: true, timeout: 600000 },
          (err) => {
            readProgressFile();
            if (err && !finalEvent) {
              return reject(new Error('UAC elevation was canceled or failed.'));
            }
            resolve();
          }
        );
      });
    }

    readProgressFile();
    if (finalEvent) return finalEvent;
    return {
      ok: false,
      code: 'NO_RESULT',
      message: 'Driver installation exited without returning a completion status.'
    };
  } finally {
    clearInterval(pollTimer);
    try {
      if (fs.existsSync(progressFile)) fs.unlinkSync(progressFile);
    } catch {}
  }
}

async function backupDrivers(targetDir) {
  if (!targetDir || typeof targetDir !== 'string') {
    return { ok: false, error: 'Target directory is required.' };
  }
  if (process.platform !== 'win32') {
    return {
      ok: true,
      isPreview: true,
      targetDir,
      summary: 'Preview Mode: pnputil /export-driver * simulated successfully.'
    };
  }
  const isAdmin = await checkWindowsAdmin();
  const scriptPath = resolveScriptPath('backup-drivers.ps1');
  if (isAdmin) {
    return runPowerShellJson('backup-drivers.ps1', ['-TargetDir', targetDir], 300000);
  }
  const safeTarget = targetDir.replace(/'/g, "''");
  const safeScript = scriptPath.replace(/'/g, "''");
  return new Promise((resolve) => {
    execFile(
      'powershell.exe',
      [
        '-NoProfile',
        '-NonInteractive',
        '-Command',
        `Start-Process -FilePath 'powershell.exe' -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File "${safeScript}" -TargetDir "${safeTarget}"'`
      ],
      { encoding: 'utf8', windowsHide: true, timeout: 300000 },
      (err) => {
        if (err) {
          return resolve({ ok: false, targetDir, error: 'Administrator approval (UAC) was canceled or failed.' });
        }
        resolve({ ok: true, targetDir, summary: 'Driver export completed.' });
      }
    );
  });
}

module.exports = {
  resolveScriptPath,
  detectHardware,
  scanWindowsUpdateDrivers,
  installWindowsUpdateDrivers,
  backupDrivers,
  checkWindowsAdmin,
  SAFE_ID_RE
};
