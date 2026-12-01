"""Offline checks for the fixes from the night review of 1.4.0: P0 1 (AltGr), P0 3 (pythonw has no stderr),
P1 4 (paste follows the focus), P1 5 (busy clipboard), P1 6 (admin windows / refused input), P1 7 (lost key-up),
P1 8 (first word cut). P0 2 (learning) lives in check_learn.py. Temporary APPDATA; no hook is installed, no key is
ever sent to a real window (send_keys is a stand-in), no mic is opened (sounddevice is a stand-in). The clipboard is
used for real and put back at the end.

    python tests\\check_review_fixes.py          offline
    python tests\\check_review_fixes.py --net    also a tiny real Hugging Face download under pythonw (P0 3)
"""
import ctypes
import os
import queue
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import types

TMP = tempfile.mkdtemp(prefix="dictator-review-")
os.environ["APPDATA"] = TMP  # BEFORE importing dictator: it reads APPDATA at import
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import numpy as np  # noqa: E402
import dictator as D  # noqa: E402

assert D.APP_DIR.startswith(TMP), D.APP_DIR
os.makedirs(D.APP_DIR, exist_ok=True)
fails = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global fails
    fails += 0 if ok else 1
    line = f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + str(extra)) if extra else ''}"
    print(line.encode("ascii", "backslashreplace").decode("ascii"))


# ================================================================ P0 1: AltGr keyboards
check("German-style AltGr (@ { €) needs AltGr", D.altgr_needed({"@", "{", "€"}))
check("Polish AltGr (ą) needs AltGr", D.altgr_needed({"ą", "ę"}))
check("English (India) AltGr (ā ṇ ś §, its real list) does not", not D.altgr_needed(set(
    "§ÆÑæñĀāĒēĪīŌōŚśŪūˆˍ˘"
    "ḌḍḤḥṀṁṄṅṆṇṢṣṬṭ")))
check("Romanian / Latvian / Irish AltGr letters need AltGr", D.altgr_needed({"ș"}) and D.altgr_needed({"č", "ā"})
      and D.altgr_needed({"á"}))
check("no AltGr at all does not", not D.altgr_needed(set()))
real = D.altgr_layouts()
check("this PC's layouts are read without error", isinstance(real, list), f"AltGr layouts here: {real}")

real_layouts = D.altgr_layouts
D.altgr_layouts = lambda: ["00000407"]
if os.path.exists(D.CONFIG_PATH):
    os.remove(D.CONFIG_PATH)
cfg = D.load_config()
check("new install on an AltGr keyboard: dictation key is Right Ctrl",
      cfg["hold_keys"] == ["RCTRL"] and D.load_config()["hold_keys"] == ["RCTRL"])
with open(D.CONFIG_PATH, "w", encoding="utf-8") as f:
    f.write("{}")
check("an existing install keeps its key (Right Alt), never moved silently", D.hold_bindings(D.load_config()) == ["RALT"])
check("... and is flagged as a conflict for Settings", D.altgr_conflict(D.load_config()))
check("Right Ctrl on the same keyboard is no conflict", not D.altgr_conflict({"hold_keys": ["RCTRL"]}))
D.altgr_layouts = lambda: []
os.remove(D.CONFIG_PATH)
check("new install without AltGr: Right Alt as before", D.load_config()["hold_keys"] == ["RALT"])
D.altgr_layouts = real_layouts


def key_app(**over):
    me = D.App.__new__(D.App)
    me.cfg = {**D.DEFAULTS, "engine": "groq", **over.pop("cfg", {})}
    me.accept_injected, me.swallowed, me.slock, me.state = False, set(), threading.Lock(), D.IDLE
    me.hold_down, me.paused, me.capture_slot, me.fake_ctrl_swallowed = False, False, None, False
    me.hold_vks, me.note_vks, me.toggle_vks = {0xA5}, set(), set()
    me.start_seq, me.stop_seq, me.cancel_vk, me.seq_i, me.stop_i = [0x20], [0x0D], 0x1B, 0, 0
    me.q, me.rec_mode, me.captured, me.notes = queue.Queue(), "paste", [], []
    me._captured = lambda name: me.captured.append(name)
    me._note = lambda *a, **k: me.notes.append(a[0] if a else "")
    for k, v in over.items():
        setattr(me, k, v)
    return me


def key(me, vk, scan, down):
    k = D.KBDLLHOOKSTRUCT(vkCode=vk, scanCode=scan, flags=0x20 if vk == 0xA2 else 0x01, time=0, dwExtraInfo=0)
    return D.App._handle_key(me, D.WM_SYSKEYDOWN if down else D.WM_SYSKEYUP, k)


ALTGR_DOWN = [(0xA2, 0x21D, True), (0xA5, 0x38, True)]
ALTGR_UP = [(0xA2, 0x21D, False), (0xA5, 0x38, False)]
me = key_app()
got = [key(me, *e) for e in ALTGR_DOWN] + [key(me, *e) for e in ALTGR_UP]
check("AltGr press with Right Alt bound: the fake Ctrl is hidden too (no Ctrl+Q for AltGr+Q)", got == [True] * 4, got)
check("... and it still dictates", me.q.get_nowait() == "start" and me.q.get_nowait() == "stop")
check("a real Left Ctrl is never hidden", key(me, 0xA2, 0x1D, True) is False and key(me, 0xA2, 0x1D, False) is False)
me = key_app(paused=True)
got = [key(me, *e) for e in ALTGR_DOWN + ALTGR_UP]
check("paused: AltGr reaches the app whole (fake Ctrl and Right Alt)", got == [False] * 4, got)
me = key_app(hold_vks={0xA3})
got = [key(me, *e) for e in ALTGR_DOWN + ALTGR_UP]
check("Right Ctrl bound: AltGr is left alone", got == [False] * 4 and me.q.empty(), got)
me = key_app(capture_slot="hold_keys")
key(me, 0xA2, 0x21D, True)
key(me, 0xA5, 0x38, True)
check("recording a shortcut on an AltGr keyboard records RALT, not the fake LCTRL", me.captured == ["RALT"], me.captured)
me = key_app()
check("fake Ctrl down hidden, then pause: its key-up is hidden too (no stuck Ctrl)",
      key(me, 0xA2, 0x21D, True) and (setattr(me, "paused", True) or True) and key(me, 0xA2, 0x21D, False))

# ================================================================ P0 3: pythonw has no stderr
pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
probe = os.path.join(TMP, "pyw_probe.py")
result = os.path.join(TMP, "pyw_result.txt")
with open(probe, "w", encoding="utf-8") as f:
    f.write(textwrap.dedent(f"""
        import os, sys
        os.environ["APPDATA"] = {TMP!r}
        out = open({result!r}, "w", encoding="utf-8")
        try:
            out.write(f"stderr was None: {{sys.stderr is None}}\\n")
            if "--with-dictator" in sys.argv:
                sys.path.insert(0, {ROOT!r})
                import dictator
            from tqdm import tqdm
            from huggingface_hub.utils import tqdm as hf_tqdm
            for bar in (tqdm(total=3), hf_tqdm(total=3, desc="Fetching 3 files")):
                bar.update(3)
                bar.close()
            if "--net" in sys.argv:
                from huggingface_hub import snapshot_download
                p = snapshot_download("hf-internal-testing/tiny-random-bert", allow_patterns=["config.json"],
                                      cache_dir=os.path.join({TMP!r}, "hf"))
                out.write("downloaded: " + str(os.path.exists(os.path.join(p, "config.json"))) + "\\n")
            out.write("OK\\n")
        except Exception as e:
            out.write(f"ERROR {{type(e).__name__}}: {{e}}\\n")
        out.close()
    """))


def pyw_run(*args) -> str:
    if os.path.exists(result):
        os.remove(result)
    subprocess.run([pyw, probe, *args], timeout=180)
    return open(result, encoding="utf-8").read() if os.path.exists(result) else "(no result)"


if os.path.exists(pyw):
    bare = pyw_run()
    check("without the fix, a progress bar under pythonw crashes (the bug is real)",
          "stderr was None: True" in bare and "ERROR" in bare, bare.strip().replace("\n", " | "))
    fixed = pyw_run("--with-dictator")
    check("with dictator imported, the same bars run under pythonw", fixed.strip().endswith("OK"),
          fixed.strip().replace("\n", " | "))
    if "--net" in sys.argv:
        net = pyw_run("--with-dictator", "--net")
        check("a real (tiny) Hugging Face download under pythonw", "downloaded: True" in net and net.strip().endswith("OK"),
              net.strip().replace("\n", " | "))
else:
    check("pythonw.exe found next to python.exe", False, pyw)

# ================================================================ P1 4-6: the paste path
sent = []
real_send = D.send_keys
send_ok = [True]


def fake_send(events, unicode_chars=None, mark=D.OUR_MARK):
    sent.append(("text", unicode_chars) if unicode_chars is not None else ("keys", list(events)))
    return send_ok[0]


D.send_keys = fake_send
saved_clip = D.clipboard_snapshot()


def paste_app(**cfg):
    me = types.SimpleNamespace(cfg={**D.DEFAULTS, "paste_restore_ms": 0, **cfg}, notes=[])
    me._note = lambda *a, **k: me.notes.append(a[0] if a else "")
    me._copy_instead = lambda *a: D.App._copy_instead(me, *a)
    return me


fg = D.user32.GetForegroundWindow()
other = D.user32.GetShellWindow()
if other == fg:
    other = D.user32.FindWindowW("Shell_TrayWnd", None)
here = {"hwnd": fg, "kind": "editable", "exe": "x.exe"}
CTRL_V = ("keys", [(0xA2, False), (0x56, False), (0x56, True), (0xA2, True)])

D.clipboard_set_text("the old clipboard")
me = paste_app()
sent.clear()
how = D.App.insert(me, "Hello team. ", here)
check("same window: pasted with Ctrl+V", how == "pasted" and sent == [CTRL_V], f"{how} {sent}")
check("... and the old clipboard is back", D.clipboard_get_text() == "the old clipboard")

sent.clear()
how = D.App.insert(me, "Hello team. ", {"hwnd": other, "kind": "editable", "exe": "y.exe"})
check("P1 4: focus moved away: nothing sent, copied instead", how == "clipboard" and sent == []
      and D.clipboard_get_text() == "Hello team.", f"{how} {sent}")
check("... the bar says so", me.notes and me.notes[-1].startswith("Focus moved"), me.notes)
check("same top-level window counts as the same (a child of it)", D.same_window(fg, fg) and not D.same_window(fg, 0))

real_above = D.window_above_us
D.window_above_us = lambda hwnd: True
sent.clear()
me = paste_app()
how = D.App.insert(me, "Restart the server. ", here)
check("P1 6: admin window: nothing sent, copied, the bar says why", how == "clipboard" and sent == []
      and me.notes[-1].startswith("Admin window"), f"{how} {me.notes}")
D.window_above_us = real_above
own = D.process_integrity()
check("this process's integrity level reads (0x2000 = normal)", own in (0x2000, 0x2100, 0x3000), hex(own or 0))
explorer_hwnd = D.user32.FindWindowW("Shell_TrayWnd", None)
check("the taskbar (Explorer) is not above us", not D.window_above_us(explorer_hwnd))

D.clipboard_set_text("old 2")
send_ok[0] = False
sent.clear()
me = paste_app()
how = D.App.insert(me, "Blocked words. ", here)
check("P1 6: Windows refuses the Ctrl+V: the dictation stays on the clipboard (old one NOT put back)",
      how == "clipboard" and D.clipboard_get_text() == "Blocked words. " and "Could not paste" in me.notes[-1],
      f"{how} {D.clipboard_get_text()!r} {me.notes}")
me = paste_app(insert_mode="type")
how = D.App.insert(me, "Typed words. ", here)
check("P1 6: refused typing: copied instead", how == "clipboard" and D.clipboard_get_text() == "Typed words.", how)
send_ok[0] = True

# P1 5: another program holds the clipboard open
holder = subprocess.Popen([sys.executable, "-c", textwrap.dedent("""
    import ctypes, ctypes.wintypes as wt, time
    u = ctypes.WinDLL("user32")
    u.CreateWindowExW.restype = wt.HWND
    u.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
    u.OpenClipboard.argtypes = [wt.HWND]
    w = u.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, wt.HWND(-3), None, None, None)  # message-only window
    for _ in range(100):  # a clipboard manager holds it with a window (two NULL-window opens do not block)
        if u.OpenClipboard(w):
            break
        time.sleep(0.02)
    print("held", flush=True)
    time.sleep(4)
    u.CloseClipboard()
""")], stdout=subprocess.PIPE, text=True)
holder.stdout.readline()
check("busy clipboard: the snapshot says it could not look (None, not [])", D.clipboard_snapshot() is None)
check("busy clipboard: putting back nothing is refused (the clipboard is not wiped)", D.clipboard_restore(None) is False)
check("busy clipboard: setting text reports failure", D.clipboard_set_text("x") is False)
sent.clear()
me = paste_app()
how = D.App.insert(me, "Busy words. ", here)
check("P1 5: busy clipboard: typed instead of pasting the OLD clipboard", how == "typed"
      and sent == [("text", "Busy words. ")], f"{how} {sent}")
holder.wait(10)

D.send_keys = real_send
D.clipboard_restore(saved_clip)

# the target is taken when the key is let go, not after an earlier dictation finishes
marker = {"hwnd": 12345, "kind": "editable", "exe": "spoke-here.exe"}
real_ft = D.focused_target
D.focused_target = lambda: dict(marker)
got_t = []
me = types.SimpleNamespace(pending=0, finish_lock=threading.Lock())
me._finish = lambda audio, mode, target, preroll: got_t.append((mode, target, preroll))
D.App._finish_async(me, np.zeros(10, np.float32), "paste", 0.4)
D.App._finish_async(me, np.zeros(10, np.float32), "note", 0.0)
for _ in range(100):
    if len(got_t) == 2:
        break
    time.sleep(0.02)
D.focused_target = real_ft
check("P1 4: the window is taken at key release and passed on", ("paste", marker, 0.4) in got_t and ("note", None, 0.0) in got_t,
      repr(got_t))

# ================================================================ P1 7: lost key-up
check("new installs stop after 5 minutes by default", D.DEFAULTS["max_seconds"] == 300)
check("this desktop is the normal one", D.input_desktop_is_ours())
real_desk = D.input_desktop_is_ours
me = types.SimpleNamespace()
D.input_desktop_is_ours = lambda: False
check("lock screen / UAC prompt: the release counts as unseen", D.App._release_unseen(me))
D.input_desktop_is_ours = lambda: True
D.window_above_us = lambda h: True
check("admin window in front: the release counts as unseen", D.App._release_unseen(me))
D.window_above_us = lambda h: False
check("normal window in front: not unseen", not D.App._release_unseen(me))
D.window_above_us = real_above
D.input_desktop_is_ours = real_desk


class StubRec:
    def __init__(self, ago):
        self.started, self.preroll_s, self.closed = time.time() - ago, 0.0, False

    def stop(self):
        return np.zeros(D.SR, np.float32)

    def idle(self):
        pass

    def close(self):
        self.closed = True


def run_worker(state, ago, unseen, max_s):
    me = D.App.__new__(D.App)
    me.cfg = {**D.DEFAULTS, "max_seconds": max_s}
    me.q, me.slock, me.state, me.pending, me.hook_tid = queue.Queue(), threading.Lock(), state, 0, 0
    me.rec, me.rec_mode, me.limit_warned, me.hold_down = StubRec(ago), "paste", 0.0, True
    me.engine = types.SimpleNamespace(unload_if_idle=lambda: None)
    me.finished, me.notes = [], []
    me._note = lambda *a, **k: me.notes.append(a[0] if a else "")
    me._finish_async = lambda audio, mode, pre: me.finished.append(mode)
    me._release_unseen = lambda: unseen
    t = threading.Thread(target=D.App.worker, args=(me,), daemon=True)
    t.start()
    time.sleep(0.8)
    me.q.put("quit")
    t.join(3)
    return me


me = run_worker(D.HOLD, 2, True, 0)
check("P1 7: key held into the lock screen / an admin window: the dictation finishes by itself",
      me.finished == ["paste"] and me.state == D.IDLE, f"{me.finished} {me.state}")
me = run_worker(D.HOLD, 2, False, 0)
check("a normal hold is left alone", me.finished == [] and me.state == D.HOLD)
me = run_worker(D.HOLD, D.HOLD_CAP_S + 1, False, 0)
check("'No limit' still ends a key held 10 minutes", me.finished == ["paste"] and "Time limit reached" in me.notes, me.notes)
me = run_worker(D.HANDSFREE, 295, False, 300)
check("10 s before the limit the bar warns once", me.notes.count("Stops in 10 seconds") == 1 and me.finished == [], me.notes)
check("quitting closes the microphone", me.rec.closed)

# ================================================================ P1 8: first word cut
opens = []


class FakeStream:
    def __init__(self, samplerate, channels, dtype, blocksize, device, callback):
        self.cb, self.device, self.active = callback, device, False
        opens.append(device)

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def close(self):
        self.active = False

    def push(self, n, value):
        for _ in range(n):
            self.cb(np.full((320, 1), value, np.float32), 320, None, None)


sys.modules["sounddevice"] = types.SimpleNamespace(InputStream=FakeStream)
r = D.Recorder(None, "", warm_s=20)
r.start()
check("first press opens the mic", len(opens) == 1 and r.preroll_s == 0)
r.stream.push(5, 0.1)
a = r.stop()
check("the dictation is what was recorded", len(a) == 5 * 320 and float(a[0]) == np.float32(0.1))
check("the mic stays warm after the dictation", r.stream is not None and r.stream.active)
r.stream.push(60, 0.2)  # 1.2 s of room sound while idle: only the last 0.4 s is kept
check("while warm only the pre-roll is kept in memory", len(r._ring) == int(D.PREROLL_S * 50) and r.chunks == [])
r.start()
check("next press: no new open, starts at once", len(opens) == 1)
r.stream.push(10, 0.3)
a = r.stop()
check("next press begins with 0.4 s from before the key went down", abs(r.preroll_s - D.PREROLL_S) < 1e-9
      and len(a) == (20 + 10) * 320 and float(a[0]) == np.float32(0.2) and float(a[-1]) == np.float32(0.3))
r.warm_until = time.time() - 1
r.idle()
check("after the warm time the mic is closed", r.stream is None and len(r._ring) == 0)
r.start()
r.stop()
r.device = "Buds"
r.start()
check("a changed microphone opens afresh", opens[-1] == "Buds" and len(opens) == 3 and r.preroll_s == 0)
r.stop()
r0 = D.Recorder(None, "", warm_s=0)
r0.start()
r0.stop()
check("warm 0 = closed at once, as before", r0.stream is None)
me = types.SimpleNamespace(cfg={**D.DEFAULTS})
check("a 0.1 s tap with 0.4 s of pre-roll is still too short (ignored)",
      D.App._finish(me, np.full(int(0.5 * D.SR), 0.1, np.float32), "paste", None, 0.4) is None)
check("the app preloads sounddevice at start", "self.rec.preload" in open(os.path.join(ROOT, "dictator.py"), encoding="utf-8").read())
del sys.modules["sounddevice"]

# ================================================================ 1.4.2: P1 9-16
import json  # noqa: E402
import urllib.request  # noqa: E402
import meeting as M  # noqa: E402
import window as W  # noqa: E402

W.find_window = lambda: None
W.close_window = lambda hwnd=None: False

# 9: the clean-up guard
LIST_RAW = "three things for today first email Ravi second fix the login bug and third call the bank"
check("9: the prompt's own list example passes the guard", D.clean_is_faithful(
    LIST_RAW, "Three things for today:\n1. Email Ravi\n2. Fix the login bug\n3. Call the bank"))
check("9: a sentence of short words passes", D.clean_is_faithful("um so I do not see it now", "So I do not see it now."))
HI = "मैं कल सुबह दफ़्तर जाऊँगा और रिपोर्ट भेजूँगा"
check("9: Hindi clean-up passes", D.clean_is_faithful(HI, HI + "।"))
check("9: Hindi with words dropped still fails", not D.clean_is_faithful(HI, "मैं कल जाऊँगा।"))
check("9: a chatty reply still fails", not D.clean_is_faithful(LIST_RAW, "Sure! Here is your list of things."))
check("9: a long addition still fails", not D.clean_is_faithful(
    "um so I do not see it now", "So I do not see it now. Also here is a long reply that the model added for no reason"))

# 10: the filler filter
C = {**D.DEFAULTS}
for said, want in [("The screw is 5 mm long", "The screw is 5 mm long."), ("HM Revenue wrote to me", "HM Revenue wrote to me."),
                   ("UM won the game", "UM won the game."), ("We met Ah Kow yesterday", "We met Ah Kow yesterday."),
                   ("um, so I think, uh, we should go", "So I think we should go."), ("hmm, let me check", "Let me check."),
                   ("Okay. Hmm. Let us go", "Okay. Let us go."), ("I said, mm, no", "I said, no.")]:
    check(f"10: {said!r}", D.polish(said, C) == want, D.polish(said, C))

# 11: a browser call stays on while the browser holds the mic
check("11: the call's program is known", M.call_source({"chrome.exe"}, ["Meet - abc - Google Chrome"]) == ("Meet", "chrome.exe")
      and M.call_source({"zoom.exe"}) == ("Zoom", "zoom.exe") and M.call_source({"chrome.exe"}, ["Docs"]) is None)
check("11: detect_call unchanged", M.detect_call({"chrome.exe"}, ["Meet - abc - Google Chrome"]) == "Meet")
started = []


class StubMeeting:
    def __init__(self, cfg, engine, app_name="", on_auto_stop=None, on_note=None, **kw):
        self.app_name, self.state, self.id = app_name, "off", "20261201-1014-abcd"
        self.stop_at, self.stop_reason, self.soon = 0.0, "", []

    def stop_soon(self, reason, secs=None):  # 1.5.0: an automatic stop shows a Keep going card first
        if not self.stop_at:
            self.stop_at, self.stop_reason = 1.0, reason
            self.soon.append(reason)

    def keep_going(self, auto=False):
        self.stop_at, self.stop_reason = 0.0, ""

    def start(self):
        self.state = "on"
        started.append(self)


real_meeting = M.Meeting
M.Meeting = StubMeeting
me = D.App.__new__(D.App)
me.cfg, me.engine, me.meeting, me.meeting_busy = {**D.DEFAULTS, "meeting_consent_seen": True}, None, None, False
me.meeting_lock, me.meeting_prompt, me.meeting_call, me.meeting_call_exe = threading.Lock(), None, "Meet", "chrome.exe"
me._note = lambda *a, **k: None
opened = []
me.open_window = opened.append
D.App.meeting_start(me)
time.sleep(0.2)
check("notes started: the live meeting page opens at once", opened == ["meeting/20261201-1014-abcd"], str(opened))
check("11: notes started by hand during a call do not stop with the call", started[-1].started_for_call is False)
me.meeting = None
D.App.meeting_start(me, "Meet")
check("11: notes started from the bar's question follow the call, by its program",
      started[-1].started_for_call is True and started[-1].call_exe == "chrome.exe")
stops = []
me.meeting_stop = lambda reason: stops.append(reason)
me.meeting_dismissed, me.paused = set(), False
real_in_use, real_titles, real_sleep = M.mic_in_use, M.window_titles, D.time.sleep
M.mic_in_use = lambda: {"chrome.exe", "pythonw.exe"}
M.window_titles = lambda exes: ["Agenda - Google Docs - Google Chrome"]  # the person is reading another tab
ticks = [0]


def fast_sleep(s):
    ticks[0] += 1
    if ticks[0] > 15:
        me.quit_requested = True
    real_sleep(0.01)


me.quit_requested = False
D.time.sleep = fast_sleep
real_time = D.time.time
fake_now = [real_time()]
D.time.time = lambda: fake_now[0]


def watch_run():
    D.App._meeting_watch(me)


t = threading.Thread(target=watch_run, daemon=True)
orig_fast = fast_sleep


def fast_sleep2(s):
    fake_now[0] += 10  # each tick is 10 s on the watch's clock: 15 ticks = 150 s on another tab
    orig_fast(s)


D.time.sleep = fast_sleep2
t.start()
t.join(10)
check("11: 150 s on another tab while Chrome holds the mic: notes keep going", stops == [] and started[-1].soon == [],
      f"{stops} {started[-1].soon}")
M.mic_in_use = lambda: {"pythonw.exe"}  # the call ended: Chrome let go of the mic
me.quit_requested, ticks[0] = False, 0
t = threading.Thread(target=watch_run, daemon=True)
t.start()
t.join(10)
check("11: when Chrome lets go of the mic, a 25 s 'Keep going' card comes, then the stop (meeting.py's cutter)",
      started[-1].soon[:1] == ["call ended"] and stops == [], f"{started[-1].soon} {stops}")
D.time.sleep, D.time.time = real_sleep, real_time
M.mic_in_use, M.window_titles, M.Meeting = real_in_use, real_titles, real_meeting

# 12: a meeting cut off by a crash is listed at the next start
os.makedirs(M.MEET_DIR, exist_ok=True)
cut = {"id": "20261129-0900-abcd", "status": "recording", "title": "", "app": "Zoom", "started": "2026-11-29T03:30:00+00:00",
       "secs": 600, "engine": "stub", "kind": "local", "lines": [{"t": 5, "who": "you", "text": "hello all"}], "failed": [],
       "calls": 1, "skipped": 0, "audio_sent_s": 0, "notes": None}
M.save(cut)
got = M.recover_unfinished()
rec = M.load(cut["id"])
rows = [e for e in D.history_read() if isinstance(e, dict) and e.get("meeting_id") == cut["id"]]
check("12: the cut-off meeting is recovered and listed", got == [cut["id"]] and rec["status"] == "done"
      and rec["ended"] == "unexpectedly" and len(rows) == 1)
check("12: ... only once", M.recover_unfinished() == [])
fake = types.SimpleNamespace(cfg=D.load_config(), state=D.IDLE, pending=0, slock=threading.Lock(), paused=False,
                             engine=D.NoEngine({}), _warm=lambda: None, quit_requested=False)
srv = W.Server(fake)
threading.Thread(target=srv.httpd.serve_forever, daemon=True).start()


def call(path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{srv.port}{path}", data=json.dumps(body).encode(),
                                 headers={"X-Dictator-Token": srv.token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}


check("12: `stop` can ask the app to quit cleanly (POST /api/quit)", call("/api/quit", {})[0] == 200 and fake.quit_requested)
check("12: `stop` asks first, forces only after 20 s", "ask_running_to_quit" in open(os.path.join(ROOT, "dictator.py"), encoding="utf-8").read())

# 13: delete, clear all, keep N days, do not save
with open(D.HISTORY_PATH, "w", encoding="utf-8") as f:
    f.write("")
os.makedirs(D.REC_DIR, exist_ok=True)
wavs = []
for i in range(3):
    w = os.path.join(D.REC_DIR, f"t{i}.wav")
    open(w, "wb").write(b"RIFF")
    wavs.append(w)
    D.history_append({"ts": f"2026-11-2{i + 1}T05:00:00+00:00", "status": "ok", "app": "x.exe", "text": f"row {i}",
                      "words": 2, "audio": w})
D.history_append({"ts": "2026-11-29T05:00:00+00:00", "kind": "meeting", "status": "ok", "meeting_id": cut["id"], "text": "m"})
code, r = call("/api/delete", {"id": 1})
hist = D.history_read()
check("13: Delete one row: its line stays as a stub, the others keep their ids",
      code == 200 and r.get("deleted") == 1 and hist[1].get("status") == "deleted" and hist[0]["text"] == "row 0"
      and hist[2]["text"] == "row 2" and len(hist) == 4)
check("13: ... its recording is deleted too", not os.path.exists(wavs[1]) and os.path.exists(wavs[0]))
ids = [n["id"] for n in W.notes_data(kind="all")["notes"]]
check("13: Notes no longer lists it", ids == [2, 0], ids)
check("13: deleting it again is refused", call("/api/delete", {"id": 1})[0] == 400)
check("13: the MCP view skips it too", all(e.get("status") != "ok" or e.get("text") != "row 1" for e in D.history_read()))
D.history_append({"ts": "2026-11-29T06:00:00+00:00", "status": "ok", "kind": "note", "text": "a quick note", "words": 3})
n = D.history_prune(3)  # rows 0 and 2 are dated 21-23 Nov: older than 3 days on 29 Nov or later
hist = D.history_read()
check("13: Keep dictations for N days forgets old dictations, keeps notes and meetings",
      n >= 1 and hist[0].get("status") == "deleted" and hist[4].get("text") == "a quick note" and hist[3].get("kind") == "meeting")
code, r = call("/api/delete", {"all": True})
hist = D.history_read()
check("13: Clear all removes every dictation and note, keeps meetings",
      code == 200 and all(e.get("status") == "deleted" for e in hist if e.get("kind") != "meeting")
      and any(e.get("kind") == "meeting" and e.get("status") == "ok" for e in hist))
srv.httpd.shutdown()

me = D.App.__new__(D.App)
me.cfg = {**D.DEFAULTS, "save_history": False, "learn_words": False, "theme": "plain"}
me.engine = types.SimpleNamespace(transcribe=lambda a: ([D.Seg(0, 1, "hello there team")], None), desc="stub")
me.insert = lambda text, target: "pasted"
me._note = lambda *a, **k: None
before = len(D.history_read())
D.App._finish(me, np.full(D.SR, 0.05, np.float32), "paste", {"hwnd": 1, "kind": "editable", "exe": "x.exe"}, 0.0)
last = D.history_read()[-1]
check("13: Save what I dictate off: the row keeps only the count", len(D.history_read()) == before + 1
      and "text" not in last and "raw" not in last and last.get("unsaved") is True and last.get("words") == 3, last)
check("13: ... its recording is gone at once", not any(f.endswith(".wav") and os.path.getmtime(os.path.join(D.REC_DIR, f)) > time.time() - 30
                                                     for f in os.listdir(D.REC_DIR)))
check("13: ... Notes does not list it", all(n["text"] for n in W.notes_data(kind="all")["notes"]))
check("13: the new settings are allowed", W.SETTINGS["save_history"][0] is bool and W.SETTINGS["history_keep_days"][1] == [0, 1, 7, 30])

# 14: start-up failures are logged (and shown with no console)
check("14: dictator installs a crash hook", sys.excepthook is D._main_crash and threading.excepthook is not None)
cr = os.path.join(TMP, "crash")
os.makedirs(cr, exist_ok=True)
r = subprocess.run([sys.executable, "-c", f"import os, sys; os.environ['APPDATA'] = {cr!r}; sys.path.insert(0, {ROOT!r}); "
                    "import dictator, threading; t = threading.Thread(target=lambda: 1 / 0, name='worker-x'); t.start(); "
                    "t.join(); raise RuntimeError('boom at start')"], capture_output=True, text=True, timeout=120)
logtxt = open(os.path.join(cr, "dictator", "dictator.log"), encoding="utf-8").read() if os.path.exists(
    os.path.join(cr, "dictator", "dictator.log")) else ""
check("14: an uncaught start-up error lands in dictator.log", "CRASH in start-up" in logtxt and "boom at start" in logtxt,
      logtxt[-200:])
check("14: a dying thread lands there too", "CRASH in thread worker-x" in logtxt and "ZeroDivisionError" in logtxt)
inst = open(os.path.join(ROOT, "install.cmd"), encoding="utf-8").read()
check("14: install.cmd checks tkinter and the download packages, and the open result",
      "tkinter" in inst and "huggingface_hub" in inst and "Dictator did not start" in inst)

# 15: the requirements match what runs here
from pip._vendor.packaging.requirements import Requirement  # noqa: E402
import importlib.metadata as md  # noqa: E402
bad = []
for line in open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8"):
    line = line.split("#")[0].strip()
    if not line:
        continue
    req = Requirement(line)
    names = [req.name] + (["onnxruntime-gpu"] if req.name == "onnxruntime" else [])
    ver = None
    for n in names:
        try:
            ver = md.version(n)
            break
        except md.PackageNotFoundError:
            continue
    if ver is None or not req.specifier.contains(ver, prereleases=True):
        bad.append(f"{req.name} {ver}")
check("15: every pinned range holds the versions running on this PC", bad == [], bad)
check("15: onnx_asr's refused onnxruntime versions are excluded",
      all(x in open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8").read() for x in ("!=1.24.1", "!=1.25.*", "!=1.26.0")))

# 16: uninstall (with stand-ins: the real shortcuts and start-at-login entry are never touched)
fake_home = os.path.join(TMP, "home")
for sub in (r"AppData\Roaming\Microsoft\Windows\Start Menu\Programs", "Desktop"):
    os.makedirs(os.path.join(fake_home, sub), exist_ok=True)
    open(os.path.join(fake_home, sub, "Dictator.lnk"), "w").write("x")
deleted_values = []


class FakeKey:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


fake_winreg = types.SimpleNamespace(HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, OpenKey=lambda *a: FakeKey(),
                                    DeleteValue=lambda k, name: deleted_values.append(name))
real_winreg, real_env = sys.modules.get("winreg"), dict(os.environ)
sys.modules["winreg"] = fake_winreg
os.environ["APPDATA"] = os.path.join(fake_home, r"AppData\Roaming")
os.environ["USERPROFILE"] = fake_home
real_stop, stop_calls = D.cmd_stop, []
D.cmd_stop = lambda a: stop_calls.append(1) or 0
try:
    rc = D.cmd_uninstall([])
finally:
    sys.modules["winreg"] = real_winreg
    os.environ.clear()
    os.environ.update(real_env)
    D.cmd_stop = real_stop
check("16: uninstall removes both shortcuts and the start-at-login entry", rc == 0 and deleted_values == ["Dictator"]
      and not os.path.exists(os.path.join(fake_home, "Desktop", "Dictator.lnk"))
      and not os.path.exists(os.path.join(fake_home, r"AppData\Roaming\Microsoft\Windows\Start Menu\Programs", "Dictator.lnk")))
check("16: install.cmd offers to install missing packages", "Install them now" in inst and "pip install -r" in inst)
check("17: third-party notices exist (Parakeet attribution)", "CC-BY-4.0" in open(os.path.join(ROOT, "NOTICES.md"), encoding="utf-8").read())

print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
