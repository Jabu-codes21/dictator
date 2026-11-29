"""Render SVG/HTML to PNG with headless Edge (no extra packages).

  python design\\render.py IN.svg|IN.html OUT.png [W H]
"""
import os
import subprocess
import sys

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def render(src: str, out: str, w: int = 256, h: int = 256) -> None:
    src, out = os.path.abspath(src), os.path.abspath(out)
    if src.endswith(".svg"):
        html = out + ".html"
        with open(html, "w", encoding="utf-8") as f:
            f.write(f'<html><body style="margin:0;background:transparent">'
                    f'<img src="file:///{src.replace(os.sep, "/")}" width="{w}" height="{h}"></body></html>')
        src = html
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--default-background-color=00000000",
                    f"--window-size={w},{h}", f"--screenshot={out}", "file:///" + src.replace(os.sep, "/")],
                   capture_output=True, timeout=60)
    if src.endswith(".png.html"):
        os.remove(src)


if __name__ == "__main__":
    a = sys.argv[1:]
    render(a[0], a[1], *(int(x) for x in a[2:4]))
