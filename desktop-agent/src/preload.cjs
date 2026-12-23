const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('aksharaDesktop', {
  getDeviceInfo: () => ipcRenderer.invoke('device:info'),
  getIdleSeconds: () => ipcRenderer.invoke('system:idle-seconds'),
  getQueueSize: () => ipcRenderer.invoke('queue:size'),
  enqueueEvent: (evt) => ipcRenderer.invoke('queue:enqueue', evt),
  flushQueue: (apiBase, token, deviceUid) => ipcRenderer.invoke('queue:flush', { apiBase, token, deviceUid }),
  setTrayStatus: (statusText) => ipcRenderer.send('tray:status', statusText),
});
