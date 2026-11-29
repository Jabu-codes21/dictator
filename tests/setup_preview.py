"""Serve the Setup page against a stand-in app for a browser check, without touching the running Dictator:
temporary APPDATA, a fake Groq API on 127.0.0.1 (accepts the key FAKE_groq_key_for_preview_000), and
window.find_window patched so the live Dictator window is never closed. Prints the page URL; Ctrl+C stops it.

    python tests\\setup_preview.py [--port-file PATH]
"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TMP = tempfile.mkdtemp(prefix="dictator-setup-")
os.environ["APPDATA"] = TMP
KEY = "FAKE_groq_key_for_preview_000"


class FakeGroq(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            code, obj = 401, {"error": {"message": "Invalid API Key"}}
        elif self.path.endswith("/transcriptions"):
            code, obj = 200, {"text": "Lets meet on Tuesday at four, no wait, sorry, Wednesday at five PM in the office."}
        else:
            code, obj = 200, {"choices": [{"message": {"content": "Let's meet on Wednesday at 5 PM in the office."}}]}
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


g = ThreadingHTTPServer(("127.0.0.1", 0), FakeGroq)
threading.Thread(target=g.serve_forever, daemon=True).start()
os.environ["DICTATOR_GROQ_BASE"] = f"http://127.0.0.1:{g.server_address[1]}"

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import dictator as D  # noqa: E402
import window as W  # noqa: E402

W.find_window = lambda: None  # never close or focus the real Dictator window
W.close_window = lambda hwnd=None: False


class FakeApp:
    def __init__(self):
        self.cfg = D.load_config()
        self.state = D.IDLE
        self.pending = 0
        self.slock = threading.Lock()
        self.engine = D.make_engine(self.cfg)
        self.paused = False

    def _warm(self):
        pass


app = FakeApp()
srv = W.Server(app)
srv.httpd.server_close() if False else None
threading.Thread(target=srv.httpd.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.port}/?t={srv.token}#setup"
print(url, flush=True)
if "--port-file" in sys.argv:
    with open(sys.argv[sys.argv.index("--port-file") + 1], "w") as f:
        f.write(url)
print(f"needs_setup on this fresh APPDATA: {W.needs_setup(app.cfg)}", flush=True)
try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    pass
