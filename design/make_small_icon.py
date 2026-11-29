"""Tray-size versions of logo A (16, 20, 24 px): the Gemini art turns to mush that small, so these are drawn as
simple original vector shapes in the same colours (emerald tile, white finger-up glove, gold cuff), then the .ico is
rebuilt: small sizes from these, 32 px and up from the Gemini art.

  python design\\make_small_icon.py
"""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
SS = 16


def small(px: int) -> Image.Image:
    u = px * SS / 16.0  # design on a 16-unit grid
    im = Image.new("RGBA", (px * SS, px * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, 16 * u - 1, 16 * u - 1), radius=3.6 * u, fill=(13, 102, 72, 255),
                        outline=(196, 160, 82, 255), width=int(0.6 * u))
    white = (250, 250, 247, 255)
    d.rounded_rectangle((6.2 * u, 2.2 * u, 8.6 * u, 9.5 * u), radius=1.2 * u, fill=white)    # raised index finger
    d.rounded_rectangle((5.0 * u, 7.0 * u, 11.2 * u, 11.9 * u), radius=1.6 * u, fill=white)  # fist
    d.line((8.9 * u, 8.3 * u, 8.9 * u, 11.0 * u), fill=(13, 102, 72, 255), width=int(0.45 * u))  # curled-finger crease
    d.rounded_rectangle((5.2 * u, 12.1 * u, 11.0 * u, 13.9 * u), radius=0.5 * u, fill=(222, 178, 82, 255))  # cuff
    return im.resize((px, px), Image.LANCZOS)


big = Image.open(os.path.join(HERE, "dictator-icon.png")).convert("RGBA")
imgs = {s: small(s) for s in (16, 20, 24)}
imgs.update({s: big.resize((s, s), Image.LANCZOS) for s in (32, 40, 48, 64, 128, 256)})
for s in (16, 24):
    imgs[s].save(os.path.join(HERE, f"dictator-{s}.png"))
order = sorted(imgs)
imgs[256].save(os.path.join(HERE, "dictator.ico"), sizes=[(s, s) for s in order],
               append_images=[imgs[s] for s in order if s != 256])
print("ico sizes", order)
