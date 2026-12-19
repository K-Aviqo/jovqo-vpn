'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const {
  OFFICIAL_VENDORS,
  extractPciVendorId,
  matchVendorLinks,
  buildMatchedVendorCatalog,
  isAllowedOfficialUrl
} = require('../src/shared/vendor-db');

const {
  formatBytes,
  formatClockMHz,
  formatCacheKB,
  normalizeHardwarePayload,
  generateMarkdownReport,
  createPreviewHardwareData,
  createPreviewWuDrivers
} = require('../src/shared/hardware-utils');

const { SAFE_ID_RE } = require('../src/main/windows-bridge');

test('PCI Vendor ID extraction works for NVIDIA, Intel, AMD, and Realtek', () => {
  assert.equal(extractPciVendorId('PCI\\VEN_10DE&DEV_2702&SUBSYS_89341043'), '10DE');
  assert.equal(extractPciVendorId('pci\\ven_8086&dev_272b'), '8086');
  assert.equal(extractPciVendorId('PCI\\VEN_10EC&DEV_8125'), '10EC');
  assert.equal(extractPciVendorId(''), '');
});

test('Official vendor matching maps GPU, CPU, Motherboard, Network, and Storage accurately', () => {
  const gpuMatches = matchVendorLinks('gpu', ['NVIDIA GeForce RTX 4080 SUPER'], 'PCI\\VEN_10DE&DEV_2702');
  assert.ok(gpuMatches.some((m) => m.url.startsWith('https://www.nvidia.com/')));

  const mbMatches = matchVendorLinks('motherboard', ['ASUSTeK COMPUTER INC.', 'ROG STRIX Z790-A']);
  assert.ok(mbMatches.some((m) => m.url.startsWith('https://www.asus.com/')));

  const nicMatches = matchVendorLinks('network', ['Realtek Gaming 2.5GbE'], 'PCI\\VEN_10EC&DEV_8125');
  assert.ok(nicMatches.some((m) => m.url.startsWith('https://www.realtek.com/')));

  const ssdMatches = matchVendorLinks('storage', ['Samsung SSD 990 PRO 2TB']);
  assert.ok(ssdMatches.some((m) => m.url.startsWith('https://semiconductor.samsung.com/')));
});

test('All curated vendor URLs pass strict HTTPS allowlist and non-official URLs are blocked', () => {
  for (const vendor of OFFICIAL_VENDORS) {
    for (const link of vendor.links) {
      assert.equal(
        isAllowedOfficialUrl(link.url),
        true,
        `Curated URL must be allowlisted: ${link.url}`
      );
    }
  }
  assert.equal(isAllowedOfficialUrl('http://www.nvidia.com/en-us/drivers/'), false);
  assert.equal(isAllowedOfficialUrl('https://evil-driver-booster.example/dl'), false);
  assert.equal(isAllowedOfficialUrl('javascript:alert(1)'), false);
  assert.equal(isAllowedOfficialUrl('file:///C:/Windows/cmd.exe'), false);
});

test('Hardware payload normalization attaches matched vendor links and preserves >4GB VRAM', () => {
  const hw = createPreviewHardwareData();
  assert.equal(hw.gpu[0].vramBytes, 17179869184);
  assert.equal(formatBytes(hw.gpu[0].vramBytes, 0), '16 GB');
  assert.equal(formatClockMHz(5600), '5.60 GHz');
  assert.equal(formatCacheKB(33792), '33 MB');
  assert.ok(Array.isArray(hw.vendorLinks) && hw.vendorLinks.length >= 5);

  const normalizedEmpty = normalizeHardwarePayload({});
  assert.deepEqual(normalizedEmpty.cpu, []);
  assert.deepEqual(normalizedEmpty.gpu, []);
  assert.deepEqual(normalizedEmpty.network, []);
});

test('Markdown report generation works in both Chinese and English and credits author K总', () => {
  const hw = createPreviewHardwareData();
  const wu = createPreviewWuDrivers();

  const zhReport = generateMarkdownReport(hw, wu.drivers, 'zh');
  assert.match(zhReport, /KGlass 硬件与驱动检测报告/);
  assert.match(zhReport, /K总/);
  assert.match(zhReport, /RTX 4080 SUPER/);

  const enReport = generateMarkdownReport(hw, wu.drivers, 'en');
  assert.match(enReport, /KGlass Hardware & Driver Report/);
  assert.match(enReport, /Author: K总/);
});

test('Bilingual i18n dictionary has exact key parity between zh and en', async () => {
  const i18nPath = path.join(__dirname, '..', 'src', 'renderer', 'i18n.js');
  const mod = await import(`file://${i18nPath}`);
  const zhKeys = Object.keys(mod.I18N.zh).sort();
  const enKeys = Object.keys(mod.I18N.en).sort();
  assert.deepEqual(zhKeys, enKeys);
  assert.ok(zhKeys.length > 90);
});

test('Windows Update ID validator rejects shell injection strings', () => {
  assert.equal(SAFE_ID_RE.test('a1b2c3d4-e5f6-4789-abcd-ef0123456789'), true);
  assert.equal(SAFE_ID_RE.test('wu-preview-nvidia-57283'), true);
  assert.equal(SAFE_ID_RE.test('id; Remove-Item C:\\'), false);
  assert.equal(SAFE_ID_RE.test('$(whoami)'), false);
});

test('PowerShell scripts exist and contain zero third-party telemetry endpoints', () => {
  const psDir = path.join(__dirname, '..', 'scripts', 'ps');
  const required = [
    'detect-hardware.ps1',
    'scan-wu-drivers.ps1',
    'install-wu-drivers.ps1',
    'backup-drivers.ps1'
  ];
  for (const file of required) {
    const content = fs.readFileSync(path.join(psDir, file), 'utf8');
    assert.ok(content.length > 200, `${file} should be non-empty`);
    assert.doesNotMatch(
      content,
      /Invoke-WebRequest|Invoke-RestMethod|System\.Net\.WebClient|HttpClient|Start-BitsTransfer|\bcurl\b|\bwget\b/i
    );
  }
});

test('Renderer HTML & CSS contain zero external CDN/font/analytics URLs (Zero Telemetry)', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'src', 'renderer', 'index.html'), 'utf8');
  const css = fs.readFileSync(path.join(__dirname, '..', 'src', 'renderer', 'styles', 'liquid-glass.css'), 'utf8');
  assert.doesNotMatch(html, /https?:\/\//i);
  assert.doesNotMatch(css, /https?:\/\//i);
});
