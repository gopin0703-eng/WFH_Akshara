const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('aksharaDesktop', {
  getDeviceInfo: () => ipcRenderer.invoke('device:info'),
  getIdleSeconds: () => ipcRenderer.invoke('system:idle-seconds'),
  getAuthenticitySample: () => ipcRenderer.invoke('system:authenticity-sample'),
  submitAuthenticitySummary: (apiBase, token, payload) =>
    ipcRenderer.invoke('authenticity:submit', { apiBase, token, payload }),
  getQueueSize: () => ipcRenderer.invoke('queue:size'),
  enqueueEvent: (evt) => ipcRenderer.invoke('queue:enqueue', evt),
  flushQueue: (apiBase, token, deviceUid) => ipcRenderer.invoke('queue:flush', { apiBase, token, deviceUid }),
  setTrayStatus: (statusText) => ipcRenderer.send('tray:status', statusText),
  onSyncSession: (cb) => ipcRenderer.on('agent:sync-session', (_e, data) => cb(data)),
});
