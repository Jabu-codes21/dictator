"""Meeting notes: both sides of a call, with no bot joining the meeting.

"Them" = what the PC plays (loopback.py, WASAPI loopback of the default speakers/headset); "You" = the microphone.
Each side is cut at pauses into 10-30 s pieces; silent pieces are skipped (no engine call, no cost); the rest are
transcribed WHILE the call runs on the engine the person picked (own Groq / own Cloudflare Worker with Whisper turbo
/ Parakeet on this PC), so the transcript is ready seconds after Stop. At Stop: the two sides are merged by time, a
"You" line that only repeats the other side (speaker echo) is dropped, and one clean-up-model call writes the title,
summary, decisions and action items. Saved as `meetings\\<id>.json` (kept on this PC) plus one Notes row
(kind "meeting"). Audio pieces live only in memory; a piece that could not be sent is kept in `meetings\\<id>\\` for
"Try again" and deleted after meeting_keep_audio_hours. The online engines keep nothing: each piece is answered and
forgotten.

    m = Meeting(cfg, engine)                    # real sources (mic + loopback)
    m = Meeting(cfg, engine, sources={"you": WavSource(a), "them": WavSource(b)})   # tests
    m.start(); ...; result = m.stop()
"""
from __future__ import annotations

import collections
import ctypes
import ctypes.wintypes as wt
import datetime as dt
import json
import os
import queue
import re
import secrets
import shutil
import threading
import time
import winreg

import numpy as np

import dictator as D

SR = D.SR
MEET_DIR = os.path.join(D.APP_DIR, "meetings")
PIECE_MIN_S, PIECE_MAX_S = 10.0, 30.0   # Groq bills every clip as at least 10 s
QUIET_DB = -45.0                         # a pause: 20 ms frames under this
PAUSE_S = 0.7                            # a pause this long after PIECE_MIN_S ends a piece early
SILENT_DB = -50.0                        # a piece whose speech level is under this is skipped
ECHO_SHARE, ECHO_SLACK_S = 0.6, 6.0
PART_CHARS = {"groq": 16000, "cloud": 60000}  # Groq free = 8,000 tokens a minute; Llama 3.3 on Workers AI = 24k context
CLOUD_PAUSE_S = 300.0                    # after an online piece fails, pieces are heard on this PC this long
STOP_WAIT_S = 600.0                      # Stop waits at most this long for the pieces still being heard


def ist_now() -> dt.datetime:
    return dt.datetime.now(D.IST)


def new_id() -> str:
    return ist_now().strftime("%Y%m%d-%H%M") + "-" + secrets.token_hex(2)


def meeting_path(mid: str) -> str:
    if not re.fullmatch(r"[0-9]{8}-[0-9]{4}-[0-9a-f]{4}", str(mid or "")):
        raise ValueError("not a meeting id")
    return os.path.join(MEET_DIR, mid + ".json")


def load(mid: str) -> dict | None:
    try:
        with open(meeting_path(mid), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def save(m: dict) -> None:
    os.makedirs(MEET_DIR, exist_ok=True)
    p = meeting_path(m["id"])
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(m, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def prune_audio(hours: float) -> None:
    """Failed pieces kept for "Try again" go after `hours`, like dictation recordings. The notes stay."""
    if not os.path.isdir(MEET_DIR):
        return
    cutoff = time.time() - hours * 3600
    for name in os.listdir(MEET_DIR):
        p = os.path.join(MEET_DIR, name)
        if os.path.isdir(p):
            try:
                if os.path.getmtime(p) < cutoff:
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass


# ---------------------------------------------------------------- sources

class MicSource:
    def __init__(self, device: str = ""):
        self.device = device or None
        self.stream = None

    def start(self, on_block) -> None:
        import sounddevice as sd
        self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="float32", blocksize=SR // 50,
                                     device=self.device,
                                     callback=lambda indata, frames, t, status: on_block(indata[:, 0].copy()))
        self.stream.start()

    def stop(self) -> None:
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception as e:
                D.log(f"meeting mic close: {e}")
            self.stream = None


class LoopSource:
    def __init__(self):
        self.lb = None

    def start(self, on_block) -> None:
        import loopback
        self.lb = loopback.Loopback(on_block)
        self.lb.start()

    def stop(self) -> None:
        if self.lb is not None:
            self.lb.stop()
            if self.lb.error:
                D.log(f"meeting loopback: {self.lb.error}")


class WavSource:
    """Tests: feeds a 16 kHz mono WAV (or an array) in 20 ms blocks. speed 0 = all at once."""

    def __init__(self, audio, speed: float = 0.0):
        self.audio = D._read_wav_16k(audio) if isinstance(audio, str) else np.asarray(audio, np.float32)
        self.speed = speed
        self._stop = threading.Event()
        self._t = None

    def start(self, on_block) -> None:
        step = SR // 50

        def run():
            t0 = time.time()
            for i in range(0, len(self.audio), step):
                if self._stop.is_set():
                    return
                if self.speed:
                    while (time.time() - t0) * SR * self.speed < i:
                        time.sleep(0.002)
                on_block(self.audio[i:i + step])
        self._t = threading.Thread(target=run, daemon=True)
        self._t.start()

    def stop(self) -> None:
        if self._t is not None:
            if not self.speed:
                self._t.join(timeout=30)  # deliver everything
            self._stop.set()
            self._t.join(timeout=2)


# ---------------------------------------------------------------- one side of the call

def frame_db(x: np.ndarray) -> np.ndarray:
    n = len(x) // 320
    if n < 1:
        return np.zeros(0)
    fr = x[: n * 320].reshape(n, 320)
    return 20 * np.log10(np.sqrt(np.mean(fr * fr, axis=1)) + 1e-9)


class Track:
    """One side's audio since the meeting started, cut into pieces at pauses (10-30 s)."""

    def __init__(self, who: str):
        self.who = who
        self.lock = threading.Lock()
        self.blocks: list[np.ndarray] = []
        self.start = 0      # sample index (from the meeting start) of the first sample still held
        self.total = 0
        self.levels = collections.deque([0.0] * 28, maxlen=28)

    def feed(self, x: np.ndarray) -> None:
        x = np.asarray(x, np.float32)
        if not len(x):
            return
        with self.lock:
            self.blocks.append(x)
            self.total += len(x)
        self.levels.append(float(np.sqrt(np.mean(x * x))))

    def take(self, final: bool = False) -> list[tuple[float, np.ndarray]]:
        """Pieces ready now: [(start seconds, audio)]."""
        with self.lock:
            if not self.blocks:
                return []
            buf = np.concatenate(self.blocks) if len(self.blocks) > 1 else self.blocks[0]
            out = []
            lo, hi = int(PIECE_MIN_S * SR), int(PIECE_MAX_S * SR)
            while True:
                n = len(buf)
                cut = None
                if n >= hi:
                    lo2 = int(PIECE_MAX_S * SR * 2 / 3)  # the quietest 0.1 s in the last third (20-30 s): fewer calls
                    db = frame_db(buf[lo2:hi])
                    sm = np.convolve(db, np.ones(5) / 5, mode="valid") if len(db) >= 5 else db
                    cut = lo2 + int(np.argmin(sm)) * 320 + 800
                elif n >= lo:
                    tail = frame_db(buf[n - int(PAUSE_S * SR):])
                    if len(tail) and float(tail.max()) < QUIET_DB:
                        cut = n - int(PAUSE_S * SR / 2)
                if cut is None and final and n:
                    cut = n
                if cut is None:
                    break
                out.append((self.start / SR, buf[:cut]))
                buf = buf[cut:]
                self.start += cut
            self.blocks = [buf] if len(buf) else []
            return out


# ---------------------------------------------------------------- the meeting

def engine_kind(engine) -> str:
    if isinstance(engine, D.GroqEngine):
        return "groq"
    if isinstance(engine, D.CloudEngine):
        return "cloud"
    return "local" if getattr(engine, "kind", "") else ""


class Meeting:
    def __init__(self, cfg: dict, engine, sources: dict | None = None, app_name: str = "", on_auto_stop=None,
                 on_note=None):
        self.cfg = cfg
        self.engine = engine
        self.kind = engine_kind(engine)
        self.id = new_id()
        self.app_name = app_name
        self.sources = sources or {"you": MicSource(cfg.get("mic_device", "")), "them": LoopSource()}
        self.tracks = {w: Track(w) for w in ("you", "them")}
        self.lines: list[dict] = []
        self.failed: list[dict] = []
        self.q: queue.Queue = queue.Queue()
        self.state = "idle"
        self.t0 = 0.0
        self.started_at = ""
        self.last_speech = 0.0
        self.calls = self.skipped = 0
        self.audio_sent_s = 0.0
        self.errors: list[str] = []
        self.on_auto_stop = on_auto_stop
        self.on_note = on_note           # one line on the bar when the online engine fails mid-call
        self.local_ok = can_hear_locally(engine, cfg)
        self.cloud_off_until = 0.0
        self.local_pieces = 0
        self._warned = False
        self.lock = threading.Lock()
        self._threads: list[threading.Thread] = []
        self.result: dict | None = None

    # --- run ---
    def elapsed(self) -> float:
        return time.time() - self.t0 if self.t0 else 0.0

    def start(self) -> None:
        self.engine.ensure()  # "pick an engine first" / no key: refuse before anything records
        self.t0 = self.last_speech = time.time()
        self.started_at = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        self.state = "on"
        for who, src in self.sources.items():
            try:
                src.start(self.tracks[who].feed)
            except Exception as e:
                self.errors.append(f"{who}: {e}")
                D.log(f"meeting {who} source failed: {e}")
        if all(f.startswith(("you:", "them:")) for f in self.errors) and len(self.errors) == len(self.sources):
            self.state = "idle"
            raise RuntimeError("no microphone and no speaker sound could be opened")
        for fn in (self._cutter, self._worker):
            t = threading.Thread(target=fn, daemon=True, name=f"meeting-{fn.__name__}")
            t.start()
            self._threads.append(t)
        self._save_partial()
        D.log(f"meeting {self.id} started ({self.kind}, {self.app_name or 'by hand'})")

    def _cutter(self) -> None:
        last_save = time.time()
        while self.state == "on":
            time.sleep(0.5)
            for who, tr in self.tracks.items():
                for start, audio in tr.take():
                    self.q.put((who, start, audio))
            now = time.time()
            if now - last_save > 60:
                last_save = now
                self._save_partial()
            reason = None
            if self.elapsed() > float(self.cfg.get("meeting_max_minutes", 180)) * 60:
                reason = "time limit"
            elif now - self.last_speech > float(self.cfg.get("meeting_silence_minutes", 15)) * 60:
                reason = "silence"
            if reason and self.on_auto_stop:
                self.on_auto_stop(reason)
                return

    def _worker(self) -> None:
        while True:
            item = self.q.get()
            try:
                if item is None:
                    return
                self._hear(*item)
            except Exception as e:  # a piece that breaks the code (not the network) is logged and skipped
                D.log(f"meeting piece crashed ({item[0]} @{item[1]:.0f}s): {e!r}")
                with self.lock:
                    self.errors.append(f"piece {item[0]} @{item[1]:.0f}s: {e}")
            finally:
                self.q.task_done()

    def _hear(self, who: str, start: float, audio: np.ndarray, retry_path: str = "") -> bool:
        if who == "you":
            audio, _g = D.auto_gain(audio, self.cfg.get("mic_boost", "auto"))
        lvl = D.speech_db(audio)
        if lvl is None or lvl < SILENT_DB:
            self.skipped += 1
            return True
        try:
            text = self._transcribe(audio)
        except Exception as e:
            self.last_speech = time.time()  # the piece had speech in it: a failed piece is not a silent call
            D.log(f"meeting piece failed ({who} @{start:.0f}s): {e}")
            self._warn(f"Notes: {piece_error(e)}. Audio kept for Try again")
            if not retry_path:
                d = os.path.join(MEET_DIR, self.id)
                os.makedirs(d, exist_ok=True)
                retry_path = os.path.join(d, f"{who}-{int(start * 1000):09d}.wav")
                D.write_wav(retry_path, audio)
                with self.lock:
                    self.failed.append({"who": who, "t": round(start, 2), "secs": round(len(audio) / SR, 2),
                                        "path": retry_path, "error": piece_error(e)})
            return False
        if text:
            db = frame_db(audio)
            loud = np.nonzero(db > QUIET_DB)[0]
            t = start + (int(loud[0]) * 320 / SR if len(loud) else 0.0)  # when the talking starts in this piece
            with self.lock:
                self.lines.append({"t": round(t, 2), "end": round(start + len(audio) / SR, 2), "who": who,
                                   "text": text})
            self.last_speech = time.time()
        return True

    def _transcribe(self, audio: np.ndarray) -> str:
        """The person's online engine; when it fails (free limit used up, no internet) and Parakeet is already on this
        PC, the piece is heard here instead and the online engine is left alone for CLOUD_PAUSE_S."""
        if not (self.local_ok and time.time() < self.cloud_off_until):
            try:
                text = hear_piece(self.engine, self.cfg, audio)
                with self.lock:
                    self.calls += 1
                    self.audio_sent_s += len(audio) / SR
                return text
            except Exception as e:
                if not self.local_ok or isinstance(e, D.GroqError) and e.status == 401:
                    raise
                D.log(f"meeting: {self.engine.desc} failed ({e}); hearing pieces on this PC for "
                      f"{CLOUD_PAUSE_S / 60:.0f} min")
                self.cloud_off_until = time.time() + CLOUD_PAUSE_S
                self._warn(f"Notes: {piece_error(e)}. Hearing the call on this PC")
        text = hear_piece(self.engine, self.cfg, audio, local=True)
        with self.lock:
            self.local_pieces += 1
        return text

    def _warn(self, text: str) -> None:
        """Say it once per meeting on the bar, so a failing online engine is seen during the call, not after it."""
        if self._warned or not self.on_note:
            return
        self._warned = True
        try:
            self.on_note(text)
        except Exception as e:
            D.log(f"meeting note failed: {e}")

    def live(self) -> dict:
        with self.lock:
            lines = sorted(self.lines, key=lambda x: x["t"])
        return {"id": self.id, "state": self.state, "secs": round(self.elapsed()), "app": self.app_name,
                "lines": dedupe_echo(lines), "failed": len(self.failed), "local_pieces": self.local_pieces,
                "engine": self.engine.desc}

    def _record(self, status: str) -> dict:
        with self.lock:
            lines = dedupe_echo(sorted(self.lines, key=lambda x: x["t"]))
            failed = list(self.failed)
        return {"id": self.id, "status": status, "title": "", "them": "Them", "app": self.app_name,
                "started": self.started_at, "secs": round(self.elapsed()), "engine": self.engine.desc,
                "kind": self.kind, "lines": lines, "failed": failed, "calls": self.calls, "skipped": self.skipped,
                "local_pieces": self.local_pieces,
                "audio_sent_s": round(self.audio_sent_s, 1), "notes": None}

    def _save_partial(self) -> None:
        try:
            save(self._record("recording"))
        except Exception as e:
            D.log(f"meeting autosave failed: {e}")

    def stop(self, summarise: bool = True) -> dict:
        """Stop both sides, finish every piece, retry failures once, summarise, save. Returns the meeting record."""
        if self.state != "on":
            return self.result or self._record("done")
        self.state = "finishing"
        secs = self.elapsed()
        for src in self.sources.values():
            try:
                src.stop()
            except Exception as e:
                D.log(f"meeting source stop: {e}")
        for who, tr in self.tracks.items():
            for start, audio in tr.take(final=True):
                self.q.put((who, start, audio))
        if not _join(self.q, STOP_WAIT_S):
            D.log(f"meeting stop: pieces still unfinished after {STOP_WAIT_S:.0f} s; saving what is heard")
        self.q.put(None)
        try:
            retry_failed(self)
        except Exception as e:
            D.log(f"meeting retry at stop failed: {e!r}")
        rec = self._record("done")
        rec["secs"] = round(secs)
        rec["title"] = default_title(rec)
        save(rec)  # the transcript is safe on disk before any summary call
        if summarise:
            try:
                rec["notes"] = summarise_record(rec, self.engine, self.cfg)
            except Exception as e:
                D.log(f"meeting summary failed: {e!r}")
                rec["notes"] = {"title": "", "summary": [], "decisions": [], "actions": rule_actions(rec),
                                "how": "rules", "error": piece_error(e)}
        rec["title"] = (rec.get("notes") or {}).get("title") or default_title(rec)
        save(rec)
        add_history_row(rec)
        self.state = "done"
        self.result = rec
        D.log(f"meeting {self.id} saved: {len(rec['lines'])} lines, {self.calls} calls, {self.local_pieces} heard on "
              f"this PC, {self.skipped} silent pieces skipped, {len(rec['failed'])} failed, {round(secs / 60)} min")
        return rec


def _join(q: queue.Queue, timeout: float) -> bool:
    """queue.join() with a time limit: True when every piece is done."""
    with q.all_tasks_done:
        end = time.time() + timeout
        while q.unfinished_tasks:
            left = end - time.time()
            if left <= 0:
                return False
            q.all_tasks_done.wait(left)
    return True


def piece_error(e: Exception) -> str:
    """Why a piece was not heard, in a few plain words ("No internet", "Groq free limit reached")."""
    return D.short_error(e).split(":")[0]


def can_hear_locally(engine, cfg: dict) -> bool:
    """An online engine whose pieces can fall back to Parakeet on this PC: only if offline_fallback is on and the model
    is already downloaded (a free limit or no internet must not start a 650 MB download mid-call)."""
    return engine_kind(engine) in ("cloud", "groq") and bool(cfg.get("offline_fallback", True)) \
        and hasattr(engine, "local_dictate") and D.parakeet_on_disk()


def hear_piece(engine, cfg: dict, audio: np.ndarray, local: bool = False) -> str:
    """One piece -> polished text ("" for nothing or a Whisper ghost line like "Thank you." on near-silence).
    local=True: Parakeet on this PC (an online engine's fallback)."""
    text = engine.local_dictate(audio) if local else engine.hear(audio)[0]
    text = D.polish(text, {**cfg, "end_with_period": True}) if text else ""
    if re.fullmatch(r"[\W_]*(thank you( very much)?|thanks for watching|you|bye)?[\W_]*", text, re.I):
        return ""
    return text


def retry_failed(m) -> None:
    """Try the kept pieces of a running/finishing Meeting again; the ones that work leave the failed list."""
    for f in list(m.failed):
        if not os.path.isfile(f["path"]):
            continue
        if m._hear(f["who"], f["t"], D._read_wav_16k(f["path"]), retry_path=f["path"]):
            with m.lock:
                m.failed.remove(f)
            try:
                os.remove(f["path"])
            except OSError:
                pass


# ---------------------------------------------------------------- merge + echo

def _words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", t.lower()) if len(w) > 2}


def dedupe_echo(lines: list[dict]) -> list[dict]:
    """On laptop speakers the mic hears the other side too: drop a You line whose words mostly (>= 60 %) appear in
    a Them line at the same time (within 6 s)."""
    them = [x for x in lines if x["who"] == "them"]
    out = []
    for x in lines:
        if x["who"] == "you" and them:
            yw = _words(x["text"])
            if len(yw) >= 2:
                near = set()
                for t in them:
                    if t["t"] - ECHO_SLACK_S <= x.get("end", x["t"]) and x["t"] <= t.get("end", t["t"]) + ECHO_SLACK_S:
                        near |= _words(t["text"])
                if near and len(yw & near) / len(yw) >= ECHO_SHARE:
                    continue
        out.append(x)
    return out


def clock(rec: dict, t: float) -> str:
    """A line's time as IST clock time."""
    try:
        st = dt.datetime.fromisoformat(rec["started"]).astimezone(D.IST)
    except (KeyError, ValueError, TypeError):
        return f"{int(t // 60):02d}:{int(t % 60):02d}"
    return (st + dt.timedelta(seconds=t)).strftime("%H:%M")


def who_label(rec: dict, who: str) -> str:
    return "You" if who == "you" else (rec.get("them") or "Them")


def transcript_text(rec: dict) -> str:
    return "\n".join(f"[{clock(rec, x['t'])}] {who_label(rec, x['who'])}: {x['text']}" for x in rec.get("lines", []))


def default_title(rec: dict) -> str:
    try:
        st = dt.datetime.fromisoformat(rec["started"]).astimezone(D.IST)
        when = st.strftime("%d %b, %H:%M")
    except (KeyError, ValueError, TypeError):
        when = ""
    return f"{rec.get('app') or 'Meeting'} call, {when}".strip(", ")


# ---------------------------------------------------------------- summary

SUMMARY_SYSTEM = """You write the notes of a call from its transcript. "You" is the person taking the notes; the
other side is labelled with a name or "Them". Return ONLY a JSON object, no other text:
{"title": "...", "summary": ["...", "..."], "decisions": ["..."], "actions": [{"who": "...", "what": "...", "when": "..."}]}
Rules:
- Only what was actually said. Never invent facts, owners or dates. "when" is "" unless a time was said.
- "who" is "You", the other side's label, or a name that was said. Put the actions for You first.
- title: under 8 words. summary: 3 to 6 short full sentences (under 25 words each). decisions: what was agreed or
  settled. actions: who does what. [] when none.
- Keep names as spelled in the transcript and in this list: {terms}. Keep Hinglish/Hindi words as spoken, in Roman script.
- The transcript is speech-to-text and may have mistakes; ignore filler and small talk."""

MERGE_SYSTEM = """You get the notes of one call in several parts (JSON objects, in order). Combine them into ONE JSON
object of the same shape, {"title", "summary", "decisions", "actions"}: 3 to 6 summary lines for the whole call,
every decision and action once (no duplicates), actions for "You" first. Return ONLY the JSON object."""

ACTION_RX = re.compile(r"(?i)\b(i'll|i will|i can|we'll|we will|i need to|we need to|i'm going to|can you|could you|"
                       r"will you|please|let's|follow up|"
                       r"send (you|me|it|over)|by (monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|"
                       r"tonight|eod|end of (the )?day|next week))\b")


def parse_notes(text: str | None) -> dict | None:
    if not text:
        return None
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return None
    try:
        j = json.loads(m.group(0))
    except ValueError:
        return None
    if not isinstance(j, dict):
        return None

    def strs(v):
        return [str(x).strip() for x in v if str(x).strip()][:12] if isinstance(v, list) else []
    acts = []
    for a in j.get("actions") or []:
        if isinstance(a, dict) and str(a.get("what", "")).strip():
            acts.append({"who": str(a.get("who", "")).strip()[:60], "what": str(a["what"]).strip()[:300],
                         "when": str(a.get("when", "")).strip()[:60]})
        elif isinstance(a, str) and a.strip():
            acts.append({"who": "", "what": a.strip()[:300], "when": ""})
    return {"title": str(j.get("title", "")).strip()[:80], "summary": strs(j.get("summary")),
            "decisions": strs(j.get("decisions")), "actions": acts[:20]}


def rule_actions(rec: dict) -> list[dict]:
    """Offline: lines that sound like a promise or a request, as possible action items (no language model)."""
    out = []
    for x in rec.get("lines", []):
        for sent in re.split(r"(?<=[.!?])\s+", x["text"]):
            if ACTION_RX.search(sent) and len(sent.split()) >= 4:
                out.append({"who": who_label(rec, x["who"]), "what": sent.strip(), "when": ""})
    return out[:15]


def split_parts(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    parts, cur = [], []
    n = 0
    for ln in text.splitlines():
        if n + len(ln) + 1 > limit and cur:
            parts.append("\n".join(cur))
            cur, n = [], 0
        cur.append(ln[:limit])
        n += len(ln) + 1
    if cur:
        parts.append("\n".join(cur))
    return parts


def online_engine(cfg: dict):
    """For a meeting heard on this PC: the person's own online engine, if one is set up (Summarise online)."""
    for kind in ("groq", "cloud"):
        e = D.make_engine(cfg, kind)
        try:
            e.ensure()
            return e
        except Exception:
            continue
    return None


def summarise_record(rec: dict, engine, cfg: dict) -> dict:
    """Title, summary, decisions and actions. One call for most meetings; long ones go in parts + one merge call.
    A meeting heard on this PC gets rule-picked possible actions only (no text leaves the PC)."""
    kind = engine_kind(engine)
    words = sum(len(x["text"].split()) for x in rec.get("lines", []))
    if not rec.get("lines"):
        return {"title": "", "summary": [], "decisions": [], "actions": [], "how": "empty"}
    if kind not in ("groq", "cloud"):
        return {"title": "", "summary": [], "decisions": [], "actions": rule_actions(rec), "how": "rules"}
    if words < 25:
        return {"title": "", "summary": [], "decisions": [], "actions": rule_actions(rec), "how": "too short"}
    terms = engine._terms() or "(none)"
    system = SUMMARY_SYSTEM.replace("{terms}", terms)
    text = transcript_text(rec)
    parts = split_parts(text, PART_CHARS[kind])
    got, calls, err = [], 0, ""
    for i, p in enumerate(parts):
        head = f"Part {i + 1} of {len(parts)} of the call.\n" if len(parts) > 1 else ""
        try:
            r = engine.chat(system, f"{head}<transcript>\n{p}\n</transcript>")
        except Exception as e:
            r = {"text": None, "error": piece_error(e)}
        calls += 1
        n = parse_notes(r.get("text"))
        if n:
            got.append(n)
        else:
            err = r.get("error") or "the summary came back unreadable"
    if len(got) > 1:
        try:
            r = engine.chat(MERGE_SYSTEM, json.dumps(got, ensure_ascii=False))
        except Exception as e:
            r = {"text": None, "error": piece_error(e)}
        calls += 1
        merged = parse_notes(r.get("text"))
        if merged:
            got = [merged]
        else:  # merge failed: keep the parts joined
            got = [{"title": got[0]["title"], "summary": sum((g["summary"] for g in got), []),
                    "decisions": sum((g["decisions"] for g in got), []), "actions": sum((g["actions"] for g in got), [])}]
    if not got:
        return {"title": "", "summary": [], "decisions": [], "actions": rule_actions(rec), "how": "rules",
                "error": err}
    return {**got[0], "how": "model", "model": re.sub(r"^@cf/", "", str(r.get("model") or "")), "calls": calls}


def redo(mid: str, cfg: dict, engine, retry: bool = True, summarise: bool = True) -> dict:
    """A saved meeting: send its kept pieces again (Try again) and/or write the notes again (Summarise online)."""
    rec = load(mid)
    if not rec or rec.get("status") != "done":
        raise ValueError("that meeting is not saved yet")
    kind = engine_kind(engine)
    if retry and rec.get("failed"):
        lines = list(rec.get("lines") or [])
        left = []
        can_local, local = can_hear_locally(engine, cfg), False
        for f in rec["failed"]:
            p = f.get("path", "")
            if not (os.path.isfile(p) and os.path.commonpath([os.path.realpath(p), os.path.realpath(MEET_DIR)])
                    == os.path.realpath(MEET_DIR)):
                continue  # gone after 24 h: nothing to send
            audio = D._read_wav_16k(p)
            try:
                if local:
                    raise RuntimeError("online engine skipped")
                text = hear_piece(engine, cfg, audio)
                rec["calls"] = rec.get("calls", 0) + 1
                rec["audio_sent_s"] = round(rec.get("audio_sent_s", 0) + len(audio) / SR, 1)
            except Exception as e:
                if not can_local or isinstance(e, D.GroqError) and e.status == 401:
                    left.append({**f, "error": piece_error(e)})
                    continue
                if not local:
                    D.log(f"meeting retry: {e}; hearing the kept pieces on this PC")
                local = True  # one failure is enough: the rest go to Parakeet without another online wait
                try:
                    text = hear_piece(engine, cfg, audio, local=True)
                except Exception as e2:
                    left.append({**f, "error": piece_error(e2)})
                    continue
                rec["local_pieces"] = rec.get("local_pieces", 0) + 1
            if text:
                lines.append({"t": f["t"], "end": round(f["t"] + f.get("secs", 0), 2), "who": f["who"], "text": text})
            try:
                os.remove(p)
            except OSError:
                pass
        rec["lines"] = dedupe_echo(sorted(lines, key=lambda x: x["t"]))
        rec["failed"] = left
    if summarise:
        if kind in ("groq", "cloud") and rec.get("kind") == "local":
            rec["summary_online"] = True  # the person asked: only the transcript TEXT went out
        rec["notes"] = summarise_record(rec, engine, cfg)
        if not rec.get("title_edited"):
            rec["title"] = rec["notes"].get("title") or rec.get("title") or default_title(rec)
    save(rec)
    return rec


def edit(mid: str, title: str | None = None, them: str | None = None) -> dict:
    rec = load(mid)
    if not rec:
        raise ValueError("that meeting is not there any more")
    if title is not None:
        t = " ".join(str(title).split())[:80]
        if not t:
            raise ValueError("the title cannot be empty")
        rec["title"], rec["title_edited"] = t, True
    if them is not None:
        t = " ".join(str(them).split())[:40]
        if not t or t.lower() == "you":
            raise ValueError("give the other side a name (not 'You')")
        rec["them"] = t
    save(rec)
    return rec


# ---------------------------------------------------------------- Notes row

def notes_text(rec: dict) -> str:
    n = rec.get("notes") or {}
    out = [rec.get("title") or default_title(rec)]
    out += n.get("summary") or []
    for a in n.get("actions") or []:
        out.append("- " + " ".join(x for x in (a.get("who", "") + ":" if a.get("who") else "", a["what"],
                                              f"({a['when']})" if a.get("when") else "") if x))
    return "\n".join(out)


def recover_unfinished() -> list[str]:
    """At start: meetings still marked "recording" were cut off (crash, `stop`, sign-out, power loss). Keep what the
    last autosave has (up to a minute is lost), mark them ended unexpectedly, and list them under Meetings."""
    out = []
    if not os.path.isdir(MEET_DIR):
        return out
    for name in sorted(os.listdir(MEET_DIR)):
        if not name.endswith(".json"):
            continue
        rec = load(name[:-5])
        if not rec or rec.get("status") != "recording":
            continue
        rec["status"], rec["ended"] = "done", "unexpectedly"
        try:
            save(rec)
            add_history_row(rec)
            out.append(rec["id"])
        except Exception as e:
            D.log(f"meeting {rec.get('id')}: recovery failed: {e}")
    if out:
        D.log(f"recovered {len(out)} meeting(s) cut off last time: {', '.join(out)}")
    return out


def add_history_row(rec: dict) -> None:
    D.history_append({"ts": rec["started"], "kind": "meeting", "status": "ok", "app": rec.get("app") or "meeting",
                      "meeting_id": rec["id"], "text": notes_text(rec), "secs": rec.get("secs", 0),
                      "words": sum(len(x["text"].split()) for x in rec.get("lines", [])), "engine": rec.get("engine")})


def cost_line(rec: dict) -> str:
    """What this meeting used of the person's own free plan."""
    k, mins = rec.get("kind"), rec.get("audio_sent_s", 0) / 60
    calls = rec.get("calls", 0) + int((rec.get("notes") or {}).get("calls", 0))
    if k == "cloud":
        n = mins * 47 + 500 * int((rec.get("notes") or {}).get("calls", 0) > 0)
        return f"About {n:,.0f} of your 10,000 free Cloudflare neurons a day ({calls} calls). Nothing is kept there."
    if k == "groq":
        return (f"{calls} of your 2,000 free Groq requests a day, {rec.get('audio_sent_s', 0):,.0f} of 28,800 audio "
                "seconds. Nothing is kept there.")
    if k == "local":
        return "Heard on this PC: nothing left the PC."
    return ""


# ---------------------------------------------------------------- call detection (read-only)

CALL_APPS = {"zoom.exe": "Zoom", "ms-teams.exe": "Teams", "teams.exe": "Teams", "msteams": "Teams",
             "webex.exe": "Webex", "ciscocollabhost.exe": "Webex", "slack.exe": "Slack", "whatsapp.exe": "WhatsApp",
             "whatsapp": "WhatsApp", "discord.exe": "Discord", "skype.exe": "Skype", "telegram.exe": "Telegram",
             "signal.exe": "Signal", "facetime": "FaceTime"}
BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "arc.exe", "vivaldi.exe"}
MEET_TITLE = re.compile(r"(?i)(\bMeet\b|meet\.google|\bZoom\b|Microsoft Teams|\bTeams\b|\bWebex\b|\bWhereby\b|\bJitsi\b|"
                        r"\bhuddle\b|\bDiscord\b|WhatsApp)")
_CONSENT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"


def mic_in_use() -> set[str]:
    """Lower-case exe names (or packaged-app family names) Windows says are using the microphone right now:
    LastUsedTimeStop = 0 in the privacy ConsentStore. Read-only."""
    out = set()

    def scan(key, name_of):
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(key, i)
            except OSError:
                return
            i += 1
            try:
                with winreg.OpenKey(key, sub) as k:
                    stop = winreg.QueryValueEx(k, "LastUsedTimeStop")[0]
                    start = winreg.QueryValueEx(k, "LastUsedTimeStart")[0]
                if start and not stop:
                    out.add(name_of(sub))
            except OSError:
                pass
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CONSENT) as root:
            scan(root, lambda s: s.split("_")[0].lower())  # packaged apps: MSTeams_8wekyb3d8bbwe -> msteams
            try:
                with winreg.OpenKey(root, "NonPackaged") as np_:
                    scan(np_, lambda s: s.split("#")[-1].lower())  # C:#...#zoom.exe -> zoom.exe
            except OSError:
                pass
    except OSError:
        pass
    return out


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_ENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [_ENUMPROC, wt.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wt.HWND]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]


def window_titles(exes: set[str]) -> list[str]:
    """Titles of visible windows of these exes (to tell a Meet tab from a YouTube one). Never stored."""
    out = []

    def cb(h, _):
        if not user32.IsWindowVisible(h):
            return True
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        hp = kernel32.OpenProcess(0x1000, False, pid.value)
        exe = ""
        if hp:
            buf = ctypes.create_unicode_buffer(520)
            n = wt.DWORD(520)
            if kernel32.QueryFullProcessImageNameW(hp, 0, buf, ctypes.byref(n)):
                exe = os.path.basename(buf.value).lower()
            kernel32.CloseHandle(hp)
        if exe in exes:
            t = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(h, t, 512)
            if t.value:
                out.append(t.value)
        return True
    user32.EnumWindows(_ENUMPROC(cb), 0)
    return out


def call_source(in_use: set[str] | None = None, titles=None) -> tuple[str, str] | None:
    """(call app name, the exe using the mic for it) right now, or None. A call app must be using the mic; a browser
    only counts with a meeting tab title (Meet, Zoom, Teams...). The exe lets notes stay on while that program still
    holds the mic, even after the person switches to another tab."""
    in_use = mic_in_use() if in_use is None else in_use
    for exe in sorted(in_use):
        if exe in CALL_APPS:
            return CALL_APPS[exe], exe
    br = in_use & BROWSERS
    if br:
        for exe in sorted(br):
            for t in (titles({exe}) if callable(titles) else titles if titles is not None else window_titles({exe})):
                m = MEET_TITLE.search(t)
                if m:
                    w = m.group(1).lower()
                    return ("Meet" if "meet" in w else "Teams" if "teams" in w else m.group(1).title()), exe
    return None


def detect_call(in_use: set[str] | None = None, titles=None) -> str | None:
    """The call app in use right now ("Zoom", "Meet", ...) or None (see call_source)."""
    src = call_source(in_use, titles)
    return src[0] if src else None
