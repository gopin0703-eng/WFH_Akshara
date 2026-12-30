const { app, BrowserWindow, ipcMain, powerMonitor, screen, Tray, Menu, nativeImage } = require('electron');
const path = require('path');
const os = require('os');
const { OfflineEventQueue } = require('./offlineQueue.cjs');

let mainWindow = null;
let tray = null;
let queue = null;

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

  setupTray();
  createWindow();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
