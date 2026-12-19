/**
 * KGlass Hardware & Driver - Secure Electron Preload Bridge
 * Author: K总
 *
 * Exposes a minimal, strict API surface to the renderer via contextBridge.
 */

'use strict';

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('kglass', {
  getAppMeta: () => ipcRenderer.invoke('app:meta'),
  detectHardware: () => ipcRenderer.invoke('hw:detect'),
  scanWuDrivers: () => ipcRenderer.invoke('drivers:scan-wu'),
  installWuDrivers: (payload) => ipcRenderer.invoke('drivers:install-wu', payload),
  backupDrivers: () => ipcRenderer.invoke('drivers:backup'),
  exportReport: (payload) => ipcRenderer.invoke('report:export', payload),
  openOfficialUrl: (url) => ipcRenderer.invoke('shell:open-official-url', url),
  windowControl: (action) => ipcRenderer.invoke('window:control', action),
  onDriverProgress: (callback) => {
    if (typeof callback !== 'function') return () => {};
    const listener = (_event, data) => callback(data);
    ipcRenderer.on('drivers:progress', listener);
    return () => ipcRenderer.removeListener('drivers:progress', listener);
  }
});
