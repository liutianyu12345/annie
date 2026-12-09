import os
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(r"G:\Continuum")
SRC = ROOT / "tests" / ".regress-data"
DATA = ROOT / "tests" / ".probe6-data"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
shutil.copytree(SRC, DATA)

JS = r"""
(async () => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  let deadline = Date.now() + 15000;
  while (Date.now() < deadline && (!state.projects.length || !state.projectId)) await sleep(100);
  const projs = state.projects;
  const mainProj = projs.find(p => p.name === 'Continuum') || projs[0];
  if (mainProj && state.projectId !== mainProj.id) await selectProject(mainProj.id);
  switchView('memory');
  await sleep(1500);
  const out = {nodes: document.querySelectorAll('.graph-node').length,
               edges: document.querySelectorAll('.graph-edge').length,
               toolbar: document.querySelectorAll('.graph-toolbar .chip').length};
  const task = document.querySelector('.graph-node.task');
  if (task) {
    task.dispatchEvent(new MouseEvent('click', {bubbles: true}));
    await sleep(300);
    out.detail = !!document.querySelector('.graph-detail h3');
    out.relBtn = !!document.querySelector('[data-action="graph-add-relation"]');
    if (out.relBtn) {
      document.querySelector('[data-action="graph-add-relation"]').click();
      await sleep(250);
      out.modal = !!document.getElementById('relation-target');
      if (out.modal) {
        const sel = document.getElementById('relation-target');
        out.candidates = sel.options.length;
        if (sel.options.length) {
          sel.selectedIndex = sel.options.length - 1;
          document.querySelector('[data-action="graph-relation-submit"]').click();
          await sleep(900);
          out.manual = document.querySelectorAll('.graph-edge.manual').length;
        } else {
          document.querySelector('[data-action="modal-close"]').click();
        }
      }
    }
  }
  switchView('chat');
  await sleep(300);
  out.thinking = document.querySelector('[data-action="thinking-open"]')?.textContent || '';
  document.querySelector('[data-action="picker-open"]').click();
  await sleep(200);
  out.picker = !!document.querySelector('#popover-root .popover');
  document.body.click();
  switchView('settings');
  state.settingsSection = 'model'; renderSettings();
  await sleep(200);
  out.modelSection = document.querySelectorAll('#view-settings select').length;
  switchView('report');
  await sleep(800);
  out.runMenus = document.querySelectorAll('[data-action="run-more"]').length;
  return out;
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
    "CONTINUUM_EVAL_DELAY": "400",
    "CONTINUUM_EVAL_RESULT": str(ROOT / "probe6-result.json"),
    "CONTINUUM_SCREENSHOT": str(ROOT / "probe6-shot.png"),
    "CONTINUUM_SCREENSHOT_DELAY": "7000",
    "CONTINUUM_WINDOW_SIZE": "1440x900",
})
for p in ("probe6-result.json", "probe6-shot.png"):
    (ROOT / p).unlink(missing_ok=True)
proc = subprocess.Popen([str(ROOT / "desktop/node_modules/electron/dist/electron.exe"), "."],
                        cwd=str(ROOT / "desktop"), env=env)
deadline = time.time() + 90
while time.time() < deadline:
    if (ROOT / "probe6-result.json").exists() and proc.poll() is not None:
        break
    if proc.poll() is not None and not (ROOT / "probe6-result.json").exists():
        raise SystemExit("electron 提前退出")
    time.sleep(0.5)
proc.kill()
res = ROOT / "probe6-result.json"
print(res.read_text(encoding="utf-8")[:1200] if res.exists() else "no result")
