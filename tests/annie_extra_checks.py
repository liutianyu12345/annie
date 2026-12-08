"""ANNIE 补充验收：四档窗口尺寸、欢迎页、配置页功能（净零）、快捷方式由 pwsh 另核。

用法：G:\\anaconda3\\python.exe tests/annie_extra_checks.py
配置页功能测试会临时写 G:\\Continuum\\.env 并在结束后删除（仅当测试前不存在 .env）。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT / "desktop"
ELECTRON = DESKTOP / "node_modules" / "electron" / "dist" / "electron.exe"
ASSETS = ROOT / "docs" / "assets"
ENV_FILE = ROOT / ".env"

SIZE_PROBE = """
(() => {
  const side = document.querySelector('.sidebar') || document.querySelector('aside');
  const sb = side ? side.getBoundingClientRect() : null;
  const send = document.querySelector('[data-action="send-message"]');
  const sr = send ? send.getBoundingClientRect() : null;
  const comp = document.querySelector('.composer');
  const cb = comp ? comp.getBoundingClientRect() : null;
  return {sideW: sb ? sb.width : 0, sideRight: sb ? sb.right : 0,
          sideClass: side ? side.className : '',
          sendVisible: !!sr && sr.width > 0 && sr.bottom <= innerHeight && sr.top >= 0,
          composerLeft: cb ? cb.left : -1, composerW: cb ? cb.width : 0,
          vw: innerWidth};
})()
"""
WELCOME_PROBE = """
(() => {
  const w = document.querySelector('.welcome');
  const img = document.querySelector('.wordmark-box img');
  const cta = [...document.querySelectorAll('button')].find(b => b.textContent.includes('添加项目'));
  return {welcome: !!w, wordmark: !!img && img.naturalWidth > 0,
          alt: img ? img.alt : null, cta: !!cta};
})()
"""
CONFIG_PROBE = """
(async () => {
  const before = {base: !!document.getElementById('cfg-base'),
                  keyType: (document.getElementById('cfg-key') || {}).type,
                  model: !!document.getElementById('cfg-model')};
  const set = (id, v) => { const el = document.getElementById(id);
    const s = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    s.call(el, v); el.dispatchEvent(new Event('input', {bubbles: true})); };
  set('cfg-base', 'http://127.0.0.1:8799/v1');
  set('cfg-key', 'sk-annie-test-1234abcd');
  set('cfg-model', 'stub-model');
  document.querySelector('[data-action="save-config"]').click();
  await new Promise(r => setTimeout(r, 16000));
  const key = document.getElementById('cfg-key');
  return {before, keyValueAfter: key.value, placeholderAfter: key.placeholder,
          configured: document.body.innerText.includes('已配置'),
          savingGone: !document.querySelector('[data-action="save-config"]').disabled};
})()
"""


def launch(env_extra: dict, shot: Path, res: Path, js: str, delay=3500, timeout=120):
    env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
    env["PERSONAL_AGENT_PYTHON"] = r"G:\anaconda3\python.exe"
    env.update(env_extra)
    env.update({"CONTINUUM_SCREENSHOT": str(shot), "CONTINUUM_SCREENSHOT_DELAY": str(delay),
                "CONTINUUM_EVAL_JS": js, "CONTINUUM_EVAL_DELAY": "400",
                "CONTINUUM_EVAL_RESULT": str(res)})
    for p in (shot, res):
        if p.exists():
            p.unlink()
    proc = subprocess.Popen([str(ELECTRON), "."], cwd=str(DESKTOP), env=env)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if res.exists() and proc.poll() is not None:
            return json.loads(res.read_text(encoding="utf-8"))
        if proc.poll() is not None and not res.exists():
            raise RuntimeError(f"exit {proc.returncode} without result")
        time.sleep(0.5)
    proc.kill()
    raise RuntimeError("timeout")


def main():
    ok = True
    for size, want_side in (("1280x860", 248), ("1000x680", 216), ("760x680", None)):
        shot = ASSETS / f"annie-size-{size}.png"
        res = ASSETS / f"annie-size-{size}.json"
        d = launch({"CONTINUUM_WINDOW_SIZE": size}, shot, res, SIZE_PROBE)
        if want_side:
            good = abs(d["sideW"] - want_side) <= 1 and d["sendVisible"]
        else:
            good = d["composerLeft"] <= 40 and d["sendVisible"] and d["sideRight"] <= 1
        ok &= good
        print(f"尺寸 {size}: sideW={d['sideW']:.0f} composerLeft={d['composerLeft']:.0f} "
              f"sendVisible={d['sendVisible']} -> {'PASS' if good else 'FAIL'}")

    tmp = Path(tempfile.mkdtemp(prefix="annie-welcome-"))
    d = launch({"CONTINUUM_WINDOW_SIZE": "1440x900",
                "PERSONAL_AGENT_DATA_DIR": str(tmp)},
               ASSETS / "annie-welcome.png", ASSETS / "annie-welcome.json", WELCOME_PROBE)
    good = d["welcome"] and d["wordmark"] and d["alt"] == "安妮 ANNIE" and d["cta"]
    ok &= good
    print(f"欢迎页: {json.dumps(d, ensure_ascii=False)} -> {'PASS' if good else 'FAIL'}")
    shutil.rmtree(tmp, ignore_errors=True)

    if ENV_FILE.exists():
        print("配置页功能测试跳过：已存在 .env（避免覆盖用户配置）")
    else:
        d = launch({"CONTINUUM_WINDOW_SIZE": "1440x900",
                    "CONTINUUM_INITIAL_VIEW": "config"},
                   ASSETS / "annie-config.png", ASSETS / "annie-config.json",
                   CONFIG_PROBE, delay=3000, timeout=150)
        good = (d["before"]["keyType"] == "password"
                and d["keyValueAfter"] == ""
                and "sk-****" in d["placeholderAfter"]
                and d["configured"] and d["savingGone"] and ENV_FILE.exists())
        ok &= good
        print(f"配置页: {json.dumps(d, ensure_ascii=False)} -> {'PASS' if good else 'FAIL'}")
        if ENV_FILE.exists():
            ENV_FILE.unlink()
            print("净零：测试 .env 已删除")
    print("总体：", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
