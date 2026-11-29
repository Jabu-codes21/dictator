"""Contact sheet: every bar state on all three docks (bottom | left | right), drawn by the real renderer (bar.py).

  python tests\\dock_stills.py OUT.png [--plain] [--scale 1.5]

Each cell is the bar's whole window over a tinted backdrop; the dashed line is the screen edge the dock sits on.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bar  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

KINDS = ["rest", "hover", "hold", "handsfree", "busy@0.2", "busy", "busy_long", "ok", "salute", "notice", "cancel",
         "error", "meeting", "prompt"]
LABEL = {"busy@0.2": "busy (round nose)", "busy": "busy (pointy)", "busy_long": "busy, 6 s"}


def sheet(out: str, theme: str = "dictator", scale: float = 1.0) -> str:
    f = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 15)
    fb = ImageFont.truetype(r"C:\Windows\Fonts\seguisb.ttf", 18)
    cells = {}
    for k in KINDS:
        if theme == "plain" and k == "salute":
            continue
        for d in bar.DOCKS:
            im = bar.Bar.still(k, theme=theme, scale=scale, dock=d, t=0.25 if k == "salute" else 1.0)
            bg = Image.new("RGBA", im.size, (52, 62, 84, 255))
            bg.alpha_composite(im)
            dr = ImageDraw.Draw(bg)
            # the screen edge this dock sits against
            if d == "bottom":
                y = int(bar.CAP_BOTTOM * scale + bar.SPEC["window"]["bottom_gap"] * scale)
                for x in range(0, bg.width, 8):
                    dr.line((x, y, x + 4, y), fill=(200, 205, 215, 255))
            else:
                ax = bar.anchor_in_window(d, scale)[0]
                x = int(ax - bar.DK["side_gap"] * scale) if d == "left" else int(ax + bar.DK["side_gap"] * scale)
                for y in range(0, bg.height, 8):
                    dr.line((x, y, x, y + 4), fill=(200, 205, 215, 255))
            cells[(k, d)] = bg
    kinds = [k for k in KINDS if (k, "bottom") in cells]
    cw = {d: max(cells[(k, d)].width for k in kinds) for d in bar.DOCKS}
    rh = {k: max(cells[(k, d)].height for d in bar.DOCKS) for k in kinds}
    lw, gap, top = 150, 16, 44
    W = lw + sum(cw.values()) + gap * 4
    H = top + sum(rh[k] + gap for k in kinds) + gap
    s = Image.new("RGBA", (W, H), (240, 238, 232, 255))
    d0 = ImageDraw.Draw(s)
    x = lw + gap
    for d in bar.DOCKS:
        d0.text((x, 12), d, font=fb, fill=(30, 30, 30))
        x += cw[d] + gap
    y = top
    for k in kinds:
        d0.text((12, y + rh[k] // 2 - 10), LABEL.get(k, k), font=f, fill=(40, 40, 40))
        x = lw + gap
        for d in bar.DOCKS:
            im = cells[(k, d)]
            s.alpha_composite(im, (x, y + (rh[k] - im.height) // 2))
            x += cw[d] + gap
        y += rh[k] + gap
    s.convert("RGB").save(out)
    return out


if __name__ == "__main__":
    out = sys.argv[1]
    theme = "plain" if "--plain" in sys.argv else "dictator"
    scale = float(sys.argv[sys.argv.index("--scale") + 1]) if "--scale" in sys.argv else 1.0
    print(sheet(out, theme, scale))
