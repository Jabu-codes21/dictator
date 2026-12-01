"""Serve the main window against a stand-in app with sample meetings (a summarised Groq call, a call heard on this PC
with rule-picked actions, one with pieces that could not be sent) and a live meeting you can Start / Stop from the
Meetings page, for a browser check of Meetings, a Meeting page, and Notes (no meetings there). Temporary APPDATA; window.find_window
patched so the live Dictator window is never touched; no mic, no speakers, no network. Prints the page URL.

    python tests\\meeting_preview.py [--port-file PATH]
"""
import datetime as dt
import json
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="dictator-meetprev-")
os.environ["APPDATA"] = TMP
os.environ["DICTATOR_GROQ_ENV"] = os.path.join(TMP, "none.env")  # no online engine: Summarise online stays hidden
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import numpy as np  # noqa: E402
import dictator as D  # noqa: E402
import meeting as M  # noqa: E402
import window as W  # noqa: E402

W.find_window = lambda: None
W.close_window = lambda hwnd=None: False
SR = D.SR

cfg = D.load_config()
cfg.update(engine="cloud", setup_done=True, meeting_consent_seen=True)
with open(D.CONFIG_PATH, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2)

now = dt.datetime.now(dt.timezone.utc)
CALL = [("them", "Hi, thanks for joining. So the plan was to launch the summer camp page on Wednesday."),
        ("you", "Right, but the brochure is not ready yet. Can we move the launch to Friday?"),
        ("them", "Friday works. Ravi, can you send the final brochure by Thursday evening?"),
        ("them", "Yes, I will send it by Thursday evening, and I'll share the photos too."),
        ("you", "Great. I'll book the hall for the parent session and send the invite to the families."),
        ("them", "And let's keep the fee at forty-five thousand a week, same as last year."),
        ("you", "Agreed. I'll update the payment links tonight.")]


def make(mid_minutes_ago, kind, engine, app, notes, them="Them", failed=None, lines=CALL):
    started = now - dt.timedelta(minutes=mid_minutes_ago)
    rec = {"id": started.astimezone(D.IST).strftime("%Y%m%d-%H%M") + "-" + f"{mid_minutes_ago % 65536:04x}",
           "status": "done", "title": (notes or {}).get("title", ""), "them": them, "app": app,
           "started": started.isoformat(timespec="seconds"), "secs": 22 * 60 + 14, "engine": engine, "kind": kind,
           "lines": [{"t": 20 + i * 41.5, "end": 20 + i * 41.5 + 12, "who": w, "text": t} for i, (w, t) in enumerate(lines)],
           "failed": failed or [], "calls": 58, "skipped": 21, "audio_sent_s": 1310.0, "notes": notes}
    rec["title"] = rec["title"] or M.default_title(rec)
    M.save(rec)
    M.add_history_row(rec)
    return rec


make(200, "cloud", "Cloudflare nova3", "Zoom", {
    "title": "Summer camp launch plan", "how": "model", "calls": 1, "model": "meta/llama-3.3-70b-instruct-fp8-fast",
    "summary": ["The camp page launch moves from Wednesday to Friday.", "The brochure is not final yet; Ravi sends it by Thursday evening.",
                "A parent session will be held in the hall.", "The fee stays at Rs 45,000 a week."],
    "decisions": ["Launch on Friday", "Fee stays at Rs 45,000 a week"],
    "actions": [{"who": "You", "what": "Book the hall for the parent session", "when": ""},
                {"who": "You", "what": "Send the invite to the families", "when": ""},
                {"who": "You", "what": "Update the payment links", "when": "tonight"},
                {"who": "Ravi", "what": "Send the final brochure and the photos", "when": "Thursday evening"}]}, them="Ravi")
rich = make(150, "cloud", "Cloudflare whisper", "Meet", {
    "title": "Parent call: summer camp", "how": "model", "calls": 1, "template": "sales",
    "tldr": "A parent of a Class 7 child asked about the summer camp; the fee and Friday launch were confirmed and she "
            "will decide after the parent session.",
    "summary": ["A parent of a Class 7 child asked about the summer camp."],
    "topics": [{"name": "Her situation", "points": ["Her daughter is in Class 7 and loves robotics.",
                                                   "She worries about the long day away from home."]},
               {"name": "What was offered", "points": ["The camp page launches on Friday.",
                                                      "The fee stays at Rs 45,000 a week, same as last year."]},
               {"name": "Objections", "points": ["Price felt high: answered with the scholarship form."]}],
    "decisions": ["She joins the parent session first"],
    "actions": [{"who": "You", "what": "Send the scholarship form", "when": "tonight", "done": True},
                {"who": "You", "what": "Book the hall for the parent session", "when": ""},
                {"who": "Ravi", "what": "Send the final brochure and the photos", "when": "Thursday evening"}],
    "open_questions": ["Is there a pick-up from Whitefield?"]}, them="Mrs Rao")
rich["my_notes"] = "Ask about pick-up from Whitefield\nScholarship form tonight"
rich["template"] = "sales"
M.save(rich)
rec_local = make(120, "local", "Parakeet v3 int8 on CPU (4 threads)", "Teams", None)
rec_local["notes"] = M.summarise_record(rec_local, D.Engine({**cfg, "engine": "parakeet"}), cfg)
M.save(rec_local)
fail_dir = os.path.join(M.MEET_DIR, "failed-demo")
os.makedirs(fail_dir, exist_ok=True)
piece = os.path.join(fail_dir, "them-000060000.wav")
D.write_wav(piece, np.zeros(SR * 12, np.float32))
make(30, "cloud", "Cloudflare nova3", "Meet", {"title": "", "summary": [], "decisions": [], "actions": [], "how": "too short"},
     failed=[{"who": "them", "t": 60.0, "secs": 12.0, "path": piece, "error": "No internet: Try again from Notes"}],
     lines=CALL[:2])
# a dictation too, so Notes has something (and shows no meetings)
D.history_append({"ts": (now - dt.timedelta(minutes=5)).isoformat(timespec="seconds"), "secs": 2.1, "app": "slack.exe",
                  "status": "ok", "raw": "pushed the fix", "text": "Pushed the fix.", "words": 3,
                  "engine": "Cloudflare nova3", "cloud_stt": "nova3", "stt_ms": 640})


class LiveEngine:
    kind = "parakeet"
    desc = "Parakeet v3 int8 on CPU (preview)"

    def ensure(self):
        pass

    def _terms(self):
        return ""

    def hear(self, audio):
        return "This is a live preview line, heard while the call runs.", {}


class Silent:
    def __init__(self, phase=0):
        self.phase = phase

    def start(self, on_block):
        self.t = threading.Thread(target=self.run, args=(on_block,), daemon=True)
        self.stop_ = False
        self.t.start()

    def run(self, on_block):
        t = np.arange(SR // 50) / SR
        i = self.phase
        while not self.stop_:
            # 11 s of "talk", then a pause: a line every ~12 s
            loud = (i % 600) < 550
            on_block((0.1 * np.sin(2 * np.pi * 300 * t) if loud else np.zeros(len(t))).astype(np.float32))
            i += 1
            time.sleep(0.02)

    def stop(self):
        self.stop_ = True


class FakeApp:
    def __init__(self):
        self.cfg = D.load_config()
        self.state = D.IDLE
        self.pending = 0
        self.slock = threading.Lock()
        self.engine = LiveEngine()
        self.paused = False
        self.meeting = None
        self.meeting_busy = False

    def _warm(self):
        pass

    def meeting_on(self):
        return bool(self.meeting and self.meeting.state == "on")

    def meeting_start(self, app_name="", resume_id=""):
        if self.meeting_on():
            return "notes are already on"
        self.meeting = M.Meeting(self.cfg, self.engine, sources={"you": Silent(), "them": Silent(300)}, app_name="Zoom",
                                 resume=M.load(resume_id) if resume_id else None)
        self.meeting.start()
        if "--stopping" in sys.argv:
            self.meeting.stop_soon("silence")
        return ""

    def meeting_keep_going(self):
        if self.meeting and self.meeting.stop_at:
            self.meeting.keep_going()
            return True
        return False

    def meeting_stop(self, reason=""):
        self.meeting_busy = True
        try:
            return self.meeting.stop()
        finally:
            self.meeting_busy = False


srv = W.Server(FakeApp())
threading.Thread(target=srv.httpd.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.port}/?t={srv.token}#meetings"
print(url, flush=True)
if "--port-file" in sys.argv:
    with open(sys.argv[sys.argv.index("--port-file") + 1], "w") as f:
        f.write(url)
try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    pass
