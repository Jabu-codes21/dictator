"""Pure unit checks: shortcut validation (3 lists), the vocabulary validator, notes filtering, the vocabulary
migration, and the quiet-voice gain. No hooks, no mic, no network; uses a temporary APPDATA, never the real one.

    python tests\\check_notes_vocab.py
"""
import json
import os
import sys
import tempfile
import types
import wave

TMP = tempfile.mkdtemp(prefix="dictator-check-")
os.environ["APPDATA"] = TMP  # BEFORE importing dictator: it reads APPDATA at import
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import numpy as np  # noqa: E402
import dictator as D  # noqa: E402
import window as W  # noqa: E402

fails = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + extra) if extra else ''}")


def raises(fn, *a) -> bool:
    try:
        fn(*a)
    except ValueError:
        return True
    return False


assert D.APP_DIR.startswith(TMP), D.APP_DIR
app = types.SimpleNamespace(cfg={"hold_keys": ["RALT"], "handsfree_toggle": ["MOUSE3"], "note_keys": ["F13"]})

# --- shortcuts
check("note_keys accepts a free key", W.check_bindings(app, "note_keys", ["f14", "MOUSE4"]) == ["F14", "MOUSE4"])
check("note_keys clashes with hold_keys", raises(W.check_bindings, app, "note_keys", ["RALT"]))
check("note_keys clashes with handsfree_toggle", raises(W.check_bindings, app, "note_keys", ["MOUSE3"]))
check("hold_keys clashes with note_keys", raises(W.check_bindings, app, "hold_keys", ["F13"]))
check("toggle clashes with note_keys", raises(W.check_bindings, app, "handsfree_toggle", ["F13"]))
check("note_keys refuses unbindable keys", raises(W.check_bindings, app, "note_keys", ["SPACE"]))
check("note_keys refuses more than 3", raises(W.check_bindings, app, "note_keys", ["F14", "F15", "F16", "F17"]))
check("note_keys may be empty", W.check_bindings(app, "note_keys", []) == [])
check("hold_keys may not be empty", raises(W.check_bindings, app, "hold_keys", []))
check("keeping its own keys is not a clash", W.check_bindings(app, "note_keys", ["F13"]) == ["F13"])

# --- vocabulary
check("vocabulary trims and de-duplicates case-insensitively",
      W.check_vocabulary(["  Fable ", "fable", "New   York", "", "FABLE"]) == ["Fable", "New York"])
check("vocabulary refuses 41 entries", raises(W.check_vocabulary, [f"w{i}" for i in range(41)]))
check("vocabulary allows 40 entries", len(W.check_vocabulary([f"w{i}" for i in range(40)])) == 40)
check("vocabulary refuses a 41-char entry", raises(W.check_vocabulary, ["x" * 41]))
check("vocabulary allows a 40-char entry", W.check_vocabulary(["x" * 40]) == ["x" * 40])
check("vocabulary refuses non-text", raises(W.check_vocabulary, [1]))
check("vocabulary refuses a non-list", raises(W.check_vocabulary, "Fable"))
check("vocabulary is a listed setting", W.SETTINGS.get("vocabulary") == (list, None) and "note_keys" in W.SETTINGS)
check("a new person starts with no vocabulary and no dictionary (nothing of the owner's)",
      D.DEFAULTS["vocabulary"] == [] and D.DEFAULTS["dictionary"] == {})
check("a new person starts with no engine chosen", D.DEFAULTS["engine"] == "")
check("polish applies a dictionary rule", "Fable review" in D.polish("did you build a fable revit",
                                                                     {**D.DEFAULTS, "dictionary": {"fable revit": "Fable review"}}))

# --- saved settings always win over the defaults (the owner's own list and engine stay as they are)
os.makedirs(D.APP_DIR, exist_ok=True)
with open(D.CONFIG_PATH, "w", encoding="utf-8") as f:
    json.dump({"vocabulary": ["BrightPath", "Meera", "Claude"], "dictionary": {"x": "y"}, "engine": "cloud"}, f)
cfg = D.load_config()
check("a saved vocabulary, dictionary and engine are kept",
      cfg["vocabulary"] == ["BrightPath", "Meera", "Claude"] and cfg["dictionary"] == {"x": "y"} and cfg["engine"] == "cloud")
os.remove(D.CONFIG_PATH)
cfg = D.load_config()
saved = json.load(open(D.CONFIG_PATH, encoding="utf-8"))
check("a fresh config.json has no engine and an empty vocabulary", saved["engine"] == "" and saved["vocabulary"] == [])

# --- notes filtering
rows = [
    {"ts": "2026-11-28T05:00:00+00:00", "status": "ok", "app": "chrome.exe", "text": "pasted words", "words": 2},
    {"ts": "2026-11-28T05:01:00+00:00", "status": "ok", "app": "note", "kind": "note", "text": "buy milk", "words": 2},
    {"ts": "2026-11-28T05:02:00+00:00", "status": "ok", "app": "mcp", "kind": "note", "text": "from an agent", "words": 3},
    {"ts": "2026-11-28T05:03:00+00:00", "status": "ok", "app": "mcp", "text": "old mcp row without kind", "words": 5},
]
for r in rows:
    D.history_append(r)
allr = W.notes_data()
check("notes_data all returns every row", allr["total"] == 4)
nts = W.notes_data(kind="note")
check("notes_data kind=note: note + both mcp rows", sorted(n["text"] for n in nts["notes"]) ==
      ["buy milk", "from an agent", "old mcp row without kind"] and all(n["kind"] == "note" for n in nts["notes"]))
dic = W.notes_data(kind="dictation")
check("notes_data kind=dictation: the pasted one", [n["text"] for n in dic["notes"]] == ["pasted words"]
      and dic["notes"][0]["kind"] == "dictation")
check("notes_data search still works with a kind", W.notes_data("milk", kind="note")["total"] == 1)
check("unknown kind means all", W.notes_data(kind="zzz")["total"] == 4)
home = W.home_data(types.SimpleNamespace(cfg=dict(D.DEFAULTS)), None)
check("home counts note words and labels them Notes",
      home["words"] == 12 and any(a["app"] == "Notes" and a["words"] == 10 for a in home["top_apps"]))

# --- quiet-voice gain
with wave.open(os.path.join(HERE, "audio", "short.wav")) as w:
    pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    if w.getnchannels() > 1:
        pcm = pcm[:: w.getnchannels()]
base = D.speech_db(pcm)
quiet = pcm * float(10 ** ((-50.0 - base) / 20))  # speech level -50 dBFS
check("test clip scaled to -50 dBFS", abs(D.speech_db(quiet) + 50) < 1.0, f"({D.speech_db(quiet):.1f} dB)")
out, g = D.auto_gain(quiet, "strong")
lvl = D.speech_db(out)
check("strong lifts -50 dBFS speech into -23..-17", -23 <= lvl <= -17, f"(+{g:.0f} dB -> {lvl:.1f} dBFS)")
check("no sample beyond 1.0", float(np.abs(out).max()) <= 1.0, f"(peak {float(np.abs(out).max()):.3f})")
out_a, g_a = D.auto_gain(quiet, "auto")
check("auto caps at +20 dB", abs(g_a - 20.0) < 0.01, f"(+{g_a:.1f} dB)")
q35 = pcm * float(10 ** ((-35.0 - base) / 20))
o35, g35 = D.auto_gain(q35, "auto")
check("auto lifts -35 dBFS speech into -23..-17", -23 <= D.speech_db(o35) <= -17, f"(+{g35:.0f} dB -> {D.speech_db(o35):.1f})")
off, g_off = D.auto_gain(quiet, "off")
check("off leaves the audio unchanged", g_off == 0.0 and off is quiet)
loud = pcm * float(10 ** ((-12.0 - base) / 20))
lo, g_lo = D.auto_gain(loud, "auto")
check("loud speech is never turned down", g_lo == 0.0 and lo is loud)
gated = np.concatenate([np.zeros(16000, np.float32), quiet, np.zeros(16000, np.float32)])
check("gated zeros do not drag the level", abs(D.speech_db(gated) - D.speech_db(quiet)) < 1.0)
check("silence gets no gain", D.auto_gain(np.zeros(16000, np.float32), "strong")[1] == 0.0)

print(f"\n{'ALL PASS' if not fails else str(fails) + ' FAILED'}")
sys.exit(1 if fails else 0)
