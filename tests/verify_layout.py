"""安妮 ANNIE 布局锚点验收：1440×900 逻辑基准，DOM rect 真值 + 截图目检存档。

基准（安妮ANNIE前端设计实施文档）：菜单 40；侧栏 248；页头约 124（含标签，容差 ±8）；
正文/优先事项/输入器共用 820 居中列（容差 ±2）；优先事项摘要最小高 66。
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
  const head = document.querySelector('.chat-header') || document.querySelector('header.chat-head');
  const comp = document.querySelector('.composer');
  const sum = document.querySelector('.focus-summary');
  const tab = document.querySelector('[data-action="chat-tab"].active');
  const col = document.querySelector('.messages') || document.querySelector('[class*=msg-list]');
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
    if d["menu"]:
        rows.append(("菜单高", d["menu"]["height"], 40, 1))
    if d["side"]:
        rows.append(("侧栏宽", d["side"]["width"], 248, 1))
    if d["header"]:
        rows.append(("页头高(约124)", d["header"]["height"], 124, 8))
    if d["tab"]:
        rows.append(("标签底线y", d["tab"]["bottom"], 164, 8))
    if d["composer"]:
        rows.append(("输入器宽", d["composer"]["width"], 820, 2))
        rows.append(("输入器左沿", d["composer"]["left"], 431, 2))
    if d["summary"]:
        rows.append(("摘要高≥66", d["summary"]["height"], 66, None))
        rows.append(("摘要左沿", d["summary"]["left"], 431, 2))
    ok = True
    print(f"{'锚点':<14}{'实测':>9}{'基准':>8}{'偏差':>8}  判定")
    for name, got, want, tol in rows:
        if tol is None:
            good = got >= want
            print(f"{name:<14}{got:>9.1f}{want:>8}{'':>8}  {'PASS' if good else 'FAIL'}")
        else:
            dev = got - want
            good = abs(dev) <= tol
            print(f"{name:<14}{got:>9.1f}{want:>8}{dev:>+8.1f}  {'PASS' if good else 'FAIL'}")
        ok &= good
    print("总体：", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
