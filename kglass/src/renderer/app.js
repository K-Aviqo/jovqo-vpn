/**
 * KGlass Hardware & Driver — Interactive Liquid Glass UI Controller
 * Author: K总
 *
 * Works natively in Electron via `window.kglass` preload bridge,
 * and seamlessly in local preview server mode via `/api/*` endpoints.
 */

import { I18N } from './i18n.js';

const state = {
  lang: 'zh',
  theme: 'light',
  activeTab: 'overview',
  scanningHw: false,
  scanningWu: false,
  installing: false,
  installProgress: null,
  installedUpdateIds: new Set(),
  wuRebootRequired: false,
  driverSearch: '',
  meta: {
    name: 'KGlass Hardware & Driver',
    version: '1.0.0',
    author: 'K总',
    license: 'MIT'
  },
  hardware: null,
  wuResult: null
};

// Bridge abstraction (Electron IPC or local preview HTTP server)
const bridge = {
  isElectron: () => Boolean(window.kglass),
  async getAppMeta() {
    if (window.kglass) return window.kglass.getAppMeta();
    const res = await fetch('/api/meta');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async detectHardware() {
    if (window.kglass) return window.kglass.detectHardware();
    const res = await fetch('/api/hardware');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async scanWuDrivers() {
    if (window.kglass) return window.kglass.scanWuDrivers();
    const res = await fetch('/api/drivers/scan-wu');
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  },
  async installWuDrivers(payload, onProgress) {
    if (window.kglass) {
      const off = window.kglass.onDriverProgress(onProgress);
      try {
        return await window.kglass.installWuDrivers(payload);
      } finally {
        off();
      }
    }
    // Browser preview streaming simulation via local server
    onProgress({ type: 'progress', stage: 'searching', percent: 18 });
    await new Promise((r) => setTimeout(r, 380));
    onProgress({ type: 'progress', stage: 'downloading', percent: 52 });
    await new Promise((r) => setTimeout(r, 450));
    onProgress({ type: 'progress', stage: 'installing', percent: 84 });
    const res = await fetch('/api/drivers/install-wu', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const data = await res.json();
    onProgress(data);
    return data;
  },
  async backupDrivers() {
    if (window.kglass) return window.kglass.backupDrivers();
    const res = await fetch('/api/drivers/backup', { method: 'POST' });
    return res.json();
  },
  async exportReport(payload) {
    if (window.kglass) return window.kglass.exportReport(payload);
    // Download directly in browser preview mode
    const res = await fetch('/api/report', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const text = await res.text();
    const blob = new Blob([text], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `KGlass-Hardware-Report-${new Date().toISOString().slice(0, 10)}.md`;
    a.click();
    URL.revokeObjectURL(url);
    return { ok: true, browserDownload: true };
  },
  async openOfficialUrl(url) {
    if (window.kglass) return window.kglass.openOfficialUrl(url);
    window.open(url, '_blank', 'noopener,noreferrer');
    return { ok: true };
  },
  windowControl(action) {
    if (window.kglass) window.kglass.windowControl(action);
  }
};

function t(key, vars = {}) {
  const dict = I18N[state.lang] || I18N.zh;
  let val = dict[key];
  if (Array.isArray(val)) return val;
  if (typeof val !== 'string') return key;
  for (const [k, v] of Object.entries(vars)) {
    val = val.replaceAll(`{${k}}`, String(v));
  }
  return val;
}

function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatBytes(bytes, decimals = 1) {
  const num = Number(bytes);
  if (!Number.isFinite(num) || num <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const idx = Math.min(Math.floor(Math.log(num) / Math.log(1024)), units.length - 1);
  return `${(num / Math.pow(1024, idx)).toFixed(idx === 0 ? 0 : decimals)} ${units[idx]}`;
}

function formatClock(mhz) {
  const num = Number(mhz);
  if (!Number.isFinite(num) || num <= 0) return '—';
  return num >= 1000 ? `${(num / 1000).toFixed(2)} GHz` : `${Math.round(num)} MHz`;
}

function formatCache(kb) {
  const num = Number(kb);
  if (!Number.isFinite(num) || num <= 0) return '—';
  return num >= 1024 ? `${(num / 1024).toFixed(num % 1024 === 0 ? 0 : 1)} MB` : `${Math.round(num)} KB`;
}

function extractHost(url) {
  try {
    return new URL(url).hostname;
  } catch {
    return url;
  }
}

function showToast(message) {
  const container = document.getElementById('toast-container');
  const el = document.createElement('div');
  el.className = 'toast';
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = '0';
    el.style.transform = 'translateY(8px)';
    el.style.transition = 'opacity 220ms ease, transform 220ms ease';
    setTimeout(() => el.remove(), 240);
  }, 3200);
}

const ICONS = {
  overview: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/></svg>',
  cpu: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/></svg>',
  gpu: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="6" width="20" height="12" rx="2.5"/><circle cx="8.5" cy="12" r="2.5"/><circle cx="15.5" cy="12" r="2.5"/></svg>',
  memory: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="7" width="18" height="10" rx="2"/><path d="M7 17v3M11 17v3M15 17v3M19 17v3M7 11h2M11 11h2M15 11h2"/></svg>',
  storage: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><circle cx="7" cy="7.5" r="1"/><circle cx="7" cy="16.5" r="1"/></svg>',
  motherboard: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2.5"/><rect x="7" y="7" width="5" height="5" rx="1"/><path d="M15 7h2M15 11h2M7 16h10"/></svg>',
  network: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.55a11 11 0 0 1 14.08 0"/><path d="M8.53 16.11a6 6 0 0 1 6.95 0"/><circle cx="12" cy="19.5" r="1"/></svg>',
  drivers: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12"/><polyline points="7 10 12 15 17 10"/><rect x="3" y="17" width="18" height="4" rx="1.5"/></svg>'
};

function getPendingWuCount() {
  if (!state.wuResult || !Array.isArray(state.wuResult.drivers)) return 0;
  return state.wuResult.drivers.filter((d) => !state.installedUpdateIds.has(d.updateId)).length;
}

function getCategoryVendorLinks(category) {
  const all = state.hardware?.vendorLinks || [];
  return all.filter((v) => v.category === category);
}

function renderInlineVendorButtons(category) {
  const links = getCategoryVendorLinks(category);
  if (!links.length) return '';
  return `
    <div class="inline-links">
      ${links
        .map(
          (l) => `
        <button type="button" class="glass-btn glass-btn-sm" data-open-url="${esc(l.url)}" title="${esc(l.url)}">
          <span>${esc(state.lang === 'zh' ? l.labelZh : l.labelEn)}</span>
          <span style="opacity:0.65">↗</span>
        </button>
      `
        )
        .join('')}
    </div>
  `;
}

function updateChromeTexts() {
  document.documentElement.lang = state.lang === 'zh' ? 'zh-CN' : 'en';
  document.title = `${t('appTitle')} — K总`;
  document.getElementById('brand-title').textContent = t('appTitle');
  document.getElementById('brand-author').textContent = t('authorLabel');
  document.getElementById('btn-theme-light').textContent = t('themeLight');
  document.getElementById('btn-theme-dark').textContent = t('themeDark');
  document.getElementById('btn-rescan-label').textContent = state.scanningHw ? t('btnScanning') : t('btnRescan');
  document.getElementById('btn-rescan').disabled = state.scanningHw;
  document.getElementById('btn-export-label').textContent = t('btnExportMd');
  document.getElementById('sidebar-privacy-badge').textContent = t('zeroAdsBadge');
  document.getElementById('sidebar-author-line').textContent = `${t('authorLabel')} · v${state.meta.version}`;

  document.getElementById('btn-lang-zh').classList.toggle('active', state.lang === 'zh');
  document.getElementById('btn-lang-en').classList.toggle('active', state.lang === 'en');
  document.getElementById('btn-theme-light').classList.toggle('active', state.theme === 'light');
  document.getElementById('btn-theme-dark').classList.toggle('active', state.theme === 'dark');

  // Hide frameless window buttons when running inside a regular web browser preview
  const winControls = document.getElementById('window-controls');
  if (winControls) {
    winControls.style.display = bridge.isElectron() ? 'inline-flex' : 'none';
  }

  // Update About modal content
  document.getElementById('about-modal-title').textContent = t('aboutTitle');
  document.getElementById('about-modal-meta').textContent = `${t('aboutAuthor')} · ${t('aboutVersion')} ${state.meta.version} · ${t('aboutLicense')}`;
  document.getElementById('about-modal-chip').textContent = t('zeroAdsBadge');
  document.getElementById('about-privacy-heading').textContent = t('privacyTitle');
  document.getElementById('btn-close-about').textContent = t('btnClose');
  const listEl = document.getElementById('about-privacy-list');
  listEl.innerHTML = t('privacyItems')
    .map((item) => `<li>${esc(item)}</li>`)
    .join('');
}

function renderSidebar() {
  const navItems = [
    { id: 'overview', label: t('navOverview'), icon: ICONS.overview },
    { id: 'cpu', label: t('navCpu'), icon: ICONS.cpu },
    { id: 'gpu', label: t('navGpu'), icon: ICONS.gpu },
    { id: 'memory', label: t('navMemory'), icon: ICONS.memory },
    { id: 'storage', label: t('navStorage'), icon: ICONS.storage },
    { id: 'motherboard', label: t('navMotherboard'), icon: ICONS.motherboard },
    { id: 'network', label: t('navNetwork'), icon: ICONS.network },
    { id: 'drivers', label: t('navDrivers'), icon: ICONS.drivers, badge: getPendingWuCount() }
  ];

  const navEl = document.getElementById('nav-list');
  navEl.innerHTML = navItems
    .map(
      (item) => `
      <button type="button" class="nav-item ${state.activeTab === item.id ? 'active' : ''}" id="nav-${item.id}" data-nav="${item.id}">
        <span class="nav-item-main">
          ${item.icon}
          <span>${esc(item.label)}</span>
        </span>
        ${item.badge > 0 ? `<span class="nav-badge">${item.badge}</span>` : ''}
      </button>
    `
    )
    .join('');
}

function renderOverviewView(hw) {
  const primaryCpu = hw.cpu[0];
  const primaryGpu = hw.gpu[0];
  const primaryDisk = hw.storage.disks[0];
  const activeNic = hw.network.find((n) => (n.status || '').toLowerCase() === 'up') || hw.network[0];
  const memPercent = hw.memory.totalBytes > 0 ? Math.round((hw.memory.usedBytes / hw.memory.totalBytes) * 100) : 0;
  const problemCount = hw.problemDevices.length;
  const pendingWu = getPendingWuCount();

  return `
    <div class="view-header">
      <div>
        <h1>${esc(t('overviewHeading'))}</h1>
        <p>${esc(t('overviewSub'))}</p>
      </div>
      <div class="view-actions">
        <button type="button" class="glass-btn glass-btn-primary" id="btn-overview-scan-wu" ${state.scanningWu ? 'disabled' : ''}>
          ${esc(state.scanningWu ? t('btnScanningWu') : t('btnQuickScanWu'))}
        </button>
      </div>
    </div>

    <div class="overview-grid">
      <section class="glass-card glass-card-interactive" data-nav="cpu">
        <div class="summary-card-head">
          <span class="summary-card-label">${esc(t('statCpu'))}</span>
          <span class="chip chip-info">${primaryCpu ? `${primaryCpu.cores}C / ${primaryCpu.threads}T` : '—'}</span>
        </div>
        <div class="summary-card-title">${esc(primaryCpu?.name || t('emptyDevice'))}</div>
        <div class="summary-card-meta">${primaryCpu ? `${formatClock(primaryCpu.maxClockMHz)} · L3 ${formatCache(primaryCpu.l3CacheKB)}` : '—'}</div>
      </section>

      <section class="glass-card glass-card-interactive" data-nav="gpu">
        <div class="summary-card-head">
          <span class="summary-card-label">${esc(t('statGpu'))}</span>
          <span class="chip chip-info">${primaryGpu && primaryGpu.vramBytes > 0 ? formatBytes(primaryGpu.vramBytes, 0) : 'GPU'}</span>
        </div>
        <div class="summary-card-title">${esc(primaryGpu?.name || t('emptyDevice'))}</div>
        <div class="summary-card-meta">${primaryGpu ? `${esc(t('lblDriverVersion'))} ${esc(primaryGpu.driverVersion || '—')}` : '—'}</div>
      </section>

      <section class="glass-card glass-card-interactive" data-nav="memory">
        <div class="summary-card-head">
          <span class="summary-card-label">${esc(t('statMemory'))}</span>
          <span class="chip chip-info">${formatBytes(hw.memory.totalBytes, 0)}</span>
        </div>
        <div class="summary-card-title">${hw.memory.modules[0]?.type || 'RAM'} · ${hw.memory.modules[0]?.speedMHz ? `${hw.memory.modules[0].speedMHz} MHz` : '—'}</div>
        <div class="summary-card-meta">${esc(t('lblUsedMem'))} ${memPercent}% (${hw.memory.usedSlots}/${hw.memory.totalSlots || hw.memory.usedSlots} ${esc(t('lblSlots'))})</div>
        <div class="meter-track"><div class="meter-fill ${memPercent > 85 ? 'meter-fill-warn' : ''}" style="width:${memPercent}%"></div></div>
      </section>

      <section class="glass-card glass-card-interactive" data-nav="storage">
        <div class="summary-card-head">
          <span class="summary-card-label">${esc(t('statStorage'))}</span>
          <span class="chip chip-ok">${hw.storage.disks.length} ${primaryDisk?.busType || 'Drive'}</span>
        </div>
        <div class="summary-card-title">${esc(primaryDisk?.model || t('emptyDevice'))}</div>
        <div class="summary-card-meta">${primaryDisk ? `${formatBytes(primaryDisk.sizeBytes, 0)} · ${esc(primaryDisk.healthStatus || 'OK')}${primaryDisk.temperatureC ? ` · ${primaryDisk.temperatureC}°C` : ''}` : '—'}</div>
      </section>

      <section class="glass-card glass-card-interactive" data-nav="motherboard">
        <div class="summary-card-head">
          <span class="summary-card-label">${esc(t('statMotherboard'))}</span>
          <span class="chip chip-ok">UEFI</span>
        </div>
        <div class="summary-card-title">${esc(hw.motherboard.product || t('emptyDevice'))}</div>
        <div class="summary-card-meta">${esc(hw.motherboard.manufacturer || '—')} · BIOS ${esc(hw.motherboard.biosVersion || '—')}</div>
      </section>

      <section class="glass-card glass-card-interactive" data-nav="network">
        <div class="summary-card-head">
          <span class="summary-card-label">${esc(t('statNetwork'))}</span>
          <span class="chip ${activeNic && activeNic.status === 'Up' ? 'chip-ok' : 'chip-warn'}">${esc(activeNic?.status === 'Up' ? t('statusUp') : t('statusDown'))}</span>
        </div>
        <div class="summary-card-title">${esc(activeNic?.description || activeNic?.name || t('emptyDevice'))}</div>
        <div class="summary-card-meta">${esc(activeNic?.linkSpeed || '—')} ${activeNic?.ipv4 ? `· ${esc(activeNic.ipv4)}` : ''}</div>
      </section>
    </div>

    <div class="two-col-grid">
      <section class="glass-card">
        <div class="card-section-head">
          <h2 class="card-section-title">${esc(t('systemEnvTitle'))}</h2>
          <span class="chip chip-ok">${esc(t('zeroAdsBadge'))}</span>
        </div>
        <div class="spec-grid">
          <div class="spec-item"><span class="spec-label">${esc(t('lblHostname'))}</span><span class="spec-value mono">${esc(hw.system.hostname)}</span></div>
          <div class="spec-item"><span class="spec-label">${esc(t('lblOs'))}</span><span class="spec-value">${esc(hw.system.osName)}</span></div>
          <div class="spec-item"><span class="spec-label">${esc(t('lblBuild'))}</span><span class="spec-value mono">${esc(hw.system.osVersion || hw.system.osBuild || '—')}</span></div>
          <div class="spec-item"><span class="spec-label">${esc(t('lblArch'))}</span><span class="spec-value">${esc(hw.system.osArchitecture || '64-bit')}</span></div>
          <div class="spec-item"><span class="spec-label">${esc(t('lblSecureBoot'))}</span><span class="spec-value">${esc(hw.system.secureBoot)}</span></div>
          <div class="spec-item"><span class="spec-label">${esc(t('lblPrivilege'))}</span><span class="spec-value">${esc(hw.system.isAdmin ? t('privAdmin') : t('privStandard'))}</span></div>
        </div>
      </section>

      <section class="glass-card">
        <div class="card-section-head">
          <div>
            <h2 class="card-section-title">${esc(t('quickDriverTitle'))}</h2>
            <p class="card-section-hint">${esc(t('quickDriverDesc'))}</p>
          </div>
          ${pendingWu > 0 ? `<span class="chip chip-info">${pendingWu}</span>` : ''}
        </div>
        <div style="margin: 12px 0 16px;">
          <span class="chip ${problemCount > 0 ? 'chip-warn' : 'chip-ok'}">
            ${esc(problemCount > 0 ? t('problemDevicesWarn', { count: problemCount }) : t('problemDevicesOk'))}
          </span>
        </div>
        <div style="display:flex; gap:10px; flex-wrap:wrap;">
          <button type="button" class="glass-btn glass-btn-primary" data-nav="drivers">${esc(t('btnGoDrivers'))}</button>
          <button type="button" class="glass-btn" id="btn-overview-backup">${esc(t('btnBackupDrivers'))}</button>
        </div>
      </section>
    </div>
  `;
}

function renderCpuView(hw) {
  return `
    <div class="view-header">
      <div><h1>${esc(t('cpuHeading'))}</h1></div>
    </div>
    <div class="stack-col">
      ${
        hw.cpu.length === 0
          ? `<div class="glass-card empty-state">${esc(t('emptyDevice'))}</div>`
          : hw.cpu
              .map(
                (c) => `
          <section class="glass-card">
            <div class="card-section-head">
              <div>
                <h2 class="card-section-title">${esc(c.name)}</h2>
                <div class="card-section-hint">${esc(c.description || c.manufacturer)}</div>
              </div>
              <span class="chip chip-ok">${esc(c.status || 'OK')}</span>
            </div>
            <div class="spec-grid">
              <div class="spec-item"><span class="spec-label">${esc(t('lblManufacturer'))}</span><span class="spec-value">${esc(c.manufacturer || '—')}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblCoresThreads'))}</span><span class="spec-value">${c.cores} / ${c.threads}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblMaxClock'))}</span><span class="spec-value">${formatClock(c.maxClockMHz)}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblCurrentClock'))}</span><span class="spec-value">${formatClock(c.currentClockMHz)}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblL2Cache'))}</span><span class="spec-value">${formatCache(c.l2CacheKB)}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblL3Cache'))}</span><span class="spec-value">${formatCache(c.l3CacheKB)}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblSocket'))}</span><span class="spec-value">${esc(c.socket || '—')}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblArch'))}</span><span class="spec-value">${esc(c.architecture || '—')}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblVirtualization'))}</span><span class="spec-value">${esc(c.virtualization ? t('valEnabled') : t('valDisabled'))}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblLoad'))}</span><span class="spec-value">${Number(c.loadPercent || 0)}%</span></div>
            </div>
            ${renderInlineVendorButtons('cpu')}
          </section>
        `
              )
              .join('')
      }
    </div>
  `;
}

function renderGpuView(hw) {
  return `
    <div class="view-header">
      <div><h1>${esc(t('gpuHeading'))}</h1></div>
    </div>
    <div class="stack-col">
      ${
        hw.gpu.length === 0
          ? `<div class="glass-card empty-state">${esc(t('emptyDevice'))}</div>`
          : hw.gpu
              .map(
                (g) => `
          <section class="glass-card">
            <div class="card-section-head">
              <div>
                <h2 class="card-section-title">${esc(g.name)}</h2>
                <div class="card-section-hint">${esc(g.vendor || g.videoProcessor || '—')}</div>
              </div>
              <span class="chip ${g.configErrorCode ? 'chip-danger' : 'chip-ok'}">${esc(g.status || 'OK')}</span>
            </div>
            <div class="spec-grid">
              <div class="spec-item"><span class="spec-label">${esc(t('lblVram'))}</span><span class="spec-value">${g.vramBytes > 0 ? formatBytes(g.vramBytes, 0) : '—'}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblDriverVersion'))}</span><span class="spec-value mono">${esc(g.driverVersion || '—')}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblDriverDate'))}</span><span class="spec-value">${esc(g.driverDate || '—')}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblResolution'))}</span><span class="spec-value">${esc(g.resolution || '—')}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblRefreshRate'))}</span><span class="spec-value">${g.refreshRateHz ? `${g.refreshRateHz} Hz` : '—'}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblPnpId'))}</span><span class="spec-value mono">${esc(g.pnpDeviceId || '—')}</span></div>
            </div>
            ${renderInlineVendorButtons('gpu')}
          </section>
        `
              )
              .join('')
      }
    </div>
  `;
}

function renderMemoryView(hw) {
  const mem = hw.memory;
  const pct = mem.totalBytes > 0 ? Math.round((mem.usedBytes / mem.totalBytes) * 100) : 0;

  return `
    <div class="view-header">
      <div><h1>${esc(t('memHeading'))}</h1></div>
    </div>
    <div class="stack-col">
      <section class="glass-card">
        <div class="card-section-head">
          <h2 class="card-section-title">${formatBytes(mem.totalBytes, 0)} (${mem.usedSlots} / ${mem.totalSlots || mem.usedSlots} ${esc(t('lblSlots'))})</h2>
          <span class="chip chip-info">${pct}% ${esc(t('lblUsedMem'))}</span>
        </div>
        <div class="meter-track"><div class="meter-fill ${pct > 85 ? 'meter-fill-warn' : ''}" style="width:${pct}%"></div></div>
        <div class="spec-grid">
          <div class="spec-item"><span class="spec-label">${esc(t('lblTotalMem'))}</span><span class="spec-value">${formatBytes(mem.totalBytes)}</span></div>
          <div class="spec-item"><span class="spec-label">${esc(t('lblUsedMem'))}</span><span class="spec-value">${formatBytes(mem.usedBytes)}</span></div>
          <div class="spec-item"><span class="spec-label">${esc(t('lblFreeMem'))}</span><span class="spec-value">${formatBytes(mem.freeBytes)}</span></div>
          <div class="spec-item"><span class="spec-label">${esc(t('lblSlots'))}</span><span class="spec-value">${mem.usedSlots} / ${mem.totalSlots || mem.usedSlots}</span></div>
        </div>
      </section>

      ${mem.modules
        .map(
          (m) => `
        <section class="glass-card">
          <div class="card-section-head">
            <h2 class="card-section-title">${esc(m.slot || 'DIMM')} · ${formatBytes(m.capacityBytes, 0)} ${esc(m.type)}</h2>
            <span class="chip chip-ok">${m.speedMHz ? `${m.speedMHz} MHz` : '—'}</span>
          </div>
          <div class="spec-grid">
            <div class="spec-item"><span class="spec-label">${esc(t('lblManufacturer'))}</span><span class="spec-value">${esc(m.manufacturer || '—')}</span></div>
            <div class="spec-item"><span class="spec-label">${esc(t('lblPartNumber'))}</span><span class="spec-value mono">${esc(m.partNumber || '—')}</span></div>
            <div class="spec-item"><span class="spec-label">${esc(t('lblMemType'))}</span><span class="spec-value">${esc(m.type || '—')}</span></div>
            <div class="spec-item"><span class="spec-label">${esc(t('lblFormFactor'))}</span><span class="spec-value">${esc(m.formFactor || '—')}</span></div>
            <div class="spec-item"><span class="spec-label">${esc(t('lblSpeed'))}</span><span class="spec-value">${m.speedMHz ? `${m.speedMHz} MHz` : '—'}</span></div>
            <div class="spec-item"><span class="spec-label">${esc(t('lblSerial'))}</span><span class="spec-value mono">${esc(m.serialNumber || '—')}</span></div>
          </div>
        </section>
      `
        )
        .join('')}
    </div>
  `;
}

function renderStorageView(hw) {
  return `
    <div class="view-header">
      <div><h1>${esc(t('storageHeading'))}</h1></div>
    </div>
    <div class="stack-col">
      ${hw.storage.disks
        .map(
          (d) => `
        <section class="glass-card">
          <div class="card-section-head">
            <div>
              <h2 class="card-section-title">${esc(d.model)}</h2>
              <div class="card-section-hint">${formatBytes(d.sizeBytes, 0)} · ${esc(d.busType || '—')} · ${esc(d.mediaType || 'Disk')}</div>
            </div>
            <span class="chip ${(d.healthStatus || '').toLowerCase() === 'healthy' || d.healthStatus === 'OK' ? 'chip-ok' : 'chip-warn'}">${esc(d.healthStatus || 'OK')}</span>
          </div>
          <div class="spec-grid">
            <div class="spec-item"><span class="spec-label">${esc(t('lblBusType'))}</span><span class="spec-value">${esc(d.busType || '—')}</span></div>
            <div class="spec-item"><span class="spec-label">${esc(t('lblFirmware'))}</span><span class="spec-value mono">${esc(d.firmwareVersion || '—')}</span></div>
            <div class="spec-item"><span class="spec-label">${esc(t('lblSerial'))}</span><span class="spec-value mono">${esc(d.serialNumber || '—')}</span></div>
            <div class="spec-item"><span class="spec-label">${esc(t('lblTemp'))}</span><span class="spec-value">${d.temperatureC ? `${d.temperatureC} °C` : '—'}</span></div>
            <div class="spec-item"><span class="spec-label">${esc(t('lblWear'))}</span><span class="spec-value">${d.wearPercent !== null && d.wearPercent !== undefined ? `${d.wearPercent}%` : '—'}</span></div>
            <div class="spec-item"><span class="spec-label">${esc(t('lblPowerHours'))}</span><span class="spec-value">${d.powerOnHours ? `${d.powerOnHours} ${esc(t('unitHours'))}` : '—'}</span></div>
          </div>
        </section>
      `
        )
        .join('')}

      <section class="glass-card">
        <div class="card-section-head">
          <h2 class="card-section-title">${esc(t('lblLogicalVolumes'))}</h2>
        </div>
        <div class="driver-list">
          ${hw.storage.volumes
            .map((v) => {
              const usedPct = v.sizeBytes > 0 ? Math.round((v.usedBytes / v.sizeBytes) * 100) : 0;
              return `
              <div class="driver-row" style="flex-direction:column; align-items:stretch;">
                <div style="display:flex; justify-content:space-between; gap:10px; flex-wrap:wrap;">
                  <strong>${esc(v.letter)} ${esc(v.label || '')} <span style="opacity:0.6; font-weight:500;">(${esc(v.fileSystem || 'NTFS')})</span></strong>
                  <span style="font-size:12.5px; color:var(--text-secondary);">${esc(t('lblFreeSpace'))}: ${formatBytes(v.freeBytes)} / ${formatBytes(v.sizeBytes)} (${usedPct}%)</span>
                </div>
                <div class="meter-track"><div class="meter-fill ${usedPct > 88 ? 'meter-fill-warn' : ''}" style="width:${usedPct}%"></div></div>
              </div>
            `;
            })
            .join('')}
        </div>
        ${renderInlineVendorButtons('storage')}
      </section>
    </div>
  `;
}

function renderMotherboardView(hw) {
  const mb = hw.motherboard;
  return `
    <div class="view-header">
      <div><h1>${esc(t('mbHeading'))}</h1></div>
    </div>
    <section class="glass-card">
      <div class="card-section-head">
        <div>
          <h2 class="card-section-title">${esc(mb.product || t('emptyDevice'))}</h2>
          <div class="card-section-hint">${esc(mb.manufacturer || '—')}</div>
        </div>
        <span class="chip chip-ok">Secure Boot: ${esc(mb.secureBoot || '—')}</span>
      </div>
      <div class="spec-grid">
        <div class="spec-item"><span class="spec-label">${esc(t('lblManufacturer'))}</span><span class="spec-value">${esc(mb.manufacturer || '—')}</span></div>
        <div class="spec-item"><span class="spec-label">${esc(t('lblBoardModel'))}</span><span class="spec-value">${esc(mb.product || '—')}</span></div>
        <div class="spec-item"><span class="spec-label">${esc(t('lblBoardRev'))}</span><span class="spec-value">${esc(mb.version || '—')}</span></div>
        <div class="spec-item"><span class="spec-label">${esc(t('lblSerial'))}</span><span class="spec-value mono">${esc(mb.serialNumber || '—')}</span></div>
        <div class="spec-item"><span class="spec-label">${esc(t('lblBiosVendor'))}</span><span class="spec-value">${esc(mb.biosVendor || '—')}</span></div>
        <div class="spec-item"><span class="spec-label">${esc(t('lblBiosVersion'))}</span><span class="spec-value mono">${esc(mb.biosVersion || '—')}</span></div>
        <div class="spec-item"><span class="spec-label">${esc(t('lblBiosDate'))}</span><span class="spec-value">${esc(mb.biosReleaseDate || '—')}</span></div>
        <div class="spec-item"><span class="spec-label">${esc(t('lblSecureBoot'))}</span><span class="spec-value">${esc(mb.secureBoot || '—')}</span></div>
      </div>
      ${renderInlineVendorButtons('motherboard')}
    </section>
  `;
}

function renderNetworkView(hw) {
  return `
    <div class="view-header">
      <div><h1>${esc(t('netHeading'))}</h1></div>
    </div>
    <div class="stack-col">
      ${
        hw.network.length === 0
          ? `<div class="glass-card empty-state">${esc(t('emptyDevice'))}</div>`
          : hw.network
              .map(
                (n) => `
          <section class="glass-card">
            <div class="card-section-head">
              <div>
                <h2 class="card-section-title">${esc(n.description || n.name)}</h2>
                <div class="card-section-hint">${esc(n.name)} · ${esc(n.mediaType || 'NIC')}</div>
              </div>
              <span class="chip ${(n.status || '').toLowerCase() === 'up' ? 'chip-ok' : 'chip-warn'}">${esc((n.status || '').toLowerCase() === 'up' ? t('statusUp') : t('statusDown'))}</span>
            </div>
            <div class="spec-grid">
              <div class="spec-item"><span class="spec-label">${esc(t('lblLinkSpeed'))}</span><span class="spec-value">${esc(n.linkSpeed || '—')}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblMacAddress'))}</span><span class="spec-value mono">${esc(n.macAddress || '—')}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblIpv4'))}</span><span class="spec-value mono">${esc(n.ipv4 || '—')}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblDhcp'))}</span><span class="spec-value">${esc(n.dhcpEnabled ? t('valEnabled') : t('valDisabled'))}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblDriverProvider'))}</span><span class="spec-value">${esc(n.driverProvider || '—')}</span></div>
              <div class="spec-item"><span class="spec-label">${esc(t('lblDriverVersion'))}</span><span class="spec-value mono">${esc(n.driverVersion || '—')} ${n.driverDate ? `(${esc(n.driverDate)})` : ''}</span></div>
            </div>
            ${renderInlineVendorButtons('network')}
          </section>
        `
              )
              .join('')
      }
    </div>
  `;
}

function renderProgressStageText(stage) {
  switch (stage) {
    case 'uac':
      return t('stageUac');
    case 'searching':
      return t('stageSearching');
    case 'downloading':
      return t('stageDownloading');
    case 'installing':
      return t('stageInstalling');
    default:
      return t('stageDone');
  }
}

function renderDriversView(hw) {
  const wu = state.wuResult;
  const wuDrivers = wu?.drivers || [];
  const pendingDrivers = wuDrivers.filter((d) => !state.installedUpdateIds.has(d.updateId));
  const vendorLinks = hw.vendorLinks || [];
  const query = state.driverSearch.trim().toLowerCase();
  const filteredInstalled = (hw.installedDrivers || []).filter((d) => {
    if (!query) return true;
    return [d.deviceName, d.deviceClass, d.driverProvider, d.driverVersion, d.manufacturer]
      .join(' ')
      .toLowerCase()
      .includes(query);
  });

  return `
    <div class="view-header">
      <div>
        <h1>${esc(t('driversHeading'))}</h1>
        <p>${esc(t('driversSub'))}</p>
      </div>
      <div class="view-actions">
        <button type="button" class="glass-btn" id="btn-backup-drivers" ${state.installing ? 'disabled' : ''}>
          ${esc(t('btnBackupDrivers'))}
        </button>
        <button type="button" class="glass-btn" id="btn-scan-wu" ${state.scanningWu || state.installing ? 'disabled' : ''}>
          ${esc(state.scanningWu ? t('btnScanningWu') : t('btnScanWu'))}
        </button>
        ${
          pendingDrivers.length > 0
            ? `<button type="button" class="glass-btn glass-btn-primary" id="btn-install-all" ${state.installing ? 'disabled' : ''}>
                ${esc(state.installing ? t('btnInstalling') : t('btnInstallAll', { count: pendingDrivers.length }))}
              </button>`
            : ''
        }
      </div>
    </div>

    <div class="stack-col">
      <!-- Problem / Missing Driver Devices -->
      ${
        hw.problemDevices.length > 0
          ? `
        <section class="glass-card">
          <div class="card-section-head">
            <h2 class="card-section-title">${esc(t('problemSectionTitle'))}</h2>
            <span class="chip chip-danger">${hw.problemDevices.length}</span>
          </div>
          <div class="driver-list">
            ${hw.problemDevices
              .map(
                (p) => `
              <div class="driver-row">
                <div class="driver-row-info">
                  <div class="driver-row-title">${esc(p.name || 'Unknown Device')}</div>
                  <div class="driver-row-meta mono">${esc(p.deviceId)}</div>
                </div>
                <span class="chip chip-danger">${esc(t('errorCodeLabel'))} ${p.errorCode}</span>
              </div>
            `
              )
              .join('')}
          </div>
        </section>
      `
          : ''
      }

      <!-- Section 1: Windows Update Official Driver Catalog -->
      <section class="glass-card">
        <div class="card-section-head">
          <div>
            <h2 class="card-section-title">${esc(t('wuSectionTitle'))}</h2>
            <p class="card-section-hint">${esc(t('wuSectionHint'))}</p>
          </div>
          ${wu ? `<span class="chip ${wu.ok ? 'chip-ok' : 'chip-warn'}">${esc(t('wuServiceLabel'))}: ${esc(wu.wuServiceStatus || 'OK')}</span>` : ''}
        </div>

        ${
          state.installProgress
            ? `
          <div class="progress-panel" id="install-progress-panel">
            <div class="progress-head">
              <span>${esc(renderProgressStageText(state.installProgress.stage))}</span>
              <span>${state.installProgress.percent ?? 100}%</span>
            </div>
            <div class="meter-track"><div class="meter-fill" style="width:${state.installProgress.percent ?? 100}%"></div></div>
          </div>
        `
            : ''
        }

        ${
          state.wuRebootRequired
            ? `<div class="preview-notice" style="margin-top:12px; margin-bottom:0;">${esc(t('wuRebootNotice'))}</div>`
            : ''
        }

        ${
          !wu
            ? `
          <div class="empty-state">
            <div class="empty-state-title">${esc(t('wuEmptyTitle'))}</div>
            <p>${esc(t('wuEmptyDesc'))}</p>
          </div>
        `
            : wu.error
              ? `<div class="empty-state"><div class="empty-state-title" style="color:var(--danger);">${esc(wu.error)}</div></div>`
              : wuDrivers.length === 0
                ? `<div class="empty-state"><div class="empty-state-title" style="color:var(--success);">${esc(t('wuAllUpToDate'))}</div></div>`
                : `
          <div class="driver-list">
            ${wuDrivers
              .map((d) => {
                const isDone = state.installedUpdateIds.has(d.updateId);
                return `
                <div class="driver-row">
                  <div class="driver-row-info">
                    <div class="driver-row-title">${esc(d.title)}</div>
                    <div class="driver-row-meta">
                      <span>${esc(t('wuProviderLabel'))}: <strong>${esc(d.driverProvider || d.driverManufacturer || 'Microsoft')}</strong></span>
                      ${d.driverVerDate ? `<span>${esc(t('wuDateLabel'))}: ${esc(d.driverVerDate)}</span>` : ''}
                      ${d.maxDownloadSize ? `<span>${esc(t('wuSizeLabel'))}: ${formatBytes(d.maxDownloadSize)}</span>` : ''}
                      ${d.rebootRequired ? `<span class="chip chip-warn">${esc(t('wuNeedRebootTag'))}</span>` : ''}
                    </div>
                  </div>
                  <div class="driver-row-actions">
                    ${
                      isDone
                        ? `<span class="chip chip-ok">${esc(t('btnInstalled'))}</span>`
                        : `<button type="button" class="glass-btn glass-btn-primary glass-btn-sm" data-install-id="${esc(d.updateId)}" ${state.installing ? 'disabled' : ''}>
                            ${esc(state.installing ? t('btnInstalling') : t('btnInstallOne'))}
                          </button>`
                    }
                  </div>
                </div>
              `;
              })
              .join('')}
          </div>
        `
        }
      </section>

      <!-- Section 2: Matched Official Vendor Portals -->
      <section class="glass-card">
        <div class="card-section-head">
          <div>
            <h2 class="card-section-title">${esc(t('vendorSectionTitle'))}</h2>
            <p class="card-section-hint">${esc(t('vendorSectionHint'))}</p>
          </div>
          <span class="chip chip-info">${vendorLinks.length}</span>
        </div>
        ${
          vendorLinks.length === 0
            ? `<div class="empty-state">${esc(t('vendorEmpty'))}</div>`
            : `
          <div class="vendor-grid">
            ${vendorLinks
              .map(
                (v) => `
              <div class="vendor-item">
                <div class="vendor-item-info">
                  <div class="vendor-item-title">${esc(state.lang === 'zh' ? v.labelZh : v.labelEn)}</div>
                  <div class="vendor-item-device" title="${esc(v.deviceLabel)}">${esc(v.deviceLabel)}</div>
                  <div class="vendor-item-domain">${esc(extractHost(v.url))}</div>
                </div>
                <button type="button" class="glass-btn glass-btn-sm" data-open-url="${esc(v.url)}">
                  ${esc(t('btnOpenOfficial'))} ↗
                </button>
              </div>
            `
              )
              .join('')}
          </div>
        `
        }
      </section>

      <!-- Section 3: Installed Local Drivers Table -->
      <section class="glass-card">
        <div class="card-section-head">
          <h2 class="card-section-title">${esc(t('installedSectionTitle'))} (${filteredInstalled.length})</h2>
          <input type="search" class="glass-input" id="driver-search-input" value="${esc(state.driverSearch)}" placeholder="${esc(t('searchDriversPlaceholder'))}" />
        </div>
        <div class="table-wrap">
          <table class="glass-table">
            <thead>
              <tr>
                <th>${esc(t('colDevice'))}</th>
                <th>${esc(t('colClass'))}</th>
                <th>${esc(t('colProvider'))}</th>
                <th>${esc(t('colVersion'))}</th>
                <th>${esc(t('colDate'))}</th>
                <th>${esc(t('colSigned'))}</th>
              </tr>
            </thead>
            <tbody>
              ${filteredInstalled
                .map(
                  (d) => `
                <tr>
                  <td><strong>${esc(d.deviceName)}</strong></td>
                  <td>${esc(d.deviceClass || '—')}</td>
                  <td>${esc(d.driverProvider || d.manufacturer || '—')}</td>
                  <td class="mono">${esc(d.driverVersion || '—')}</td>
                  <td>${esc(d.driverDate || '—')}</td>
                  <td><span class="chip ${d.isSigned ? 'chip-ok' : 'chip-warn'}">${esc(d.isSigned ? t('signedYes') : t('signedNo'))}</span></td>
                </tr>
              `
                )
                .join('')}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  `;
}

function renderMainContent() {
  const container = document.getElementById('main-content');
  const hw = state.hardware;
  if (!hw) {
    container.innerHTML = `<div class="glass-card empty-state"><div class="empty-state-title">${esc(t('btnScanning'))}</div></div>`;
    return;
  }

  let bodyHtml = '';
  if (hw.isPreview) {
    bodyHtml += `<div class="preview-notice">${esc(t('previewBanner'))}</div>`;
  }

  switch (state.activeTab) {
    case 'cpu':
      bodyHtml += renderCpuView(hw);
      break;
    case 'gpu':
      bodyHtml += renderGpuView(hw);
      break;
    case 'memory':
      bodyHtml += renderMemoryView(hw);
      break;
    case 'storage':
      bodyHtml += renderStorageView(hw);
      break;
    case 'motherboard':
      bodyHtml += renderMotherboardView(hw);
      break;
    case 'network':
      bodyHtml += renderNetworkView(hw);
      break;
    case 'drivers':
      bodyHtml += renderDriversView(hw);
      break;
    default:
      bodyHtml += renderOverviewView(hw);
  }

  container.innerHTML = bodyHtml;

  // Bind dynamic search input without losing focus
  const searchInput = document.getElementById('driver-search-input');
  if (searchInput) {
    searchInput.addEventListener('input', (e) => {
      state.driverSearch = e.target.value;
      const pos = e.target.selectionStart;
      renderMainContent();
      const restored = document.getElementById('driver-search-input');
      if (restored) {
        restored.focus();
        restored.setSelectionRange(pos, pos);
      }
    });
  }
}

function renderAll() {
  updateChromeTexts();
  renderSidebar();
  renderMainContent();
}

async function runHardwareDetection(notify = false) {
  state.scanningHw = true;
  updateChromeTexts();
  try {
    const hw = await bridge.detectHardware();
    if (!hw || hw.ok === false) {
      throw new Error(hw?.error || 'Hardware detection failed');
    }
    state.hardware = hw;
    if (notify) showToast(t('toastScanComplete'));
  } catch (err) {
    showToast(err?.message || 'Hardware detection failed');
  } finally {
    state.scanningHw = false;
    renderAll();
  }
}

async function runWuDriverScan(switchToDrivers = false) {
  if (switchToDrivers) {
    state.activeTab = 'drivers';
  }
  state.scanningWu = true;
  renderAll();
  try {
    const res = await bridge.scanWuDrivers();
    state.wuResult = res;
    const count = res?.drivers?.length || 0;
    if (res?.ok) {
      showToast(count > 0 ? t('toastWuFound', { count }) : t('toastWuNone'));
    } else {
      showToast(res?.error || 'Windows Update scan failed');
    }
  } catch (err) {
    state.wuResult = { ok: false, wuServiceStatus: 'Error', error: err?.message || 'Scan failed', drivers: [] };
    showToast(err?.message || 'Windows Update scan failed');
  } finally {
    state.scanningWu = false;
    renderAll();
  }
}

async function runInstallDrivers({ updateIds = [], installAll = false }) {
  if (state.installing) return;
  state.installing = true;
  state.installProgress = { stage: 'searching', percent: 10 };
  renderAll();

  try {
    const res = await bridge.installWuDrivers({ updateIds, installAll }, (evt) => {
      if (evt.type === 'progress') {
        state.installProgress = { stage: evt.stage, percent: evt.percent };
        renderMainContent();
      }
    });

    if (res && res.ok) {
      state.installProgress = { stage: 'done', percent: 100 };
      const succeededIds = (res.results || [])
        .filter((r) => r.resultCode === 'Succeeded')
        .map((r) => r.updateId);
      for (const id of succeededIds) {
        state.installedUpdateIds.add(id);
      }
      if (res.rebootRequired) state.wuRebootRequired = true;
      showToast(t('wuInstallSuccess', { count: res.installedCount ?? succeededIds.length }));
    } else {
      showToast(t('wuInstallFailed', { msg: res?.message || res?.resultCode || 'Unknown error' }));
    }
  } catch (err) {
    showToast(t('wuInstallFailed', { msg: err.message }));
  } finally {
    state.installing = false;
    renderAll();
  }
}

async function runBackupDrivers() {
  const res = await bridge.backupDrivers();
  if (res?.canceled) return;
  if (res?.ok) {
    showToast(t('toastBackupOk', { path: res.targetDir }));
  } else {
    showToast(t('toastBackupFail', { msg: res?.error || 'Error' }));
  }
}

async function runExportReport() {
  if (!state.hardware) return;
  const res = await bridge.exportReport({
    hardware: state.hardware,
    wuDrivers: state.wuResult?.drivers || [],
    lang: state.lang,
    format: 'md'
  });
  if (res?.canceled) return;
  if (res?.ok) {
    showToast(res.browserDownload ? t('toastExportBrowser') : t('toastExportOk', { path: res.filePath }));
  }
}

function bindGlobalEvents() {
  document.getElementById('btn-lang-zh').addEventListener('click', () => {
    state.lang = 'zh';
    renderAll();
  });
  document.getElementById('btn-lang-en').addEventListener('click', () => {
    state.lang = 'en';
    renderAll();
  });

  document.getElementById('btn-theme-light').addEventListener('click', () => {
    state.theme = 'light';
    document.documentElement.setAttribute('data-theme', 'light');
    updateChromeTexts();
  });
  document.getElementById('btn-theme-dark').addEventListener('click', () => {
    state.theme = 'dark';
    document.documentElement.setAttribute('data-theme', 'dark');
    updateChromeTexts();
  });

  document.getElementById('btn-rescan').addEventListener('click', () => runHardwareDetection(true));
  document.getElementById('btn-export').addEventListener('click', () => runExportReport());

  document.getElementById('win-min').addEventListener('click', () => bridge.windowControl('minimize'));
  document.getElementById('win-max').addEventListener('click', () => bridge.windowControl('maximize'));
  document.getElementById('win-close').addEventListener('click', () => bridge.windowControl('close'));

  const modal = document.getElementById('about-modal');
  document.getElementById('btn-open-about').addEventListener('click', () => modal.classList.add('open'));
  document.getElementById('btn-close-about').addEventListener('click', () => modal.classList.remove('open'));
  modal.addEventListener('click', (e) => {
    if (e.target === modal) modal.classList.remove('open');
  });

  // Event delegation for nav, official links, and driver actions
  document.addEventListener('click', async (e) => {
    const navEl = e.target.closest('[data-nav]');
    if (navEl) {
      state.activeTab = navEl.getAttribute('data-nav');
      renderAll();
      return;
    }

    const urlBtn = e.target.closest('[data-open-url]');
    if (urlBtn) {
      const url = urlBtn.getAttribute('data-open-url');
      const res = await bridge.openOfficialUrl(url);
      showToast(res?.ok ? t('toastUrlOpened') : t('toastUrlBlocked'));
      return;
    }

    const installBtn = e.target.closest('[data-install-id]');
    if (installBtn) {
      const id = installBtn.getAttribute('data-install-id');
      runInstallDrivers({ updateIds: [id], installAll: false });
      return;
    }

    if (e.target.closest('#btn-scan-wu')) {
      runWuDriverScan(false);
    } else if (e.target.closest('#btn-overview-scan-wu')) {
      runWuDriverScan(true);
    } else if (e.target.closest('#btn-install-all')) {
      runInstallDrivers({ installAll: true });
    } else if (e.target.closest('#btn-backup-drivers') || e.target.closest('#btn-overview-backup')) {
      runBackupDrivers();
    }
  });
}

async function init() {
  bindGlobalEvents();
  try {
    state.meta = await bridge.getAppMeta();
  } catch {}
  renderAll();
  await runHardwareDetection(false);
}

init();
