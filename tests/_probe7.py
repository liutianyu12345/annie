import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(r"G:\Continuum")
SRC = ROOT / "tests" / ".regress-data"
DATA = ROOT / "tests" / ".probe7-data"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
shutil.copytree(SRC, DATA)

JS = r"""
(async () => {
  const errs = [];
  window.addEventListener('error', (e) => errs.push(String(e.message)));
  window.addEventListener('unhandledrejection', (e) => errs.push(String(e.reason && e.reason.message || e.reason)));
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  try {
    let deadline = Date.now() + 15000;
    while (Date.now() < deadline && (!state.projects.length || !state.projectId)) await sleep(100);
    const projs = state.projects;
    const mainProj = projs.find(p => p.name === 'Continuum') || projs[0];
    if (mainProj && state.projectId !== mainProj.id) await selectProject(mainProj.id);
    switchView('memory');
    await sleep(500);
    const out = {pid: state.projectId, scope: state.memScope, memView: state.memView,
                 view: state.view, graphPage: !!document.querySelector('.graph-page'),
                 graphNull: state.graph === null, graphNodes: state.graph ? state.graph.nodes.length : -1,
                 graphErr: state.graphError, toolbar: document.querySelectorAll('.graph-toolbar').length};
    await sleep(1500);
    out.graphPage2 = !!document.querySelector('.graph-page');
    out.nodes2 = document.querySelectorAll('.graph-node').length;
    out.toolbar2 = document.querySelectorAll('.graph-toolbar .chip').length;
    out.errs = errs;
    return out;
  } catch (e) {
    return {error: String(e && e.message), stack: String(e && e.stack).slice(0, 500), errs};
  }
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
    "CONTINUUM_EVAL_RESULT": str(ROOT / "probe7-result.json"),
    "CONTINUUM_SCREENSHOT": str(ROOT / "probe7-shot.png"),
    "CONTINUUM_SCREENSHOT_DELAY": "6500",
    "CONTINUUM_WINDOW_SIZE": "1440x900",
})
for p in ("probe7-result.json", "probe7-shot.png"):
    (ROOT / p).unlink(missing_ok=True)
proc = subprocess.Popen([str(ROOT / "desktop/node_modules/electron/dist/electron.exe"), "."],
                        cwd=str(ROOT / "desktop"), env=env)
deadline = time.time() + 90
while time.time() < deadline:
    if (ROOT / "probe7-result.json").exists() and proc.poll() is not None:
        break
    if proc.poll() is not None and not (ROOT / "probe7-result.json").exists():
        raise SystemExit("electron 提前退出")
    time.sleep(0.5)
proc.kill()
res = ROOT / "probe7-result.json"
print(res.read_text(encoding="utf-8")[:1500] if res.exists() else "no result")
