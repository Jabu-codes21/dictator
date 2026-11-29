"""Render every bar state with the real renderer (bar.py) and time it; with --compare, a side-by-side sheet against
the designers' stills in design\\bar-stills\\ (rendered from bar-prototype.html at 2x).

  python tests\\bar_stills.py OUT_DIR [--plain] [--scale 2] [--compare]
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bar  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

out = sys.argv[1]
theme = "plain" if "--plain" in sys.argv else "dictator"
scale = float(sys.argv[sys.argv.index("--scale") + 1]) if "--scale" in sys.argv else 1.0
os.makedirs(out, exist_ok=True)
KINDS = ["rest", "hover", "hold", "handsfree", "busy", "ok", "salute", "error", "notice", "cancel"]
times, shots = [], []
for k in KINDS:
    if theme == "plain" and k == "salute":
        continue
    t0 = time.perf_counter()
    im = bar.Bar.still(k, theme=theme, scale=scale, t=0.25 if k == "salute" else 1.0)
    times.append(time.perf_counter() - t0)
    bg = Image.new("RGBA", im.size, (52, 62, 84, 255))
    bg.alpha_composite(im)
    bg.save(os.path.join(out, f"{theme}-{k}.png"))
    shots.append((k, bg))

# cost of one live recording frame (update + render)
b = bar.Bar(scale)
now = 10.0
for _ in range(30):
    b.update(bar.Inputs(state="hold", level=0.08, theme=theme), now)
    now += 0.016
t0 = time.perf_counter()
for _ in range(60):
    b.update(bar.Inputs(state="hold", level=0.08, theme=theme), now)
    b.render(now)
    now += 0.016
print(f"live recording frame at {scale}x: {(time.perf_counter() - t0) / 60 * 1000:.1f} ms")

if "--compare" in sys.argv:
    ref = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "design", "bar-stills")
    f = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 14)
    rows = []
    for k, im in shots:
        rp = os.path.join(ref, f"{k}-{theme}.png")
        rows.append((k, im, Image.open(rp).convert("RGBA") if os.path.exists(rp) else None))
    CW = 720
    H = 40 + sum(max(im.height, r.height if r else 0) + 26 for _, im, r in rows)
    sheet = Image.new("RGBA", (2 * CW + 60, H), (245, 245, 245, 255))
    d = ImageDraw.Draw(sheet)
    d.text((20, 8), "left: live bar.py      right: designer still (bar-prototype.html)", font=f, fill=(20, 20, 20))
    y = 36
    for k, im, r in rows:
        d.text((20, y), k, font=f, fill=(60, 60, 60))
        im2 = im.crop(((im.width - CW) // 2, 0, (im.width - CW) // 2 + CW, im.height)) if im.width > CW else im
        sheet.alpha_composite(im2, (20, y + 18))
        if r:
            sheet.alpha_composite(r, (CW + 40, y + 18))
        y += max(im.height, r.height if r else 0) + 26
    p = os.path.join(out, f"compare-{theme}.png")
    sheet.save(p)
    print(p)
