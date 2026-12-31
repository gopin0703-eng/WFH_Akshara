const { app, BrowserWindow, ipcMain, powerMonitor, screen, Tray, Menu, nativeImage } = require('electron');
const http = require('http');
const path = require('path');
const os = require('os');
const { OfflineEventQueue } = require('./offlineQueue.cjs');

let mainWindow = null;
let tray = null;
let queue = null;
let companionServer = null;
let pendingSyncPayload = null;

const COMPANION_PORT = 47821;

function dispatchSyncPayload(payload) {
  if (!payload) return;
  if (mainWindow && !mainWindow.isDestroyed() && !mainWindow.webContents.isLoading()) {
    mainWindow.webContents.send('agent:sync-session', payload);
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.show();
  } else {
    pendingSyncPayload = payload;
  }
}

function parseProtocolArgs(argv) {
  const rawUrl = (argv || []).find((arg) => typeof arg === 'string' && arg.startsWith('akshara-agent://'));
  if (!rawUrl) return null;
  try {
    const u = new URL(rawUrl);
    const action = u.hostname || u.pathname.replace(/^\/+/, '') || 'start';
    const apiBase = u.searchParams.get('api') || '';
    const token = u.searchParams.get('token') || '';
    if (!token) return null;
    return { action, apiBase, token };
  } catch {
    return null;
  }
}

if (process.env.AKSHARA_HEADLESS_SMOKE !== '1') {
  const gotLock = app.requestSingleInstanceLock();
  if (!gotLock) {
    app.quit();
  } else {
    app.on('second-instance', (_event, argv) => {
      const parsed = parseProtocolArgs(argv);
      if (parsed) dispatchSyncPayload(parsed);
      else if (mainWindow) {
        if (mainWindow.isMinimized()) mainWindow.restore();
        mainWindow.show();
        mainWindow.focus();
      }
    });
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1120,
    height: 780,
    title: 'Akshara Work Intelligence — Desktop Agent',
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.loadFile(path.join(__dirname, 'index.html'));
  mainWindow.webContents.on('did-finish-load', () => {
    if (pendingSyncPayload) {
      const payload = pendingSyncPayload;
      pendingSyncPayload = null;
      mainWindow.webContents.send('agent:sync-session', payload);
    }
  });
}

function startCompanionBridge() {
  if (companionServer) return;
  const allowedOrigin = (origin) => {
    if (!origin) return '';
    if (origin === 'https://wfh-akshara.vercel.app') return origin;
    if (/^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(origin)) return origin;
    return '';
  };
  companionServer = http.createServer((req, res) => {
    const origin = allowedOrigin(req.headers.origin);
    if (origin) {
      res.setHeader('Access-Control-Allow-Origin', origin);
      res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
      res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Authorization');
    }
    if (req.method === 'OPTIONS') {
      res.writeHead(204);
      res.end();
      return;
    }
    if (req.method === 'GET' && req.url === '/health') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ ok: true, agent: 'akshara-desktop', version: '1.0.0' }));
      return;
    }
    if (req.method === 'POST' && req.url === '/sync-session') {
      let body = '';
      req.on('data', (chunk) => {
        body += chunk;
        if (body.length > 65536) req.destroy();
      });
      req.on('end', () => {
        try {
          const data = JSON.parse(body || '{}');
          if (!data.token) {
            res.writeHead(400, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({ ok: false, error: 'Missing token' }));
            return;
          }
          dispatchSyncPayload(data);
          res.writeHead(200, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ ok: true, synced: data.action || 'start' }));
        } catch {
          res.writeHead(400, { 'Content-Type': 'application/json' });
          res.end(JSON.stringify({ ok: false, error: 'Invalid JSON' }));
        }
      });
      return;
    }
    res.writeHead(404, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ok: false, error: 'Not found' }));
  });
  companionServer.on('error', () => {
    // Port already bound by another instance; ignore gracefully
  });
  companionServer.listen(COMPANION_PORT, '127.0.0.1');
}

function setupTray() {
  try {
    const emptyIcon = nativeImage.createEmpty();
    tray = new Tray(emptyIcon);
    tray.setToolTip('Akshara Work Intelligence — Stopped');
    const contextMenu = Menu.buildFromTemplate([
      { label: 'Show Akshara Agent', click: () => mainWindow && mainWindow.show() },
      { type: 'separator' },
      { label: 'Quit', click: () => app.quit() },
    ]);
    tray.setContextMenu(contextMenu);
  } catch {
    // Tray icon optional in headless test environments
  }
}

app.whenReady().then(() => {
  const queuePath = path.join(app.getPath('userData'), 'offline-queue.json');
  queue = new OfflineEventQueue(queuePath);

  ipcMain.handle('device:info', () => ({
    device_uid: `win-${os.hostname().toLowerCase()}`,
    hostname: os.hostname(),
    os_name: process.platform === 'win32' ? 'Windows' : process.platform,
    os_version: os.release(),
    agent_version: '1.0.0',
  }));

  let lastCursor = { x: -1, y: -1 };
  let stationarySince = Date.now();
  let moveCount = 0;
  let recentPositions = [];
  let screenLocked = false;

  powerMonitor.on('lock-screen', () => {
    screenLocked = true;
    stationarySince = Date.now();
  });
  powerMonitor.on('unlock-screen', () => {
    screenLocked = false;
    stationarySince = Date.now();
  });
  powerMonitor.on('suspend', () => {
    screenLocked = true;
  });
  powerMonitor.on('resume', () => {
    screenLocked = false;
    stationarySince = Date.now();
  });

  setInterval(() => {
    if (screenLocked) return;
    try {
      const pt = screen.getCursorScreenPoint();
      if (lastCursor.x < 0) {
        lastCursor = pt;
        return;
      }
      const dx = Math.abs(pt.x - lastCursor.x);
      const dy = Math.abs(pt.y - lastCursor.y);
      if (dx > 5 || dy > 5) {
        moveCount += 1;
        lastCursor = pt;
        stationarySince = Date.now();
        recentPositions.push(`${Math.round(pt.x / 10)},${Math.round(pt.y / 10)}`);
        if (recentPositions.length > 30) recentPositions.shift();
      }
    } catch {
      // screen API unavailable in headless smoke mode
    }
  }, 1000);

  ipcMain.handle('system:authenticity-sample', () => {
    const idleSec = (() => {
      try {
        return powerMonitor.getSystemIdleTime();
      } catch {
        return 0;
      }
    })();
    const stationarySec = Math.floor((Date.now() - stationarySince) / 1000);
    const uniqueBuckets = new Set(recentPositions).size;
    const repetitiveMovement = recentPositions.length >= 20 && uniqueBuckets <= 3;
    const sample = {
      mouse_move_count: moveCount,
      stationary_pointer_seconds: stationarySec,
      idle_seconds: idleSec,
      repetitive_mouse_movement: repetitiveMovement,
      repeated_pointer_positions: repetitiveMovement,
      source_mode: 'electron',
      capability_status: process.platform === 'win32' ? 'AVAILABLE' : 'UNAVAILABLE',
      telemetry_complete: !screenLocked,
    };
    moveCount = 0;
    recentPositions = [];
    return sample;
  });

  ipcMain.handle('authenticity:submit', async (_e, { apiBase, token, payload }) => {
    try {
      const resp = await fetch(`${apiBase}/authenticity/summaries`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      return await resp.json();
    } catch (err) {
      if (queue) {
        queue.enqueue({ ...payload, event_type: 'authenticity_summary', is_offline_synced: true });
      }
      return { status: 'queued_offline', error: String(err) };
    }
  });

  ipcMain.handle('system:idle-seconds', () => {
    try {
      return powerMonitor.getSystemIdleTime();
    } catch {
      return 0;
    }
  });

  ipcMain.handle('queue:size', () => (queue ? queue.size() : 0));

  ipcMain.handle('queue:enqueue', (_e, evt) => {
    return queue ? queue.enqueue(evt) : false;
  });

  ipcMain.handle('queue:flush', async (_e, { apiBase, token, deviceUid }) => {
    if (!queue || queue.size() === 0) return { sent: 0, remaining: 0 };
    return queue.flush(async (batch) => {
      const resp = await fetch(`${apiBase}/activity/batch`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ device_uid: deviceUid, events: batch }),
      });
      if (!resp.ok) {
        throw new Error(`Sync failed with HTTP ${resp.status}`);
      }
      return resp.json();
    });
  });

  ipcMain.on('tray:status', (_e, statusText) => {
    if (tray) tray.setToolTip(`Akshara Work Intelligence — ${statusText}`);
  });

  if (process.env.AKSHARA_HEADLESS_SMOKE === '1') {
    app.quit();
    return;
  }

  try {
    if (process.defaultApp && process.argv.length >= 2) {
      app.setAsDefaultProtocolClient('akshara-agent', process.execPath, [path.resolve(process.argv[1])]);
    } else {
      app.setAsDefaultProtocolClient('akshara-agent');
    }
  } catch {
    // Protocol registration optional on restricted environments
  }

  const initialProtocol = parseProtocolArgs(process.argv);
  if (initialProtocol) {
    pendingSyncPayload = initialProtocol;
  }

  startCompanionBridge();
  setupTray();
  createWindow();
});

app.on('will-quit', () => {
  if (companionServer) {
    try {
      companionServer.close();
    } catch {
      // ignore close errors
    }
  }
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
