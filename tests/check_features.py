"""Unit checks for quick inserts, tone per app, and the Notes row (engine label, flag, play). No hooks, no mic, no
real network: a temporary APPDATA, engines with a stand-in _post, and a real window.Server on 127.0.0.1 with
find_window patched (so the live Dictator window is never touched).

    python tests\\check_features.py
"""
import json
import os
import sys
import tempfile
import threading
import types
import urllib.request

TMP = tempfile.mkdtemp(prefix="dictator-feat-")
os.environ["APPDATA"] = TMP  # BEFORE importing dictator: it reads APPDATA at import
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import numpy as np  # noqa: E402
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


def raises(fn, *a) -> str:
    try:
        fn(*a)
    except ValueError as e:
        return str(e)
    return ""


# ---------------------------------------------------------------- quick inserts
EMAIL = "asha@example.com"
LINK = "https://example.com/camp?utm_source=x"
cfg = {"snippets": {"insert my email": EMAIL, "camp link": LINK, "camp link long": "LONG", "sign off": "Thanks,\nAsha"},
       "capitalize": True, "end_with_period": True, "remove_fillers": True, "dictionary": {}, "vocabulary": ["Ravi"]}
check("key normalises case, commas, dashes", D.snippet_key("Camp-link,") == "camp link")
check("whole dictation = phrase", D.apply_snippets("Insert my email.", cfg) == (EMAIL, 1))
check("whole match keeps the text exactly (no period added)",
      D.finish_text("insert my email", cfg) == (EMAIL, 1), repr(D.finish_text("insert my email", cfg)))
t, n = D.apply_snippets("Please write to insert my email today.", cfg)
check("mid-sentence phrase", t == f"Please write to {EMAIL} today." and n == 1, t)
t, n = D.apply_snippets("Here is the Camp-Link long one", cfg)
check("longest phrase wins", t == "Here is the LONG one" and n == 1, t)
t, n = D.apply_snippets("Open camp link, then camp link.", cfg)
check("two uses in one dictation", t == f"Open {LINK}, then {LINK}." and n == 2, t)
check("no match inside a word", D.apply_snippets("the campaign link", cfg)[1] == 0)
check("multi-line text goes in as saved", D.apply_snippets("sign off", cfg)[0] == "Thanks,\nAsha")
check("nothing saved = unchanged", D.apply_snippets("camp link", {}) == ("camp link", 0))
check("snippet_whole only for a lone phrase",
      D.snippet_whole("Camp link.", cfg) == LINK and D.snippet_whole("the camp link", cfg) is None)

app = types.SimpleNamespace(cfg={"dictionary": {"jabu": "Jabu"}, "snippets": {}})
check("validator keeps good ones", W.check_snippets({" camp  link ": " x "}, app.cfg) == {"camp link": "x"})
check("validator: empty text refused", "no text" in raises(W.check_snippets, {"camp link": ""}, app.cfg))
check("validator: one-letter phrase refused", "2 to 60" in raises(W.check_snippets, {"a": "x"}, app.cfg))
check("validator: over 60 refused", "2 to 60" in raises(W.check_snippets, {"x" * 61: "x"}, app.cfg))
check("validator: over 4,000 refused", "4,000" in raises(W.check_snippets, {"camp link": "x" * 4001}, app.cfg))
check("validator: same-sounding twice refused", "twice" in raises(W.check_snippets, {"camp link": "a", "Camp-Link": "b"}, app.cfg))
check("validator: clash with Dictionary refused", "Dictionary" in raises(W.check_snippets, {"Jabu": "x"}, app.cfg))
check("validator: over 100 refused", "100" in raises(W.check_snippets, {f"phrase {i}": "x" for i in range(101)}, app.cfg))
check("validator: blank rows dropped", W.check_snippets({"": ""}, app.cfg) == {})

# ---------------------------------------------------------------- tone per app
check("WhatsApp exe = chats", D.app_group("WhatsApp.exe") == "chats")
check("Slack exe = work", D.app_group("slack.exe") == "work")
check("Outlook exe = email", D.app_group("OUTLOOK.EXE") == "email")
check("Gmail tab in Chrome = email", D.app_group("chrome.exe", "Inbox (3) - someone@example.com - Gmail - Google Chrome") == "email")
check("Workspace mail tab = email", D.app_group("msedge.exe", "Inbox - asha@school.example - School Mail - Microsoft Edge") == "email")
check("WhatsApp Web tab = chats", D.app_group("chrome.exe", "(2) WhatsApp - Google Chrome") == "chats")
check("Slack tab = work", D.app_group("firefox.exe", "general - Team - Slack — Mozilla Firefox") == "work")
check("other tab = other", D.app_group("chrome.exe", "Claude - Google Chrome") == "other")
check("title ignored outside browsers", D.app_group("code.exe", "gmail.py - VS Code") == "other")
check("unknown = other", D.app_group("") == "other")
check("tone_for falls back to formal", D.tone_for({"tones": {"chats": "loud"}}, "chats") == "formal"
      and D.tone_for({}, "email") == "formal")

check("formal leaves text alone", D.apply_tone("See you at 5 PM.", "formal") == "See you at 5 PM.")
check("casual drops the last full stop", D.apply_tone("Sure, see you at 5 PM.", "casual") == "Sure, see you at 5 PM")
check("casual keeps a question mark", D.apply_tone("Coming today?", "casual") == "Coming today?")
check("casual keeps an ellipsis", D.apply_tone("Well...", "casual") == "Well...")
check("casual leaves multi-line text alone", D.apply_tone("Three things:\n1. A.\n2. B.", "casual") == "Three things:\n1. A.\n2. B.")
vc = D.apply_tone("Sure, I'll come. Ravi is driving. OK see you there.", "very_casual", cfg)
check("very casual: lower-case starts, keeps I'll, vocab names and OK", vc == "sure, I'll come. Ravi is driving. OK see you there", vc)
check("very casual: lower-cases a plain start", D.apply_tone("Haha nice.", "very_casual") == "haha nice")
check("style line: formal chats = none", D.style_line("chats", "formal") == "")
check("style line: email always has the greeting rule", "greeting" in D.style_line("email", "formal"))
check("style line: casual says no full stop", "no full stop" in D.style_line("work", "casual"))
check("finish_text: tone then insert", D.finish_text("ok camp link", {**cfg, "end_with_period": True}, "casual") == (f"Ok {LINK}", 1),
      repr(D.finish_text("ok camp link", cfg, "casual")))
SIGNED = "Hi Ravi\nDates are set.\nThanks,\nAsha"
check("sign-off name gets no full stop", D.finish_text(SIGNED, cfg)[0] == SIGNED, repr(D.finish_text(SIGNED, cfg)[0]))
check("a normal last line still gets one", D.finish_text("Plan:\nwe go at five", cfg)[0].endswith("five."))
check("check_tones fills missing groups", W.check_tones({"chats": "casual"}) ==
      {"chats": "casual", "work": "formal", "email": "formal", "other": "formal"})
check("check_tones refuses unknown tone", "tone must be" in raises(W.check_tones, {"chats": "shouty"}))
check("dictionary refuses a quick-insert phrase", "quick insert" in raises(
    W.apply_setting, types.SimpleNamespace(cfg={"snippets": {"camp link": "x"}}), "dictionary", {"Camp link": "y"}))

# ---------------------------------------------------------------- engines carry the tone line
sent = []


def fake_post(path, body, ctype):
    sent.append((path, body))
    if path.startswith("/dictate"):
        return {"raw": "First draft.", "text": "First draft.", "stt_ms": 300}
    if path == "/clean":
        return {"text": "cleaned"}
    return {"choices": [{"message": {"content": "cleaned"}}]}


ce = D.CloudEngine({"cloud_stt": "nova3", "cloud_clean_model": "m", "vocabulary": [], "snippets": {**cfg["snippets"], "first draft": "DRAFT"}})
ce.env = {"DICTATOR_URL": "https://x.invalid", "DICTATOR_TOKEN": "t"}
ce._post = fake_post
ce.clean("hello", "slack.exe", "m", D.style_line("work", "casual"))
check("Cloudflare /clean sends the style", json.loads(sent[-1][1]).get("style", "").startswith("Tone: casual"))
ce.clean("hello", "slack.exe", "m")
check("Cloudflare /clean sends no style when formal", "style" not in json.loads(sent[-1][1]))
sent.clear()
ce.cfg["cloud_clean_always"] = False
raw, text, meta = ce.dictate(np.zeros(16000, np.float32) + 0.01, "chrome.exe", "Tone: casual.")
check("Cloudflare /dictate carries ?style=", "style=Tone" in sent[0][0], sent[0][0][:120])
check("a lone quick-insert phrase skips the clean-up call (\"first\" would trigger one)", len(sent) == 1 and raw == "First draft.")

ge = D.GroqEngine({"groq_clean_model": "llama-x", "vocabulary": []})
ge.env = {"DICTATOR_URL": "http://127.0.0.1:9", "GROQ_API_KEY": "k"}
ge._post = fake_post
sent.clear()
ge.clean("hello there", "whatsapp.exe", "llama-x", D.style_line("chats", "very_casual"))
sysmsg = json.loads(sent[-1][1])["messages"][0]["content"]
check("Groq prompt has the app line and the tone line", "pasted into whatsapp.exe" in sysmsg and "very casual texting" in sysmsg)
ge.clean("hello there", "", "llama-x")
check("Groq prompt unchanged with no app and no tone", "{app_line}" not in json.loads(sent[-1][1])["messages"][0]["content"]
      and "Tone:" not in json.loads(sent[-1][1])["messages"][0]["content"])

# ---------------------------------------------------------------- Notes row: engine label, flag, play
check("label: Cloudflare + clean-up + time", W.engine_label({"engine": "Cloudflare nova3", "cloud_stt": "nova3",
      "cloud_model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast", "stt_ms": 912}) == "Cloudflare nova3 · clean-up llama-3.3-70b · 0.9 s")
check("label: Groq without clean-up", W.engine_label({"engine": "Groq whisper-large-v3-turbo", "cloud_stt": "whisper-large-v3-turbo",
      "cloud_model": "rules", "stt_ms": 1200}) == "Groq whisper-large-v3-turbo · no clean-up · 1.2 s")
check("label: offline fallback", W.engine_label({"engine": "Cloudflare nova3", "cloud_stt": "parakeet-local", "stt_ms": 700})
      == "Parakeet on this PC (offline fallback) · 0.7 s")
check("label: local engine", W.engine_label({"engine": "Parakeet v3 int8 on CPU (4 threads)", "stt_ms": 650})
      == "Parakeet v3 int8 on CPU (4 threads) · 0.7 s")
check("label: old entry = empty", W.engine_label({}) == "")

os.makedirs(D.REC_DIR, exist_ok=True)
wav = os.path.join(D.REC_DIR, "20261128T060000000000Z.wav")
D.write_wav(wav, np.zeros(8000, np.float32))
outside = os.path.join(TMP, "elsewhere.wav")
D.write_wav(outside, np.zeros(800, np.float32))
D.history_append({"ts": "2026-11-28T06:00:00+00:00", "secs": 1.0, "app": "slack.exe", "audio": wav, "status": "ok",
                  "raw": "hi", "text": "Hi.", "words": 1, "engine": "Cloudflare nova3", "cloud_stt": "nova3",
                  "cloud_model": "rules", "stt_ms": 800})
D.history_append({"ts": "2026-11-28T06:01:00+00:00", "secs": 1.0, "app": "chrome.exe", "audio": outside, "status": "ok",
                  "raw": "x", "text": "X.", "words": 1})
D.history_append({"ts": "2026-11-28T06:02:00+00:00", "secs": 1.0, "app": "chrome.exe", "audio": wav, "status": "failed",
                  "error": "boom"})
n0 = {n["id"]: n for n in W.notes_data()["notes"]}
check("notes row has the engine label", n0[0]["engine"] == "Cloudflare nova3 · no clean-up · 0.8 s", n0[0]["engine"])
check("notes row: audio inside recordings = playable", n0[0]["has_audio"] is True)
check("notes row: audio outside recordings is never served", n0[1]["has_audio"] is False)
check("flag on keeps a copy of the recording", W.flag_entry(0, True)["kept_audio"] is True
      and os.path.isfile(os.path.join(W.FLAG_DIR, os.path.basename(wav))))
check("flagged filter shows only flagged", [n["id"] for n in W.notes_data(kind="flagged")["notes"]] == [0])
os.remove(wav)  # the 24 h recording is gone ...
check("... the flagged copy still plays", W.notes_data()["notes"][-1]["has_audio"] is True)
check("flag refuses a failed row", "not there" in raises(W.flag_entry, 2, True))
check("flag refuses a bad id", "not there" in raises(W.flag_entry, 99, True))
D.write_wav(wav, np.zeros(8000, np.float32))
W.flag_entry(0, False)
check("flag off removes the copy and the flag", not os.listdir(W.FLAG_DIR) and W.notes_data(kind="flagged")["notes"] == [])
check("prune leaves the flagged folder alone", (W.flag_entry(0, True), D.prune_recordings(0), os.path.isdir(W.FLAG_DIR))[2]
      and len(os.listdir(W.FLAG_DIR)) == 1)

# real Server: /api/audio, /api/flag, token, CSP
fake = types.SimpleNamespace(cfg=D.load_config(), state=D.IDLE, pending=0, slock=threading.Lock(), paused=False,
                             engine=D.NoEngine({}), _warm=lambda: None)
srv = W.Server(fake)
threading.Thread(target=srv.httpd.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.port}"


def call(path, body=None, token=True):
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"X-Dictator-Token": srv.token if token else "nope", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


st, data, hdr = call("/api/audio?id=0")
check("GET /api/audio serves the kept WAV", st == 200 and data[:4] == b"RIFF" and hdr.get("Content-Type") == "audio/wav")
check("CSP lets the page play a blob", "media-src blob:" in hdr.get("Content-Security-Policy", ""))
check("GET /api/audio needs the token", call("/api/audio?id=0", token=False)[0] == 403)
check("GET /api/audio refuses a file outside recordings", call("/api/audio?id=1")[0] == 404)
check("GET /api/audio refuses a failed row", call("/api/audio?id=2")[0] == 404)
check("GET /api/audio refuses junk ids", call("/api/audio?id=abc")[0] == 404)
st, data, _ = call("/api/flag", {"id": 0, "on": False})
check("POST /api/flag works", st == 200 and json.loads(data)["flagged"] is False)
st, data, _ = call("/api/settings", {"key": "snippets", "value": {"camp link": LINK}})
check("POST /api/settings saves quick inserts", st == 200 and D.load_config()["snippets"] == {"camp link": LINK})
st, data, _ = call("/api/settings", {"key": "tones", "value": {"chats": "very_casual"}})
check("POST /api/settings saves tones", st == 200 and D.load_config()["tones"]["chats"] == "very_casual")
st, data, _ = call("/api/settings", {"key": "tones", "value": {"chats": "loud"}})
check("POST /api/settings refuses a bad tone", st == 400)
srv.httpd.shutdown()

print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
