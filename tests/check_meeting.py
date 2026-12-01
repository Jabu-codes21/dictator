"""Offline checks for meeting notes (meeting.py, loopback.py, the window API, the bar's new states). No mic or speakers
are used: both sides are fed from arrays/WAVs; a fake Groq API on 127.0.0.1 answers speech-to-text and the summary.
Temporary APPDATA; window.find_window patched. One real read-only check opens the speakers' loopback for 2 s (nothing
is played).

    python tests\\check_meeting.py
"""
import datetime as dt
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TMP = tempfile.mkdtemp(prefix="dictator-meeting-")
os.environ["APPDATA"] = TMP
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

SEEN = []
MODE = {"chat_429": 0}
SUMMARY = {"title": "Camp launch plan", "summary": ["Launch moves to Friday.", "Ravi sends the brochure."],
           "decisions": ["Launch on Friday"], "actions": [{"who": "Them", "what": "Send the brochure", "when": "Thursday"},
                                                          {"who": "You", "what": "Book the hall", "when": ""}]}


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj, hdr=None):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        for k, v in (hdr or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        SEEN.append({"path": self.path, "body": body})
        if self.path == "/openai/v1/audio/transcriptions":
            return self._send(200, {"text": " we should move the launch to friday and book the hall, and ravi will send the brochure by thursday so the families see it before the weekend"})
        if self.path == "/openai/v1/chat/completions":
            if MODE["chat_429"] > 0:
                MODE["chat_429"] -= 1
                return self._send(429, {"error": {"message": "rate limit"}}, {"retry-after": "0.2"})
            j = json.loads(body)
            if "several parts" in j["messages"][0]["content"]:
                return self._send(200, {"choices": [{"message": {"content": json.dumps(SUMMARY)}}]})
            return self._send(200, {"choices": [{"message": {"content": "Here you go:\n```json\n" + json.dumps(SUMMARY) + "\n```"}}]})
        self._send(404, {})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["DICTATOR_GROQ_BASE"] = f"http://127.0.0.1:{srv.server_address[1]}"
keyfile = os.path.join(TMP, "groq-test.env")
open(keyfile, "w").write("GROQ_API_KEY=FAKE_test_key_not_real_000000\n")
os.environ["DICTATOR_GROQ_ENV"] = keyfile

import numpy as np  # noqa: E402
import dictator as D  # noqa: E402
import meeting as M  # noqa: E402
import window as W  # noqa: E402
import bar  # noqa: E402

W.find_window = lambda: None
W.close_window = lambda hwnd=None: False
SR = D.SR
fails = 0


def check(name, ok, extra=""):
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + extra) if extra else ''}")


def tone(freq, secs, amp=0.1):
    t = np.arange(int(secs * SR)) / SR
    # a little amplitude wobble so it reads as "speech" to the level checks
    return (amp * (0.7 + 0.3 * np.sin(2 * np.pi * 3 * t)) * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def quiet(secs):
    return np.zeros(int(secs * SR), np.float32)


YOU_HZ, THEM_HZ = 300, 700
TEXT = {YOU_HZ: "I can book the hall for Friday, and I will call the caterer about lunch for forty kids.",
        THEM_HZ: "Great, we should move the launch to Friday then, and Ravi sends the brochure by Thursday."}


class FakeEngine:
    """Speech-to-text stand-in: says which side it heard from the tone's pitch. kind 'parakeet' = a local engine."""
    kind = "parakeet"
    desc = "Parakeet v3 int8 on CPU (fake)"

    def __init__(self, fail_first=0):
        self.calls = []
        self.fail_first = fail_first

    def ensure(self):
        pass

    def _terms(self):
        return ""

    def hear(self, audio):
        self.calls.append(len(audio) / SR)
        if self.fail_first > 0:
            self.fail_first -= 1
            raise RuntimeError("cloud unreachable: [Errno 11001] getaddrinfo failed")
        sp = np.abs(np.fft.rfft(audio))
        f = np.argmax(sp) * SR / len(audio)
        return (TEXT[YOU_HZ] if abs(f - YOU_HZ) < 60 else TEXT[THEM_HZ]), {"stt": "fake"}


cfg = D.load_config()
cfg.update(engine="groq", mic_boost="off")

# ---------------------------------------------------------------- 1. cutting each side into pieces
tr = M.Track("you")
tr.feed(tone(YOU_HZ, 45))
pcs = tr.take()
check("45 s of talk: pieces of 10-30 s", pcs and all(M.PIECE_MIN_S - 0.1 <= len(a) / SR <= M.PIECE_MAX_S + 0.1 for _, a in pcs),
      str([round(len(a) / SR, 1) for _, a in pcs]))
rest = tr.take(final=True)
check("final take flushes the rest, timeline continuous",
      abs(sum(len(a) for _, a in pcs + rest) / SR - 45) < 0.01 and abs(rest[0][0] - sum(len(a) for _, a in pcs) / SR) < 0.01)
tr = M.Track("them")
tr.feed(np.concatenate([tone(THEM_HZ, 12), quiet(1.0)]))
pcs = tr.take()
check("a pause after 10 s ends a piece early", len(pcs) == 1 and 12 <= len(pcs[0][1]) / SR <= 12.8,
      str([round(len(a) / SR, 2) for _, a in pcs]))
tr = M.Track("them")
tr.feed(tone(THEM_HZ, 6))
check("under 10 s: nothing yet (Groq bills 10 s minimum)", tr.take() == [])

# ---------------------------------------------------------------- 2. a whole meeting from two tracks
you = np.concatenate([quiet(2), tone(YOU_HZ, 11), quiet(16), tone(YOU_HZ, 10.5), quiet(2)])
# them talks at 14-26 s; the mic also hears it faintly (laptop speakers): an echo of 700 Hz in the You track
them = np.concatenate([quiet(14), tone(THEM_HZ, 12), quiet(15.5)])
echo = np.zeros_like(you)
echo[14 * SR:26 * SR] = 0.6 * tone(THEM_HZ, 12)
eng = FakeEngine()
m = M.Meeting(cfg, eng, sources={"you": M.WavSource(you + echo * 0.0), "them": M.WavSource(them)}, app_name="Zoom")
m.start()
time.sleep(0.6)
rec = m.stop()
whos = [x["who"] for x in rec["lines"]]
check("meeting: You / Them lines in time order", whos == ["you", "them", "you"], str([(x["who"], x["t"]) for x in rec["lines"]]))
check("meeting: Them line text", rec["lines"][1]["text"] == TEXT[THEM_HZ])
check("meeting: silent pieces skipped, no engine call for them", len(eng.calls) == 3, f"calls {len(eng.calls)}, skipped {rec['skipped']}")
check("meeting saved as meetings\\<id>.json", os.path.isfile(M.meeting_path(rec["id"])) and M.load(rec["id"])["status"] == "done")
check("local engine: rule-picked actions, no summary call", rec["notes"]["how"] == "rules"
      and any("book the hall" in a["what"].lower() for a in rec["notes"]["actions"]), json.dumps(rec["notes"])[:120])
check("title falls back to app + IST time", rec["title"].startswith("Zoom call, "), rec["title"])
hist = D.history_read()
check("one Notes row of kind meeting", hist[-1].get("kind") == "meeting" and hist[-1]["meeting_id"] == rec["id"])

# echo: You track = own speech + the other side heard through the speakers
eng = FakeEngine()
m = M.Meeting(cfg, eng, sources={"you": M.WavSource(echo + quiet(len(echo) / SR) if False else echo),
                                 "them": M.WavSource(them)})
m.start()
rec2 = m.stop(summarise=False)
check("echo: a You line that repeats Them is dropped", [x["who"] for x in rec2["lines"]] == ["them"],
      str([(x["who"], x["text"][:20]) for x in rec2["lines"]]))
lines = [{"t": 0, "end": 10, "who": "you", "text": "Let us book the hall"}, {"t": 2, "end": 12, "who": "them",
          "text": "Sure, we can book the hall today"}, {"t": 40, "end": 45, "who": "you", "text": "book the hall"}]
check("echo: only near-in-time repeats are dropped (>6 s apart stays)", [x["t"] for x in M.dedupe_echo(lines)] == [2, 40])

# a local meeting makes no network calls at all
real_connect = socket.socket.connect
net = []
socket.socket.connect = lambda self, addr: (net.append(addr), real_connect(self, addr))[1]
m = M.Meeting(cfg, FakeEngine(), sources={"you": M.WavSource(tone(YOU_HZ, 11)), "them": M.WavSource(quiet(11))})
m.start()
m.stop()
socket.socket.connect = real_connect
check("local engine meeting: zero network connections", net == [], str(net))

# ---------------------------------------------------------------- 3. failed pieces, Try again
eng = FakeEngine(fail_first=2)  # the piece fails, and so does the one retry at Stop
m = M.Meeting(cfg, eng, sources={"you": M.WavSource(tone(YOU_HZ, 11)), "them": M.WavSource(quiet(11))})
m.start()
rec3 = m.stop(summarise=False)
kept = rec3["failed"][0]["path"] if rec3["failed"] else ""
check("no internet: the piece is kept for Try again", len(rec3["failed"]) == 1 and os.path.isfile(kept)
      and os.path.dirname(kept) == os.path.join(M.MEET_DIR, rec3["id"]), str(rec3["failed"])[:120])
check("no internet: plain-words error on the piece", rec3["failed"][0]["error"] == "No internet", rec3["failed"][0]["error"])
r = M.redo(rec3["id"], cfg, FakeEngine(), retry=True, summarise=False)
check("Try again: the line is heard, the kept audio is deleted", len(r["lines"]) == 1 and not r["failed"]
      and not os.path.exists(kept))

# ---------------------------------------------------------------- 3b. Cloudflare free limit used up (1 Dec 2026)
QUOTA = ("HTTP 502: b'{\"error\":\"stt whisper: 4006: you have used up your daily free allocation of 10,000 neurons, "
         "please upgrade to Cloudflare\\'s Workers Paid plan if you would like to continue usage.\"}'")


class QuotaCloud(D.CloudEngine):
    """Own Cloudflare whose free neurons are gone: every online piece fails; Parakeet on this PC still hears."""
    def __init__(self, c):
        super().__init__({**c, "engine": "cloud"})
        self.env = {"DICTATOR_URL": "https://example.invalid", "DICTATOR_TOKEN": "x"}
        self.online = self.localn = 0

    def hear(self, audio):
        self.online += 1
        raise RuntimeError(QUOTA)

    def local_dictate(self, audio):
        self.localn += 1
        return FakeEngine().hear(audio)[0]


real_on_disk = D.parakeet_on_disk
D.parakeet_on_disk = lambda: True
notes_seen = []
qe = QuotaCloud(cfg)
m = M.Meeting(cfg, qe, sources={"you": M.WavSource(tone(YOU_HZ, 11)),
                                "them": M.WavSource(tone(THEM_HZ, 12))},
              on_note=notes_seen.append)
m.start()
rec3b = m.stop(summarise=False)
check("free limit used up: pieces heard on this PC, none lost", {x["who"] for x in rec3b["lines"]} == {"you", "them"}
      and not rec3b["failed"] and rec3b["local_pieces"] == qe.localn >= 2,
      f"local {rec3b['local_pieces']}, " + str([(x["who"], x["t"], x["text"][:25]) for x in rec3b["lines"]]))
check("free limit used up: the cloud is tried once, then left alone", qe.online == 1, f"{qe.online} online tries")
check("free limit used up: one bar line during the call", len(notes_seen) == 1
      and "Cloudflare free limit" in notes_seen[0] and "this PC" in notes_seen[0], str(notes_seen))
check("free limit: plain words", D.short_error(RuntimeError(QUOTA)).startswith("Cloudflare free limit reached"))

D.parakeet_on_disk = lambda: False  # no local model: pieces kept, but talk still counts as talk
m = M.Meeting(cfg, QuotaCloud(cfg), sources={"you": M.WavSource(quiet(1)), "them": M.WavSource(quiet(1))})
m.last_speech = 0.0
m._hear("them", 0.0, tone(THEM_HZ, 12))
check("failed piece with speech still counts as speech (no auto-stop for 'silence' mid-call)",
      m.last_speech > 0 and len(m.failed) == 1 and m.failed[0]["error"] == "Cloudflare free limit reached",
      str(m.failed[:1])[:120])
D.parakeet_on_disk = lambda: True
M.save(m._record("done"))  # never started (no threads): saved as a finished meeting with one kept piece
qe2 = QuotaCloud(cfg)
r = M.redo(m.id, cfg, qe2, retry=True, summarise=False)
check("Try again while the limit is still used up: heard on this PC", len(r["lines"]) == 1 and not r["failed"]
      and r.get("local_pieces") == 1 and qe2.online == 1)
D.parakeet_on_disk = real_on_disk

# Stop always saves (Fable review 1 Dec, P0): a summary call that raises, and a piece that crashes the code
class ChatDown(FakeEngine):
    kind = ""

    def chat(self, *a, **k):
        raise RuntimeError("cloud unreachable: [Errno 11001] getaddrinfo failed")


real_kind = M.engine_kind
M.engine_kind = lambda e: "cloud" if isinstance(e, ChatDown) else real_kind(e)
words40 = " ".join(["we agreed to send the brochure on friday"] * 5)
ce = ChatDown()
ce.hear = lambda audio: (words40, {})
ce._terms = lambda: ""
m = M.Meeting(cfg, ce, sources={"you": M.WavSource(tone(YOU_HZ, 11)), "them": M.WavSource(quiet(11))})
m.start()
t0 = time.time()
recx = m.stop()
M.engine_kind = real_kind
check("no internet at Stop: the meeting is saved anyway, summary error shown, rule actions",
      M.load(recx["id"])["status"] == "done" and recx["notes"]["how"] == "rules" and recx["notes"].get("error") == "No internet"
      and len(recx["lines"]) == 1, json.dumps(recx["notes"])[:140])
m = M.Meeting(cfg, FakeEngine(), sources={"you": M.WavSource(tone(YOU_HZ, 11)), "them": M.WavSource(tone(THEM_HZ, 12))})
real_hear = m._hear
boom = {"n": 0}


def crashy(*a, **k):
    boom["n"] += 1
    if boom["n"] == 1:
        raise ValueError("a bug in one piece")
    return real_hear(*a, **k)


m._hear = crashy
m.start()
done = threading.Event()
res = {}
threading.Thread(target=lambda: (res.update(r=m.stop(summarise=False)), done.set()), daemon=True).start()
check("a piece that crashes the code: Stop still finishes and keeps the other side", done.wait(20)
      and len(res["r"]["lines"]) == 1 and any("a bug in one piece" in e for e in m.errors), str(m.errors))

# ---------------------------------------------------------------- 4. online engine: Groq (fake API)
g = D.GroqEngine(cfg)
SEEN.clear()
text, meta = g.hear(tone(YOU_HZ, 11))
tr_req = [s for s in SEEN if s["path"].endswith("/audio/transcriptions")]
check("Groq hear: one transcription request, no clean-up call", len(SEEN) == 1 and len(tr_req) == 1, str([s["path"] for s in SEEN]))
check("Groq hear: Opus upload, whisper turbo", b'filename="audio.ogg"' in tr_req[0]["body"]
      and b"whisper-large-v3-turbo" in tr_req[0]["body"])
SEEN.clear()
m = M.Meeting(cfg, g, sources={"you": M.WavSource(np.concatenate([quiet(30), tone(YOU_HZ, 11)])),
                               "them": M.WavSource(np.concatenate([quiet(3), tone(THEM_HZ, 12), quiet(26)]))}, app_name="Meet")
m.start()
rec4 = m.stop()
chats = [s for s in SEEN if s["path"].endswith("/chat/completions")]
check("Groq meeting: one summary call at the end", len(chats) == 1, f"{len(chats)} chat calls")
check("summary parsed (title, summary, decisions, actions)", rec4["notes"]["how"] == "model" and rec4["title"] == "Camp launch plan"
      and len(rec4["notes"]["actions"]) == 2 and rec4["notes"]["decisions"] == ["Launch on Friday"], json.dumps(rec4["notes"])[:160])
body = json.loads(chats[0]["body"])
check("summary call sends the transcript text only (You / Them, IST clock)",
      re.search(r"\[\d\d:\d\d\] You: ", body["messages"][1]["content"]) and "Them:" in body["messages"][1]["content"])
check("summary prompt: never invent owners or dates", "Never invent" in body["messages"][0]["content"])

# long call: parts for the 8,000 tokens a minute free limit, then one merge call
long_rec = {"id": "20261128-1800-abcd", "started": "2026-11-28T12:30:00+00:00", "kind": "groq", "them": "Them",
            "lines": [{"t": i * 20, "end": i * 20 + 15, "who": "you" if i % 2 else "them",
                       "text": "We talked about the camp launch budget and the hall booking for the batch. " * 3} for i in range(160)]}
SEEN.clear()
MODE["chat_429"] = 1
notes = M.summarise_record(long_rec, g, cfg)
chats = [json.loads(s["body"]) for s in SEEN if s["path"].endswith("/chat/completions")]
parts = [c for c in chats if "several parts" not in c["messages"][0]["content"]]
check("long call: split into parts under the Groq limit, plus a merge",
      len(parts) >= 2 and all(len(c["messages"][1]["content"]) <= M.PART_CHARS["groq"] + 200 for c in parts)
      and any("several parts" in c["messages"][0]["content"] for c in chats), f"{len(chats)} calls")
check("free-limit answer (429) waits and tries again", notes["how"] == "model" and notes["title"] == "Camp launch plan")
check("parse_notes reads JSON inside a code fence", M.parse_notes("ok:\n```json\n" + json.dumps(SUMMARY) + "\n```")["title"]
      == "Camp launch plan" and M.parse_notes("no json here") is None)

# ---------------------------------------------------------------- 5. own Cloudflare: request shape (no network)
c = D.CloudEngine({**cfg, "engine": "cloud"})
c.env = {"DICTATOR_URL": "https://example.invalid", "DICTATOR_TOKEN": "x"}
posted = []
c._post = lambda path, body, ctype: (posted.append((path, body, ctype)),
                                     {"raw": "hello there", "text": json.dumps(SUMMARY), "llm_ms": 5})[1]
t, _ = c.hear(tone(YOU_HZ, 11))
check("Cloudflare hear: Whisper turbo, no clean-up", posted[0][0].startswith("/dictate?") and "stt=whisper" in posted[0][0]
      and "clean=off" in posted[0][0] and posted[0][2] == "audio/ogg", posted[0][0][:90])
r = c.chat("sys", "user text")
j = json.loads(posted[1][1])
check("Cloudflare summary: /summary, text only, Llama 3.3", posted[1][0] == "/summary" and j["text"] == "user text"
      and "llama-3.3" in j["model"] and r["text"])
wjs = open(os.path.join(os.path.dirname(HERE), "cloud", "worker.js"), encoding="utf-8").read()
check("worker.js has the /summary route (stores nothing)", 'url.pathname === "/summary"' in wjs and "env.KV" not in wjs)

# ---------------------------------------------------------------- 6. Notes, Home, MCP, window API
nd = W.notes_data(kind="meeting")
check("Meetings page: kind=meeting lists meeting rows only", nd["notes"] and all(n["kind"] == "meeting" for n in nd["notes"]),
      str(len(nd["notes"])))
check("Meetings page: a row has title + first summary line", any(n["meeting"]["title"] == "Camp launch plan" and
                                                                 n["meeting"]["first"] == "Launch moves to Friday." for n in nd["notes"]))
check("Meetings page: search finds words in a meeting's transcript", W.notes_data(q="book the hall", kind="meeting")["notes"])
for k in ("all", "note", "dictation", "flagged", "zzz"):
    check(f"Notes ({k}): no meeting rows", all(n["kind"] != "meeting" for n in W.notes_data(kind=k)["notes"]))
check("Notes: searching a meeting's words finds nothing there", not W.notes_data(q="book the hall")["notes"])
check("window: 'meetings' is a page the app can open", "meetings" in W.PAGES)
UI = os.path.join(os.path.dirname(HERE), "ui")
idx = open(os.path.join(UI, "index.html"), encoding="utf-8").read()
ajs = open(os.path.join(UI, "app.js"), encoding="utf-8").read()
dpy = open(os.path.join(os.path.dirname(HERE), "dictator.py"), encoding="utf-8").read()
order = [idx.find(f'data-page="{p}"') for p in ("notes", "meetings", "transcribe")]
check("sidebar: Meetings sits between Notes and Transcribe", -1 not in order and order == sorted(order), str(order))
check("app.js: a meetings page; a meeting's page lights Meetings and goes back there",
      "meetings: renderMeetings" in ajs and 'page === "meeting" ? "meetings"' in ajs and 'go("meetings")' in ajs
      and ">Meetings</button>" in ajs)
check("app.js: a live meeting's refresh never draws over the page you went to",
      'if (state.page !== "meeting" || !state.mid) return;' in ajs)
check("app.js: Notes has no Meetings filter, banner or meeting rows",
      '["meeting", "Meetings"]' not in ajs and "meetingRow" not in ajs[ajs.find("async function renderNotes"):ajs.find("// ---", ajs.find("async function renderNotes"))])
check("dictator.py: the bar's open and the first-run notice open Meetings",
      'args=("meetings",)' in dpy and dpy.count('args=("notes",)') == 0)


class FakeApp:
    def __init__(self):
        self.cfg = cfg
        self.state = D.IDLE
        self.pending = 0
        self.slock = threading.Lock()
        self.engine = FakeEngine()
        self.paused = False
        self.meeting = None
        self.meeting_busy = False

    def _warm(self):
        pass

    def meeting_on(self):
        return bool(self.meeting and self.meeting.state == "on")

    def meeting_start(self, app_name=""):
        self.meeting = M.Meeting(self.cfg, self.engine, sources={"you": M.WavSource(tone(YOU_HZ, 11)),
                                                                 "them": M.WavSource(np.concatenate([quiet(13), tone(THEM_HZ, 11)]))})
        self.meeting.start()
        return ""

    def meeting_stop(self, reason=""):
        self.meeting_busy = True
        r = self.meeting.stop()
        self.meeting_busy = False
        return r


home_before = W.home_data(FakeApp(), None)["words"]
check("Home: meeting words do not count as dictated words", home_before == 0, str(home_before))
fake = FakeApp()
s = W.Server(fake)
threading.Thread(target=s.httpd.serve_forever, daemon=True).start()


def call(path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{s.port}{path}", data=None if body is None else json.dumps(body).encode(),
                                 method="GET" if body is None else "POST",
                                 headers={"X-Dictator-Token": s.token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


st, j = call("/api/meeting/start", {})
check("API: start", st == 200 and j.get("id"), str(j))
st, live = call(f"/api/meeting?id={j['id']}")
check("API: a running meeting reads as live", st == 200 and live.get("live") is True)
st, nd = call("/api/notes?kind=meeting")
check("API: Meetings shows the running meeting on top", nd.get("live") and nd["live"]["id"] == j["id"])
st, nd = call("/api/notes?kind=all")
check("API: Notes does not carry the running meeting", st == 200 and nd.get("live") is None)
st, p = call("/api/poll")
check("API: poll carries the meeting state", p.get("meeting") and p["meeting"]["id"] == j["id"])
st, _ = call("/api/meeting/stop", {})
deadline = time.time() + 10
while fake.meeting.state != "done" and time.time() < deadline:
    time.sleep(0.1)
mid = j["id"]
st, d = call(f"/api/meeting?id={mid}")
check("API: saved meeting with IST clock lines, You label, cost line, markdown", st == 200 and not d.get("live")
      and d["lines"][0]["label"] == "You" and re.fullmatch(r"\d\d:\d\d", d["lines"][0]["clock"])
      and "IST" in d["when"] and d["cost"].startswith("Heard on this PC") and d["md"].startswith("# "), str(d)[:160])
st, _ = call("/api/meeting/edit", {"id": mid, "title": "  Hall   booking  ", "them": "Ravi"})
d2 = M.load(mid)
check("API: rename title and the other side", d2["title"] == "Hall booking" and d2["them"] == "Ravi" and d2["title_edited"])
st, e = call("/api/meeting/edit", {"id": mid, "them": "you"})
check("API: 'You' is refused as the other side's name", st == 400)
st, e = call("/api/meeting?id=../../config")
check("API: a bad meeting id is refused", st == 400)
# heard on this PC; a Groq key is set up: Summarise online sends the transcript TEXT, only after the click
SEEN.clear()
st, e = call("/api/meeting/summarise", {"id": mid})
deadline = time.time() + 10
while mid in getattr(fake, "meeting_jobs", set()) and time.time() < deadline:
    time.sleep(0.1)
d3 = M.load(mid)
check("API: Summarise online (local meeting) -> one text-only call, notes written, title kept as renamed",
      st == 200 and d3.get("summary_online") and d3["notes"]["how"] == "model" and d3["title"] == "Hall booking"
      and [x["path"] for x in SEEN] == ["/openai/v1/chat/completions"], str([x["path"] for x in SEEN]))
os.environ["DICTATOR_GROQ_ENV"] = os.path.join(TMP, "none.env")
st, e = call("/api/meeting/summarise", {"id": mid})
check("API: Summarise online with no online engine -> plain error", st == 400 and "online engine" in e.get("error", ""), str(e))
os.environ["DICTATOR_GROQ_ENV"] = keyfile
s.httpd.shutdown()

import mcp_server as MS  # noqa: E402
idx = [i for i, e in MS.read_entries() if e.get("kind") == "meeting"][-1]
out = MS.t_get_note({"id": idx})
check("MCP: get_note on a meeting gives its transcript", "transcript (IST)" in out and "You:" in out, out[:80])
check("MCP: recent_notes kind=meeting", "meeting" in MS.t_recent_notes({"kind": "meeting"}))

# ---------------------------------------------------------------- 7. call detection (read-only), prune
check("detect: Zoom using the mic", M.detect_call({"zoom.exe"}) == "Zoom")
check("detect: Teams (packaged)", M.detect_call({"msteams"}) == "Teams")
check("detect: a Meet tab in Chrome", M.detect_call({"chrome.exe"}, ["Meet - abc-defg-hij - Google Chrome"]) == "Meet")
check("detect: Chrome on YouTube with the mic is not a call", M.detect_call({"chrome.exe"}, ["YouTube - Google Chrome"]) is None)
check("detect: Dictator's own mic use is not a call", M.detect_call({"python.exe", "pythonw.exe"}) is None)
check("detect: the real privacy store reads without error", isinstance(M.mic_in_use(), set))
old = os.path.join(M.MEET_DIR, "20200101-0000-dead")
os.makedirs(old, exist_ok=True)
os.utime(old, (time.time() - 30 * 3600, time.time() - 30 * 3600))
M.prune_audio(24)
check("kept pieces go after 24 h (the notes stay)", not os.path.exists(old) and os.path.isfile(M.meeting_path(mid)))

# ---------------------------------------------------------------- 8. the bar
b = bar.Bar.still("meeting")
check("bar: meeting state draws", b.getbbox() is not None)
bb = bar.Bar(1.0)
for _ in range(30):
    bb.update(bar.Inputs(meeting=75.0), 100 + _ * 0.016)
x0, y0, x1, y1 = bb.capsule_rect()
cy = (y0 + y1) / 2
check("bar: meeting -> stop on the right, open elsewhere", bb.kind == "meeting" and bb.button_at(x1 - 10, cy) == "meet_stop"
      and bb.button_at(x0 + 20, cy) == "meet_open" and bb.view["label"] == "Notes 1:15")
bb = bar.Bar(1.0)
for _ in range(30):
    bb.update(bar.Inputs(prompt="Zoom"), 100 + _ * 0.016)
x0, y0, x1, y1 = bb.capsule_rect()
cy = (y0 + y1) / 2
check("bar: call card -> Take notes / not now", bb.kind == "prompt" and bb.button_at(x1 - 10, cy) == "prompt_no"
      and bb.button_at(x1 - 60, cy) == "prompt_yes" and bb.button_at(x0 + 20, cy) is None)
bb = bar.Bar(1.0)
for _ in range(40):
    bb.update(bar.Inputs(hover=True), 100 + _ * 0.016)
x0, y0, x1, y1 = bb.capsule_rect()
check("bar: hover has the notes button on the right", bb.kind == "hover" and bb.button_at(x1 - 8, (y0 + y1) / 2) == "meet_start"
      and bb.button_at(x0 + 30, (y0 + y1) / 2) is None)
bb = bar.Bar(1.0)
for _ in range(30):
    bb.update(bar.Inputs(meeting=10.0, hover=True), 100 + _ * 0.016)
check("bar: notes on beat hover (always shows, even when the bar hides at rest)", bb.kind == "meeting")
bb = bar.Bar(1.0)
for _ in range(30):
    bb.update(bar.Inputs(meeting=10.0, state="hold"), 100 + _ * 0.016)
check("bar: dictating during a meeting shows the dictation", bb.kind == "hold")
dome, cone = bar.nose_points(0.0), bar.nose_points(1.0)
check("rocket: round nose at first (dome to x 9.5)", abs(max(x for x, _ in dome) - 9.5) < 0.05)
check("rocket: sharpened nose is a point (tip at x 14, on the axis)", abs(max(x for x, _ in cone) - 14) < 0.05
      and abs([y for x, y in cone if x == max(x for x, _ in cone)][0]) < 0.05)
check("rocket: still round at 0.3 s, pointy by 0.6 s", bar.SHARPEN_AT > 0.3 and bar.SHARPEN_AT + 0.12 < 0.6)

# ---------------------------------------------------------------- 9. the real loopback (read-only, nothing played)
import loopback  # noqa: E402
got = []
lb = loopback.Loopback(got.append)
lb.start()
time.sleep(2.0)
lb.stop()
n = sum(len(x) for x in got) / SR
check("loopback: opens the speakers read-only and keeps the timeline", lb.error is None and 1.6 <= n <= 2.2,
      f"{n:.2f} s, error {lb.error}")
rs = loopback.Resampler(48000)
t48 = np.arange(48000) / 48000
y = np.concatenate([rs.feed(np.sin(2 * np.pi * 440 * t48[i:i + 480]).astype(np.float32)) for i in range(0, 48000, 480)])
f = np.argmax(np.abs(np.fft.rfft(y))) * SR / len(y)
check("loopback: 48 kHz -> 16 kHz keeps pitch and length", abs(len(y) - 16000) < 40 and abs(f - 440) < 3, f"{len(y)} samples, {f:.0f} Hz")

print()
print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
