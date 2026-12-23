const { app, BrowserWindow, ipcMain, powerMonitor, Tray, Menu, nativeImage } = require('electron');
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
