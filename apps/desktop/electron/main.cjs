const { app, BrowserWindow, ipcMain, globalShortcut, screen, session } = require('electron')
const { randomBytes } = require('node:crypto')
const { spawn } = require('node:child_process')
const path = require('node:path')
const net = require('node:net')

let panel, overlay, overlayTimer, backend, token, port
let quitting = false, eventStream, reconnectTimer
let backendReady = false
let backendFailure = ''
let backendShutdownRequested = false
let expanded = false
const lock = app.requestSingleInstanceLock()
if (!lock) app.quit()
app.on('second-instance', () => panel?.showInactive())

function getPort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer()
    server.once('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const p = server.address().port
      server.close(() => resolve(p))
    })
  })
}
async function call(method, endpoint, body, raw = false) {
  if (!backendReady || !backend || backend.exitCode !== null) throw new Error(backendFailure || 'Local backend is starting. Please wait.')
  const headers = { 'X-AeroDesk-Token': token }
  if (body !== undefined) headers['Content-Type'] = raw ? 'application/octet-stream' : 'application/json'
  const response = await fetch('http://127.0.0.1:' + port + endpoint, {
    method, headers, body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
    signal: AbortSignal.timeout(raw ? 180000 : 45000), redirect: 'error'
  })
  const result = await response.json()
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Local request rejected.')
  return result
}
async function launchBackend() {
  token = randomBytes(32).toString('hex')
  port = await getPort()
  const root = path.resolve(__dirname, '..', '..', '..')
  const exe = app.isPackaged ? path.join(process.resourcesPath, 'backend', 'aerodesk-backend.exe') :
    process.env.AERODESK_PYTHON || path.join(root, 'backend', '.venv', 'Scripts', 'python.exe')
  const args = app.isPackaged ? [] : ['-m', 'aerodesk.server']
  backend = spawn(exe, args, {
    cwd: app.isPackaged ? process.resourcesPath : path.join(root, 'backend'),
    env: { ...process.env, AERODESK_SERVER_TOKEN: token, AERODESK_PORT: String(port) },
    windowsHide: true, stdio: 'ignore', shell: false
  })
  backend.on('error', () => { backendReady=false;backendFailure='Unable to start the Python backend. Run local setup and restart.';backend = null })
  backend.on('exit', code => { backendReady=false;backendFailure='The Python backend exited (code '+code+'). Restart AeroDesk.' })
  // Uvicorn imports may take several seconds; wait before exposing the IPC API.
  for (let i=0;i<80;i++) {
    if (!backend || backend.exitCode !== null) break
    try {
      const response = await fetch('http://127.0.0.1:'+port+'/health',{
        headers:{'X-AeroDesk-Token':token},signal:AbortSignal.timeout(500),redirect:'error'
      })
      if (response.ok) { backendReady=true;backendFailure='';return }
    } catch {}
    await new Promise(resolve=>setTimeout(resolve,500))
  }
  if (!backendFailure) backendFailure='The local backend did not become ready. Restart AeroDesk or rerun local setup.'
  console.error(backendFailure)
}
function connectEvents() {
  if (quitting || !backendReady || !backend) return
  try {
    eventStream = new WebSocket('ws://127.0.0.1:' + port + '/events')
    eventStream.addEventListener('open', () => eventStream.send(token))
    eventStream.addEventListener('message', event => {
      try {
        const state = JSON.parse(event.data)
        allowedMarker = state?.marker || null
        if (panel && !panel.isDestroyed()) panel.webContents.send('aero:state', state)
      } catch {}
    })
    eventStream.addEventListener('error', () => {})
    eventStream.addEventListener('close', () => { if (!quitting) reconnectTimer = setTimeout(connectEvents, 1500) })
  } catch { reconnectTimer = setTimeout(connectEvents, 1500) }
}
function dockPanel() {
  if (!panel || panel.isDestroyed()) return
  const area = screen.getDisplayMatching(panel.getBounds()).workArea
  const width = Math.min(360,area.width), height = Math.min(expanded ? 264 : 82,area.height)
  panel.setBounds({x:Math.round(area.x+(area.width-width)/2),y:area.y+area.height-height-16,width,height})
}
function createPanel() {
  const area = screen.getPrimaryDisplay().workArea
  panel = new BrowserWindow({
    width: 360, height: 82, x: Math.round(area.x+(area.width-360)/2), y: area.y+area.height-98,
    title: 'AeroDesk', backgroundColor: '#142129', alwaysOnTop: true,
    frame:false, resizable:false, maximizable:false, fullscreenable:false, skipTaskbar:true,
    autoHideMenuBar:true, show:false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true,
      nodeIntegration: false, sandbox: true, webSecurity: true, backgroundThrottling: false
    }
  })
  panel.removeMenu()
  panel.once('ready-to-show',()=>{dockPanel();panel?.showInactive()})
  screen.on('display-metrics-changed',dockPanel)
  panel.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  panel.webContents.on('will-navigate', e => e.preventDefault())
  panel.loadFile(path.join(__dirname, '..', 'dist', 'index.html'))
  panel.on('close', event => { if (!quitting) { event.preventDefault(); void exitApp() } })
  panel.on('closed', () => { panel = null; app.quit() })
}
async function exitApp() {
  if (quitting) return
  quitting=true
  // Ask only our authenticated backend to stop its own tasks and exit. Never
  // terminate other applications or Ollama, which may be shared by other tools.
  try {
    if (backendReady && backend?.exitCode===null) {
      const response=await fetch('http://127.0.0.1:'+port+'/shutdown',{
        method:'POST',headers:{'X-AeroDesk-Token':token},signal:AbortSignal.timeout(1500),redirect:'error'
      })
      backendShutdownRequested=response.ok
    }
  } catch {} finally { app.quit() }
}
function clearMarker() {
  clearTimeout(overlayTimer)
  if (overlay && !overlay.isDestroyed()) overlay.close()
  overlay = undefined
}
let allowedMarker = null
function showMarker(point) {
  if (!point || !Number.isInteger(point.x) || !Number.isInteger(point.y)) throw new Error('Invalid marker.')
  if (!allowedMarker || point.x !== allowedMarker.x || point.y !== allowedMarker.y) throw new Error('Marker not produced by current guide task.')
  clearMarker()
  const p = screen.screenToDipPoint({ x: point.x, y: point.y })
  const window = new BrowserWindow({
    x: Math.round(p.x - 48), y: Math.round(p.y - 48), width: 96, height: 96,
    transparent: true, frame: false, alwaysOnTop: true, focusable: false,
    skipTaskbar: true, hasShadow: false, show: false,
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true }
  })
  overlay = window
  window.setIgnoreMouseEvents(true)
  window.webContents.setWindowOpenHandler(() => ({action:'deny'}))
  window.webContents.on('will-navigate', e => e.preventDefault())
  window.once('ready-to-show', () => { if (!window.isDestroyed()) window.showInactive() })
  window.loadFile(path.join(__dirname, 'overlay.html'))
  overlayTimer = setTimeout(clearMarker, 12000)
}
function registered(name, handler) {
  ipcMain.handle('aero:' + name, async (event, ...args) => {
    if (!panel || event.sender.id !== panel.webContents.id) throw new Error('Invalid sender.')
    return handler(...args)
  })
}
async function desktopCall(method, endpoint, body) {
  allowedMarker = null
  clearMarker()
  const window = panel
  window?.hide()
  try {
    // Let the OS restore the selected app; the native controller still checks focus.
    await new Promise(resolve => setTimeout(resolve, 200))
    const result = await call(method, endpoint, body)
    allowedMarker = result?.marker || null
    return result
  } finally {
    if (window && !window.isDestroyed() && !quitting) window.showInactive()
  }
}
function pathFor(id, operation) {
  if (typeof id !== 'string' || !/^[0-9a-f-]{36}$/i.test(id)) throw new Error('Invalid task ID.')
  return '/tasks/' + id + '/' + operation
}
function revision(value) {
  if (!Number.isInteger(value) || value < 0) throw new Error('Invalid revision.')
  return { revision: value }
}
function ownHandle() {
  if (!panel) return null
  const buffer = panel.getNativeWindowHandle()
  return buffer.length >= 8 ? Number(buffer.readBigUInt64LE()) : buffer.readUInt32LE()
}
if (lock) app.whenReady().then(async () => {
  await launchBackend()
  createPanel()
  connectEvents()
  // Microphone only, only from our own renderer. The renderer requests it on user click.
  const permission = (contents, name, details) => Boolean(panel && contents?.id === panel.webContents.id &&
    name === 'media' && (details?.mediaType === 'audio' || details?.mediaTypes?.every(t => t === 'audio')))
  session.defaultSession.setPermissionCheckHandler((contents, name, _origin, details) => permission(contents, name, details))
  session.defaultSession.setPermissionRequestHandler((contents, name, callback, details) => callback(permission(contents, name, details)))

  registered('health', () => call('GET', '/health'))
  registered('windows', async () => (await call('GET', '/windows')).filter(w => w.ref.hwnd !== ownHandle()))
  registered('current', async () => {
    const state = await call('GET', '/tasks/current')
    allowedMarker = state?.marker || null
    return state
  })
  registered('start', body => {
    if (body?.target && body.target.hwnd === ownHandle()) throw new Error('AeroDesk cannot control itself.')
    return desktopCall('POST', '/tasks', body)
  })
  registered('approve', (id, rev) => desktopCall('POST', pathFor(id, 'approve'), revision(rev)))
  registered('next', (id, rev) => desktopCall('POST', pathFor(id, 'next'), revision(rev)))
  registered('stop', () => { allowedMarker = null; clearMarker(); return call('POST', '/stop') })
  registered('marker', point => showMarker(point))
  registered('clear', () => clearMarker())
  registered('hide', () => panel?.hide())
  registered('close', () => { void exitApp() })
  registered('expand', value => { expanded = value===true; dockPanel() })
  registered('voice', bytes => {
    if (!(bytes instanceof Uint8Array) || bytes.byteLength > 8 * 1024 * 1024) throw new Error('Invalid recording.')
    return call('POST', '/voice', bytes, true)
  })
  registered('assistant-start', async prompt => {
    if (typeof prompt !== 'string' || !prompt.trim() || prompt.length > 2000) throw new Error('Invalid instruction.')
    clearMarker()
    panel?.blur()
    return call('POST','/assistant',{ prompt, consent:true, excluded_hwnd:ownHandle() || 0 })
  })
  registered('assistant-current', async () => {
    const state = await call('GET','/assistant/current')
    return state
  })
  registered('assistant-approve', async (id, rev) => {
    if (typeof id !== 'string' || !/^[0-9a-f-]{36}$/i.test(id)) throw new Error('Invalid task ID.')
    panel?.blur()
    return call('POST','/assistant/'+id+'/approve',revision(rev))
  })
  registered('assistant-stop', async () => {
    const state=await call('POST','/assistant/stop')
    panel?.showInactive()
    return state
  })
  globalShortcut.register('CommandOrControl+Alt+Space', () => {
    if (panel?.isVisible()) panel.hide(); else panel?.showInactive()
  })
  globalShortcut.register('CommandOrControl+Alt+Escape', async () => {
    clearMarker()
    allowedMarker = null
    try { await call('POST', '/stop') } catch {}
    panel?.showInactive()
  })
})
app.on('before-quit', () => {
  quitting = true
  globalShortcut.unregisterAll()
  clearTimeout(reconnectTimer)
  try { eventStream?.close() } catch {}
  clearMarker()
  if (!backendShutdownRequested && backend && backend.exitCode === null) backend.kill()
})
app.on('window-all-closed', () => app.quit())
