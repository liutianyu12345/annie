"""GUI 业务回归：真实 Electron + 真实后端 + 本地 mock 模型服务（HTTP 全链路）。

前置：tests/mock_model_server.py 已在 127.0.0.1:8799 运行；tests/seed_demo.py 已种子。
用法：G:\\anaconda3\\python.exe tests/gui_regression.py
每步启动一次 Electron（dev-only 截图钩子），执行页内脚本断言并截图存档。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"
ELECTRON = DESKTOP / "node_modules" / "electron" / "dist" / "electron.exe"
ASSETS = ROOT / "docs" / "assets"

STUB_ENV = {
    "PERSONAL_AGENT_BASE_URL": "http://127.0.0.1:8799/v1",
    "PERSONAL_AGENT_API_KEY": "sk-stub-key",
    "PERSONAL_AGENT_MODEL": "stub-model",
    "PERSONAL_AGENT_PYTHON": r"G:\anaconda3\python.exe",
    "PERSONAL_AGENT_DATA_DIR": str(ROOT / "tests" / ".regress-data"),
}

FIND_SESSION = """
const base = window.continuum.backendUrl;
const ps = (await (await fetch(base + '/api/projects')).json()).projects;
const proj = ps.find(p => p.name === 'Continuum');
const ts = (await (await fetch(base + `/api/projects/${proj.id}/threads`)).json()).threads;
let target = null;
for (const t of ts) {
  const ms = (await (await fetch(base + `/api/threads/${t.id}/messages`)).json()).messages;
  if (ms.length && ms[0].content === '按文档实施本地Agent助手项目') { target = {proj, t, ms}; break; }
}
"""

STEPS = [
    ("R1-chat-initial", "chat", """
        (() => {
          const opts = [...document.querySelectorAll('[data-action="clarify-option"]')].map(b => b.dataset.label);
          return {options: opts,
                  question: document.body.innerText.includes('接下来做 CSV 导出，还是 PDF 导出？')};
        })()
    """, lambda r: r["options"] == ["CSV 导出", "PDF 导出"] and r["question"]),
    ("R2-clarify-reply", "chat", """
        (async () => {
          """ + FIND_SESSION + """
          document.querySelector('[data-action="clarify-option"][data-label="CSV 导出"]').click();
          await new Promise(r => setTimeout(r, 3000));
          const mem = await (await fetch(base + `/api/projects/${target.proj.id}/memories`)).json();
          const focus = mem.items.find(i => i.kind === 'focus');
          const csv = mem.items.find(i => i.item_key === 'csv-export');
          const evs = (await (await fetch(base + `/api/threads/${target.t.id}/messages`)).json()).events;
          const orig = evs.find(e => e.status === 'resolved');
          return {focusIsCsv: focus.value.task_id === csv.id,
                  origResolved: !!orig,
                  replyLinked: focus.source.reply_to_event_id === (orig && orig.id),
                  bodyHasReply: document.body.innerText.includes('已将 CSV 导出设为当前优先事项')};
        })()
    """, lambda r: all(r.values())),
    ("R3-trace-tab", "chat", """
        (async () => {
          document.querySelector('[data-action="chat-tab"][data-tab="trace"]').click();
          await new Promise(r => setTimeout(r, 400));
          return {traceEntries: document.querySelectorAll('[data-action="toggle-trace"]').length};
        })()
    """, lambda r: r["traceEntries"] >= 3),
    ("R4-details-drawer", "chat", """
        (async () => {
          document.querySelector('[data-action="chat-tab"][data-tab="chat"]').click();
          await new Promise(r => setTimeout(r, 200));
          document.getElementById('details-toggle').click();
          await new Promise(r => setTimeout(r, 400));
          const t = document.body.innerText;
          return {drawerFocus: t.includes('当前优先事项') && t.includes('CSV 导出')};
        })()
    """, lambda r: r["drawerFocus"]),
    ("R5-memory-view", "memory", """
        (async () => {
          const rows = document.querySelectorAll('[data-action="mem-edit"]').length;
          document.querySelector('[data-action="mem-history"]').click();
          await new Promise(r => setTimeout(r, 400));
          return {rows, historyOpen: document.body.innerText.includes('版本')};
        })()
    """, lambda r: r["rows"] >= 3 and r["historyOpen"]),
    ("R6-report-generate", "report", """
        (async () => {
          const retry = document.querySelector('[data-action="report-retry"]');
          (retry || document.querySelector('[data-action="report-generate"]')).click();
          await new Promise(r => setTimeout(r, 9000));
          const t = document.body.innerText;
          return {succeeded: t.includes('已成功'),
                  citations: t.includes('来源：'),
                  reusedRun: !!retry};
        })()
    """, lambda r: r["succeeded"] and r["citations"]),
    ("R7-model-check", "model", """
        (async () => {
          document.querySelector('[data-action="model-check"]').click();
          await new Promise(r => setTimeout(r, 4500));
          const t = document.body.innerText;
          return {showsModel: t.includes('stub-model'), checkFinished:
                  !document.querySelector('[data-action="model-check"]').disabled,
                  okShown: t.includes('连接正常')};
        })()
    """, lambda r: r["showsModel"] and r["checkFinished"] and r["okShown"]),
    ("R8-retry-same-request", "chat", """
        (async () => {
          """ + FIND_SESSION + """
          const ta = document.getElementById('composer-input');
          const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
          const content = '限流演示：建一个任务 ' + Date.now();
          setter.call(ta, content);
          ta.dispatchEvent(new Event('input', {bubbles: true}));
          await new Promise(r => setTimeout(r, 200));
          document.querySelector('[data-action="send-message"]').click();
          await new Promise(r => setTimeout(r, 6000));
          const failed = !!document.querySelector('.event-row.st-pending') ||
                         document.body.innerText.includes('rate_limited');
          let retryBtn = document.querySelector('[data-action="retry-chat"]') ||
                         document.querySelector('[data-action="retry-pending-send"]');
          if (!retryBtn) {
            const head = document.querySelector('.event-row.st-pending [data-action="toggle-event"]');
            if (head && head.getAttribute('aria-expanded') === 'false') head.click();
            await new Promise(r => setTimeout(r, 400));
            retryBtn = document.querySelector('[data-action="retry-chat"]') ||
                       document.querySelector('[data-action="retry-pending-send"]');
          }
          if (!retryBtn) return {failed, retried: false};
          const rid = retryBtn.dataset.requestId || retryBtn.dataset.eventId;
          retryBtn.click();
          await new Promise(r => setTimeout(r, 4000));
          const evs = (await (await fetch(base + `/api/threads/${target.t.id}/messages`)).json()).events;
          const demo = evs.filter(e => (e.result && e.result.reply_text || '').includes('限流演示'));
          const mem = await (await fetch(base + `/api/projects/${target.proj.id}/memories`)).json();
          const item = mem.items.find(i => i.item_key === 'rate-demo');
          const vers = item ? (await (await fetch(base + `/api/memories/${item.id}/versions`)).json()).versions : [];
          return {failed, retried: true, appliedOnce: vers.length === 1,
                  sameRequest: demo.length >= 1};
        })()
    """, lambda r: r["failed"] and r["retried"] and r["appliedOnce"]),
]


def run_step(name: str, view: str, js: str, check) -> bool:
    shot = ASSETS / f"regress-{name}.png"
    result = ASSETS / f"regress-{name}.json"
    for p in (shot, result):
        if p.exists():
            p.unlink()
    env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
    env.update(STUB_ENV)
    env.update({
        "CONTINUUM_WINDOW_SIZE": "1280x860",
        "CONTINUUM_INITIAL_VIEW": view,
        "CONTINUUM_SCREENSHOT": str(shot),
        "CONTINUUM_SCREENSHOT_DELAY": "3500",
        "CONTINUUM_EVAL_JS": js,
        "CONTINUUM_EVAL_DELAY": "500",
        "CONTINUUM_EVAL_RESULT": str(result),
    })
    proc = subprocess.Popen([str(ELECTRON), "."], cwd=str(DESKTOP), env=env)
    deadline = time.time() + 120
    while time.time() < deadline and proc.poll() is None:
        time.sleep(0.5)
    if proc.poll() is None:
        proc.kill()
        print(f"{name}: TIMEOUT")
        return False
    if not result.exists():
        print(f"{name}: 无断言结果文件")
        return False
    data = json.loads(result.read_text(encoding="utf-8"))
    ok = bool(check(data))
    print(f"{name}: {'PASS' if ok else 'FAIL'} {json.dumps(data, ensure_ascii=False)[:220]}")
    return ok


def main():
    data_dir = Path(STUB_ENV["PERSONAL_AGENT_DATA_DIR"])
    if data_dir.exists():
        import shutil
        shutil.rmtree(data_dir)
    subprocess.run([sys.executable, str(ROOT / "tests" / "seed_demo.py"),
                    "--data-dir", str(data_dir)], check=True,
                   cwd=str(ROOT), capture_output=True)
    steps = STEPS
    if len(sys.argv) > 1:
        steps = [s for s in STEPS if s[0].startswith(sys.argv[1])]
    results = [run_step(n, v, j, c) for n, v, j, c in steps]
    print(f"\nGUI 回归：{sum(results)}/{len(results)} 通过")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
