"""Dictator's icon: logo A exactly as Gemini drew it (picked 27 Nov 2026 23:35 IST; his words 23:53 IST: "the one
with the cuffs and all of those things. I wanted it that way"). Emerald tile, thin gold rim, white glove with the
index finger raised, gold braided cuff with two buttons. Every size is a clean high-quality downscale of that art
(Lanczos in one step from 1024 px, then a light unsharp mask on the small sizes), never nearest-neighbour.

    python icons.py                 builds design\\icon\\*.png, design\\dictator.ico and the tray icons
    import icons; icons.tray(16, dot="rec")    -> PIL image for the tray, with an optional state dot

Source art, in order of preference: design\\gemini\\logo-a-crisp.png (Gemini's crisper redraw of the same icon, if he
keeps it), else design\\gemini\\dictator-icon-gemini-crop.png (the original A, cropped to the tile).
"""
from __future__ import annotations

import io
import os
import struct

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "design", "icon")
SOURCES = [os.path.join(HERE, "design", "gemini", n) for n in ("logo-a-crisp.png", "dictator-icon-gemini-crop.png")]
DOTS = {"rec": (229, 72, 77), "busy": (227, 179, 65), "error": (255, 107, 94), "offline": None}
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
_master: Image.Image | None = None


def master() -> Image.Image:
    """The 1024 px art, transparent outside the rounded tile."""
    global _master
    if _master is None:
        src = next(p for p in SOURCES if os.path.exists(p))
        _master = Image.open(src).convert("RGBA").resize((1024, 1024), Image.LANCZOS)
    return _master


def tile_icon(px: int) -> Image.Image:
    im = master().resize((px, px), Image.LANCZOS, reducing_gap=None)
    if px <= 48:  # small sizes: a touch of sharpening so the finger and cuff keep their edges
        rgb = im.convert("RGB").filter(ImageFilter.UnsharpMask(radius=0.6, percent=60 if px <= 24 else 40,
                                                               threshold=0))
        rgb.putalpha(im.getchannel("A"))
        im = rgb
    return im


def tray(px: int, dark: bool = True, dot: str | None = None) -> Image.Image:
    """Tray icon: the same tile icon, with a state dot at the bottom right cut out with a 1 px gap ring
    (rec = red, busy = gold, error = coral, offline = hollow). `dark` is kept for callers; the tile reads on both."""
    if not dot:
        return tile_icon(px)
    SS = 8
    n = px * SS
    up = tile_icon(px).resize((n, n), Image.LANCZOS)
    u = px / 16 * SS
    r, ring = 3.2 * u, 1.0 * u
    cx = cy = n - r - 0.2 * u
    hole = Image.new("L", (n, n), 0)
    ImageDraw.Draw(hole).ellipse((cx - r - ring, cy - r - ring, cx + r + ring, cy + r + ring), fill=255)
    up.putalpha(ImageChops.subtract(up.getchannel("A"), hole))
    d = ImageDraw.Draw(up)
    col = DOTS[dot]
    if col is None:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(255, 255, 255, 255), width=int(round(1.3 * u)))
    else:
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col + (255,))
    return up.reduce(SS)


def write_ico(path: str, images: dict[int, Image.Image]) -> None:
    """A PNG-compressed .ico holding exactly these images (Pillow's own writer resamples a single image)."""
    sizes = sorted(images)
    blobs = []
    for s in sizes:
        b = io.BytesIO()
        images[s].save(b, "PNG")
        blobs.append(b.getvalue())
    off = 6 + 16 * len(sizes)
    dirs = b""
    for s, blob in zip(sizes, blobs):
        dirs += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(blob), off)
        off += len(blob)
    with open(path, "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, len(sizes)) + dirs + b"".join(blobs))


TRAY_SIZES = (16, 20, 24, 32, 40, 48)


def tray_ico(dark: bool = True, dot: str | None = None) -> str:
    path = os.path.join(OUT, f"tray{'-' + dot if dot else ''}.ico")
    if not os.path.exists(path):
        os.makedirs(OUT, exist_ok=True)
        write_ico(path, {s: tray(s, dark, dot) for s in TRAY_SIZES})
    return path


def build() -> None:
    os.makedirs(OUT, exist_ok=True)
    tiles = {s: tile_icon(s) for s in ICO_SIZES + (512,)}
    for s, im in tiles.items():
        im.save(os.path.join(OUT, f"dictator-{s}.png"))
    write_ico(os.path.join(HERE, "design", "dictator.ico"), {s: tiles[s] for s in ICO_SIZES})
    for dot in (None, *DOTS):
        write_ico(os.path.join(OUT, f"tray{'-' + dot if dot else ''}.ico"), {s: tray(s, True, dot) for s in TRAY_SIZES})
    master().save(os.path.join(HERE, "design", "dictator-icon.png"))
    print("built from", next(p for p in SOURCES if os.path.exists(p)))


if __name__ == "__main__":
    build()
