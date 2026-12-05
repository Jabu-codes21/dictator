"""Can auto-learning read Chromium text boxes (Chrome, Edge, Gmail, WhatsApp Web, Electron apps such as Claude)?
Opens tests\\uia_chromium.html in an Edge app window (it takes the focus for ~12 s, then closes), reads the focused
element as Dictator does, and checks a textarea and a rich-text (contenteditable) box both read and learn.

    python tests\\check_uia_chromium.py
"""
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="dictator-uiac-")
import dictator as D  # noqa: E402
import uia  # noqa: E402
import window as W  # noqa: E402

P = "I watched the cal mora video and joined fiver today."
edge = W.edge_path()
prof = tempfile.mkdtemp(prefix="dictator-edge-")
url = "file:///" + os.path.join(HERE, "uia_chromium.html").replace("\\", "/")
proc = subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={prof}", "--no-first-run", "--guest", "--disable-sync", "--no-default-browser-check",
                         "--force-renderer-accessibility", "--window-size=700,300"])
seen = []
try:
    r = uia.FocusReader()
    t0 = time.time()
    while time.time() - t0 < 12:
        got = r.read()
        if got and got["text"] and "video" in got["text"]:
            seen.append((round(time.time() - t0, 1), got["text"].strip()))
        time.sleep(0.5)
    r.close()
finally:
    proc.kill()
fails = 0


def check(name, ok, extra=""):
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + extra) if extra else ''}")


ta = [t for s, t in seen if s < 6]
ce = [t for s, t in seen if s >= 6.5]
check("textarea read", any("cal mora" in t for t in ta), repr(ta[:1]))
check("textarea fix learned", bool(ta) and D.learn_candidates(ta[0], ta[-1], P) == [("cal mora", "Kalmora"), ("fiver", "Fiverr")])
check("rich-text box read", any("cal mora" in t for t in ce), repr(ce[:1]))
check("rich-text fix learned", bool(ce) and D.learn_candidates(ce[0], ce[-1], P) == [("cal mora", "Kalmora"), ("fiver", "Fiverr")])
print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
