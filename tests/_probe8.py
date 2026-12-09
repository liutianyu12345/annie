import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(r"G:\Continuum")
SRC = ROOT / "tests" / ".regress-data"
DATA = ROOT / "tests" / ".probe8-data"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
shutil.copytree(SRC, DATA)

JS = r"""
(async () => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  const base = window.continuum.backendUrl;
  const errs = [];
  window.addEventListener('error', (e) => errs.push(String(e.message)));
  let deadline = Date.now() + 15000;
  while (Date.now() < deadline && (!state.projects.length || !state.projectId)) await sleep(100);
  const projs = state.projects;
  const mainProj = projs.find(p => p.name === 'Continuum') || projs[0];
  if (mainProj && state.projectId !== mainProj.id) await selectProject(mainProj.id);
  const ts = (await (await fetch(base + `/api/projects/${state.projectId}/threads`)).json()).threads;
  let target = null;
  for (const t of ts) {
    const ms = (await (await fetch(base + `/api/threads/${t.id}/messages`)).json()).messages;
    if (ms.length && ms[0].content === '按文档实施本地Agent助手项目') { target = t; break; }
  }
  if (!target) return {error: 'no target thread'};
  await selectThread(target.id);
  await sleep(600);
  const btn = document.querySelector('[data-action="clarify-option"][data-label="CSV 导出"]');
  if (!btn) return {error: 'no clarify button', events: state.events.map(e => e.status)};
  btn.click();
  await sleep(7000);
  const d = (await (await fetch(base + `/api/threads/${target.id}/messages`)).json());
  const mem = (await (await fetch(base + `/api/projects/${state.projectId}/memories`)).json());
  const focus = (mem.items || []).find(i => i.kind === 'focus');
  const calls = (await (await fetch(base + `/api/usage/calls?thread_id=${target.id}`)).json()).calls;
  return {turns: d.turns.slice(-2), events: d.events.slice(-2).map(e => ({id: e.id, status: e.status, err: e.result && e.result.last_error})),
          focus: focus && focus.value, calls: calls.slice(0, 5).map(c => ({role: c.role, err: c.error_code})), errs};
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
    "CONTINUUM_EVAL_JS": JS,
    "CONTINUUM_EVAL_DELAY": "300",
    "CONTINUUM_EVAL_RESULT": str(ROOT / "probe8-result.json"),
    "CONTINUUM_SCREENSHOT": str(ROOT / "probe8-shot.png"),
    "CONTINUUM_SCREENSHOT_DELAY": "6000",
    "CONTINUUM_WINDOW_SIZE": "1440x900",
})
for p in ("probe8-result.json", "probe8-shot.png"):
    (ROOT / p).unlink(missing_ok=True)
proc = subprocess.Popen([str(ROOT / "desktop/node_modules/electron/dist/electron.exe"), "."],
                        cwd=str(ROOT / "desktop"), env=env)
deadline = time.time() + 90
while time.time() < deadline:
    if (ROOT / "probe8-result.json").exists() and proc.poll() is not None:
        break
    if proc.poll() is not None and not (ROOT / "probe8-result.json").exists():
        raise SystemExit("electron 提前退出")
    time.sleep(0.5)
proc.kill()
res = ROOT / "probe8-result.json"
print(res.read_text(encoding="utf-8")[:1800] if res.exists() else "no result")
