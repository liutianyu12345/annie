from PIL import Image
from collections import Counter
im = Image.open(r"G:\Continuum\desktop\dev-shot.png").convert("RGB")
px = im.load()
def sample(x0,y0,x1,y1,label):
    c = Counter()
    for y in range(y0,y1):
        for x in range(x0,x1):
            c[px[x,y]] += 1
    print(label, c.most_common(6))
# folder icon of first project row (phys ~ x30-50, y525-545)
sample(28,522,52,548,"tree folder icon")
# nav icon (project memory) phys ~ x30-50, y270-292
sample(28,268,52,294,"nav icon")
# hover band row sample project B phys y ~ 680-730, x 100-400
sample(100,690,400,725,"project B row bg")
# meta folder icon (Continuum project meta, phys ~ x1005-1035, y98-124)
sample(1005,98,1035,124,"meta folder icon")
