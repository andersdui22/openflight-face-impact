// Expose only the local app's close action, startup availability and explicit report export.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('openFlightDesktop', {
  quit: () => ipcRenderer.send('openflight:quit'),
  backendAvailable: ipcRenderer.sendSync('openflight:backend-ready') === true,
  preferredCameraStartup: process.platform === 'win32',
  readBackendStartup: () => ipcRenderer.invoke('openflight:backend-startup'),
  exportStartupDiagnostics: () => ipcRenderer.invoke('openflight:export-startup-diagnostics'),
  workspace: 'desktop',
});
