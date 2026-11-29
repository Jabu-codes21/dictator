"""Clean Gemini's crisper redraw of logo A (27 Nov 2026 23:54 IST) into design\\gemini\\logo-a-crisp.png:
remove Gemini's sparkle mark (inpainted from the surrounding tile) and make the black corners transparent.

    python design\\prep_crisp.py
"""
import os

import cv2
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
src = os.path.join(HERE, "gemini", "logo-a-crisp-raw.png")
a = np.asarray(Image.open(src).convert("RGB")).copy()

# 1. sparkle watermark, bottom right inside the tile (found at about (905, 905) on the 1024 canvas)
mask = np.zeros(a.shape[:2], np.uint8)
cv2.circle(mask, (905, 905), 30, 255, -1)
a = cv2.inpaint(a, mask, 9, cv2.INPAINT_TELEA)

# 2. transparent outside the rounded tile: the tile's corner radius measures about 232 px (22.7%)
im = Image.fromarray(a).convert("RGBA")
SS = 4
m = Image.new("L", (1024 * SS, 1024 * SS), 0)
inset = 2 * SS
ImageDraw.Draw(m).rounded_rectangle((inset, inset, 1024 * SS - 1 - inset, 1024 * SS - 1 - inset),
                                    radius=230 * SS, fill=255)
im.putalpha(m.resize((1024, 1024), Image.LANCZOS))
out = os.path.join(HERE, "gemini", "logo-a-crisp.png")
im.save(out)
print(out)
