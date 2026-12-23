// KineCaps launcher for DaVinci Resolve (Workspace > Workflow Integrations).
// Starts the KineCaps Python app, or brings it forward if it is already running.
const { app, BrowserWindow, ipcMain } = require('electron');
const { spawn, execFile } = require('child_process');
const path = require('path');
const os = require('os');
const fs = require('fs');

const HOME = path.join(os.homedir(), 'Movies', 'KineCaps');
const PY = path.join(HOME, '.venv', 'bin', 'python');
const LOG = path.join(HOME, 'app.log');

let pending = null; // launch in progress, so a double click never starts two copies

function run(cmd, args) {
  return new Promise((resolve) => {
    execFile(cmd, args, { timeout: 5000 }, (err, out) => resolve(err ? '' : String(out).trim()));
  });
}

async function findPid() {
  const out = await run('/usr/bin/pgrep', ['-u', String(process.getuid()), '-f', '--', '-m kinecaps\\.app( |$)']);
  return out ? Number(out.split('\n')[0]) : 0;
}

// AppKit activation: unlike System Events it needs no Automation/Accessibility permission.
async function bringForward(pid) {
  const js = `ObjC.import('AppKit');
    const a = $.NSRunningApplication.runningApplicationWithProcessIdentifier(${pid});
    a.isNil() ? false : a.activateWithOptions(3)`;
  return (await run('/usr/bin/osascript', ['-l', 'JavaScript', '-e', js])) === 'true';
}

function logTail() {
  try { return fs.readFileSync(LOG, 'utf8').trim().split('\n').slice(-3).join('\n'); } catch (e) { return ''; }
}

async function launch() {
  const running = await findPid();
  if (running) {
    const ok = await bringForward(running);
    return { ok: true, text: ok ? 'KineCaps is already running, window brought to front.' : 'KineCaps is already running.' };
  }
  if (!fs.existsSync(PY)) {
    return { ok: false, text: `${PY} not found\nRun install.command in Movies/KineCaps.` };
  }
  // Do not leak Resolve's or Electron's own settings into Python.
  const env = { ...process.env };
  for (const k of Object.keys(env)) {
    if (/^(ELECTRON_|DYLD_|PYTHON|QT_)/.test(k)) delete env[k];
  }
  const log = fs.openSync(LOG, 'w');
  let failure = null;
  const p = spawn(PY, ['-m', 'kinecaps.app'], { cwd: HOME, env, detached: true, stdio: ['ignore', log, log] });
  fs.closeSync(log);
  p.on('error', (e) => { failure = e.message; });
  p.on('exit', (code, sig) => { failure = failure || `exit code ${code === null ? sig : code}\n${logTail()}`; });
  p.unref();
  // A broken install exits within a few seconds; watch for that before reporting success.
  for (let i = 0; i < 16 && !failure; i++) await new Promise((r) => setTimeout(r, 250));
  return failure ? { ok: false, text: `KineCaps failed to start: ${failure}` } : { ok: true, text: 'KineCaps started.' };
}

ipcMain.handle('launch', () => {
  if (!pending) {
    pending = launch()
      .catch((e) => ({ ok: false, text: `Error: ${e.message}` }))
      .finally(() => { pending = null; });
  }
  return pending;
});

// One window only: launch KineCaps straight away and close this launcher on success.
// The small panel is shown only if something went wrong, to display the reason.
app.whenReady().then(async () => {
  const r = await launch().catch((e) => ({ ok: false, text: `Error: ${e.message}` }));
  if (r.ok) { app.quit(); return; }
  const win = new BrowserWindow({
    width: 380, height: 270, title: 'KineCaps', backgroundColor: '#1b1b1e',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), nodeIntegration: false, contextIsolation: true },
  });
  win.loadFile(path.join(__dirname, 'index.html'), { query: { msg: r.text } });
});
app.on('window-all-closed', () => app.quit());
