"""Review sheet: logo A at REAL size (1 screen pixel = 1 image pixel, no zoom) on light and dark Windows 11 taskbar
mocks, for the original Gemini art and Gemini's crisper redraw of it.

    python design\\icon_sheet.py  -> design\\icon\\review-real-size.png
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import icons  # noqa: E402

FONT = "C:/Windows/Fonts/segoeui.ttf"
VARIANTS = [("Gemini crisper A (in use)", os.path.join(HERE, "gemini", "logo-a-crisp.png")),
            ("Original A", os.path.join(HERE, "gemini", "dictator-icon-gemini-crop.png"))]


def font(px):
    return ImageFont.truetype(FONT, px)


def use(path):
    icons._master = Image.open(path).convert("RGBA").resize((1024, 1024), Image.LANCZOS)


def taskbar(dark: bool, w: int = 760) -> Image.Image:
    bg = (32, 32, 32) if dark else (238, 238, 238)
    fg = (255, 255, 255) if dark else (26, 26, 26)
    im = Image.new("RGBA", (w, 48), bg + (255,))
    d = ImageDraw.Draw(im)
    x = 300
    for i in range(4):
        if i == 2:
            im.alpha_composite(icons.tile_icon(24), (x + 8, 12))
            d.rounded_rectangle((x + 14, 43, x + 26, 45), radius=1, fill=(118, 185, 237))
        else:
            d.rounded_rectangle((x + 10, 14, x + 30, 34), radius=4, fill=(90, 90, 96) if dark else (170, 170, 176))
        x += 44
    tx = w - 190
    for dot in (None, "rec", "busy"):
        im.alpha_composite(icons.tray(16, dark, dot), (tx, 16))
        tx += 28
    d.text((w - 96, 9), "23:58", font=font(12), fill=fg)
    d.text((w - 104, 25), "27-11-2026", font=font(12), fill=fg)
    return im


def block(title: str) -> Image.Image:
    W = 820
    im = Image.new("RGBA", (W, 330), (250, 250, 250, 255))
    d = ImageDraw.Draw(im)
    d.text((20, 6), title, font=font(14), fill=(30, 30, 30))
    y = 30
    for dark in (False, True):
        im.alpha_composite(taskbar(dark), (20, y))
        y += 56
    for dark in (False, True):
        bg = (32, 32, 32, 255) if dark else (243, 243, 243, 255)
        strip = Image.new("RGBA", (W - 40, 86), bg)
        x = 14
        for s in (16, 20, 24, 32, 40, 48, 64):
            strip.alpha_composite(icons.tile_icon(s), (x, 6 + (64 - s)))
            ImageDraw.Draw(strip).text((x, 72), f"{s}", font=font(10),
                                       fill=(200, 200, 200) if dark else (90, 90, 90))
            x += s + 30
        strip.alpha_composite(icons.tile_icon(128).resize((80, 80), Image.LANCZOS), (x + 20, 3))
        im.alpha_composite(strip, (20, y))
        y += 92
    return im.crop((0, 0, W, y + 4))


def main():
    blocks = []
    for title, path in VARIANTS:
        use(path)
        blocks.append(block(title + ": real size, 24 px taskbar icon, 16 px tray (idle / recording / transcribing)"))
    H = sum(b.height for b in blocks)
    sheet = Image.new("RGBA", (blocks[0].width, H), (250, 250, 250, 255))
    y = 0
    for b in blocks:
        sheet.alpha_composite(b, (0, y))
        y += b.height
    out = os.path.join(HERE, "icon", "review-real-size.png")
    sheet.save(out)
    icons._master = None
    print(out)


if __name__ == "__main__":
    main()
