"""Screenshots of the running Dictator for a status update: main window pages, the tray corner and the bar states.
    python tests\\shots.py OUTDIR
Needs the app running (it opens the window through `dictator.py open`). Bar states come from pill-demo (its own
process, no hooks). Times in file names are IST."""
import ctypes
import ctypes.wintypes as wt
import datetime as dt
import os
import subprocess
import sys
import time

from PIL import ImageGrab

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import window  # noqa: E402

ctypes.windll.shcore.SetProcessDpiAwareness(2)
u = ctypes.windll.user32
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "design", "shots")
os.makedirs(OUT, exist_ok=True)
stamp = dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y%m%d-%H%M")
PY = sys.executable


def rect(h):
    r = wt.RECT()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(h), 9, ctypes.byref(r), ctypes.sizeof(r))  # extended frame
    return r.left, r.top, r.right, r.bottom


def grab_window(page):
    subprocess.run([PY, os.path.join(ROOT, "dictator.py"), "open", page], timeout=30)
    h = None
    for _ in range(60):
        h = window.find_window()
        if h:
            break
        time.sleep(0.25)
    if not h:
        print("window not found")
        return
    window.focus(h)
    time.sleep(1.6)
    p = os.path.join(OUT, f"window-{page}-{stamp}.png")
    ImageGrab.grab(bbox=rect(h), all_screens=True).save(p)
    print(p)


for page in ("home", "notes", "settings"):
    grab_window(page)

# tray corner of the primary taskbar
sw, sh = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
p = os.path.join(OUT, f"tray-{stamp}.png")
ImageGrab.grab(bbox=(sw - 420, sh - 64, sw, sh)).save(p)
print(p)

for state in ("rest", "hold", "handsfree", "busy", "ok"):
    p = os.path.join(OUT, f"bar-{state}-{stamp}.png")
    subprocess.run([PY, os.path.join(ROOT, "dictator.py"), "pill-demo", state, "--shot", p], timeout=30)
    print(p)
