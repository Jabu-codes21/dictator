"""Meeting notes under stress, for real: a made-up two-voice call (Windows TTS, voices David + Zira) is PLAYED THROUGH
THE SPEAKERS, the real WASAPI loopback hears it, and the real meeting pipeline writes transcript + notes. Opt-in: it
makes sound for minutes and (cases that use it) calls your own Cloudflare Worker. Temporary APPDATA, so your own
Meetings and Notes are untouched; cloud.env is read from your real profile.

    python tests\\stress_meeting.py                 # every case
    python tests\\stress_meeting.py long quota-mid  # some cases

Cases
  long          8 min call, own Cloudflare, REAL mic too (the mic hears the speakers: echo dedupe for real; it also
                hears whoever talks in the room, so the temporary data is deleted at the end)
  quota-mid     4 min; Cloudflare answers 4006 from 0:50 to 2:20, then works again (pause shortened to 60 s)
  offline       3 min; the Worker is unreachable for everything (speech and summary)
  keep-up       6 min, every piece on Parakeet (CPU): does the PC keep up in real time?
  silence       auto-stop: stops on real silence; does NOT stop while speech pieces fail with no local model
  start-stop    10 quick start/stop cycles: no errors, loopback released, no threads left behind
Prints one result block per case and writes tests\\_run\\stress-<IST time>.json.
"""
import collections
import datetime as dt
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import wave

REAL_APP = os.path.join(os.environ["APPDATA"], "dictator")
os.environ.setdefault("DICTATOR_CLOUD_ENV", os.path.join(REAL_APP, "cloud.env"))
try:
    CFG_REAL = json.load(open(os.path.join(REAL_APP, "config.json"), encoding="utf-8"))
except OSError:
    CFG_REAL = {}
TMP = tempfile.mkdtemp(prefix="dictator-stress-")
os.environ["APPDATA"] = TMP
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import numpy as np  # noqa: E402
import dictator as D  # noqa: E402
import meeting as M  # noqa: E402

SR = D.SR
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
QUOTA = ("HTTP 502: b'{\"error\":\"stt whisper: 4006: you have used up your daily free allocation of 10,000 neurons, "
         "please upgrade to Cloudflare\\'s Workers Paid plan\"}'")

# ---------------------------------------------------------------- a made-up call
NAMES = ["Meera", "Arjun", "Ravi", "Sam"]
LINES = [
    "Good morning everyone, thanks for joining the BrightPath planning call.",
    "Let's start with the winter camp. We have forty two families signed up so far.",
    "{n} will send the updated brochure to the schools by {d}.",
    "We decided to keep the fee the same as last year, no increase this time.",
    "The science lab needs new microscopes, and the budget for that is about thirty thousand rupees.",
    "Can {n} check whether the hall is free on the second weekend of January?",
    "I spoke to the transport company yesterday and they can run two buses from the city centre.",
    "One risk is that the exam dates might move, so we should keep a backup week.",
    "{n} owns the parent webinar. It moves to {d} evening at seven.",
    "For the robotics batch we need two more mentors, ideally people who have taught before.",
    "The feedback from last camp was mostly good, but the food got a lot of complaints.",
    "Let's switch the caterer and ask {n} to get three quotes by {d}.",
    "Registration closes on the twentieth, and after that we open the waiting list.",
    "We agreed that every mentor gets a one hour training session before the camp starts.",
    "Is there anything else on the agenda, or should we move to the action items?",
    "{n} will update the website with the new dates and the fee by {d}.",
    "The scholarship form is ready, we only need the principal's signature on it.",
    "Okay, so to sum up, brochure, hall, caterer quotes, and the webinar on {d}.",
]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def make_call(minutes: float, seed: int, path: str) -> dict:
    """Two voices take turns with pauses of 0.3-3 s, and some turns are long (> 30 s, so a piece cuts mid-sentence).
    Returns {"wav", "secs", "words"} (the script's words, for recall)."""
    rnd = random.Random(seed)
    turns, total = [], 0.0
    voice = 0
    while total < minutes * 60:
        k = rnd.choice([1, 1, 2, 3, 6])  # sentences in this turn; 6 = a long monologue
        text = " ".join(rnd.choice(LINES).format(n=rnd.choice(NAMES), d=rnd.choice(DAYS)) for _ in range(k))
        turns.append({"voice": ["Microsoft David Desktop", "Microsoft Zira Desktop"][voice], "text": text,
                      "pause": round(rnd.choice([0.3, 0.6, 1.0, 1.5, 3.0]), 1)})
        total += len(text.split()) / 2.6 + turns[-1]["pause"]
        voice = 1 - voice
    spec = os.path.join(os.path.dirname(path), f"turns-{seed}.json")
    json.dump(turns, open(spec, "w", encoding="utf-8"))
    ps = ("Add-Type -AssemblyName System.Speech; $t = Get-Content -Raw -Encoding UTF8 $env:S_SPEC | ConvertFrom-Json;"
          "$i = 0; foreach ($x in $t) { $s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
          "$s.SelectVoice($x.voice); $s.SetOutputToWaveFile((Join-Path $env:S_DIR ('t' + $i + '.wav')));"
          "$s.Speak($x.text); $s.Dispose(); $i++ }")
    d = tempfile.mkdtemp(prefix="turns-", dir=os.path.dirname(path))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True,
                   env={**os.environ, "S_SPEC": spec, "S_DIR": d})
    parts = []
    for i, t in enumerate(turns):
        parts.append(D._read_wav_16k(os.path.join(d, f"t{i}.wav")))
        parts.append(np.zeros(int(t["pause"] * SR), np.float32))
    audio = np.concatenate(parts)
    D.write_wav(path, audio)
    return {"wav": path, "secs": len(audio) / SR, "words": " ".join(t["text"] for t in turns)}


def play(path: str) -> None:
    ps = "$p = New-Object System.Media.SoundPlayer $env:S_WAV; $p.PlaySync()"
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, env={**os.environ, "S_WAV": path})


def words(t: str) -> list[str]:
    return [w for w in re.findall(r"[a-z']+", t.lower()) if len(w) >= 4]


def recall(truth: str, got: str) -> float:
    a, b = collections.Counter(words(truth)), collections.Counter(words(got))
    return round(sum((a & b).values()) / max(1, sum(a.values())), 3)


# ---------------------------------------------------------------- one run
class Probe:
    """Wraps an engine: injects failures by playback time, times every call, counts what went where."""
    def __init__(self, eng, fail_stt=None, fail_chat=False):
        self.eng, self.fail_stt, self.fail_chat = eng, fail_stt, fail_chat
        self.t_play = None
        self.stt_ms, self.local_ms, self.errors = [], [], []
        h, ld, ch = eng.hear, eng.local_dictate, eng.chat

        def hear(audio):
            t = time.time() - self.t_play if self.t_play else 0
            if self.fail_stt and self.fail_stt(t):
                self.errors.append(round(t, 1))
                raise RuntimeError(QUOTA if self.fail_stt.__name__ != "offline" else
                                   "cloud unreachable: [Errno 11001] getaddrinfo failed")
            t0 = time.time()
            r = h(audio)
            self.stt_ms.append(int((time.time() - t0) * 1000))
            return r

        def local(audio):
            t0 = time.time()
            r = ld(audio)
            self.local_ms.append((int((time.time() - t0) * 1000), round(len(audio) / SR, 1)))
            return r

        def chat(*a, **k):
            if self.fail_chat:
                raise RuntimeError("cloud unreachable: [Errno 11001] getaddrinfo failed")
            return ch(*a, **k)
        eng.hear, eng.local_dictate, eng.chat = hear, local, chat


def run(name: str, call: dict, real_mic=False, fail_stt=None, fail_chat=False, cfg_extra=None, local_off=False) -> dict:
    cfg = {**CFG_REAL, "engine": "cloud", **(cfg_extra or {})}
    eng = D.make_engine(cfg, "cloud")
    probe = Probe(eng, fail_stt, fail_chat)
    real_on_disk = D.parakeet_on_disk
    if local_off:
        D.parakeet_on_disk = lambda: False
    notes, stops = [], []
    mic = M.MicSource(cfg.get("mic_device", "")) if real_mic else M.WavSource(np.zeros(SR, np.float32))
    m = M.Meeting(cfg, eng, sources={"you": mic, "them": M.LoopSource()}, app_name=f"stress {name}",
                  on_note=notes.append, on_auto_stop=lambda r: stops.append((round(time.time() - probe.t_play, 1), r)))
    D.parakeet_on_disk = real_on_disk
    threads0 = threading.active_count()
    m.start()
    qmax, lag = [0], []
    done = threading.Event()
    seen = set()
    meters = {"you": 0.0, "them": 0.0}

    def watch():
        while not done.is_set():
            qmax[0] = max(qmax[0], m.q.qsize())
            now = time.time()
            with m.lock:
                new = [x for x in m.lines if (x["who"], x["t"]) not in seen]
            for x in new:  # how long after its words ended does a line show on the live page
                seen.add((x["who"], x["t"]))
                lag.append(now - (m.t0 + x["end"]))
            for w, v in m.sound()["meters"].items():
                meters[w] = max(meters[w], v)
            time.sleep(0.25)
    threading.Thread(target=watch, daemon=True).start()
    time.sleep(1.0)
    probe.t_play = time.time()
    play(call["wav"])
    played = time.time() - probe.t_play
    time.sleep(2.0)
    t_stop = time.time()
    rec = m.stop()
    stop_s = time.time() - t_stop
    done.set()
    text = " ".join(x["text"] for x in rec["lines"] if x["who"] == "them")
    you = [x for x in rec["lines"] if x["who"] == "you"]
    n = rec.get("notes") or {}
    out = {"case": name, "played_s": round(played, 1), "pieces_online": rec["calls"], "pieces_local": rec["local_pieces"],
           "failed": len(rec["failed"]), "lines": len(rec["lines"]), "you_lines_kept": len(you),
           "recall_them": recall(call["words"], text), "stop_to_notes_s": round(stop_s, 1), "queue_max": qmax[0],
           "stt_ms_median": int(np.median(probe.stt_ms)) if probe.stt_ms else None,
           "local_rtf_max": round(max(ms / 1000 / s for ms, s in probe.local_ms), 2) if probe.local_ms else None,
           "injected_failures": len(probe.errors), "bar_notes": notes, "auto_stops": stops,
           "notes_how": n.get("how"), "title": rec.get("title"), "actions": len(n.get("actions") or []),
           "decisions": len(n.get("decisions") or []), "notes_error": n.get("error"),
           "threads_left": threading.active_count() - threads0, "errors": rec.get("errors", []) + m.errors,
           "line_lag_median_s": round(float(np.median(lag)), 1) if lag else None,
           "line_lag_max_s": round(float(max(lag)), 1) if lag else None, "meter_max": meters,
           "warnings": m.warnings, "tldr": bool(n.get("tldr")), "topics": len(n.get("topics") or []),
           "open_questions": len(n.get("open_questions") or []), "pending": bool(n.get("pending")),
           "fallback": n.get("fallback")}
    print(json.dumps(out, ensure_ascii=False))
    return out


def run_silence() -> list[dict]:
    """(a) 20 s of talk then silence: a "stopping" card ~30 s after the talk, the stop 10 s later (card shortened from
    30 s). (b) 60 s of talk whose pieces all fail, no local model: must NOT stop (before 1.4.4 a failed piece never
    counted as speech)."""
    res = []
    M.STOP_SOON_S = 10.0
    for label, fail, local_off, call_min in (("talk-then-quiet", None, False, 0.35), ("failing-talk", lambda t: True, True, 1.1)):
        call = make_call(call_min, 7 if label == "talk-then-quiet" else 8, os.path.join(TMP, f"silence-{label}.wav"))
        if label == "talk-then-quiet":  # add 60 s of silence after the talk
            a = np.concatenate([D._read_wav_16k(call["wav"]), np.zeros(60 * SR, np.float32)])
            D.write_wav(call["wav"], a)
        stopped = threading.Event()
        cfg = {**CFG_REAL, "engine": "cloud", "meeting_silence_minutes": 0.5}
        eng = D.make_engine(cfg, "cloud")
        probe = Probe(eng, fail)
        real_on_disk = D.parakeet_on_disk
        if local_off:
            D.parakeet_on_disk = lambda: False
        stops = []
        m = M.Meeting(cfg, eng, sources={"you": M.WavSource(np.zeros(SR, np.float32)), "them": M.LoopSource()},
                      on_auto_stop=lambda r: (stops.append((round(time.time() - probe.t_play, 1), r)), stopped.set()))
        D.parakeet_on_disk = real_on_disk
        m.start()
        probe.t_play = time.time()
        card = []

        def watch_card(m=m, card=card, probe=probe):  # when the "Notes stop in N s" card first shows
            while m.state == "on":
                if m.stop_at and not card:
                    card.append(round(time.time() - probe.t_play, 1))
                time.sleep(0.25)
        threading.Thread(target=watch_card, daemon=True).start()
        play(call["wav"])
        rec = m.stop(summarise=False)
        speech_s = call["secs"]  # make_call's length = the talk; the 60 s of silence was added after it
        ok = (bool(stops) and bool(card) and speech_s + 25 <= card[0] <= speech_s + 45
              and 8 <= stops[0][0] - card[0] <= 12) if label == "talk-then-quiet" else not stops and not card
        out = {"case": f"silence/{label}", "speech_s": round(speech_s, 1), "card_at": card[:1], "auto_stops": stops,
               "ok": ok, "failed": len(rec["failed"]), "lines": len(rec["lines"])}
        print(json.dumps(out))
        res.append(out)
    M.STOP_SOON_S = 30.0
    return res


def run_start_stop() -> dict:
    cfg = {**CFG_REAL, "engine": "cloud"}
    t0 = threading.active_count()
    errs = []
    for i in range(10):
        try:
            m = M.Meeting(cfg, D.make_engine(cfg, "cloud"),
                          sources={"you": M.MicSource(cfg.get("mic_device", "")), "them": M.LoopSource()})
            m.start()
            time.sleep(random.uniform(0.2, 1.5))
            m.stop(summarise=False)
            errs += m.errors
        except Exception as e:
            errs.append(f"cycle {i}: {e}")
    time.sleep(1.0)
    out = {"case": "start-stop", "cycles": 10, "errors": errs, "threads_left": threading.active_count() - t0,
           "ok": not errs and threading.active_count() - t0 <= 1}
    print(json.dumps(out))
    return out


def main(argv):
    cases = argv or ["long", "quota-mid", "offline", "keep-up", "silence", "start-stop"]
    results = []
    stamp = dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    print(f"stress run {stamp}: {cases} (temporary data in {TMP})")
    for c in cases:
        t0 = time.time()
        try:
            if c == "long":
                results.append(run(c, make_call(8, 1, os.path.join(TMP, "long.wav")), real_mic=True))
            elif c == "quota-mid":
                M.CLOUD_PAUSE_S = 60.0

                def quota(t):
                    return 50 <= t <= 140
                results.append(run(c, make_call(4, 2, os.path.join(TMP, "quota.wav")), fail_stt=quota))
                M.CLOUD_PAUSE_S = 300.0
            elif c == "offline":
                def offline(t):
                    return True
                results.append(run(c, make_call(3, 3, os.path.join(TMP, "offline.wav")), fail_stt=offline,
                                   fail_chat=True))
            elif c == "keep-up":
                def quota_all(t):
                    return True
                M.CLOUD_PAUSE_S = 10_000.0
                results.append(run(c, make_call(6, 4, os.path.join(TMP, "keepup.wav")), fail_stt=quota_all))
                M.CLOUD_PAUSE_S = 300.0
            elif c == "silence":
                results += run_silence()
            elif c == "start-stop":
                results.append(run_start_stop())
        except Exception as e:
            import traceback
            traceback.print_exc()
            results.append({"case": c, "crash": repr(e)})
        print(f"  ({c}: {time.time() - t0:.0f} s)")
    os.makedirs(os.path.join(HERE, "_run"), exist_ok=True)
    p = os.path.join(HERE, "_run", f"stress-{dt.datetime.now(IST).strftime('%Y%m%d-%H%M')}.json")
    json.dump({"stamp": stamp, "results": results}, open(p, "w", encoding="utf-8"), indent=1)
    print("saved", p)
    import shutil
    shutil.rmtree(TMP, ignore_errors=True)  # transcripts may hold room speech from the real mic: never keep them


if __name__ == "__main__":
    main(sys.argv[1:])
