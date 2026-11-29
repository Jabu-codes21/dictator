"""Serve the main window against a stand-in app with sample Notes (engine labels, a playable recording, a flagged
row), quick inserts and tones, for a browser check of the Notes row and the Settings sections. Temporary APPDATA;
window.find_window patched so the live Dictator window is never closed. Prints the page URL; Ctrl+C stops it.

    python tests\\features_preview.py [--port-file PATH]
"""
import datetime as dt
import json
import os
import sys
import tempfile
import threading
import time

TMP = tempfile.mkdtemp(prefix="dictator-featprev-")
os.environ["APPDATA"] = TMP
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import numpy as np  # noqa: E402
import dictator as D  # noqa: E402
import window as W  # noqa: E402

W.find_window = lambda: None
W.close_window = lambda hwnd=None: False

cfg = D.load_config()
cfg.update(engine="cloud", setup_done=True,
           snippets={"insert my email": "asha@example.com",
                     "camp link": "https://example.com/camp?utm_source=dictator&utm_medium=chat",
                     "sign off": "Thanks,\nAsha"},
           tones={"chats": "very_casual", "work": "casual", "email": "formal", "other": "formal"},
           vocabulary=["BrightPath", "Hormozi", "Fiverr"], dictionary={"her mozi": "Hormozi", "fiver": "Fiverr"},
           learned=[{"word": "Hormozi", "said": ["her mozi"], "at": ""}, {"word": "Fiverr", "said": ["fiver"], "at": ""}])
with open(D.CONFIG_PATH, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2)

os.makedirs(D.REC_DIR, exist_ok=True)
now = dt.datetime.now(dt.timezone.utc)
t = np.arange(int(1.2 * D.SR)) / D.SR
tone = (0.2 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
rows = [
    ("whatsapp.exe", "haha ok see you at 5", {"engine": "Cloudflare nova3", "cloud_stt": "nova3", "cloud_model": "rules", "stt_ms": 640}),
    ("slack.exe", "Pushed the fix, can you check the login page", {"engine": "Cloudflare nova3", "cloud_stt": "nova3",
     "cloud_model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast", "stt_ms": 1180}),
    ("chrome.exe", "Hi Ravi,\nThe camp dates are confirmed for May.\nThanks,\nAsha", {"engine": "Groq whisper-large-v3-turbo",
     "cloud_stt": "whisper-large-v3-turbo", "cloud_model": "openai/gpt-oss-20b", "stt_ms": 950}),
    ("code.exe", "Fable review of the setup page is done.", {"engine": "Cloudflare nova3", "cloud_stt": "parakeet-local", "stt_ms": 2100}),
]
for i, (exe, text, meta) in enumerate(rows):
    ts = (now - dt.timedelta(minutes=10 * (len(rows) - i))).isoformat(timespec="seconds")
    wav = os.path.join(D.REC_DIR, f"preview{i}.wav")
    D.write_wav(wav, tone)
    D.history_append({"ts": ts, "secs": 1.2, "app": exe, "audio": wav, "status": "ok", "raw": text, "text": text,
                      "words": len(text.split()), **meta})
W.flag_entry(3, True)


class FakeApp:
    def __init__(self):
        self.cfg = D.load_config()
        self.state = D.IDLE
        self.pending = 0
        self.slock = threading.Lock()
        self.engine = D.NoEngine(self.cfg)
        self.paused = False

    def _warm(self):
        pass


srv = W.Server(FakeApp())
threading.Thread(target=srv.httpd.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.port}/?t={srv.token}#notes"
print(url, flush=True)
if "--port-file" in sys.argv:
    with open(sys.argv[sys.argv.index("--port-file") + 1], "w") as f:
        f.write(url)
try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    pass
