const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('native', {
  config: () => ipcRenderer.invoke('config'),
  pickFolder: () => ipcRenderer.invoke('pick-folder'),
  computerAction: (text) => ipcRenderer.send('computer-action', text),
  attention: () => ipcRenderer.send('attention'),
  overlayControl: (action) => ipcRenderer.send('overlay-control', action),
  onControl: (fn) => ipcRenderer.on('control', (_e, a) => fn(a)),
  onOverlayText: (fn) => ipcRenderer.on('overlay-text', (_e, t) => fn(t)),
});
