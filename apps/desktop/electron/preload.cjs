const { contextBridge, ipcRenderer } = require('electron')
contextBridge.exposeInMainWorld('aero', {
  health: () => ipcRenderer.invoke('aero:health'),
  windows: () => ipcRenderer.invoke('aero:windows'),
  current: () => ipcRenderer.invoke('aero:current'),
  start: request => ipcRenderer.invoke('aero:start', request),
  approve: (id, revision) => ipcRenderer.invoke('aero:approve', id, revision),
  next: (id, revision) => ipcRenderer.invoke('aero:next', id, revision),
  stop: () => ipcRenderer.invoke('aero:stop'),
  marker: point => ipcRenderer.invoke('aero:marker', point),
  clearMarker: () => ipcRenderer.invoke('aero:clear'),
  transcribe: bytes => ipcRenderer.invoke('aero:voice', bytes),
  hide: () => ipcRenderer.invoke('aero:hide'),
  close: () => ipcRenderer.invoke('aero:close'),
  expand: value => ipcRenderer.invoke('aero:expand', value),
  assistantStart: prompt => ipcRenderer.invoke('aero:assistant-start', prompt),
  assistantCurrent: () => ipcRenderer.invoke('aero:assistant-current'),
  assistantApprove: (id, revision) => ipcRenderer.invoke('aero:assistant-approve', id, revision),
  assistantStop: () => ipcRenderer.invoke('aero:assistant-stop'),
  onState: callback => {
    const handler = (_event, state) => callback(state)
    ipcRenderer.on('aero:state', handler)
    return () => ipcRenderer.removeListener('aero:state', handler)
  },
})
