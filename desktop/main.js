/* 安妮 ANNIE 桌面端主进程：启动本地后端、健康检查、双主题窗口、配置 IPC、退出清理。
 * API Key 只进入后端子进程环境与 .env，绝不传给渲染进程明文、绝不写日志。 */
'use strict';

const { app, BrowserWindow, Menu, dialog, ipcMain, shell, nativeTheme } = require('electron');
const path = require('path');
const fs = require('fs');
const http = require('http');
const { spawn, spawnSync } = require('child_process');

const APP_ROOT = path.resolve(__dirname, '..'); // G:\Continuum
const WINDOW_TITLE = '安妮 ANNIE';
const ENV_KEYS = ['PERSONAL_AGENT_BASE_URL', 'PERSONAL_AGENT_API_KEY', 'PERSONAL_AGENT_MODEL'];
const THEME_REG_KEY = 'HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize';

let mainWindow = null;
let splashWindow = null;
let backendChild = null;
let backendUrl = '';
let quitting = false;
let backendExited = false;
let restarting = false;
const backendOutput = []; // 仅内存缓冲，用于启动失败诊断；不落盘

// ---------- 主题（跟随系统） ----------

nativeTheme.themeSource = 'system';

function themeColors() {
  const dark = nativeTheme.shouldUseDarkColors;
  return {
    dark,
    canvas: dark ? '#15111F' : '#FAF8FE',
    menu: dark ? '#191426' : '#F2ECFA',
    symbol: dark ? '#F4F0FB' : '#251A35',
    text: dark ? '#F4F0FB' : '#251A35',
    muted: dark ? '#BAAFCC' : '#665879',
  };
}

function syncNativeTheme() {
  const t = themeColors();
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.setBackgroundColor(t.canvas);
    mainWindow.setTitleBarOverlay({ color: t.menu, symbolColor: t.symbol, height: 40 });
  }
  if (splashWindow && !splashWindow.isDestroyed()) {
    splashWindow.setBackgroundColor(t.canvas);
    splashWindow.webContents.executeJavaScript(
      `document.body.style.background=${JSON.stringify(t.canvas)};` +
      `document.body.style.color=${JSON.stringify(t.text)};` +
      `var m=document.getElementById('splash-sub');if(m)m.style.color=${JSON.stringify(t.muted)};`,
      true
    ).catch(() => {});
  }
}

nativeTheme.on('updated', syncNativeTheme);

// ---------- 外观与聊天操作偏好（userData/preferences.json） ----------

function preferencesFile() {
  return path.join(app.getPath('userData'), 'preferences.json');
}

function readPreferences() {
  try { return JSON.parse(fs.readFileSync(preferencesFile(), 'utf8')) || {}; }
  catch (_) { return {}; }
}

function writePreferences(patch) {
  const next = { ...readPreferences(), ...(patch || {}) };
  try {
    fs.mkdirSync(path.dirname(preferencesFile()), { recursive: true });
    fs.writeFileSync(preferencesFile(), JSON.stringify(next, null, 2), 'utf8');
  } catch (_) { /* 偏好写失败不影响主流程 */ }
  return next;
}

function applyPreferences(prefs) {
  const theme = ['light', 'dark', 'system'].includes(prefs && prefs.theme)
    ? prefs.theme : 'system';
  nativeTheme.themeSource = theme;
}

applyPreferences(readPreferences());

// ---------- 配置与 .env ----------

function loadConfig() {
  const file = path.join(__dirname, 'config.json');
  try {
    if (fs.existsSync(file)) return JSON.parse(fs.readFileSync(file, 'utf8'));
  } catch (err) {
    dialog.showErrorBox('配置文件错误', `desktop/config.json 解析失败，将使用默认配置。\n${err.message}`);
  }
  return {};
}

function resolvePython(config) {
  return process.env.PERSONAL_AGENT_PYTHON || config.pythonPath || 'python';
}

function resolvePort(config) {
  const fromConfig = Number(config.backendPort);
  if (Number.isInteger(fromConfig) && fromConfig > 0) return fromConfig;
  const fromEnv = Number(process.env.PERSONAL_AGENT_PORT);
  if (Number.isInteger(fromEnv) && fromEnv > 0) return fromEnv;
  return 8765;
}

/** 读取 .env 原始行与键值（保留注释与无关行，供合并写回）。 */
function envFilePath() {
  return app.isPackaged
    ? path.join(app.getPath('userData'), '.env')
    : path.join(APP_ROOT, '.env');
}

function readEnvFile() {
  const file = envFilePath();
  const lines = [];
  const map = {};
  try {
    if (fs.existsSync(file)) {
      const text = fs.readFileSync(file, 'utf8');
      for (const rawLine of text.split(/\r?\n/)) {
        lines.push(rawLine);
        const line = rawLine.trim();
        if (!line || line.startsWith('#')) continue;
        const eq = line.indexOf('=');
        if (eq <= 0) continue;
        const key = line.slice(0, eq).trim();
        let value = line.slice(eq + 1).trim();
        if ((value.startsWith('"') && value.endsWith('"')) ||
            (value.startsWith("'") && value.endsWith("'"))) {
          value = value.slice(1, -1);
        }
        map[key] = value;
      }
    }
  } catch (err) {
    console.error('读取 .env 失败：', err.message); // 不打印内容，避免泄露凭据
  }
  return { lines, map };
}

function loadDotEnv() {
  // dev-only：回归测试隔离，避免消耗真实 .env 凭据
  if (process.env.CONTINUUM_IGNORE_DOTENV) return {};
  const { map } = readEnvFile();
  const out = {};
  for (const key of ENV_KEYS) if (map[key]) out[key] = map[key];
  return out;
}

function currentModelEnv() {
  const { map } = readEnvFile();
  const get = (k) => map[k] || process.env[k] || '';
  return {
    base_url: get('PERSONAL_AGENT_BASE_URL'),
    api_key: get('PERSONAL_AGENT_API_KEY'),
    model: get('PERSONAL_AGENT_MODEL'),
  };
}

function maskKey(key) {
  if (!key) return '';
  if (key.length <= 7) return '****';
  return `${key.slice(0, 3)}****${key.slice(-4)}`;
}

// ---------- 后端启动 ----------

function pushOutput(chunk) {
  backendOutput.push(String(chunk));
  if (backendOutput.length > 200) backendOutput.splice(0, backendOutput.length - 200);
}

function redactSecrets(text) {
  // 诊断输出展示前兜底脱敏（正常情况下后端日志不含凭据）。
  const key = process.env.__CONTINUUM_KEY_FOR_REDACT;
  if (key && key.length > 4) return text.split(key).join('***');
  return text;
}

function checkDependencies(python) {
  const probe = spawnSync(python, ['-c', 'import fastapi, uvicorn, openai, langgraph'], {
    cwd: APP_ROOT,
    windowsHide: true,
    timeout: 60000,
    encoding: 'utf8',
  });
  if (probe.error || probe.status !== 0) {
    const detail = probe.error
      ? `无法启动 Python：${probe.error.message}`
      : (probe.stderr || probe.stdout || `退出码 ${probe.status}`).trim();
    dialog.showErrorBox(
      '后端依赖缺失',
      '启动本地后端前需要安装 Python 依赖（fastapi、uvicorn、openai、langgraph 等）。\n\n' +
      `使用的解释器：${python}\n` +
      '请先安装依赖，例如：\n' +
      `  "${python}" -m pip install fastapi uvicorn openai langgraph sse-starlette pydantic\n\n` +
      '也可以在 desktop/config.json 的 pythonPath 指定已装好依赖的解释器' +
      '（示例：G:\\\\anaconda3\\\\python.exe）。\n\n' +
      `诊断信息：\n${String(detail).slice(0, 1500)}`
    );
    return false;
  }
  return true;
}

function startBackend(launcher, port, envFromFile) {
  const childEnv = Object.assign({}, process.env, envFromFile, {
    PERSONAL_AGENT_PORT: String(port),
  });
  delete childEnv.__CONTINUUM_KEY_FOR_REDACT;
  const child = spawn(launcher.cmd, launcher.args, {
    cwd: launcher.cwd,
    env: childEnv,
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  child.stdout.on('data', pushOutput);
  child.stderr.on('data', pushOutput);
  child.on('error', (err) => {
    if (quitting || restarting) return;
    backendExited = true;
    dialog.showErrorBox('后端启动失败', `无法启动后端进程：${err.message}\n启动器：${launcher.cmd}`);
    app.quit();
  });
  child.on('exit', (code, signal) => {
    backendChild = null;
    if (quitting || restarting) return;
    backendExited = true;
    sendBackendEvent({ type: 'exit', code, signal });
  });
  return child;
}

function pollHealth(port, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    const tryOnce = () => {
      if (backendExited) {
        reject(new Error('后端进程已退出。\n' + redactSecrets(backendOutput.join('').slice(-1500))));
        return;
      }
      const req = http.get(
        { host: '127.0.0.1', port, path: '/api/health', timeout: 2000 },
        (res) => {
          let body = '';
          res.on('data', (c) => { body += c; });
          res.on('end', () => {
            let ok = false;
            try { ok = res.statusCode === 200 && JSON.parse(body).ok === true; } catch (_) { /* ignore */ }
            if (ok) { resolve(); return; }
            schedule();
          });
        }
      );
      req.on('timeout', () => { req.destroy(); schedule(); });
      req.on('error', () => schedule());
    };
    const schedule = () => {
      if (Date.now() >= deadline) {
        reject(new Error('等待后端就绪超时（30 秒）。\n' + redactSecrets(backendOutput.join('').slice(-1500))));
        return;
      }
      setTimeout(tryOnce, 400);
    };
    tryOnce();
  });
}

function killBackendTree() {
  if (!backendChild || backendChild.pid == null) return;
  const pid = backendChild.pid;
  try {
    if (process.platform === 'win32') {
      spawnSync('taskkill', ['/pid', String(pid), '/T', '/F'], { windowsHide: true, timeout: 10000 });
    } else {
      backendChild.kill('SIGTERM');
    }
  } catch (_) { /* 退出阶段尽力而为 */ }
  backendChild = null;
}

/** 配置保存后重启后端：杀进程树 → 以新 env 重生 → 轮询健康（30s）。 */
async function restartBackend() {
  restarting = true;
  sendBackendEvent({ type: 'restarting' });
  killBackendTree();
  backendExited = false;
  const config = loadConfig();
  const python = resolvePython(config);
  const port = resolvePort(config);
  const envFromFile = loadDotEnv();
  process.env.__CONTINUUM_KEY_FOR_REDACT = envFromFile.PERSONAL_AGENT_API_KEY || '';
  backendChild = startBackend(python, port, envFromFile);
  backendUrl = `http://127.0.0.1:${port}`;
  try {
    await pollHealth(port, 30000);
    restarting = false;
    sendBackendEvent({ type: 'restarted' });
    return { ok: true };
  } catch (err) {
    restarting = false;
    const message = String(err.message || err);
    sendBackendEvent({ type: 'restart-failed', error: message });
    return { ok: false, error: message };
  }
}

// ---------- 窗口与 IPC ----------

function sendBackendEvent(payload) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('continuum:backend-event', payload);
  }
}

function createSplash() {
  const t = themeColors();
  splashWindow = new BrowserWindow({
    width: 380,
    height: 150,
    frame: false,
    resizable: false,
    alwaysOnTop: true,
    title: WINDOW_TITLE,
    backgroundColor: t.canvas,
    icon: path.join(__dirname, 'assets', 'annie-shortcut.ico'),
    webPreferences: { contextIsolation: true, nodeIntegration: false },
  });
  const html = '<!doctype html><meta charset="utf-8">' +
    `<body style="margin:0;font-family:'Microsoft YaHei UI','Microsoft YaHei','Segoe UI',sans-serif;` +
    `background:${t.canvas};color:${t.text};display:flex;align-items:center;justify-content:center;height:100vh">` +
    '<div style="text-align:center"><div style="font-size:18px;font-weight:700">安妮 ANNIE</div>' +
    `<div id="splash-sub" style="margin-top:10px;font-size:13px;color:${t.muted}">正在启动本地后端，请稍候…</div></div></body>`;
  splashWindow.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(html));
}

function closeSplash() {
  if (splashWindow && !splashWindow.isDestroyed()) splashWindow.close();
  splashWindow = null;
}

function initialWindowSize() {
  // dev-only：CONTINUUM_WINDOW_SIZE="宽x高" 覆盖初始尺寸，便于固定画布验收。
  const m = /^(\d{3,5})x(\d{3,5})$/.exec(process.env.CONTINUUM_WINDOW_SIZE || '');
  if (m) return { width: Number(m[1]), height: Number(m[2]) };
  return { width: 1280, height: 860 };
}

function createMainWindow() {
  const size = initialWindowSize();
  const t = themeColors();
  mainWindow = new BrowserWindow({
    width: size.width,
    height: size.height,
    title: WINDOW_TITLE,
    backgroundColor: t.canvas,
    titleBarStyle: 'hidden',
    titleBarOverlay: { color: t.menu, symbolColor: t.symbol, height: 40 },
    icon: path.join(__dirname, 'assets', 'annie-shortcut.ico'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  mainWindow.loadFile(path.join(__dirname, 'renderer', 'index.html'),
    process.env.CONTINUUM_INITIAL_VIEW
      ? { query: { continuumView: process.env.CONTINUUM_INITIAL_VIEW } }
      : undefined);
  mainWindow.on('closed', () => { mainWindow = null; });
  // 渲染进程只允许访问本地后端，禁止打开新窗口或跳转外部页面。
  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.webContents.on('will-navigate', (event) => event.preventDefault());
  setupScreenshotHook(mainWindow);
}

// ---------- dev-only 验收钩子 ----------

function readAppsUseLightTheme() {
  const r = spawnSync('reg', ['query', THEME_REG_KEY, '/v', 'AppsUseLightTheme'], {
    windowsHide: true, encoding: 'utf8', timeout: 10000,
  });
  const m = /AppsUseLightTheme\s+REG_DWORD\s+0x([0-9a-fA-F]+)/.exec(r.stdout || '');
  return m ? parseInt(m[1], 16) : 1;
}

function writeAppsUseLightTheme(value) {
  spawnSync('reg', ['add', THEME_REG_KEY, '/v', 'AppsUseLightTheme', '/t', 'REG_DWORD',
    '/d', String(value), '/f'], { windowsHide: true, encoding: 'utf8', timeout: 10000 });
}

function broadcastThemeChange() {
  const cmd = 'Add-Type -Namespace W -Name N -MemberDefinition ' +
    '\'[DllImport("user32.dll")] public static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint Msg, UIntPtr wParam, string lParam, uint f, uint t, out UIntPtr r);\'; ' +
    '$r=[UIntPtr]::Zero; [W.N]::SendMessageTimeout([IntPtr]0xFFFF,0x1A,[UIntPtr]::Zero,\'ImmersiveColorSet\',2,5000,[ref]$r) | Out-Null';
  spawnSync('powershell', ['-NoProfile', '-Command', cmd], {
    windowsHide: true, encoding: 'utf8', timeout: 20000,
  });
}

function writeJsonFile(filePath, value) {
  try {
    fs.writeFileSync(filePath, JSON.stringify(value === undefined ? null : value), 'utf8');
    console.log('eval result saved:', filePath);
  } catch (err) {
    console.error('eval result write failed:', err.message);
  }
}

/* CONTINUUM_SCREENSHOT=<png路径>：加载完成（后端已就绪）后延迟 CONTINUUM_SCREENSHOT_DELAY
 * 毫秒截图并退出；截图模式给 body 加 continuum-capture（禁指针、抑制 hover）。
 * CONTINUUM_EVAL_JS 在延迟结束后执行，返回值 JSON 写 CONTINUUM_EVAL_RESULT；再等
 * CONTINUUM_EVAL_DELAY（默认 1200）毫秒截图。
 * CONTINUUM_THEME_SWITCH=1：第一轮截图后用 reg.exe 反转 AppsUseLightTheme 并广播
 * WM_SETTINGCHANGE("ImmersiveColorSet")，等 1500ms，执行 CONTINUUM_EVAL_JS2（返回值写
 * CONTINUUM_EVAL_RESULT2），截第二张图 CONTINUUM_SCREENSHOT2，恢复原注册表值后退出。
 * 不设置这些变量时行为完全不变。 */
function setupScreenshotHook(win) {
  const shotPath = process.env.CONTINUUM_SCREENSHOT;
  if (!shotPath) return;
  const rawDelay = Number(process.env.CONTINUUM_SCREENSHOT_DELAY);
  const delay = Number.isFinite(rawDelay) && rawDelay >= 0 ? rawDelay : 3000;
  const evalJs = process.env.CONTINUUM_EVAL_JS || '';
  const evalResultPath = process.env.CONTINUUM_EVAL_RESULT || '';
  const rawEvalDelay = Number(process.env.CONTINUUM_EVAL_DELAY);
  const evalDelay = Number.isFinite(rawEvalDelay) && rawEvalDelay >= 0 ? rawEvalDelay : 1200;
  const themeSwitch = process.env.CONTINUUM_THEME_SWITCH === '1';
  const evalJs2 = process.env.CONTINUUM_EVAL_JS2 || '';
  const evalResult2Path = process.env.CONTINUUM_EVAL_RESULT2 || '';
  const shot2Path = process.env.CONTINUUM_SCREENSHOT2 || '';
  const capture = async (target) => {
    for (let attempt = 0; attempt < 6; attempt++) {
      try {
        if (!win.isDestroyed() && !win.isVisible()) win.show();
        await win.webContents.executeJavaScript(
          "new Promise(r=>{setTimeout(r,250);requestAnimationFrame(()=>requestAnimationFrame(r))})", true)
          .catch(() => {});
        let deadline;
        const image = await Promise.race([
          win.webContents.capturePage(),
          new Promise(resolve => { deadline = setTimeout(() => resolve(null), 1000); }),
        ]).finally(() => clearTimeout(deadline));
        if (!image) continue;
        const png = image.toPNG();
        if (png && png.length > 1000) {
          fs.writeFileSync(target, png);
          console.log('screenshot saved:', target);
          return;
        }
      } catch (err) {
        console.error('screenshot failed:', err.message);
      }
      await new Promise((resolve) => setTimeout(resolve, 400));
    }
    console.error('screenshot empty after retries:', target);
  };
  win.webContents.once('did-finish-load', () => {
    win.webContents.executeJavaScript("document.body.classList.add('continuum-capture')", true)
      .catch(() => {});
    setTimeout(async () => {
      const recordDir = process.env.CONTINUUM_RECORD_DIR;
      let recording = false;
      let frameIndex = 0;
      const recordLoop = async () => {
        if (recordDir) {
          fs.mkdirSync(recordDir, { recursive: true });
        }
        while (recording) {
          try {
            const image = await win.webContents.capturePage();
            const png = image.toPNG();
            if (png && png.length > 1000) {
              fs.writeFileSync(
                path.join(recordDir, `f-${String(frameIndex).padStart(5, '0')}.png`), png);
              frameIndex += 1;
            }
          } catch (err) {
            console.error('record frame failed:', err.message);
          }
          await new Promise((resolve) => setTimeout(resolve, 180));
        }
      };
      if (evalJs) {
        if (recordDir) {
          recording = true;
          recordLoop();
        }
        try {
          const value = await win.webContents.executeJavaScript(evalJs, true);
          if (evalResultPath) writeJsonFile(evalResultPath, value);
        } catch (err) {
          console.error('CONTINUUM_EVAL_JS failed:', err.message);
        }
        await new Promise((resolve) => setTimeout(resolve, evalDelay));
        if (recordDir) {
          recording = false;
          await new Promise((resolve) => setTimeout(resolve, 500));
        }
      }
      await capture(shotPath);
      if (themeSwitch && shot2Path) {
        const original = readAppsUseLightTheme();
        writeAppsUseLightTheme(original === 1 ? 0 : 1);
        broadcastThemeChange();
        await new Promise((resolve) => setTimeout(resolve, 1500));
        if (evalJs2) {
          try {
            const value2 = await win.webContents.executeJavaScript(evalJs2, true);
            if (evalResult2Path) writeJsonFile(evalResult2Path, value2);
          } catch (err) {
            console.error('CONTINUUM_EVAL_JS2 failed:', err.message);
          }
          await new Promise((resolve) => setTimeout(resolve, evalDelay));
        }
        await capture(shot2Path);
        // 恢复原系统主题设置，避免验收改变用户环境
        writeAppsUseLightTheme(original);
        broadcastThemeChange();
        await new Promise((resolve) => setTimeout(resolve, 300));
      }
      app.quit();
    }, delay);
  });
}

function registerIpc() {
  ipcMain.on('continuum:backend-url', (event) => { event.returnValue = backendUrl; });
  ipcMain.handle('continuum:choose-directory', async () => {
    const parent = mainWindow || undefined;
    const result = await dialog.showOpenDialog(parent, {
      title: '选择项目目录',
      properties: ['openDirectory'],
    });
    if (result.canceled || !result.filePaths.length) return null;
    return result.filePaths[0];
  });
  ipcMain.handle('continuum:open-path', async (_event, targetPath) => {
    if (typeof targetPath !== 'string' || !targetPath) return '路径无效';
    return shell.openPath(targetPath);
  });
  ipcMain.handle('continuum:show-item-in-folder', (_event, targetPath) => {
    if (typeof targetPath !== 'string' || !targetPath) return;
    shell.showItemInFolder(targetPath);
  });
  ipcMain.handle('continuum:popup-menu', (_event, name) => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const template = name === 'edit' ? EDIT_SUBMENU : APP_SUBMENU;
    Menu.buildFromTemplate(template).popup({ window: mainWindow });
  });
  // 配置页：只回脱敏值，绝不回明文密钥
  ipcMain.handle('continuum:get-preferences', () => readPreferences());

ipcMain.handle('continuum:capture', async (_event, name) => {
  const dir = process.env.CONTINUUM_SNAPSHOT_DIR;
  if (!dir || !mainWindow || mainWindow.isDestroyed()) return false;
  try {
    fs.mkdirSync(dir, { recursive: true });
    try {
      mainWindow.show();
      mainWindow.focus();
      mainWindow.setAlwaysOnTop(true, 'screen-saver');
    } catch (_) { /* ignore */ }
    for (let attempt = 0; attempt < 4; attempt += 1) {
      const image = await mainWindow.webContents.capturePage();
      const png = image.toPNG();
      if (png && png.length > 1000) {
        fs.writeFileSync(path.join(dir, `${String(name || 'shot')}.png`), png);
        try { mainWindow.setAlwaysOnTop(false); } catch (_) { /* ignore */ }
        return true;
      }
      await new Promise((resolve) => setTimeout(resolve, 300));
    }
    try { mainWindow.setAlwaysOnTop(false); } catch (_) { /* ignore */ }
    fs.writeFileSync(path.join(dir, `capture-error-${Date.now()}.txt`),
      'empty png after retries');
    return false;
  } catch (err) {
    try {
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(path.join(dir, `capture-error-${Date.now()}.txt`), String(err.message));
    } catch (_) { /* ignore */ }
    console.error('snapshot failed:', err.message);
    return false;
  }
});

ipcMain.handle('continuum:set-preferences', (_event, patch) => {
  const prefs = writePreferences(patch);
  applyPreferences(prefs);
  return prefs;
});

ipcMain.handle('continuum:get-model-config', () => {
    const env = currentModelEnv();
    return {
      base_url: env.base_url,
      model: env.model,
      keyMasked: maskKey(env.api_key),
      configured: Boolean(env.base_url && env.api_key && env.model),
    };
  });
  // 配置页：合并写 .env（保留无关行与注释）→ 重启后端 → 轮询健康
  ipcMain.handle('continuum:save-model-config', async (_event, cfg) => {
    try {
      const base = String((cfg && cfg.base_url) || '').trim();
      const model = String((cfg && cfg.model) || '').trim();
      const key = String((cfg && cfg.api_key) || '').trim();
      if (!base || !model) return { ok: false, error: 'API 地址与模型标识不能为空' };
      const updates = { PERSONAL_AGENT_BASE_URL: base, PERSONAL_AGENT_MODEL: model };
      if (key) updates.PERSONAL_AGENT_API_KEY = key; // 留空＝保留现有密钥
      const { lines } = readEnvFile();
      const seen = new Set();
      const outLines = lines.map((line) => {
        const t = line.trim();
        if (!t || t.startsWith('#')) return line;
        const eq = t.indexOf('=');
        if (eq <= 0) return line;
        const k = t.slice(0, eq).trim();
        if (Object.prototype.hasOwnProperty.call(updates, k)) {
          seen.add(k);
          return `${k}=${updates[k]}`;
        }
        return line;
      });
      for (const [k, v] of Object.entries(updates)) if (!seen.has(k)) outLines.push(`${k}=${v}`);
      fs.writeFileSync(envFilePath(), outLines.join('\r\n') + '\r\n', 'utf8');
      const res = await restartBackend();
      const masked = maskKey(currentModelEnv().api_key);
      return res.ok ? { ok: true, masked } : { ok: false, error: res.error, masked };
    } catch (err) {
      return { ok: false, error: String(err.message || err) };
    }
  });
}

const APP_SUBMENU = [
  { label: '重新加载界面', role: 'reload' },
  { label: '开发者工具', role: 'toggleDevTools' },
  { type: 'separator' },
  { label: '退出 安妮 ANNIE', role: 'quit' },
];
const EDIT_SUBMENU = [
  { label: '撤销', role: 'undo' },
  { label: '重做', role: 'redo' },
  { type: 'separator' },
  { label: '剪切', role: 'cut' },
  { label: '复制', role: 'copy' },
  { label: '粘贴', role: 'paste' },
  { label: '全选', role: 'selectAll' },
];

function buildMenu() {
  // 保留应用菜单（快捷键可用）；界面顶栏触发器通过 IPC 弹出同一套命令。
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    { label: '应用', submenu: APP_SUBMENU },
    { label: '编辑', submenu: EDIT_SUBMENU },
  ]));
}

// ---------- 启动流程 ----------

async function bootstrap() {
  const config = loadConfig();
  const port = resolvePort(config);
  const envFromFile = loadDotEnv();
  // 仅用于诊断输出脱敏，不进入子进程环境。
  process.env.__CONTINUUM_KEY_FOR_REDACT = envFromFile.PERSONAL_AGENT_API_KEY || '';

  createSplash();
  let launcher;
  if (app.isPackaged) {
    // 安装包内置自包含后端 exe（PyInstaller onedir）
    const exe = path.join(process.resourcesPath, 'backend', 'continuum-backend.exe');
    launcher = { cmd: exe, args: [], cwd: path.dirname(exe) };
  } else {
    const python = resolvePython(config);
    if (!checkDependencies(python)) {
      closeSplash();
      app.quit();
      return;
    }
    launcher = { cmd: python, args: ['-m', 'backend'], cwd: APP_ROOT };
  }
  backendChild = startBackend(launcher, port, envFromFile);
  backendUrl = `http://127.0.0.1:${port}`;
  try {
    await pollHealth(port, 30000);
  } catch (err) {
    closeSplash();
    killBackendTree();
    dialog.showErrorBox('后端启动失败', String(err.message || err));
    app.quit();
    return;
  }
  // 先创建主窗口再关闭 splash，避免 window-all-closed 竞态导致提前退出。
  createMainWindow();
  closeSplash();
}

// 单实例：避免两个后端争用同一端口。
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });
  app.whenReady().then(() => {
    buildMenu();
    registerIpc();
    bootstrap();
  });
  app.on('window-all-closed', () => { app.quit(); });
  app.on('before-quit', () => {
    quitting = true;
    killBackendTree();
  });
}
