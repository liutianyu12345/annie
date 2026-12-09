"""录制 0.2.6 无声演示视频：真实 Electron + mock 模型，窗口级录屏 + 中文字幕烧录。"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(r"G:\Continuum")
DESKTOP = ROOT / "desktop"
ELECTRON = DESKTOP / "node_modules" / "electron" / "dist" / "electron.exe"
DATA = ROOT / "tests" / ".demo-data"
RAW = ROOT / "demo-raw.mp4"
OUT = ROOT / "docs" / "assets" / "annie-demo-0.2.6.mp4"
SRT = ROOT / "demo.srt"

if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
shutil.copytree(ROOT / "tests" / ".regress-data", DATA)

user32 = ctypes.windll.user32
try:
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except OSError:
    pass


def find_window(pid: int):
    found = []
    pid_ref = ctypes.c_ulong(0)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_ref))
        if pid_ref.value != pid:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
        if area > 800 * 500:
            found.append((area, hwnd))
        return True

    user32.EnumWindows(cb, 0)
    if not found:
        return None
    return max(found)[1]


JS = r"""
(async () => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  await sleep(600);
  const base = window.continuum.backendUrl;
  const ts = (await (await fetch(base + `/api/projects/${state.projectId}/threads`)).json()).threads;
  let target = null;
  for (const t of ts) {
    const ms = (await (await fetch(base + `/api/threads/${t.id}/messages`)).json()).messages;
    if (ms.length && ms[0].content === '按文档实施本地Agent助手项目') { target = t; break; }
  }
  if (target) { await selectThread(target.id); await sleep(900); }
  const ta = document.getElementById('composer-input');
  ta.value = '我现在正在学习 Python';
  ta.dispatchEvent(new Event('input', {bubbles: true}));
  document.querySelector('[data-action="send-message"]').click();
  await sleep(2600);
  document.querySelector('[data-action="thinking-open"]').click();
  await sleep(1800);
  document.body.click();
  await sleep(300);
  document.querySelector('[data-action="picker-open"]').click();
  await sleep(2000);
  document.body.click();
  await sleep(300);
  const projs = state.projects;
  const main = projs.find(p => p.name === 'Continuum') || projs[0];
  if (main && state.projectId !== main.id) await selectProject(main.id);
  switchView('memory');
  await sleep(1800);
  const node = document.querySelector('.graph-node.task') || document.querySelector('.graph-node');
  node.dispatchEvent(new MouseEvent('click', {bubbles: true}));
  await sleep(1800);
  const add = document.querySelector('[data-action="graph-add-relation"]');
  if (add) {
    add.click();
    await sleep(2200);
    const close = document.querySelector('[data-action="modal-close"]');
    if (close) close.click();
  }
  await sleep(800);
  switchView('settings');
  state.settingsSection = 'model'; renderSettings();
  await sleep(2600);
  state.settingsSection = 'usage'; renderSettings();
  await sleep(2400);
  state.settingsSection = 'report'; renderSettings();
  await sleep(1500);
  switchView('report');
  await sleep(1200);
  const more = document.querySelector('[data-action="run-more"]');
  if (more) { more.click(); await sleep(2400); document.body.click(); }
  await sleep(400);
  switchView('chat');
  await sleep(1200);
  return {ok: true};
})()
"""

env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
env.update({
    "CONTINUUM_IGNORE_DOTENV": "1",
    "PERSONAL_AGENT_DATA_DIR": str(DATA),
    "PERSONAL_AGENT_BASE_URL": "http://127.0.0.1:8799/v1",
    "PERSONAL_AGENT_API_KEY": "sk-stub-key",
    "PERSONAL_AGENT_MODEL": "stub-model",
    "PERSONAL_AGENT_PYTHON": r"G:\anaconda3\python.exe",
    "CONTINUUM_WINDOW_SIZE": "1440x900",
    "CONTINUUM_EVAL_JS": JS,
    "CONTINUUM_EVAL_DELAY": "200",
    "CONTINUUM_EVAL_RESULT": str(ROOT / "demo-eval.json"),
    "CONTINUUM_SCREENSHOT": str(ROOT / "demo-final.png"),
    "CONTINUUM_SCREENSHOT_DELAY": "9000",
})
for p in (RAW, ROOT / "demo-eval.json", ROOT / "demo-final.png"):
    if p.exists():
        p.unlink()

proc = subprocess.Popen([str(ELECTRON), "."], cwd=str(DESKTOP), env=env)
hwnd = None
deadline = time.time() + 40
while time.time() < deadline:
    hwnd = find_window(proc.pid)
    if hwnd:
        break
    time.sleep(0.4)
if not hwnd:
    proc.kill()
    raise SystemExit("未找到应用窗口")
rect = wintypes.RECT()
user32.GetWindowRect(hwnd, ctypes.byref(rect))
x, y = rect.left, rect.top
w, h = rect.right - rect.left, rect.bottom - rect.top
print("window", x, y, w, h)
# 窗口尽量置前，避免录到被遮挡画面
user32.ShowWindow(hwnd, 9)
user32.SetWindowPos(hwnd, -1, 20, 10, w, h, 0x0040)
user32.BringWindowToTop(hwnd)
user32.SetForegroundWindow(hwnd)
time.sleep(1.2)
user32.GetWindowRect(hwnd, ctypes.byref(rect))
x, y = rect.left, rect.top
w, h = rect.right - rect.left, rect.bottom - rect.top

rec = subprocess.Popen([
    "ffmpeg", "-y", "-loglevel", "error", "-f", "gdigrab", "-framerate", "15",
    "-i", "desktop", "-t", "50", "-c:v", "libx264", "-preset", "veryfast",
    "-crf", "23", "-pix_fmt", "yuv420p", str(RAW),
])
try:
    proc.wait(timeout=70)
except subprocess.TimeoutExpired:
    proc.kill()
rec.wait(timeout=90)

SRT.write_text("""1
00:00:00,500 --> 00:00:07,000
ANNIE 安妮 · 本地个人项目 Agent

2
00:00:08,000 --> 00:00:14,000
自然回复：先接住当下话题，项目记忆只在相关时使用

3
00:00:14,000 --> 00:00:20,000
当前模型与思考程度：聊天和设置共用同一项配置

4
00:00:20,000 --> 00:00:27,000
记忆关系图：节点状态、来源与手动关联

5
00:00:27,000 --> 00:00:33,000
设置：当前模型、缓存命中率、周报与导出

6
00:00:33,000 --> 00:00:40,000
周报运行可重命名、编辑正文与删除

7
00:00:40,000 --> 00:00:48,000
记忆写入有回执，来源可追溯；数据只保存在本机
""", encoding="utf-8")

OUT.parent.mkdir(parents=True, exist_ok=True)
subprocess.run([
    "ffmpeg", "-y", "-loglevel", "error", "-i", str(RAW),
    "-vf", f"crop={w}:{h}:{x}:{y},subtitles=demo.srt:force_style='FontName=Microsoft YaHei,FontSize=18,"
           "PrimaryColour=&HFFFFFF&,OutlineColour=&H000000&,BorderStyle=1,Outline=1,Shadow=0'",
    "-c:v", "libx264", "-preset", "medium", "-crf", "27", "-pix_fmt", "yuv420p",
    "-an", str(OUT),
], check=True, cwd=str(ROOT))
print("video:", OUT, OUT.stat().st_size)
