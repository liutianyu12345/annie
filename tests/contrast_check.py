"""WCAG 对比度验收：按《安妮ANNIE前端设计实施文档》配色表计算比值。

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


LIGHT = {
    "menu": "F2ECFA", "side": "F4EFFB", "canvas": "FAF8FE", "panel": "FFFFFF",
    "accent_panel": "F6F1FD", "line": "E4DAF0", "stroke": "8D7DA4",
    "text": "251A35", "muted": "665879", "primary": "6540B8", "primary_hover": "5633A3",
    "on_primary": "FFFFFF", "link": "6035AB", "sel_bg": "EDE2FB", "sel_text": "4B2785",
    "gold": "E7B65B", "ok_bg": "E7F5ED", "ok_text": "235D47",
    "warn_bg": "FFF2DC", "warn_text": "744B10", "err_bg": "FCECF1", "err_text": "8D2E4B",
    "dis_bg": "E6DCF4", "dis_text": "665879",
}
DARK = {
    "menu": "191426", "side": "1B1529", "canvas": "15111F", "panel": "201A30",
    "accent_panel": "2A2140", "line": "3A2D50", "stroke": "8B77A9",
    "text": "F4F0FB", "muted": "BAAFCC", "primary": "C2A7FF", "primary_hover": "D2BBFF",
    "on_primary": "241538", "link": "D0B8FF", "sel_bg": "33244D", "sel_text": "EADFFF",
    "gold": "F2CD7D", "ok_bg": "1A302A", "ok_text": "A0E1BF",
    "warn_bg": "382B25", "warn_text": "F3CF8E", "err_bg": "412638", "err_text": "FFB6CA",
    "dis_bg": "332849", "dis_text": "B9ACCC",
}

TEXT_PAIRS = [
    ("text", "canvas"), ("text", "panel"), ("text", "side"), ("text", "menu"),
    ("muted", "canvas"), ("muted", "panel"), ("muted", "side"),
    ("on_primary", "primary"), ("on_primary", "primary_hover"),
    ("link", "canvas"), ("link", "panel"),
    ("sel_text", "sel_bg"),
    ("ok_text", "ok_bg"), ("warn_text", "warn_bg"), ("err_text", "err_bg"),
    ("dis_text", "dis_bg"),
    ("text", "accent_panel"), ("muted", "accent_panel"),
]
NONTEXT_PAIRS = [
    # 文档口径：控件辨识所需的描边与焦点轮廓（2px 主色外轮廓、活动行短竖标）≥3:1
    ("stroke", "panel"), ("stroke", "canvas"),
    ("primary", "canvas"), ("primary", "panel"), ("primary", "side"),
    ("primary", "sel_bg"),
]
# 装饰/冗余元素（分隔线、选中底色、星金高光）：状态另有文字与形状，仅信息性报告
INFO_PAIRS = [
    ("line", "panel"), ("line", "canvas"),
    ("gold", "panel"), ("gold", "accent_panel"),
    ("sel_bg", "side"),
]


def main():
    ok = True
    for name, pal in (("浅色", LIGHT), ("深色", DARK)):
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
