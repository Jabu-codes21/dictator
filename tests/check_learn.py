"""Checks for auto-learning from corrections: which edits count, how words and rules are added and undone, the
40-word cap, the watch loop (with a stand-in reader), the real UI Automation reader against two plain Win32 edit
boxes (tests\\uia_target.py, shown without taking the focus), and the /api/unlearn route. Temporary APPDATA.

    python tests\\check_learn.py
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.request

TMP = tempfile.mkdtemp(prefix="dictator-learn-")
os.environ["APPDATA"] = TMP
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import dictator as D  # noqa: E402
import window as W  # noqa: E402

W.find_window = lambda: None
W.close_window = lambda hwnd=None: False
assert D.APP_DIR.startswith(TMP), D.APP_DIR
os.makedirs(D.APP_DIR, exist_ok=True)
fails = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + extra) if extra else ''}")


P = "I watched the her mozi video and joined fiver today."
B = "Hi team. " + P
A = "Hi team. I watched the Hormozi video and joined Fiverr today."

# ---------------------------------------------------------------- which corrections count
got = D.learn_candidates(B, A, P)
check("two name fixes found", got == [("her mozi", "Hormozi"), ("fiver", "Fiverr")], repr(got))
check("no change = nothing", D.learn_candidates(B, B, P) == [])
check("rewrite = nothing", D.learn_candidates(B, "Hi team. Totally new message about something else now.", P) == [])
check("edit outside the pasted words = nothing", D.learn_candidates(B, "Hello Ravi. " + P, P) == [])
check("pasted text not in the field = nothing", D.learn_candidates("other text", "other Hormozi", P) == [])
check("lower-case grammar fix ignored", D.learn_candidates(B, B.replace("joined", "joins"), P) == [])
check("common word fix ignored (There)", not D.learn_ok("their", "There"))
check("unrelated word ignored", not D.learn_ok("cat", "Hormozi"))
check("sound-alike learned (feeble -> Fable)", D.learn_ok("feeble", "Fable"))
check("inner-capital case fix learned (brightpath -> BrightPath)", D.learn_ok("brightpath", "BrightPath"))
check("plain capitalisation ignored (ok -> Ok)", not D.learn_ok("ok", "Ok"))
check("over 3 words ignored", not D.learn_ok("a b c d", "Alpha Beta Gamma Delta"))
check("over 40 characters ignored", not D.learn_ok("x" * 41, "X" * 41))
check("theme word never learned", not D.learn_ok("aladin", "Aladeen") and not D.learn_ok("Aladeen", "Aladdin"))
check("symbols ignored", not D.learn_ok("hi there", "Hi <there>"))
check("added words are not corrections", D.learn_candidates(B, B.replace("joined", "joined Figma and"), P) == [])

# ---------------------------------------------------------------- learn, cap, undo
cfg = {"vocabulary": ["BrightPath"], "dictionary": {"bright path": "BrightPath"}, "learned": [], "snippets": {"camp link": "x"}}
for said, word in got:
    cfg.update(D.learn_word(cfg, said, word, "t"))
check("words added to the list", cfg["vocabulary"] == ["BrightPath", "Hormozi", "Fiverr"])
check("one fix writes no Dictionary rule (it may be a changed mind)", cfg["dictionary"] == {"bright path": "BrightPath"},
      repr(cfg["dictionary"]))
check("the fix is counted", cfg.get("learn_seen") == {"her mozi -> Hormozi": 1, "fiver -> Fiverr": 1}, repr(cfg.get("learn_seen")))
for said, word in got:
    cfg.update(D.learn_word(cfg, said, word, "t"))
check("the same fix twice adds the rules", cfg["dictionary"] == {"bright path": "BrightPath", "her mozi": "Hormozi", "fiver": "Fiverr"},
      repr(cfg["dictionary"]))
check("a rule made clears its count", cfg["learn_seen"] == {}, repr(cfg["learn_seen"]))
check("recorded as learned", [x["word"] for x in cfg["learned"]] == ["Hormozi", "Fiverr"]
      and cfg["learned"][0]["said"] == ["her mozi"])
check("learning it again = nothing", D.learn_word(cfg, "her mozi", "Hormozi") is None)
ch = D.learn_word(cfg, "hor mozi", "Hormozi")
check("a new way of mishearing, once: only counted", ch and set(ch) == {"learn_seen"} and ch["learn_seen"] == {"hor mozi -> Hormozi": 1})
cfg.update(ch)
ch = D.learn_word(cfg, "hor mozi", "Hormozi")
check("... twice: adds only a rule", ch and ch["vocabulary"] == cfg["vocabulary"] and ch["dictionary"]["hor mozi"] == "Hormozi"
      and ch["learned"][0]["said"] == ["her mozi", "hor mozi"])
cfg.update(ch)

# finding 2 (P0): a changed mind must never become a rule
check("Tuesday -> Thursday is not learned at all", D.learn_candidates("Let us meet on Tuesday.", "Let us meet on Thursday.",
                                                                       "Let us meet on Tuesday.") == [])
check("months and day words are not learned", not D.learn_ok("March", "May") and not D.learn_ok("tomorrow", "Tomorrow's")
      and not D.learn_ok("monday", "Sunday"))
cm = {"vocabulary": [], "dictionary": {}, "learned": []}
cm.update(D.learn_word(cm, "John", "Joan"))
check("John -> Joan once: a spelling hint, no rule", cm["vocabulary"] == ["Joan"] and cm["dictionary"] == {})
check("... and the next dictation keeps John", D.polish("ask john about it", {**D.DEFAULTS, **cm}) == "Ask john about it.",
      D.polish("ask john about it", {**D.DEFAULTS, **cm}))
own = {"vocabulary": ["Arjun", "Meera"], "dictionary": {}, "learned": []}
for _ in range(3):
    own.update(D.learn_word(own, "Arjun", "Meera") or {})
check("a word already in the list is never rewritten (Arjun -> Meera three times)", own["dictionary"] == {})
many = {"vocabulary": [], "dictionary": {}, "learned": [], "learn_seen": {f"w{i} -> W{i}x": 1 for i in range(200)}}
ch = D.learn_word(many, "zed", "Zedd")
check("fix counts are capped at 200, oldest out", len(ch["learn_seen"]) == 200 and "w0 -> W0x" not in ch["learn_seen"]
      and ch["learn_seen"].get("zed -> Zedd") == 1)
check("no rule for a common word", D.learn_word({"vocabulary": []}, "the", "Thé")["dictionary"] == {})
check("no rule over a quick-insert phrase", D.learn_word(cfg, "camp link", "CampLink")["dictionary"].get("camp link") is None)
check("no rule over an existing Dictionary entry", D.learn_word(cfg, "bright path", "Brightpath2")["dictionary"]["bright path"] == "BrightPath")
undo = D.unlearn_word(cfg, "hormozi")
check("undo removes the word and its rules", "Hormozi" not in undo["vocabulary"] and "her mozi" not in undo["dictionary"]
      and "hor mozi" not in undo["dictionary"] and undo["dictionary"]["bright path"] == "BrightPath")
check("undo keeps it from coming back", "Hormozi" in undo["learn_ignore"])
cfg.update(undo)
check("an undone word is never learned again", D.learn_word(cfg, "her mozi", "Hormozi") is None)
try:
    D.unlearn_word(cfg, "Nobody")
    check("undo of an unknown word refused", False)
except ValueError:
    check("undo of an unknown word refused", True)

full = {"vocabulary": [f"Hand{i}" for i in range(38)] + ["Old1", "Old2"], "dictionary": {"old one": "Old1"},
        "learned": [{"word": "Old1", "said": ["old one"], "at": "1"}, {"word": "Old2", "said": [], "at": "2"}]}
ch = D.learn_word(full, "new word", "Newword9")
check("full list: the oldest learned word makes room", ch and len(ch["vocabulary"]) == 40 and "Old1" not in ch["vocabulary"]
      and "Newword9" in ch["vocabulary"] and "old one" not in ch["dictionary"])
hand = {"vocabulary": [f"Hand{i}" for i in range(40)], "learned": []}
check("full of hand-added words: nothing dropped, nothing learned", D.learn_word(hand, "new word", "Newword9") is None)
check("result passes the list's own validator", W.check_vocabulary(ch["vocabulary"]) == ch["vocabulary"])

# ---------------------------------------------------------------- the watch loop (stand-in reader, no sleeping)
import uia  # noqa: E402

reads = []


class FakeReader:
    seq = []

    def __init__(self):
        pass

    def read(self):
        reads.append(1)
        return FakeReader.seq.pop(0) if FakeReader.seq else {"text": "", "password": False, "pid": 7}

    def close(self):
        pass


real_reader, real_sleep = uia.FocusReader, D.time.sleep
uia.FocusReader = FakeReader
D.time.sleep = lambda s: None
notes = []


def run_watch(seq, cfg_):
    FakeReader.seq = list(seq)
    me = types.SimpleNamespace(cfg=cfg_, watch_gen=1, _note=lambda t, *a, **k: notes.append(t))
    D.App._watch_edits(me, P, 1)
    return me


saved_path = D.CONFIG_PATH
me = run_watch([{"text": B, "password": False, "pid": 7},
                {"text": B.replace("her mozi", "Hor"), "password": False, "pid": 7},  # typing in progress
                {"text": "Other app text", "password": False, "pid": 9},               # looked elsewhere
                {"text": A, "password": False, "pid": 7},
                {"text": "", "password": False, "pid": 7}], {"vocabulary": [], "dictionary": {}, "learned": []})
check("watch learns from the last reading before the box was cleared", me.cfg["vocabulary"] == ["Hormozi", "Fiverr"],
      repr(me.cfg.get("vocabulary")))
check("the bar says what was learned", notes == ["Learned: Hormozi", "Learned: Fiverr"], repr(notes))
check("learned words saved to config.json", D.load_config()["vocabulary"] == ["Hormozi", "Fiverr"])
notes.clear()
SEQ = [{"text": B, "password": False, "pid": 7}, {"text": A, "password": False, "pid": 7}, {"text": "", "password": False, "pid": 7}]
run_watch(SEQ, me.cfg)
check("the same fix again: the bar shows the new rule", notes == ["Learned: her mozi → Hormozi", "Learned: fiver → Fiverr"],
      ascii(notes))
check("... and the rules are saved", D.load_config()["dictionary"] == {"her mozi": "Hormozi", "fiver": "Fiverr"})
notes.clear()
me = run_watch([{"text": None, "password": True, "pid": 7}, {"text": A, "password": False, "pid": 7}],
               {"vocabulary": [], "dictionary": {}, "learned": []})
check("a password box stops the watch at once", me.cfg["vocabulary"] == [] and notes == [])
me = run_watch([{"text": None, "password": False, "pid": 7}] * 6, {"vocabulary": [], "dictionary": {}, "learned": []})
check("an app that hides its text: nothing learned", me.cfg["vocabulary"] == [])
reads.clear()
FakeReader.seq = [{"text": B, "password": False, "pid": 7}] + [{"text": A, "password": False, "pid": 7}] * 500
newer = types.SimpleNamespace(cfg={"vocabulary": [], "dictionary": {}, "learned": []}, watch_gen=1,
                              _note=lambda *a, **k: None)
real_read = FakeReader.read


def read_then_newer(self):
    if len(reads) == 4:
        newer.watch_gen = 2  # the next dictation was pasted: this watch must stop
    return real_read(self)


FakeReader.read = read_then_newer
D.App._watch_edits(newer, P, 1)
FakeReader.read = real_read
check("a newer paste stops the older watch (and it still learns what it saw)",
      len(reads) == 5 and newer.cfg["vocabulary"] == ["Hormozi", "Fiverr"], f"{len(reads)} reads")
uia.FocusReader, D.time.sleep = real_reader, real_sleep

# ---------------------------------------------------------------- the real reader on two Win32 edit boxes
hf = os.path.join(TMP, "hwnds.txt")
proc = subprocess.Popen([sys.executable, os.path.join(HERE, "uia_target.py"), hf])
try:
    for _ in range(100):
        if os.path.exists(hf) and open(hf).read().strip():
            break
        time.sleep(0.1)
    edit, pw = map(int, open(hf).read().split())
    r = uia.FocusReader()
    try:
        got = r.read_hwnd(edit)
        check("UI Automation reads an edit box", got and got["text"] == B and not got["password"], repr(got))
        got = r.read_hwnd(pw)
        check("UI Automation never reads a password box", got and got["password"] and got["text"] is None, repr(got))
        import ctypes
        ctypes.windll.user32.SendMessageW(edit, 0x000C, 0, ctypes.c_wchar_p(A))  # WM_SETTEXT: the person's fix
        after = r.read_hwnd(edit)["text"]
        check("a fix in the box is seen and learned", D.learn_candidates(B, after, P) == [("her mozi", "Hormozi"), ("fiver", "Fiverr")])
    finally:
        r.close()
finally:
    proc.kill()

# ---------------------------------------------------------------- window: settings data, toggle, undo route
fake = types.SimpleNamespace(cfg=D.load_config(), state=D.IDLE, pending=0, slock=threading.Lock(), paused=False,
                             engine=D.NoEngine({}), _warm=lambda: None)
fake.cfg.update(learned=[{"word": "Hormozi", "said": ["her mozi"], "at": "t"}, {"word": "Gone", "said": [], "at": "t"}])
sd = W.settings_data(fake)
check("Settings lists learned words still in the list", [x["word"] for x in sd["learned"]] == ["Hormozi"])
check("learn_words is a setting, on by default", sd["values"]["learn_words"] is True)
srv = W.Server(fake)
threading.Thread(target=srv.httpd.serve_forever, daemon=True).start()


def call(path, body):
    req = urllib.request.Request(f"http://127.0.0.1:{srv.port}{path}", data=json.dumps(body).encode(),
                                 headers={"X-Dictator-Token": srv.token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code


check("POST /api/unlearn works", call("/api/unlearn", {"word": "Hormozi"}) == 200
      and "Hormozi" not in D.load_config()["vocabulary"] and "Hormozi" in D.load_config()["learn_ignore"])
check("POST /api/unlearn refuses an unknown word", call("/api/unlearn", {"word": "Nobody"}) == 400)
check("learning can be turned off", call("/api/settings", {"key": "learn_words", "value": False}) == 200
      and D.load_config()["learn_words"] is False)
srv.httpd.shutdown()

print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
