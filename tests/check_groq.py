"""Offline checks for the Groq engine and the setup helpers: a fake Groq API on 127.0.0.1 checks the request shape
(auth header, multipart fields, chat payload) and the app's handling of 401 / 429 / a refused Opus file / a failing
clean-up. No real key, no network, temporary APPDATA.

    python tests\\check_groq.py
"""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TMP = tempfile.mkdtemp(prefix="dictator-groq-")
os.environ["APPDATA"] = TMP
SEEN = []
MODE = {"stt": "ok", "chat": "ok"}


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
        SEEN.append({"path": self.path, "auth": self.headers.get("Authorization"),
                     "ctype": self.headers.get("Content-Type"), "body": body})
        if self.headers.get("Authorization") != "Bearer FAKE_test_key_not_real_000000":
            return self._send(401, {"error": {"message": "Invalid API Key"}})
        if self.path == "/openai/v1/audio/transcriptions":
            if MODE["stt"] == "429":
                return self._send(429, {"error": {"message": "rate limit"}}, {"retry-after": "7"})
            if MODE["stt"] == "no-ogg" and b'filename="audio.ogg"' in body:
                return self._send(400, {"error": {"message": "could not process file"}})
            return self._send(200, {"text": " Lets meet on Tuesday at four, no wait, sorry, Wednesday at five PM in the office."})
        if self.path == "/openai/v1/chat/completions":
            j = json.loads(body)
            if MODE["chat"] == "fail":
                return self._send(500, {"error": {"message": "boom"}})
            if MODE["chat"] == "no-reasoning" and "reasoning_effort" in j:
                return self._send(400, {"error": {"message": "reasoning_effort is not supported"}})
            return self._send(200, {"choices": [{"message": {"content": "Let's meet on Wednesday at 5 PM in the office."}}]})
        self._send(404, {})


srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["DICTATOR_GROQ_BASE"] = f"http://127.0.0.1:{srv.server_address[1]}"
keyfile = os.path.join(TMP, "groq-test.env")
open(keyfile, "w").write("GROQ_API_KEY=FAKE_test_key_not_real_000000\n")
os.environ["DICTATOR_GROQ_ENV"] = keyfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import dictator as D  # noqa: E402
import setup_tools as S  # noqa: E402

fails = 0


def check(name, ok, extra=""):
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + extra) if extra else ''}")


cfg = D.load_config()
cfg["engine"] = "groq"
cfg["vocabulary"] = ["Dictator", "Groq"]  # a person's own words (new installs start with none)
audio = D._read_wav_16k(os.path.join(HERE, "audio", "correction.wav"))
eng = D.make_engine(cfg)
check("make_engine groq -> GroqEngine (a CloudEngine, so fallback/retry paths apply)",
      isinstance(eng, D.GroqEngine) and isinstance(eng, D.CloudEngine))
check("make_engine parakeet keeps the live cfg", D.make_engine(cfg, "parakeet").cfg is cfg)

raw, text, meta = eng.dictate(audio, "notepad.exe")
stt = [s for s in SEEN if s["path"].endswith("/transcriptions")][-1]
chat = [s for s in SEEN if s["path"].endswith("/completions")][-1]
check("STT: bearer key + multipart", stt["ctype"].startswith("multipart/form-data; boundary="))
check("STT: model, language, prompt, Opus file", all(x in stt["body"] for x in (
    b'name="model"\r\n\r\nwhisper-large-v3-turbo', b'name="language"\r\n\r\nen', b'name="prompt"',
    b'filename="audio.ogg"', b"OggS")))
cj = json.loads(chat["body"])
check("clean-up: gpt-oss-20b, temperature 0, reasoning low, transcript tags",
      cj["model"] == "openai/gpt-oss-20b" and cj["temperature"] == 0 and cj.get("reasoning_effort") == "low"
      and cj["messages"][1]["content"].startswith("<transcript>"))
check("clean-up prompt has terms and the app", "Spell these names" in cj["messages"][0]["content"]
      and "notepad.exe" in cj["messages"][0]["content"] and "{terms}" not in cj["messages"][0]["content"])
check("dictate returns raw + cleaned text", "Wednesday" in raw and text == "Let's meet on Wednesday at 5 PM in the office.",
      repr(text))
check("meta names the models", meta["stt"] == "whisper-large-v3-turbo" and meta["model"] == "openai/gpt-oss-20b")

MODE["chat"] = "no-reasoning"
_, text, _ = eng.dictate(audio)
check("a model without reasoning_effort: retried without it", text and "Wednesday" in text)

MODE["chat"] = "fail"
raw, text, meta = eng.dictate(audio)
check("clean-up failure: raw text kept, no crash", text is None and "Wednesday" in raw and meta.get("llm_error"))
MODE["chat"] = "ok"

MODE["stt"] = "no-ogg"
raw, _, _ = eng.dictate(audio)
last = [s for s in SEEN if s["path"].endswith("/transcriptions")][-1]
check("Opus refused (400): resent as WAV", b'filename="audio.wav"' in last["body"] and b"RIFF" in last["body"] and raw)

MODE["stt"] = "429"
try:
    eng.dictate(audio)
    check("429 raises", False)
except D.GroqError as e:
    check("429: clear 'free limit' error with retry-after", e.status == 429 and "free limit" in str(e) and "7" in str(e))
MODE["stt"] = "ok"

bad = D.GroqEngine.__new__(D.GroqEngine)
D.GroqEngine.__init__(bad, cfg)
bad.env["GROQ_API_KEY"] = "gsk_wrong"
try:
    bad.dictate(audio)
    check("401 raises", False)
except D.GroqError as e:
    check("401: says the key is wrong", e.status == 401 and "key is wrong" in str(e))

nokey = dict(os.environ)
os.environ["DICTATOR_GROQ_ENV"] = os.path.join(TMP, "missing.env")
try:
    D.GroqEngine(cfg).dictate(audio)
    check("no key raises", False)
except RuntimeError as e:
    check("no key: tells you to open Setup", "open Setup" in str(e))
os.environ["DICTATOR_GROQ_ENV"] = keyfile

# set-key: clipboard in, file out, nothing printed, clipboard cleared
saved = D.clipboard_get_text()
try:
    import io
    import contextlib
    D.clipboard_set_text("not a key")
    with contextlib.redirect_stdout(io.StringIO()) as o:
        rc = S.cmd_set_key(["groq"])
    check("set-key groq rejects a non-key clipboard", rc == 1 and not os.path.exists(os.path.join(TMP, "dictator", "groq.env")))
    D.clipboard_set_text("gsk_FAKE_for_tests_only_0000000000")
    with contextlib.redirect_stdout(io.StringIO()) as o:
        rc = S.cmd_set_key(["groq"])
    out = o.getvalue()
    gp = os.path.join(TMP, "dictator", "groq.env")
    check("set-key groq saves the key, never prints it, clears the clipboard",
          rc == 0 and open(gp).read() == "GROQ_API_KEY=gsk_FAKE_for_tests_only_0000000000\n"
          and "gsk_FAKE" not in out and not D.clipboard_get_text())
    D.clipboard_set_text("tok_abcdefghijklmnopqrstuvwxyz")
    with contextlib.redirect_stdout(io.StringIO()):
        rc1 = S.cmd_set_key(["cloud", "https://dictator.example.workers.dev"])
        D.clipboard_set_text("tok_second_abcdefghijklmnopqrstuvwxyz")
        rc2 = S.cmd_set_key(["cloud", "https://dictator.example.workers.dev"])
    check("set-key cloud saves once, refuses to overwrite without --replace", rc1 == 0 and rc2 == 1)
finally:
    D.clipboard_set_text(saved or "")

# set-engine and the hardware assessment
with contextlib.redirect_stdout(io.StringIO()):
    S.cmd_set_engine(["groq"])
check("set-engine groq writes config", json.load(open(D.CONFIG_PATH))["engine"] == "groq")
hw = {"threads": 20, "ram_gb": 16, "laptop": True, "disk_free_gb": 50,
      "gpus": [{"name": "NVIDIA GeForce RTX 4060 Laptop GPU", "vendor": "nvidia", "vram_gb": 8}]}
ids = {o["id"]: o for o in S.assess(hw)}
check("assess: Groq fits (recommend() picks the suggestion), Cloudflare offered, GPU possible with laptop caution",
      ids["groq"]["fit"] == "ok" and "cloudflare" in ids and ids["whisper-gpu"]["fit"] == "possible"
      and "battery" in ids["whisper-gpu"]["caution"])
ids = {o["id"]: o for o in S.assess({"threads": 4, "ram_gb": 4, "gpus": [{"name": "Intel UHD", "vendor": "intel", "vram_gb": 1}]})}
check("assess: low RAM -> local not recommended; Intel GPU -> unavailable",
      ids["parakeet"]["fit"] == "not_recommended" and ids["whisper-gpu"]["fit"] == "unavailable")

calm_desktop = {"threads": 16, "ram_gb": 32, "laptop": False, "on_ac": None, "cpu_busy_pct": 8, "gpus": []}
check("recommend: strong calm desktop -> local processor", S.recommend(calm_desktop)["id"] == "parakeet")
check("recommend: same PC but busy -> Groq", S.recommend({**calm_desktop, "cpu_busy_pct": 80})["id"] == "groq")
check("recommend: Hindi on a strong CPU, no GPU -> Groq", S.recommend(calm_desktop, "hi")["id"] == "groq")
gpu_desk = {**calm_desktop, "threads": 8, "gpus": [{"name": "NVIDIA RTX 4070", "vendor": "nvidia", "vram_gb": 12,
                                                    "busy_pct": 3, "temp_c": 45}]}
check("recommend: modest CPU + idle 12 GB NVIDIA desktop -> local GPU", S.recommend(gpu_desk)["id"] == "whisper-gpu")
check("recommend: same but GPU hot -> Groq",
      S.recommend({**gpu_desk, "gpus": [{**gpu_desk["gpus"][0], "temp_c": 80}]})["id"] == "groq")
lap = {"threads": 20, "ram_gb": 24, "laptop": True, "on_ac": True, "cpu_busy_pct": 10, "gpus": []}
check("recommend: strong laptop on charger -> local; on battery -> Groq",
      S.recommend(lap)["id"] == "parakeet" and S.recommend({**lap, "on_ac": False})["id"] == "groq")
check("recommend: light PC -> Groq, and says why Groq over Cloudflare",
      "Cloudflare needs Node.js" in S.recommend({"threads": 4, "ram_gb": 8, "gpus": [], "cpu_busy_pct": 5})["reason"])

# --- friend-readiness (28 Nov review): no engine before the owner picks, Cloudflare never replaces a server it did
# not make, plain-words errors, language saved, ARM PCs
import re  # noqa: E402
import numpy as np  # noqa: E402
import window as W  # noqa: E402


def raises_msg(fn, part):
    try:
        fn()
    except Exception as e:
        return part in str(e)
    return False


check("a new install has no engine: NoEngine, never a download",
      isinstance(D.make_engine({**D.DEFAULTS}), D.NoEngine) and raises_msg(D.make_engine({**D.DEFAULTS}).ensure, "open Setup"))
check("needs_setup: new install yes; engine picked or setup done no",
      W.needs_setup({**D.DEFAULTS}) and not W.needs_setup({**D.DEFAULTS, "engine": "cloud"})
      and not W.needs_setup({**D.DEFAULTS, "setup_done": True}))
_ce = os.environ.pop("DICTATOR_CLOUD_ENV", None)
_cp = os.path.join(D.APP_DIR, "cloud.env")
if not os.path.exists(_cp):
    check("CloudEngine without cloud.env points to Setup, not a missing script",
          raises_msg(D.CloudEngine({**D.DEFAULTS, "engine": "cloud"}).ensure, "open Setup"))
if _ce:
    os.environ["DICTATOR_CLOUD_ENV"] = _ce
check("bar errors are plain words",
      D.short_error(D.GroqError(401, "the Groq key is wrong: open Setup and paste a new one")) == "Groq key is wrong: open Setup"
      and "free limit" in D.short_error(D.GroqError(429, "Groq free limit reached, try again in 7 s"))
      and "No internet" in D.short_error(RuntimeError("Groq unreachable: [Errno 11001] getaddrinfo failed"))
      and "dictator" not in D.short_error(RuntimeError("boom")).lower())
_old = os.environ.get("DICTATOR_GROQ_BASE")
os.environ["DICTATOR_GROQ_BASE"] = "http://evil.example.org"
check("Groq base: plain http only to this PC", D._groq_base() == "https://api.groq.com")
os.environ["DICTATOR_GROQ_BASE"] = _old
check("parakeet_on_disk answers yes/no", isinstance(D.parakeet_on_disk(), bool))
wav = D._read_wav_16k(S.TEST_CLIP)
check("the test clip is read without faster-whisper", wav.dtype == np.float32 and len(wav) > D.SR)

with contextlib.redirect_stdout(io.StringIO()):
    rc_cloud = S.cmd_set_engine(["cloud"])
    rc_hi = S.cmd_set_engine(["groq", "--lang=hi"])
check("set-engine: 'cloud' alone is not a choice; --lang=hi saves auto-detect",
      rc_cloud == 2 and rc_hi == 0 and json.load(open(D.CONFIG_PATH))["language"] == "auto")
with contextlib.redirect_stdout(io.StringIO()):
    S.cmd_set_engine(["groq", "--lang=en"])

envp = os.path.join(D.APP_DIR, "cloud.env")
before = open(envp, encoding="utf-8").read()  # written by set-key cloud above: NOT made by setup-cloudflare
said = []
rc = S.setup_cloudflare(["--replace"], said.append)
check("setup-cloudflare never replaces a server it did not make, even with --replace",
      rc == 1 and open(envp, encoding="utf-8").read() == before and "will not replace" in " ".join(said))
ours = {"DICTATOR_URL": "https://dictator-abc123.x.workers.dev", "DICTATOR_TOKEN": "t" * 30,
        "DICTATOR_WORKER": "dictator-abc123", "DICTATOR_MADE_BY": S.MADE_BY}
with open(envp, "w", encoding="utf-8") as f:
    f.write("".join(f"{k}={v}\n" for k, v in ours.items()))
said = []
rc = S.setup_cloudflare([], said.append)
check("setup-cloudflare: its own server is replaced only with --replace", rc == 1 and "--replace" in " ".join(said))
n1, n2 = S.worker_name({}), S.worker_name({})
check("a new Worker gets its own unique name (never plain 'dictator')",
      bool(re.fullmatch(r"dictator-[0-9a-f]{6}", n1)) and n1 != n2 and S.worker_name(ours) == "dictator-abc123"
      and 'name = "dictator-abc123"' in S.wrangler_toml("dictator-abc123"))
check("cloud_env_ours: marker + own name only", S.cloud_env_ours(ours) and not S.cloud_env_ours(
    {**ours, "DICTATOR_MADE_BY": ""}) and not S.cloud_env_ours({**ours, "DICTATOR_WORKER": "dictator"}))
os.remove(envp)

arm = {"threads": 8, "ram_gb": 16, "arm": True, "gpus": [], "cpu_busy_pct": 5}
ids = {o["id"]: o for o in S.assess(arm)}
check("ARM PC: local options not offered, suggestion is online",
      ids["parakeet"]["fit"] == "unavailable" and ids["whisper-gpu"]["fit"] == "unavailable"
      and S.recommend(arm)["id"] == "groq")

srv.shutdown()
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
