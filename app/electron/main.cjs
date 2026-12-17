const { app, BrowserWindow, ipcMain, dialog, globalShortcut, Menu, shell, screen } = require('electron');
const { spawn, spawnSync } = require('child_process');
const crypto = require('crypto');
const net = require('net');
const path = require('path');

const token = crypto.randomBytes(24).toString('hex');
let win, overlay, backend, port, backendLog = '';

if (!app.requestSingleInstanceLock()) app.quit();
app.on('second-instance', () => { if (win) { win.restore(); win.focus(); } });

const freePort = () => new Promise((res) => {
  const s = net.createServer().listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => res(p)); });
});

function startBackend() {
  const env = { ...process.env, AGENT_TOKEN: token, AGENT_PORT: String(port), PYTHONUTF8: '1', AGENT_WATCH_PARENT: '1' };
  if (app.isPackaged) {
    const dir = path.join(process.resourcesPath, 'backend');
    backend = spawn(path.join(dir, process.platform === 'win32' ? 'agent-backend.exe' : 'agent-backend'), [], { env, windowsHide: true });
  } else {
    backend = spawn(process.env.AGENT_PYTHON || (process.platform === 'win32' ? 'python' : 'python3'),
      [path.join(__dirname, '..', '..', 'backend', 'run_backend.py')], { env, windowsHide: true });
  }
  const log = (d) => { backendLog = (backendLog + d).slice(-4000); };
  backend.stdout.on('data', log);
  backend.stderr.on('data', log);
  backend.on('error', (e) => log(String(e)));
}

async function waitForBackend() {
  for (let i = 0; i < 150; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/api/state`, { headers: { 'x-agent-token': token } });
      if (r.ok) return true;
    } catch { /* not up yet */ }
    if (backend.exitCode !== null) return false;
    await new Promise((r) => setTimeout(r, 200));
  }
  return false;
}

const webPreferences = { preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true };

function showOverlay(text) {
  if (!overlay) {
    const { workArea } = screen.getPrimaryDisplay();
    overlay = new BrowserWindow({ width: 460, height: 84, x: workArea.x + workArea.width - 476, y: workArea.y + workArea.height - 100,
      frame: false, alwaysOnTop: true, resizable: false, skipTaskbar: true, focusable: false, webPreferences });
    overlay.setContentProtection(true); // keeps this bar out of the agent's screenshots
    overlay.loadFile(path.join(__dirname, 'overlay.html'));
    overlay.on('closed', () => { overlay = null; });
  }
  const send = () => overlay && overlay.webContents.send('overlay-text', text);
  overlay.webContents.isLoading() ? overlay.webContents.once('did-finish-load', send) : send();
  overlay.showInactive();
}

function bringBack() {
  if (overlay) overlay.hide();
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
  win.flashFrame(true);
}

ipcMain.handle('config', () => ({ base: `http://127.0.0.1:${port}`, token }));
ipcMain.handle('pick-folder', async () => {
  const r = await dialog.showOpenDialog(win, { properties: ['openDirectory', 'createDirectory'] });
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.on('computer-action', (_e, text) => { showOverlay(text); win.minimize(); });
ipcMain.on('attention', bringBack);
ipcMain.on('overlay-control', (_e, action) => { bringBack(); win.webContents.send('control', action); });

app.whenReady().then(async () => {
  port = await freePort();
  startBackend();
  Menu.setApplicationMenu(null);
  win = new BrowserWindow({ width: 1440, height: 900, minWidth: 980, minHeight: 620, title: 'Agent Studio', backgroundColor: '#1b1d23', webPreferences });
  win.webContents.setWindowOpenHandler(({ url }) => { if (/^https?:/.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  win.webContents.on('will-navigate', (e) => e.preventDefault());
  if (!(await waitForBackend())) {
    dialog.showErrorBox('Agent Studio could not start its engine', backendLog || 'No output from the engine.');
    return app.quit();
  }
  await win.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  globalShortcut.register('CommandOrControl+Alt+S', () => { bringBack(); win.webContents.send('control', 'stop'); });
});

app.on('window-all-closed', () => app.quit());
app.on('will-quit', () => {
  globalShortcut.unregisterAll();
  if (backend && backend.exitCode === null) {
    if (process.platform === 'win32') spawnSync('taskkill', ['/F', '/T', '/PID', String(backend.pid)], { windowsHide: true });
    else backend.kill();
  }
});
