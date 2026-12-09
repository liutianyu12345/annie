"""后台截帧录制 0.2.6 演示视频：Electron capturePage 逐帧，ffmpeg 合成并烧录中文字幕。"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(r"G:\Continuum")
DESKTOP = ROOT / "desktop"
ELECTRON = DESKTOP / "node_modules" / "electron" / "dist" / "electron.exe"
DATA = ROOT / "tests" / ".demo-data"
FRAMES = ROOT / "demo-frames"
OUT = ROOT / "docs" / "assets" / "annie-demo-0.2.6.mp4"
SRT = ROOT / "demo.srt"

if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
shutil.copytree(ROOT / "tests" / ".regress-data", DATA)
if FRAMES.exists():
    shutil.rmtree(FRAMES, ignore_errors=True)
FRAMES.mkdir(parents=True)

JS = r"""
(async () => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const base = window.continuum.backendUrl;
  await sleep(500);
  const projs = (await (await fetch(base + '/api/projects')).json()).projects;
  const main = projs.find(p => p.name === 'Continuum') || projs[0];
  if (main && state.projectId !== main.id) await selectProject(main.id);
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
  await sleep(3200);
  document.querySelector('[data-action="thinking-open"]').click();
  await sleep(1800);
  document.body.click();
  await sleep(300);
  document.querySelector('[data-action="picker-open"]').click();
  await sleep(2000);
  document.body.click();
  await sleep(400);
  switchView('memory');
  await sleep(2200);
  const node = document.querySelector('.graph-node.task') || document.querySelector('.graph-node');
  node.dispatchEvent(new MouseEvent('click', {bubbles: true}));
  await sleep(2000);
  const add = document.querySelector('[data-action="graph-add-relation"]');
  if (add) {
    add.click();
    await sleep(2200);
    const close = document.querySelector('[data-action="modal-close"]');
    if (close) close.click();
  }
  await sleep(900);
  switchView('settings');
  state.settingsSection = 'model'; renderSettings();
  await sleep(2600);
  state.settingsSection = 'usage'; renderSettings();
  await sleep(2600);
  state.settingsSection = 'report'; renderSettings();
  await sleep(1600);
  switchView('report');
  await sleep(1400);
  const more = document.querySelector('[data-action="run-more"]');
  if (more) { more.click(); await sleep(2400); document.body.click(); }
  await sleep(500);
  switchView('chat');
  await sleep(1400);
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
    "CONTINUUM_SCREENSHOT_DELAY": "2500",
    "CONTINUUM_RECORD_DIR": str(FRAMES),
})
for p in (ROOT / "demo-eval.json", ROOT / "demo-final.png"):
    if p.exists():
        p.unlink()

proc = subprocess.Popen([str(ELECTRON), "."], cwd=str(DESKTOP), env=env)
try:
    proc.wait(timeout=120)
except subprocess.TimeoutExpired:
    proc.kill()

frames = sorted(FRAMES.glob("f-*.png"))
print("frames", len(frames))
if len(frames) < 10:
    raise SystemExit("帧数不足，录制失败")
stamps = [f.stat().st_mtime for f in frames]
span = stamps[-1] - stamps[0]
fps = max(3.0, min(8.0, (len(frames) - 1) / span)) if span > 0 else 4.0
print("fps", round(fps, 2), "span", round(span, 1))

SRT.write_text("""1
00:00:00,300 --> 00:00:06,000
ANNIE 安妮 · 本地个人项目 Agent

2
00:00:06,000 --> 00:00:12,000
自然回复：先接住当下话题，项目记忆只在相关时使用

3
00:00:12,000 --> 00:00:18,000
当前模型与思考程度：聊天和设置共用同一项配置

4
00:00:18,000 --> 00:00:25,000
记忆关系图：节点状态、来源与手动关联

5
00:00:25,000 --> 00:00:31,000
设置：当前模型、缓存命中率、周报与导出

6
00:00:31,000 --> 00:00:36,000
周报运行可重命名、编辑正文与删除

7
00:00:36,000 --> 00:00:44,000
记忆写入有回执，来源可追溯；数据只保存在本机
""", encoding="utf-8")

OUT.parent.mkdir(parents=True, exist_ok=True)
subprocess.run([
    "ffmpeg", "-y", "-loglevel", "error", "-framerate", f"{fps:.3f}",
    "-i", str(FRAMES / "f-%05d.png"),
    "-vf", "scale=1280:-2,subtitles=demo.srt:force_style='FontName=Microsoft YaHei,FontSize=16,"
           "PrimaryColour=&HFFFFFF&,OutlineColour=&H000000&,BorderStyle=1,Outline=1,Shadow=0'",
    "-c:v", "libx264", "-preset", "medium", "-crf", "26", "-pix_fmt", "yuv420p",
    "-an", str(OUT),
], check=True, cwd=str(ROOT))
print("video:", OUT, OUT.stat().st_size)
