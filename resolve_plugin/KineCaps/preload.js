const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('kinecaps', { launch: () => ipcRenderer.invoke('launch') });
