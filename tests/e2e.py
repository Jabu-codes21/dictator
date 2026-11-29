"""End-to-end test of Dictator on this PC.

Drives the real app with synthetic key presses (the app runs with --accept-injected) and a WAV file standing in for
the mic (--test-audio), into a separate target window. Uses a throwaway APPDATA so real history is untouched.
  python tests\\e2e.py            all scripted tests
  python tests\\e2e.py acoustic   also: real mic, the test WAV played through the speakers
"""
import ctypes
import os
import subprocess
import sys
import time
import winsound

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import dictator as A  # noqa: E402

RUN = os.path.join(HERE, "_run")
os.makedirs(RUN, exist_ok=True)
PY = sys.executable
results = []
STARTED = []  # every app instance, killed at the end even if a test stops early


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}  {detail}", flush=True)


class FocusLost(Exception):
    pass


def key(code, up=False):
    t = fg_title()
    if not up and not (t == "Dictator test target" or "Notepad" in t):  # never type into the person's own windows
        for c in (0xA5, 0xA2):
            A.send_keys([(c, True)], mark=0)
        raise FocusLost(f"focus moved to {t!r}; stopping")
    A.send_keys([(code, up)], mark=0)  # mark 0 = looks like any other injected key


def tap(code):
    key(code)
    time.sleep(0.04)
    key(code, True)
    time.sleep(0.04)


def start_app(wav=None):
    env = dict(os.environ, APPDATA=os.path.join(RUN, "appdata"),
               DICTATOR_CLOUD_ENV=os.path.join(os.environ["APPDATA"], "dictator", "cloud.env"),
               DICTATOR_TEST_ONLY_INTO="Dictator test target")
    args = [PY, os.path.join(ROOT, "dictator.py"), "run", "--accept-injected"]
    if wav:
        args += ["--test-audio", os.path.join(HERE, "audio", wav)]
    p = subprocess.Popen(args, env=env, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    STARTED.append(p)
    lines = []
    t0 = time.time()
    while time.time() - t0 < 60:
        ln = p.stderr.readline()
        lines.append(ln)
        if "hook installed" in ln:
            break
    import threading
    threading.Thread(target=lambda: [lines.append(x) for x in p.stderr], daemon=True).start()
    time.sleep(0.5)
    return p, lines


def start_target(tag):
    tf, kf = os.path.join(RUN, f"{tag}.txt"), os.path.join(RUN, f"{tag}.keys")
    p = subprocess.Popen([PY, os.path.join(HERE, "target_app.py"), tf, kf])
    time.sleep(1.5)
    return p, tf, kf


def read(path):
    try:
        return open(path, encoding="utf-8").read()
    except OSError:
        return ""


def wait_text(path, timeout=15, min_len=1):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = read(path)
        if len(s.strip()) >= min_len:
            time.sleep(0.6)
            return read(path)
        time.sleep(0.1)
    return read(path)


def fg_title():
    h = A.user32.GetForegroundWindow()
    b = ctypes.create_unicode_buffer(256)
    A.user32.GetWindowTextW(h, b, 256)
    return b.value


def test_hold():
    app, log = start_app("short.wav")
    tgt, tf, kf = start_target("hold")
    check("target window has focus", fg_title() == "Dictator test target", fg_title())
    A.clipboard_set_text("ORIGINAL-CLIP-123")
    t_up = None
    key(0xA5)                     # Right Alt down
    time.sleep(4.3)
    key(0xA5, True)               # release -> transcribe -> paste
    t_up = time.time()
    text = wait_text(tf)
    lat = time.time() - t_up
    check("hold-to-talk pastes the transcript", "brochure" in text.lower() and "friday" in text.lower(), repr(text))
    check("release-to-text latency", lat < 3.0, f"{lat:.2f}s (includes 0.6s settle in the test)")
    time.sleep(0.3)
    check("old clipboard restored after paste", A.clipboard_get_text() == "ORIGINAL-CLIP-123", repr(A.clipboard_get_text()))
    keys = read(kf).split()
    check("target never saw the Right Alt key", not any(k.startswith("Alt") for k in keys), str(keys[:8]))
    # a tap shorter than 0.3 s is ignored
    before = read(tf)
    key(0xA5)
    time.sleep(0.12)
    key(0xA5, True)
    time.sleep(2)
    check("tap < 0.3 s ignored", read(tf) == before)
    tgt.kill()
    app.kill()
    return "".join(log)


def test_handsfree():
    app, log = start_app("handsfree.wav")
    tgt, tf, kf = start_target("handsfree")
    key(0xA5)
    time.sleep(0.3)
    tap(0x20)                     # Space: hands-free
    key(0xA5, True)               # let go: recording must continue
    time.sleep(12)
    check("still recording after release (nothing pasted yet)", read(tf) == "")
    key(0xA5)
    tap(0x0D)                     # Right Alt + Enter ends it
    key(0xA5, True)
    text = wait_text(tf, 15)
    check("hands-free dictation pasted", "away from the keyboard" in text.lower(), repr(text[:90]))
    keys = read(kf).split()
    leaked = [k for k in keys if k.lower() in ("space", " ", "return") or k.startswith("Alt")]
    check("Space and Enter not leaked to the app", not leaked, str(leaked))
    check("no newline typed", "\n" not in text)
    # Esc cancels
    before = read(tf)
    key(0xA5)
    tap(0x20)
    key(0xA5, True)
    time.sleep(2)
    tap(0x1B)
    time.sleep(3)
    check("Esc cancels a hands-free recording", read(tf) == before)
    check("Esc not passed to the app", "Escape" not in read(kf).split())
    tgt.kill()
    app.kill()
    return "".join(log)


def test_notepad():
    app, log = start_app("filler.wav")
    np_ = subprocess.Popen(["notepad.exe"])
    time.sleep(2.5)
    title = fg_title()
    key(0xA5)
    time.sleep(5.3)
    key(0xA5, True)
    time.sleep(4)
    A.clipboard_set_text("")
    for down in (0xA2, 0x41):
        key(down)
    key(0x41, True)
    key(0xA2, True)                # Ctrl+A
    key(0xA2); key(0x43); key(0x43, True); key(0xA2, True)  # Ctrl+C
    time.sleep(0.6)
    got = A.clipboard_get_text() or ""
    check("pastes into Windows Notepad", "exam results" in got.lower(), f"{title!r}: {got!r}")
    check("filler words removed", not any(w in got.lower().split() for w in ("um,", "uh,", "um", "uh")), repr(got))
    np_.kill()
    app.kill()
    subprocess.run(["taskkill", "/IM", "notepad.exe", "/F"], capture_output=True)
    return "".join(log)


def test_acoustic():
    app, log = start_app(None)    # real microphone
    tgt, tf, kf = start_target("acoustic")
    key(0xA5)
    time.sleep(0.4)
    winsound.PlaySound(os.path.join(HERE, "audio", "short.wav"), winsound.SND_FILENAME)
    time.sleep(0.4)
    key(0xA5, True)
    text = wait_text(tf, 15)
    check("real mic (speaker->mic loop) transcribes", "friday" in text.lower() or "brochure" in text.lower(), repr(text))
    tgt.kill()
    app.kill()
    return "".join(log)


def middle_click():
    t = fg_title()
    if t != "Dictator test target":
        raise FocusLost(f"focus moved to {t!r}; stopping")
    for flag in (0x20, 0x40):  # MOUSEEVENTF_MIDDLEDOWN, MIDDLEUP
        inp = A.INPUT(type=0)
        inp.u.mi = A.MOUSEINPUT(0, 0, 0, flag, 0, 0)
        A.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(A.INPUT))
        time.sleep(0.05)


def test_mouse_toggle():
    """Settings can bind mouse buttons: here the wheel click (Mouse 3) turns hands-free on and off."""
    import json
    cfgp = os.path.join(RUN, "appdata", "dictator", "config.json")
    os.makedirs(os.path.dirname(cfgp), exist_ok=True)
    old = read(cfgp)
    cfg = json.loads(old) if old.strip() else {}
    cfg["handsfree_toggle"] = ["MOUSE3"]
    with open(cfgp, "w", encoding="utf-8") as f:
        f.write(json.dumps(cfg))
    try:
        app, log = start_app("handsfree.wav")
        tgt, tf, kf = start_target("mouse")
        middle_click()                # wheel click: hands-free on
        time.sleep(12)
        check("wheel click starts hands-free (nothing pasted yet)", read(tf) == "")
        middle_click()                # wheel click again: finish
        text = wait_text(tf, 15)
        check("second wheel click pastes the dictation", "away from the keyboard" in text.lower(), repr(text[:90]))
        tgt.kill()
        app.kill()
        return "".join(log)
    finally:
        if old:
            with open(cfgp, "w", encoding="utf-8") as f:
                f.write(old)
        elif os.path.exists(cfgp):
            os.remove(cfgp)


if __name__ == "__main__":
    logs = []
    tests = [test_hold, test_handsfree, test_mouse_toggle] + ([test_notepad] if "notepad" in sys.argv else []) + ([test_acoustic] if "acoustic" in sys.argv else [])
    for t in tests:
        try:
            logs.append(t())
        except FocusLost as e:
            check(t.__name__, False, str(e))
            subprocess.run(["taskkill", "/F", "/FI", "WINDOWTITLE eq Dictator test target"], capture_output=True)
            break
    for proc in STARTED:
        if proc.poll() is None:
            proc.kill()
    with open(os.path.join(RUN, "app-logs.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(logs))
    print(f"\n{sum(ok for _, ok, _ in results)}/{len(results)} passed")
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)
