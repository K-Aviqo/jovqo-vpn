/**
 * KGlass Hardware & Driver — Local UI Preview Server (Zero dependencies)
 * Author: K总
 *
 * Serves `src/renderer` on 127.0.0.1 and exposes `/api/*` endpoints backed by
 * `windows-bridge.js` (real Windows CIM/WUA on win32, preview fixtures on non-win32).
 */

'use strict';

const fs = require('fs');
const http = require('http');
const path = require('path');
const pkg = require('../package.json');
const { generateMarkdownReport } = require('../src/shared/hardware-utils');
const {
  detectHardware,
  scanWindowsUpdateDrivers,
  installWindowsUpdateDrivers,
  backupDrivers
} = require('../src/main/windows-bridge');

const RENDERER_DIR = path.join(__dirname, '..', 'src', 'renderer');
const PORT = Number(process.env.PORT || 4173);
const HOST = '127.0.0.1';

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.json': 'application/json; charset=utf-8'
};

function readBody(req) {
  return new Promise((resolve) => {
    let body = '';
    req.on('data', (chunk) => {
      body += chunk.toString('utf8');
    });
    req.on('end', () => {
      try {
        resolve(body ? JSON.parse(body) : {});
      } catch {
        resolve({});
      }
    });
  });
}

function sendJson(res, status, data) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
  res.end(JSON.stringify(data));
}

const server = http.createServer(async (req, res) => {
  const urlPath = (req.url || '/').split('?')[0];

  try {
    if (urlPath === '/api/meta') {
      return sendJson(res, 200, {
        name: pkg.productName,
        version: pkg.version,
        author: pkg.author,
        platform: process.platform,
        license: pkg.license
      });
    }

    if (urlPath === '/api/hardware') {
      const hw = await detectHardware();
      return sendJson(res, 200, hw);
    }

    if (urlPath === '/api/drivers/scan-wu') {
      const wu = await scanWindowsUpdateDrivers();
      return sendJson(res, 200, wu);
    }

    if (urlPath === '/api/drivers/install-wu' && req.method === 'POST') {
      const body = await readBody(req);
      const result = await installWindowsUpdateDrivers(body);
      return sendJson(res, 200, result);
    }

    if (urlPath === '/api/drivers/backup' && req.method === 'POST') {
      const result = await backupDrivers('C:\\KGlass-DriverBackup-Preview');
      return sendJson(res, 200, result);
    }

    if (urlPath === '/api/report' && req.method === 'POST') {
      const body = await readBody(req);
      const md = generateMarkdownReport(body.hardware, body.wuDrivers || [], body.lang || 'zh');
      res.writeHead(200, { 'Content-Type': 'text/markdown; charset=utf-8' });
      return res.end(md);
    }

    // Serve static renderer assets safely
    const relPath = urlPath === '/' ? 'index.html' : urlPath.replace(/^\/+/, '');
    const fullPath = path.resolve(RENDERER_DIR, relPath);
    if (!fullPath.startsWith(RENDERER_DIR)) {
      res.writeHead(403);
      return res.end('Forbidden');
    }

    if (!fs.existsSync(fullPath) || fs.statSync(fullPath).isDirectory()) {
      res.writeHead(404);
      return res.end('Not Found');
    }

    const ext = path.extname(fullPath).toLowerCase();
    res.writeHead(200, {
      'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
      'Content-Security-Policy':
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; connect-src 'self'; frame-src 'none'; object-src 'none';"
    });
    fs.createReadStream(fullPath).pipe(res);
  } catch (err) {
    sendJson(res, 500, { ok: false, error: err.message });
  }
});

server.listen(PORT, HOST, () => {
  console.log(`KGlass Hardware preview server running at http://${HOST}:${PORT}`);
});
