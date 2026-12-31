"""安妮 ANNIE 布局锚点验收：1440×900 逻辑基准，DOM rect 真值 + 截图目检存档。

基准：标题栏与会话头合并，侧栏和正文宽度随视口缩放。
用法：G:\\anaconda3\\python.exe tests/verify_layout.py [--size 1440x900]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"
ELECTRON = DESKTOP / "node_modules" / "electron" / "dist" / "electron.exe"

PROBE_JS = """
(() => {
  const r = (el) => { if (!el) return null;
    const b = el.getBoundingClientRect();
    return {left: b.left, top: b.top, width: b.width, height: b.height, bottom: b.bottom}; };
  const tb = document.querySelector('.titlebar');
  const side = document.querySelector('.sidebar') || document.querySelector('aside');
  const head = document.querySelector('.chat-head');
  const comp = document.querySelector('.composer');
  const sum = document.querySelector('.chat-progress > summary');
  const tab = document.querySelector('.chat-title');
  const col = document.querySelector('.msg-col');
  const cs = getComputedStyle(document.body);
  return {menu: r(tb), side: r(side), header: r(head), composer: r(comp),
          summary: r(sum), tab: r(tab), messages: r(col),
          bg: cs.backgroundColor,
          dark: matchMedia('(prefers-color-scheme: dark)').matches};
})()
"""


def capture(size: str, out: Path, result: Path, delay=4000):
    env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
    env.update({
        "PERSONAL_AGENT_PYTHON": r"G:\anaconda3\python.exe",
        "CONTINUUM_WINDOW_SIZE": size,
        "CONTINUUM_SCREENSHOT": str(out),
        "CONTINUUM_SCREENSHOT_DELAY": str(delay),
        "CONTINUUM_EVAL_JS": PROBE_JS,
        "CONTINUUM_EVAL_DELAY": "400",
        "CONTINUUM_EVAL_RESULT": str(result),
    })
    for p in (out, result):
        if p.exists():
            p.unlink()
    proc = subprocess.Popen([str(ELECTRON), "."], cwd=str(DESKTOP), env=env)
    deadline = time.time() + 90
    while time.time() < deadline:
        if result.exists() and proc.poll() is not None:
            return
        if proc.poll() is not None and not result.exists():
            raise RuntimeError(f"electron 退出但未产出结果（code={proc.returncode}）")
        time.sleep(0.5)
    proc.kill()
    raise RuntimeError("截图超时")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="1440x900")
    ap.add_argument("--out", default=str(ROOT / "docs" / "assets" / "annie-capture.png"))
    args = ap.parse_args()
    out = Path(args.out)
    result = out.with_suffix(".json")
    capture(args.size, out, result)
    d = json.loads(result.read_text(encoding="utf-8"))
    img = Image.open(out).convert("RGB")
    print(f"截图原始尺寸：{img.size}；主题：{'dark' if d['dark'] else 'light'}")
    rows = []
    if not all(d[k] for k in ('menu','side','header','tab','composer','messages')):
        raise RuntimeError("请使用有对话历史的测试库进行布局测量")
    head, title, composer, column = (d[key] for key in ("header", "tab", "composer", "messages"))
    viewport = head["width"] + d["side"]["width"]
    column_width = min(1000, viewport*.664)
    rows.append(("独立菜单栏占高", d["menu"]["height"], 0, 1))
    rows.append(("侧栏宽", d["side"]["width"], min(300,round(viewport*.198)) if viewport>=1180 else 216, 2))
    rows.append(("会话头高", head["height"], min(88,max(66,viewport*.058)), 2))
    rows.append(("标题居中", title["top"] + title["height"]/2, head["top"] + head["height"]/2, 2))
    rows.append(("输入器宽", composer["width"], column_width, 2))
    rows.append(("消息列宽", column["width"], column_width, 2))
    rows.append(("输入器对齐", composer["left"], column["left"], 8))
    if d["summary"] and d["summary"]["width"]:
        summary = d["summary"]
        rows.append(("摘要居中", summary["left"] + summary["width"]/2, column["left"] + column["width"]/2, 2))
    ok = True
    print(f"{'锚点':<14}{'实测':>9}{'基准':>8}{'偏差':>8}  判定")
    for name, got, want, tol in rows:
        dev = got - want
        good = abs(dev) <= tol
        print(f"{name:<14}{got:>9.1f}{want:>9.1f}{dev:>+8.1f}  {'PASS' if good else 'FAIL'}")
        ok &= good
    print("总体：", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
