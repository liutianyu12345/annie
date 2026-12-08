from PIL import Image
im = Image.open(r"G:\Continuum\desktop\dev-shot.png").convert("RGB")
W, H = im.size
px = im.load()
DPR = 1.75
def near(c, t, tol=2): return all(abs(a - b) <= tol for a, b in zip(c, t))
WIN = (27, 27, 28); BG = (21, 21, 23); SURF = (39, 39, 41); INPUT = (44, 44, 46); ACC = (122, 170, 255)
mb = next(y for y in range(0, 200) if near(px[1200, y], BG))
sr = next(x for x in range(100, 900) if near(px[x, 1000], BG))
rows = [y for y in range(150, 260) if near(px[560, y], ACC, 10)]
def run_row(y, target, x0=500, x1=None):
    x1 = x1 or W - 40
    xs = [x for x in range(x0, x1) if near(px[x, y], target)]
    return (min(xs), max(xs)) if xs else None
ev = run_row(720, SURF)
co = run_row(1350, INPUT)
ys = [y for y in range(1200, H) if near(px[1300, y], INPUT)]
ct, cb = min(ys), max(ys)
print("image", W, H, "DPR", DPR)
print("menu_bottom logical", round(mb / DPR, 1), "(target 40)")
print("sidebar_right logical", round(sr / DPR, 1), "(target 280)")
print("tab_underline_bottom logical", round((max(rows) + 1) / DPR, 1), "(target 116)")
print("event_row left/width logical", round(ev[0] / DPR, 1), round((ev[1] - ev[0] + 1) / DPR, 1), "(target 437 / 680)")
print("composer left/width logical", round(co[0] / DPR, 1), round((co[1] - co[0] + 1) / DPR, 1), "(target 421 / 712)")
print("composer height logical", round((cb - ct + 1) / DPR, 1), "(target ~100)")
print("status_row height logical", round((H - 1 - cb) / DPR, 1), "(target 29)")