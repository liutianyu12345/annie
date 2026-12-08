"""主题切换状态保留验收：浅色启动→留草稿/开抽屉/滚动→切换系统深色→断言保留。

依赖 desktop dev-only 钩子 CONTINUUM_THEME_SWITCH / CONTINUUM_EVAL_JS / EVAL_JS2 /
CONTINUUM_SCREENSHOT / SCREENSHOT2。结束后恢复原系统主题设置。
用法：G:\\anaconda3\\python.exe tests/theme_check.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import winreg

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"
ELECTRON = DESKTOP / "node_modules" / "electron" / "dist" / "electron.exe"
ASSETS = ROOT / "docs" / "assets"
KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"

SETUP_JS = """
(async () => {
  const ta = document.getElementById('composer-input');
  const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
  setter.call(ta, '主题切换保留草稿测试');
  ta.dispatchEvent(new Event('input', {bubbles: true}));
  const dt = document.getElementById('details-toggle');
  if (dt) dt.click();
  await new Promise(r => setTimeout(r, 400));
  const sc = document.querySelector('.messages') || document.querySelector('[class*=message]');
  if (sc) sc.scrollTop = 0;
  await new Promise(r => setTimeout(r, 200));
  const cs = getComputedStyle(document.body);
  return {draft: ta.value, drawerOpen: !!document.querySelector('.drawer, [class*=drawer]'),
          scrollTop: sc ? sc.scrollTop : -1,
          tab: (document.querySelector('[data-action="chat-tab"].active') || {}).dataset?.tab,
          bg: cs.backgroundColor};
})()
"""
VERIFY_JS = """
(() => {
  const ta = document.getElementById('composer-input');
  const sc = document.querySelector('.messages') || document.querySelector('[class*=message]');
  const cs = getComputedStyle(document.body);
  return {draft: ta ? ta.value : null,
          drawerOpen: !!document.querySelector('.drawer, [class*=drawer]'),
          scrollTop: sc ? sc.scrollTop : -1,
          tab: (document.querySelector('[data-action="chat-tab"].active') || {}).dataset?.tab,
          bg: cs.backgroundColor};
})()
"""


def read_theme() -> int:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as k:
        return winreg.QueryValueEx(k, "AppsUseLightTheme")[0]


def main():
    original = read_theme()
    # 强制浅色启动
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, 1)
    shot1 = ASSETS / "theme-light.png"
    shot2 = ASSETS / "theme-dark.png"
    res1 = ASSETS / "theme-state1.json"
    res2 = ASSETS / "theme-state2.json"
    for p in (shot1, shot2, res1, res2):
        if p.exists():
            p.unlink()
    env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
    env.update({
        "PERSONAL_AGENT_PYTHON": r"G:\anaconda3\python.exe",
        "CONTINUUM_WINDOW_SIZE": "1440x900",
        "CONTINUUM_SCREENSHOT": str(shot1),
        "CONTINUUM_SCREENSHOT2": str(shot2),
        "CONTINUUM_SCREENSHOT_DELAY": "3500",
        "CONTINUUM_THEME_SWITCH": "1",
        "CONTINUUM_EVAL_JS": SETUP_JS,
        "CONTINUUM_EVAL_JS2": VERIFY_JS,
        "CONTINUUM_EVAL_RESULT": str(res1),
        "CONTINUUM_EVAL_RESULT2": str(res2),
        "CONTINUUM_EVAL_DELAY": "400",
    })
    proc = subprocess.Popen([str(ELECTRON), "."], cwd=str(DESKTOP), env=env)
    try:
        proc.wait(timeout=120)
    except subprocess.TimeoutExpired:
        proc.kill()
        print("超时")
        return 1
    finally:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, original)
    if not (res1.exists() and res2.exists()):
        print("缺少状态文件")
        return 1
    a = json.loads(res1.read_text(encoding="utf-8"))
    b = json.loads(res2.read_text(encoding="utf-8"))
    print("浅色态:", json.dumps(a, ensure_ascii=False))
    print("深色态:", json.dumps(b, ensure_ascii=False))
    ok = (a["draft"] == b["draft"] == "主题切换保留草稿测试"
          and a["drawerOpen"] == b["drawerOpen"] == True
          and a["scrollTop"] == b["scrollTop"]
          and a["tab"] == b["tab"]
          and a["bg"] != b["bg"])
    print("主题切换保留草稿/抽屉/滚动/标签且底色变化：", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
