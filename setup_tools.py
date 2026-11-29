"""Setup helpers for Dictator (used by INSTALL-FOR-AGENTS.md). Run through dictator.py:

  dictator.py hwcheck [--json]          this PC's CPU, RAM, GPU, and which speech engine fits (with GPU cautions)
  dictator.py set-key groq              save the Groq key from the clipboard to %APPDATA%\\dictator\\groq.env
  dictator.py set-key cloud URL         save a Worker key from the clipboard (setup-cloudflare does this itself)
  dictator.py set-engine NAME [--lang=en|hi]   groq | cloudflare | parakeet | whisper-cpu | whisper-gpu
  dictator.py engine-test               transcribe a built-in test clip with the chosen engine
  dictator.py setup-cloudflare          put Dictator's server on the person's OWN free Cloudflare account

Keys are read from the clipboard so they never pass through an AI agent's chat, and are never printed.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time

import dictator as D

HERE = os.path.dirname(os.path.abspath(__file__))
NO_WINDOW = 0x08000000

_PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
$c = Get-CimInstance Win32_Processor | Select-Object -First 1 Name,NumberOfCores,NumberOfLogicalProcessors
$m = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory
$g = @(Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion)
$r = @(Get-ItemProperty 'HKLM:\SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*' |
       Select-Object DriverDesc,@{n='mem';e={$_.'HardwareInformation.qwMemorySize'}})
$bat = @(Get-CimInstance Win32_Battery)
$b = $bat.Count
$ac = if ($b) { @($bat | Where-Object { $_.BatteryStatus -in 2,3,6,7,8,9 }).Count -gt 0 } else { $null }
$load = @(1..3 | ForEach-Object { (Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average; Start-Sleep -Milliseconds 700 })
$l = ($load | Measure-Object -Average).Average
[pscustomobject]@{cpu=$c; ram=$m; gpus=$g; reg=$r; battery=$b; on_ac=$ac; load=$l} | ConvertTo-Json -Depth 4 -Compress
"""

_SKIP_GPU = re.compile(r"(?i)basic display|basic render|remote|virtual|parsec|meta|citrix|vmware|hyper-v|dummy")


def _run(cmd: list[str], timeout: int = 30) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              creationflags=NO_WINDOW).stdout
    except Exception:
        return ""


def _num(x: str):
    try:
        return float(x)
    except ValueError:
        return None


def hardware() -> dict:
    raw = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS], 60)
    try:
        h = json.loads(raw)
    except Exception:
        h = {}
    cpu = h.get("cpu") or {}
    reg = {(x.get("DriverDesc") or ""): (x.get("mem") or 0) for x in (h.get("reg") or []) if isinstance(x, dict)}
    smi = {}
    exe = shutil.which("nvidia-smi")
    if exe:
        q = "--query-gpu=name,memory.total,driver_version,utilization.gpu,temperature.gpu"
        for ln in _run([exe, q, "--format=csv,noheader,nounits"]).splitlines():
            p = [x.strip() for x in ln.split(",")]
            if len(p) >= 5:
                mem, util, temp = _num(p[1]), _num(p[3]), _num(p[4])
                smi[p[0]] = (mem / 1024 if mem else None, p[2], util, temp)
    gpus = []
    for g in h.get("gpus") or []:
        name = (g.get("Name") or "").strip()
        if not name or _SKIP_GPU.search(name):
            continue
        vendor = "nvidia" if "nvidia" in name.lower() else "amd" if re.search(r"(?i)amd|radeon", name) else \
            "intel" if "intel" in name.lower() else "other"
        vram, driver, util, temp = None, g.get("DriverVersion"), None, None
        if name in smi:
            vram, driver, util, temp = smi[name]
        elif reg.get(name):
            vram = reg[name] / 2 ** 30
        elif g.get("AdapterRAM"):
            vram = (g["AdapterRAM"] % 2 ** 32) / 2 ** 30  # WMI caps this at 4 GB
        gpus.append({"name": name, "vendor": vendor, "vram_gb": round(vram, 1) if vram else None, "driver": driver,
                     "busy_pct": util, "temp_c": temp})
    try:
        free = shutil.disk_usage(D.APP_DIR if os.path.isdir(D.APP_DIR) else os.path.expanduser("~")).free / 2 ** 30
    except OSError:
        free = None
    arch = (os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE") or "").upper()
    return {"cpu": (cpu.get("Name") or "").strip() or "unknown", "arm": arch == "ARM64",
            "cores": cpu.get("NumberOfCores") or 0, "threads": cpu.get("NumberOfLogicalProcessors") or os.cpu_count() or 0,
            "ram_gb": round((h.get("ram") or 0) / 2 ** 30, 1), "gpus": gpus, "laptop": bool(h.get("battery")),
            "on_ac": h.get("on_ac"), "cpu_busy_pct": round(h["load"]) if isinstance(h.get("load"), (int, float)) else None,
            "disk_free_gb": round(free, 1) if free else None}


def assess(hw: dict) -> list[dict]:
    """One entry per way to run Dictator: fit = recommended | ok | possible | not_recommended | unavailable."""
    out = [{"id": "groq", "name": "A. Free online (Groq, your own free account)", "fit": "ok",
            "why": "Works on any PC: the PC only records and pastes, Groq's servers do the speech-to-text and the "
                   "clean-up. About 1 second per sentence. Free plan: up to 2,000 dictations or 8 hours of audio a "
                   "day. Needs internet and a free Groq account: you sign in and copy one key.",
            "caution": "Your audio is sent to Groq (a US company) to be transcribed. For private notes pick Local."},
           {"id": "cloudflare", "name": "B. Free online on your own Cloudflare (Workers AI)", "fit": "ok",
            "why": "Works on any PC. Dictator puts its small server on your own free Cloudflare account: "
                   "the most accurate speech model (Deepgram Nova-3) for about 15-20 minutes of talking a day, then "
                   "Whisper automatically for the rest of the day, all inside Cloudflare's free allowance. About 1 "
                   "second per sentence. Needs a free Cloudflare account (you sign in) and Node.js (installed for you).",
            "caution": "Your audio goes to your own Cloudflare account to be transcribed; nothing is stored there."}]
    t, ram = hw.get("threads") or 0, hw.get("ram_gb") or 0
    if hw.get("arm"):
        out += [{"id": "parakeet", "name": "C. Local on the processor", "fit": "unavailable",
                 "why": "This PC has an ARM processor (e.g. Snapdragon): Dictator's local models are not tested on it. "
                        "Use A or B.", "caution": ""},
                {"id": "whisper-gpu", "name": "D. Local on the graphics card", "fit": "unavailable",
                 "why": "Needs an NVIDIA graphics card on a regular (x64) PC.", "caution": ""}]
        return out
    if ram and ram < 8:
        fit, why = "not_recommended", f"Only {ram:g} GB of memory: the local model needs about 1.5 GB while loaded."
    elif t >= 8:
        fit, why = "ok", f"{t} processor threads: a few seconds per sentence."
    elif t >= 4:
        fit, why = "ok", f"{t} processor threads: works, but slower (about 3-6 seconds per sentence)."
    else:
        fit, why = "not_recommended", f"{t} processor threads: too slow for comfortable dictation."
    disk = hw.get("disk_free_gb")
    out.append({"id": "parakeet", "name": "C. Local on the processor (Parakeet, offline)", "fit": fit,
                "why": why + " Free, nothing leaves the PC, works offline. English and European languages "
                             "(for Hindi pick A, B or D). One-time download of about 650 MB.",
                "caution": "Each dictation uses the processor hard for a moment (fan may spin up); about 1.5 GB of "
                           "memory while loaded, freed after 30 idle minutes." +
                           (f" Only {disk:g} GB of disk free." if disk is not None and disk < 3 else "")})
    nv = [g for g in hw.get("gpus", []) if g["vendor"] == "nvidia"]
    best = max(nv, key=lambda g: g["vram_gb"] or 0) if nv else None
    caution = ("Uses your graphics card on every dictation: its fan and heat go up for a second or two, it holds "
               "about 2-3 GB of video memory while loaded (freed after 30 idle minutes), and it competes with games, "
               "video editing, renders and other AI tools running at the same time; if one of those is using the "
               "card, dictation slows down or fails." +
               (" On a laptop it drains the battery faster and runs warmer: keep it plugged in." if hw.get("laptop") else "") +
               " Extra one-time download of about 3 GB (graphics libraries + model).")
    if best and (best["vram_gb"] or 0) >= 4:
        out.append({"id": "whisper-gpu", "name": "D. Local on the graphics card (Whisper, offline)", "fit": "possible",
                    "why": f"{best['name']} with {best['vram_gb']:g} GB of video memory can run Whisper large-v3 "
                           "turbo: fast and accurate, many languages including Hindi, nothing leaves the PC.",
                    "caution": caution})
    elif best:
        out.append({"id": "whisper-gpu", "name": "D. Local on the graphics card", "fit": "not_recommended",
                    "why": f"{best['name']} has only {best['vram_gb'] or '?'} GB of video memory (4 GB or more needed).",
                    "caution": caution})
    else:
        names = ", ".join(g["name"] for g in hw.get("gpus", [])) or "no separate graphics card found"
        out.append({"id": "whisper-gpu", "name": "D. Local on the graphics card", "fit": "unavailable",
                    "why": f"{names}: Dictator can only use NVIDIA graphics cards. Local means the processor (C).",
                    "caution": ""})
    return out


ONLINE_WHY = ("Groq over Cloudflare: one sign-in and one key, nothing to install or keep running, and the biggest free "
              "allowance (about 8 hours of talking a day). Cloudflare needs Node.js and a small server on your account, "
              "and its best model only lasts about 15-20 minutes a day.")


def recommend(hw: dict, lang: str = "en") -> dict:
    """A SUGGESTION for this PC (local when it is strong and calm, else Groq), with the reason. The person decides."""
    t, ram = hw.get("threads") or 0, hw.get("ram_gb") or 0
    load = hw.get("cpu_busy_pct")
    nv = [g for g in hw.get("gpus", []) if g.get("vendor") == "nvidia"]
    g = max(nv, key=lambda x: x.get("vram_gb") or 0) if nv else None
    hindi = lang not in ("en", "english", "")
    laptop, on_ac = hw.get("laptop"), hw.get("on_ac")
    busy = load is not None and load >= 50
    gpu_busy = bool(g) and ((g.get("busy_pct") or 0) >= 30 or (g.get("temp_c") or 0) >= 70)
    strong_cpu = t >= 12 and ram >= 16
    laptop_ok = (not laptop) or (on_ac is not False and t >= 16 and ram >= 16)
    gpu_ok = bool(g) and (g.get("vram_gb") or 0) >= 8 and not gpu_busy and not laptop
    calm = f"processor {load:.0f}% busy" if load is not None else "processor load unknown"
    if hw.get("arm"):
        return {"id": "groq", "reason": "This PC has an ARM processor, where the local models are not tested, so "
                                       "online fits best. " + ONLINE_WHY}
    if busy:
        return {"id": "groq", "reason": f"This PC is already working hard ({calm}), so a local model would make it "
                                       "slower and hotter. Online keeps the PC cool. " + ONLINE_WHY}
    if strong_cpu and laptop_ok and not hindi:
        where = "a desktop" if not laptop else ("a laptop on the charger" if on_ac else "a laptop")
        return {"id": "parakeet", "reason": f"{t} processor threads, {ram:g} GB of memory, {calm}, {where}: local runs "
                                           "well here. Free, offline, no daily limits, and nothing ever leaves your PC. "
                                           "If it ever feels slow or the PC runs hot, switch to Groq in Settings > Engine."}
    if gpu_ok:
        return {"id": "whisper-gpu", "reason": f"A desktop with {g['name']} ({g['vram_gb']:g} GB, idle now): local on the "
                                              "graphics card is fast, offline and handles Hindi. Read its caution: if "
                                              "you game, edit video or render while you dictate, pick Groq instead."}
    why = []
    if hindi:
        why.append("you dictate in Hindi/Hinglish, which the processor model does not handle")
    if not strong_cpu:
        why.append(f"{t} threads / {ram:g} GB is on the light side for a local model")
    if laptop and not laptop_ok:
        why.append("on a laptop" + (" running on battery" if on_ac is False else "") + " a local model costs heat and battery")
    return {"id": "groq", "reason": ("Online fits this PC best: " + "; ".join(why) + ". " if why else "") + ONLINE_WHY}


def cmd_hwcheck(args: list[str]) -> int:
    hw = hardware()
    opts = assess(hw)
    lang = next((a.split("=", 1)[1] for a in args if a.startswith("--lang=")), "en").lower()
    rec = recommend(hw, lang)
    for o in opts:
        if o["id"] == rec["id"]:
            o["fit"] = "recommended"
        elif o["fit"] == "recommended":
            o["fit"] = "ok"
    if "--json" in args:
        print(json.dumps({"hardware": hw, "recommended": rec, "options": opts}, indent=2))
        return 0
    sys.stdout.reconfigure(encoding="utf-8")
    print("This PC")
    print(f"  Processor  {hw['cpu']} ({hw['cores']} cores, {hw['threads']} threads)" + (", ARM" if hw.get("arm") else ""))
    print(f"  Memory     {hw['ram_gb']:g} GB")
    for g in hw["gpus"] or [{"name": "none found", "vram_gb": None}]:
        vr = f", {g['vram_gb']:g} GB video memory" if g.get("vram_gb") else ""
        print(f"  Graphics   {g['name']}{vr}")
    ac = {True: "on the charger", False: "on battery"}.get(hw.get("on_ac"), "charger unknown")
    print(f"  Laptop     {('yes, ' + ac) if hw['laptop'] else 'no'}")
    if hw.get("cpu_busy_pct") is not None:
        gb = "".join(f", {g['name']} {g['busy_pct']:.0f}% at {g['temp_c']:.0f} C" for g in hw["gpus"]
                     if g.get("busy_pct") is not None and g.get("temp_c") is not None)
        print(f"  Busy now   processor {hw['cpu_busy_pct']}%{gb}")
    if hw["disk_free_gb"] is not None:
        print(f"  Disk free  {hw['disk_free_gb']:g} GB")
    pick = next(o for o in opts if o["id"] == rec["id"])
    print(f"\nSUGGESTED FOR THIS PC: {pick['name']}\n  Why: {rec['reason']}")
    print("  This is only a suggestion: you choose. Nothing is set up until you pick one of the ways below.")
    print("\nAll the ways to run Dictator on this PC")
    label = {"recommended": "SUGGESTED", "ok": "fits", "possible": "possible, read the caution",
             "not_recommended": "not recommended", "unavailable": "not available"}
    for o in opts:
        print(f"\n  {o['name']}  [{label[o['fit']]}]\n    {o['why']}")
        if o["caution"]:
            print(f"    Caution: {o['caution']}")
    return 0


GROQ_KEY_RE = re.compile(r"[A-Za-z0-9_\-]{20,300}")


def _write_secret(path: str, body: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(body)
    os.replace(tmp, path)


def save_groq_key(key: str) -> tuple[bool, str]:
    """Validate and save a Groq key to %APPDATA%/dictator/groq.env. The message never contains the key."""
    key = (key or "").strip()
    if not GROQ_KEY_RE.fullmatch(key):
        return False, ("That does not look like a Groq key. On console.groq.com/keys click Create API Key, then Copy, "
                       "and paste it here.")
    path = os.path.join(D.APP_DIR, "groq.env")
    _write_secret(path, f"GROQ_API_KEY={key}\n")
    note = "" if key.startswith("gsk_") else " (Groq keys normally start with gsk_; the test will tell)"
    return True, f"Key saved on this PC{note}."


def groq_key_saved() -> bool:
    return bool(D.read_env_file(os.path.join(D.APP_DIR, "groq.env")).get("GROQ_API_KEY"))


def cloud_saved() -> bool:
    return bool(D.read_env_file(os.path.join(D.APP_DIR, "cloud.env")).get("DICTATOR_URL"))


def cmd_set_key(args: list[str]) -> int:
    if not args or args[0] not in ("groq", "cloud") or (args[0] == "cloud" and len(args) < 2):
        print("usage: dictator.py set-key groq | set-key cloud https://ADDRESS [--replace]  (the key is read from the "
              "clipboard)", file=sys.stderr)
        return 2
    key = (D.clipboard_get_text() or "").strip()
    os.makedirs(D.APP_DIR, exist_ok=True)
    if args[0] == "groq":
        ok, msg = save_groq_key(key)
        if not ok:
            print("The clipboard does not hold a Groq key. On https://console.groq.com/keys click Create API Key, "
                  "then Copy, and run this again.")
            return 1
        print(f"{msg} Saved to {os.path.join(D.APP_DIR, 'groq.env')} (key not shown; {_clear_clipboard()})")
        return 0
    else:
        url = args[1].rstrip("/")
        if not re.fullmatch(r"https://[A-Za-z0-9.\-]+(:\d+)?", url):
            print("The address must look like https://name.example.workers.dev (your own Worker address).")
            return 1
        if not re.fullmatch(r"[A-Za-z0-9_\-]{16,300}", key):
            print("The clipboard does not hold a Worker key. Copy it and run "
                  "this again.")
            return 1
        path, body = os.path.join(D.APP_DIR, "cloud.env"), f"DICTATOR_URL={url}\nDICTATOR_TOKEN={key}\n"
        if os.path.exists(path) and "--replace" not in args:
            print(f"A Worker key is already saved in {path}. Add --replace to overwrite it.")
            return 1
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(body)
    os.replace(tmp, path)
    print(f"saved to {path} (key not shown; {_clear_clipboard()})")
    return 0


def _clear_clipboard() -> str:
    """Do not leave a key on the clipboard; say honestly whether that worked."""
    for _ in range(3):
        D.clipboard_set_text("")
        if not (D.clipboard_get_text() or "").strip():
            return "clipboard cleared"
        time.sleep(0.2)
    return "could not clear the clipboard: copy any other text now to replace the key"


ENGINES = {
    "groq": {"engine": "groq"},
    "cloud": {"engine": "cloud"},
    "cloudflare": {"engine": "cloud"},  # the person's own Worker (setup-cloudflare)
    "parakeet": {"engine": "parakeet"},
    "whisper-cpu": {"engine": "whisper", "whisper_device": "cpu", "whisper_model": "small"},
    "whisper-gpu": {"engine": "whisper", "whisper_device": "cuda", "whisper_model": "large-v3-turbo"},
}


LANGS = {"en": "en", "english": "en", "hi": "auto", "hindi": "auto", "auto": "auto"}  # Hindi/Hinglish = auto-detect


def cmd_set_engine(args: list[str]) -> int:
    name = args[0] if args else ""
    lang = next((a.split("=", 1)[1].lower() for a in args if a.startswith("--lang=")), None)
    if name not in ENGINES or name == "cloud" or (lang is not None and lang not in LANGS):
        print(f"usage: dictator.py set-engine {' | '.join(n for n in ENGINES if n != 'cloud')} [--lang=en|hi]",
              file=sys.stderr)
        return 2
    if lang and LANGS[lang] == "auto" and name in ("parakeet", "whisper-cpu"):
        print("Note: this engine does not handle Hindi well; A (groq), B (cloudflare) or D (whisper-gpu) do.")
    if name == "cloudflare" and not cloud_saved():
        print("No Cloudflare server is set up on this PC yet: run dictator.py setup-cloudflare first.")
        return 1
    if name == "groq" and not groq_key_saved():
        print("No Groq key saved yet: run dictator.py set-key groq first.")
        return 1
    if name == "whisper-gpu":
        import importlib.util
        missing = [p for p in ("nvidia.cublas", "nvidia.cudnn") if importlib.util.find_spec(p.split(".")[0]) is None
                   or _missing(p)]
        if missing:
            print("The graphics-card libraries are not installed. First run:\n"
                  f'  "{sys.executable}" -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10"')
            return 1
    D.load_config()  # creates config.json on a fresh PC
    for k, v in ENGINES[name].items():
        D.save_config_key(k, v)
    if lang:
        D.save_config_key("language", LANGS[lang])
    D.save_config_key("setup_done", True)  # chosen with the owner through the agent: no first-run page
    print(f"engine set to {name}" + (f", language {LANGS[lang]}" if lang else "") +
          ". Restart Dictator to use it: dictator.py stop, then start it again.")
    return 0


def gpu_libs_ready() -> bool:
    return not _missing("nvidia.cublas") and not _missing("nvidia.cudnn")


GPU_PIP = ["nvidia-cublas-cu12", "nvidia-cudnn-cu12>=9,<10"]


def console_python() -> str:
    """python.exe next to pythonw.exe (pip under pythonw has no console but works; python.exe gives clean output)."""
    exe = sys.executable
    alt = os.path.join(os.path.dirname(exe), "python.exe")
    return alt if os.path.exists(alt) else exe


def _missing(mod: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(mod) is None
    except (ImportError, ValueError):
        return True


TEST_CLIP = os.path.join(HERE, "tests", "audio", "correction.wav")  # synthetic voice: "...Tuesday at four, no wait..."
TEST_SAYS = "Let's meet on Tuesday at four, no wait, sorry, Wednesday at five PM in the office."


def engine_test(eng) -> dict:
    """Transcribe the built-in clip with `eng`. Returns {ok, text, how, secs} or {ok: False, error}."""
    if not os.path.exists(TEST_CLIP):
        return {"ok": False, "error": f"test clip missing: {TEST_CLIP}"}
    audio = D._read_wav_16k(TEST_CLIP)
    t0 = time.time()
    try:
        if isinstance(eng, D.CloudEngine):
            raw, clean, meta = eng.dictate(audio)
            text, how = clean or raw, f"{meta.get('stt')}, clean-up {meta.get('model')}"
        else:
            eng.ensure()
            segs, _ = eng.transcribe(audio)
            text, how = " ".join(s.text for s in segs).strip(), eng.desc
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": "wednesday" in text.lower(), "text": text, "how": how, "secs": round(time.time() - t0, 1)}


def cmd_engine_test(_args: list[str]) -> int:
    cfg = D.load_config()
    print(f"engine: {cfg.get('engine')} (first local use downloads the model; this can take a few minutes)")
    r = engine_test(D.make_engine(cfg))
    sys.stdout.reconfigure(encoding="utf-8")
    if "error" in r:
        print(f"FAILED: {r['error']}")
        return 1
    print(f"heard: {r['text']}\n({r['how']}, {r['secs']} s)")
    print("OK: the engine works." if r["ok"] else "CHECK: the text looks wrong (expected Wednesday at five PM).")
    return 0 if r["ok"] else 1


MADE_BY = "setup-cloudflare"  # written into cloud.env: only a server this tool made may ever be replaced by it


def wrangler_toml(name: str) -> str:
    return (f'name = "{name}"\nmain = "worker.js"\ncompatibility_date = "2026-11-01"\nworkers_dev = true\n\n'
            '[ai]\nbinding = "AI"\n')


def cloud_env_ours(env: dict) -> bool:
    """True if cloud.env was written by setup-cloudflare on this PC (it names its own Worker)."""
    return env.get("DICTATOR_MADE_BY") == MADE_BY and bool(re.fullmatch(r"dictator-[0-9a-f]{6}",
                                                                        env.get("DICTATOR_WORKER", "")))


def worker_name(env: dict) -> str:
    """Our own Worker's name on a re-run; else a new unique one, so a deploy can never overwrite any other Worker
    (whatever account the browser sign-in belongs to)."""
    import secrets
    return env["DICTATOR_WORKER"] if cloud_env_ours(env) else "dictator-" + secrets.token_hex(3)


def find_npx() -> str | None:
    for c in (shutil.which("npx"), os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "nodejs", "npx.cmd"),
              os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "nodejs", "npx.cmd")):
        if c and os.path.exists(c):
            return c
    return None


# wrangler would silently use these instead of the browser sign-in; Dictator only ever uses the sign-in
_CF_ENV_DROP = ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_API_KEY", "CLOUDFLARE_EMAIL", "CLOUDFLARE_ACCOUNT_ID", "CF_API_TOKEN",
                "CF_ACCOUNT_ID")


class WranglerTimeout(RuntimeError):
    pass


def _wrangler(args: list[str], cwd: str, env: dict | None = None, timeout: int = 300, stdin: str | None = None):
    npx = find_npx()
    if not npx:
        raise RuntimeError("Node.js is not installed (npx not found)")
    path = os.path.dirname(npx) + os.pathsep + os.environ.get("PATH", "")  # node.exe sits next to npx.cmd
    base = {k: v for k, v in os.environ.items() if k.upper() not in _CF_ENV_DROP}
    p = subprocess.Popen([npx, "--yes", "wrangler@4", *args], cwd=cwd, stdin=subprocess.PIPE if stdin else None,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                         env={**base, "PATH": path, **(env or {})}, creationflags=NO_WINDOW)
    try:
        out, err = p.communicate(stdin, timeout=timeout)
    except subprocess.TimeoutExpired:
        # kill the whole tree: a left-over node.exe would keep the sign-in port busy for the next try
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
        p.communicate()
        raise WranglerTimeout(f"wrangler {args[0]} did not finish in {timeout // 60} minutes")
    return subprocess.CompletedProcess(p.args, p.returncode, out or "", err or "")


def _account_name(whoami: str, acct: str | None) -> str:
    """The account's name from `wrangler whoami`'s table (the row holding its id)."""
    for ln in whoami.splitlines():
        if acct and acct in ln:
            name = re.sub(r"[│|]", " ", ln.replace(acct, "")).strip()
            if name:
                return name
    m = re.search(r"associated with the email (\S+?)\.?\s*$", whoami, re.M)
    return m.group(1) if m else "unknown"


def setup_cloudflare(args: list[str], say=print, set_engine: bool = True) -> int:
    """Put Dictator's server (cloud/worker.js) on the person's OWN free Cloudflare account under its own unique Worker
    name, make a random key, store it only in %APPDATA%/dictator/cloud.env. The person only signs in (browser).
    Never replaces a cloud.env this tool did not write (e.g. a server set up by hand)."""
    try:
        return _setup_cloudflare(args, say, set_engine)
    except WranglerTimeout as e:
        say(f"Cloudflare did not answer in time ({e}). Check the internet connection and try again.")
        return 1


def _setup_cloudflare(args: list[str], say, set_engine: bool) -> int:
    import secrets
    src = os.path.join(HERE, "cloud", "worker.js")
    envp = os.path.join(D.APP_DIR, "cloud.env")
    if not os.path.exists(src):
        say(f"missing {src}")
        return 1
    old = D.read_env_file(envp) if os.path.exists(envp) else {}
    if os.path.exists(envp):
        if not cloud_env_ours(old):
            say("A Cloudflare server that this setup did not create is already saved on this PC. Dictator will not "
                "replace it. Keep using it, or pick another way in Setup.")
            return 1
        if "--replace" not in args:
            say(f"Your Cloudflare server ({old.get('DICTATOR_URL', '?')}) is already set up on this PC. Add --replace "
                "to set it up again.")
            return 1
    if not find_npx():
        say("Node.js is needed first. Ask the person, then: winget install --id OpenJS.NodeJS.LTS -e "
            "--accept-package-agreements --accept-source-agreements ; open a NEW PowerShell window and rerun.")
        return 1
    name = worker_name(old)
    work = os.path.join(D.APP_DIR, "worker")
    os.makedirs(work, exist_ok=True)
    shutil.copyfile(src, os.path.join(work, "worker.js"))
    with open(os.path.join(work, "wrangler.toml"), "w", encoding="utf-8") as f:
        f.write(wrangler_toml(name))

    say("Checking the Cloudflare sign-in (the first time also downloads Cloudflare's tool, up to a few minutes)...")
    who = _wrangler(["whoami"], work, timeout=420)
    if "not authenticated" in (who.stdout + who.stderr).lower() or who.returncode != 0:
        say("Opening the Cloudflare sign-in in the browser. Sign in (or make a free account) and click Allow. "
            "Waiting up to 5 minutes...")
        r = _wrangler(["login"], work, timeout=330)
        if r.returncode != 0:
            say("Cloudflare sign-in did not finish:\n" + (r.stdout + r.stderr)[-600:])
            return 1
        who = _wrangler(["whoami"], work, timeout=120)
    ids = list(dict.fromkeys(re.findall(r"\b[0-9a-f]{32}\b", who.stdout)))
    acct = next((a.split("=", 1)[1] for a in args if a.startswith("--account=")), None)
    if not acct:
        if len(ids) > 1:
            say("This Cloudflare login has several accounts. Pick one and enter its Account ID (or rerun with "
                "--account=<id>):\n" + who.stdout[-1500:])
            return 1
        acct = ids[0] if ids else None
    env = {"CLOUDFLARE_ACCOUNT_ID": acct} if acct else {}
    say(f"Cloudflare account: {_account_name(who.stdout, acct)}" + (f" ({acct})" if acct else "") +
        f". Putting Dictator's server there as '{name}'. If this is not your own account, stop now (close this) "
        "and sign out at dash.cloudflare.com first.")
    r = _wrangler(["deploy"], work, env, timeout=300)
    out = r.stdout + r.stderr
    url = next(iter(re.findall(r"https://[A-Za-z0-9.\-]+\.workers\.dev", out)), None)
    if r.returncode != 0 or not url:
        if re.search(r"(?i)workers\.dev subdomain|register a workers\.dev|onboard", out):
            say("This Cloudflare account has no workers.dev address yet. Open https://dash.cloudflare.com, click "
                "Workers & Pages (Compute) once and accept the free subdomain it offers, then try again.")
        else:
            say("Deploy failed:\n" + out[-800:])
        return 1
    token = secrets.token_urlsafe(32)
    r = _wrangler(["secret", "put", "DICTATOR_TOKEN"], work, env, timeout=180, stdin=token + "\n")
    if r.returncode != 0:
        say("Could not set the server key:\n" + (r.stdout + r.stderr)[-600:].replace(token, "***"))
        return 1
    _write_secret(envp, f"DICTATOR_URL={url}\nDICTATOR_TOKEN={token}\nDICTATOR_WORKER={name}\n"
                        f"DICTATOR_MADE_BY={MADE_BY}\n")
    if set_engine:
        D.load_config()
        D.save_config_key("engine", "cloud")
        D.save_config_key("setup_done", True)
    import urllib.request
    ok = False
    for _ in range(6):  # a new Worker can take a few seconds to answer
        try:
            req = urllib.request.Request(url + "/health", headers={"Authorization": f"Bearer {token}",
                                                                    "User-Agent": "dictator/0.5"})
            ok = json.loads(urllib.request.urlopen(req, timeout=15).read()).get("ok") is True
            if ok:
                break
        except Exception:
            time.sleep(5)
    say(f"Done: Dictator's server runs on your own Cloudflare at {url} (key saved on this PC only, not shown).")
    say("Health check: " + ("OK" if ok else "no answer yet; test it again in a minute"))
    if set_engine:
        say("Engine set to cloud. Restart Dictator to use it: dictator.py stop, then start it again.")
    return 0 if ok else 1


def cmd_setup_cloudflare(args: list[str]) -> int:
    return setup_cloudflare(args, print)
