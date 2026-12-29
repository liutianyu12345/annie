"""WCAG 对比度验收：按桌面端六套实际主题色值计算比值。

文字 ≥4.5:1；控件描边/焦点轮廓与相邻底色 ≥3:1。
用法：G:\\anaconda3\\python.exe tests/contrast_check.py
"""
from __future__ import annotations

import sys


def lum(hexstr: str) -> float:
    h = hexstr.lstrip("#")
    vals = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        vals.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = vals
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def themes():
    # 直接读取生产环境色表，避免重复维护一份测试色值。
    import json
    import subprocess
    from pathlib import Path

    source = Path(__file__).resolve().parents[1] / 'desktop' / 'renderer' / 'theme.js'
    javascript = '''
    const theme = require(process.argv[1]);
    const values = {};
    for (const id of Object.keys(theme.palettes)) {
      for (const dark of [false, true]) {
        values[id + (dark ? ' dark' : ' light')] = theme.colors(id, dark);
      }
    }
    console.log(JSON.stringify(values));
    '''
    palettes = json.loads(subprocess.check_output(['node', '-e', javascript, str(source)]))
    for name, colors in palettes.items():
        yield name, {key.replace('-', '_'): value for key, value in colors.items()}


TEXT_PAIRS = [
    (text, surface)
    for text in ['text','muted','link']
    for surface in ['canvas','panel','side','selected_bg']
] + [
    ('on_primary','primary'), ('on_primary','primary_hover'), ('selected_text','selected_bg'),
    ('ok_text','ok_bg'), ('warn_text','warn_bg'), ('err_text','err_bg'),
    ('disabled_text','disabled_bg'),
]
NONTEXT_PAIRS = [
    (control, surface) for control in ['control_border','primary']
    for surface in ['canvas','panel','side']
]
INFO_PAIRS = [('divider','panel'), ('divider','canvas'), ('selected_bg','side')]


def main():
    ok = True
    for name, pal in themes():
        print(f"--- {name} 文字 ≥4.5 ---")
        for a, b in TEXT_PAIRS:
            r = ratio(pal[a], pal[b])
            good = r >= 4.5
            ok &= good
            print(f"{a:>10} on {b:<12} {r:5.2f}  {'PASS' if good else 'FAIL'}")
        print(f"--- {name} 非文字 ≥3（控件辨识） ---")
        for a, b in NONTEXT_PAIRS:
            r = ratio(pal[a], pal[b])
            good = r >= 3.0
            ok &= good
            print(f"{a:>10} vs {b:<12} {r:5.2f}  {'PASS' if good else 'FAIL'}")
        print(f"--- {name} 装饰/冗余（信息性，状态另有文字与形状） ---")
        for a, b in INFO_PAIRS:
            print(f"{a:>10} vs {b:<12} {ratio(pal[a], pal[b]):5.2f}  info")
    print("总体：", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
