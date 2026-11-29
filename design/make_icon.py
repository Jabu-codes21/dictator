"""Cut the chosen Gemini logo (A, picked 27 Nov 2026) out of its grey margin and build the icons.

  python design\\make_icon.py   ->  design\\dictator-icon.png (1024, transparent corners), design\\dictator.ico (16-256)
"""
import os

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
src = Image.open(os.path.join(HERE, "gemini", "dictator-gemini-a.png")).convert("RGB")
a = np.asarray(src).astype(int)
bg = a[8, 8]
diff = (a.max(axis=2) - a.min(axis=2)) > 45     # tile = saturated green/gold; the grey margin and its shadow are not
rows, cols = np.where(diff[:, :])
# the sparkle watermark sits bottom-right outside the tile: use the largest dense block (median-based bounds)
y0, y1 = np.percentile(rows, [0.5, 99.5]).astype(int)
x0, x1 = np.percentile(cols, [0.5, 99.5]).astype(int)
side = max(x1 - x0, y1 - y0)
cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
box = (cx - side // 2, cy - side // 2, cx + side // 2, cy + side // 2)
tile = src.crop(box).resize((1024, 1024), Image.LANCZOS).convert("RGBA")
# transparent outside the rounded square (supersampled mask for a smooth edge)
m = Image.new("L", (4096, 4096), 0)
ImageDraw.Draw(m).rounded_rectangle((6, 6, 4089, 4089), radius=int(4096 * 0.225), fill=255)
tile.putalpha(m.resize((1024, 1024), Image.LANCZOS))
tile.save(os.path.join(HERE, "dictator-icon.png"))
tile.save(os.path.join(HERE, "dictator.ico"), sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48),
                                                     (64, 64), (128, 128), (256, 256)])
print("box", box)
