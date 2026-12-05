"""Dictator's main window (DESIGN-LANGUAGE.md section 11): Home, Notes, Transcribe, Settings.

The app serves the page on 127.0.0.1 (random port, random token; every /api call must carry the token and the Host
header must be ours) and shows it in a Microsoft Edge `--app` window: real Windows text rendering, its own taskbar
button with our icon as the favicon, light/dark from the OS. Closing the window leaves Dictator in the tray.

    window.Server(app).start()     inside the running app (dictator.App.run does this)
    server.open("settings")        focus the window if it is open (and switch page), else start it
    window.open_running("notes")   from another process: reads %APPDATA%\\dictator\\window.json
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import datetime as dt
import http.server
import json
import os
import re
import secrets
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "ui")
sys.path.insert(0, HERE)
import dictator as D  # noqa: E402  (the running module: dictator.py aliases itself)

STATE_PATH = os.path.join(D.APP_DIR, "window.json")
PROFILE_DIR = os.path.join(D.APP_DIR, "window")
TRANS_DIR = os.path.join(D.APP_DIR, "transcribe")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
EDGE = [os.path.expandvars(p) for p in (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
                                        r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
                                        r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe")]
PAGES = ("home", "notes", "meetings", "transcribe", "settings", "setup")


def valid_page(page) -> str | None:
    """A page the window can open: one of PAGES, or one meeting's page "meeting/<id>" (the live notes)."""
    if page in PAGES or isinstance(page, str) and re.fullmatch(r"meeting/[0-9]{8}-[0-9]{4}-[0-9a-f]{4}", page):
        return page
    return None
TITLE = "Dictator"
TYPING_WPM = 40

MAX_BINDINGS = 3
BINDING_KEYS = ("hold_keys", "handsfree_toggle", "note_keys")
MAX_VOCAB, MAX_VOCAB_LEN = 40, 40
SETTINGS = {  # key: (type, allowed values or None)
    "hold_keys": (list, None), "handsfree_toggle": (list, None), "note_keys": (list, None), "vocabulary": (list, None), "theme": (str, ["dictator", "plain"]), "pill_always": (bool, None), "bar_follow": (bool, None),
    "show_pill": (bool, None), "end_with_period": (bool, None), "capitalize": (bool, None),
    "remove_fillers": (bool, None), "trailing_space": (bool, None), "insert_mode": (str, ["paste", "type"]),
    "always_copy": (bool, None), "mic_device": (str, None), "mic_boost": (str, ["off", "auto", "strong"]), "language": (str, ["en", "hi", "auto"]),
    "engine": (str, ["cloud", "groq", "parakeet", "whisper"]), "max_seconds": (int, [0, 30, 60, 120, 300, 600]),
    "keep_audio_hours": (int, [1, 24, 72, 168]), "dictionary": (dict, None), "snippets": (dict, None),
    "tones": (dict, None), "learn_words": (bool, None), "meeting_detect": (bool, None),
    "mic_warm_seconds": (int, [0, 20, 60]), "save_history": (bool, None), "history_keep_days": (int, [0, 1, 7, 30]),
    "meeting_open_window": (bool, None),
    "meeting_template": (str, ["auto", "one_on_one", "sales", "standup", "interview", "custom"]),
    "meeting_custom_instructions": (str, None),
}
FLAGS_PATH = os.path.join(D.APP_DIR, "flags.json")  # flagged dictations: {history ts: {...}}; history stays append-only
FLAG_DIR = os.path.join(D.REC_DIR, "flagged")       # flagged recordings are copied here and kept (prune skips folders)
APP_NAMES = {"note": "Notes", "mcp": "MCP", "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "code": "VS Code", "slack": "Slack",
             "winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint", "outlook": "Outlook",
             "notepad": "Notepad", "claude": "Claude", "whatsapp": "WhatsApp", "explorer": "File Explorer",
             "windowsterminal": "Terminal", "powershell": "PowerShell", "cmd": "Command Prompt", "teams": "Teams",
             "ms-teams": "Teams", "discord": "Discord", "telegram": "Telegram", "notion": "Notion",
             "obsidian": "Obsidian", "cursor": "Cursor", "zoom": "Zoom", "python": "Python", "pythonw": "Python"}

user32 = ctypes.WinDLL("user32", use_last_error=True)
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.GetForegroundWindow.restype = wt.HWND
user32.SwitchToThisWindow.argtypes = [wt.HWND, wt.BOOL]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.AllowSetForegroundWindow.argtypes = [wt.DWORD]
WM_CLOSE = 0x0010
ASFW_ANY = 0xFFFFFFFF


# ---------------------------------------------------------------- helpers

def app_label(exe: str) -> str:
    base = re.sub(r"\.exe$", "", (exe or "").strip(), flags=re.I)
    return APP_NAMES.get(base.lower(), base[:1].upper() + base[1:] if base else "Unknown")


def parse_ts(ts) -> dt.datetime | None:
    """A history timestamp as an aware datetime, or None if it is missing or garbled (one bad row must not 500 a page)."""
    try:
        t = dt.datetime.fromisoformat(str(ts))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def to_local(ts: str) -> dt.datetime:
    return D.local(parse_ts(ts) or dt.datetime.now(dt.timezone.utc))


def is_note(e: dict) -> bool:
    """A quick note (saved by a note key, or added through MCP) as opposed to a dictation that was pasted."""
    return e.get("kind") == "note" or e.get("app") in ("note", "mcp")


def history_rows() -> list[tuple[int, dict, dt.datetime]]:
    """(row index, entry, time) for every history entry with a readable timestamp. The index is the row's id."""
    out = []
    for i, e in enumerate(D.history_read()):
        if not isinstance(e, dict) or e.get("status") == "deleted":
            continue  # deleted rows keep their line, so the ids of the others never move
        t = parse_ts(e.get("ts")) if isinstance(e, dict) else None
        if t is not None:
            out.append((i, e, t))
    return out


def find_window() -> int | None:
    """Our Edge app window: a visible Chrome_WidgetWin_1 whose title is exactly the page title."""
    found = []

    def cb(h, _):
        if user32.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(64)
            user32.GetWindowTextW(h, b, 64)
            if b.value == TITLE:
                c = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(h, c, 64)
                if c.value == "Chrome_WidgetWin_1":
                    found.append(h)
                    return False
        return True
    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return found[0] if found else None


def close_window(hwnd: int | None = None) -> bool:
    """Ask our Edge window to close (WM_CLOSE). Used on start/stop so a window of an older run, whose port and token
    are dead, is never focused again."""
    h = hwnd or find_window()
    if not h:
        return False
    user32.PostMessageW(h, WM_CLOSE, 0, 0)
    return True


def focus(hwnd: int) -> None:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    if not user32.SetForegroundWindow(hwnd) or user32.GetForegroundWindow() != hwnd:
        user32.SwitchToThisWindow(hwnd, True)


def edge_path() -> str | None:
    return next((p for p in EDGE if os.path.exists(p)), None) or shutil.which("msedge")


def launch_edge(url: str) -> bool:
    exe = edge_path()
    if not exe:
        try:
            os.startfile(url)  # no Edge: the default browser still works
            return True
        except OSError as e:
            D.log(f"window: no Edge and the default browser did not open: {e}")
            return False
    scale = 1.0
    try:
        scale = user32.GetDpiForSystem() / 96.0
    except Exception:
        pass
    r = D.work_area(0, 0)
    w, h = 960, 640
    x = int((r.left + (r.right - r.left - w * scale) / 2) / scale)
    y = int((r.top + (r.bottom - r.top - h * scale) / 2) / scale)
    os.makedirs(PROFILE_DIR, exist_ok=True)
    subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={PROFILE_DIR}", f"--window-size={w},{h}",
                      f"--window-position={max(x, 0)},{max(y, 0)}", "--no-first-run", "--no-default-browser-check",
                      "--disable-sync", "--disable-features=Translate,msEdgeSidebarV2,msHubApps",
                      "--disable-background-mode"], close_fds=True)
    return True


def open_running(page: str | None = None, wait: float = 15.0) -> bool:
    """From another process (Start-menu shortcut, `dictator open`, a second launch): focus or open the running app's
    window. page None = just focus it (Home if it has to open). Right after install the app may not have written
    window.json yet (or it is a stale one), so this re-reads it and retries every 0.5 s for up to `wait` seconds."""
    page = page if page in PAGES else None
    import urllib.request
    try:  # we were just started by the user, so the window we ask for may take the foreground
        user32.AllowSetForegroundWindow(ASFW_ANY)
    except Exception:
        pass
    deadline = time.time() + wait
    last = "no window.json yet"
    while True:
        try:
            with open(STATE_PATH, encoding="utf-8") as f:
                st = json.load(f)
            req = urllib.request.Request(f"http://127.0.0.1:{st['port']}/api/open", method="POST",
                                         data=json.dumps({"page": page}).encode(),
                                         headers={"X-Dictator-Token": st["token"], "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=3).read()
            return True
        except Exception as e:
            last = str(e)
        if time.time() >= deadline:
            print(f"Dictator is not running or did not answer ({last})", file=sys.stderr)
            return False
        time.sleep(0.5)


def ask_running_to_quit() -> bool:
    """From another process: ask the running app to quit cleanly (as the tray's Quit does). True if it said yes."""
    import urllib.request
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            st = json.load(f)
        req = urllib.request.Request(f"http://127.0.0.1:{st['port']}/api/quit", method="POST", data=b"{}",
                                     headers={"X-Dictator-Token": st["token"], "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=3).read()
        return True
    except Exception:
        return False


def login_command() -> str:
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pyw):
        pyw = sys.executable
    return f'"{pyw}" "{os.path.join(HERE, "dictator.py")}" run'


def login_enabled() -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, "Dictator")
            return True
    except OSError:
        return False


def set_login(on: bool) -> None:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "Dictator", 0, winreg.REG_SZ, login_command())
        else:
            try:
                winreg.DeleteValue(k, "Dictator")
            except FileNotFoundError:
                pass


def mic_options() -> list[dict]:
    try:
        import sounddevice as sd
        apis = sd.query_hostapis()
        out, seen = [], set()
        for d in sd.query_devices():
            if d["max_input_channels"] <= 0 or apis[d["hostapi"]]["name"] != "MME":
                continue
            name = d["name"].strip()
            if "Sound Mapper" in name or name in seen:
                continue
            seen.add(name)
            out.append({"value": f"{name}, MME", "label": name})
        return out
    except Exception as e:
        D.log(f"window: microphone list failed: {e}")
        return []


# ---------------------------------------------------------------- data for the pages

def home_data(app, days: int | None) -> dict:
    rows = history_rows()
    ok = [e for _, e, _ in rows if e.get("status") == "ok" and e.get("kind") != "meeting"]  # a call is not dictation
    times = {id(e): t for _, e, t in rows}
    now = dt.datetime.now(dt.timezone.utc)
    sel = [e for e in ok if days is None or now - times[id(e)] <= dt.timedelta(days=days)]
    words = sum(int(e.get("words", 0)) for e in sel)
    secs = sum(float(e.get("secs", 0)) for e in sel)
    saved_min = max(words / TYPING_WPM - secs / 60, 0.0)
    wpm = words / (secs / 60) if secs > 1 else 0.0
    # day streak in local days: consecutive days with a dictation, ending today (or yesterday, if none yet today)
    dayset = {D.local(times[id(e)]).date() for e in ok}
    today = D.local().date()
    d0 = today if today in dayset else today - dt.timedelta(days=1)
    streak = 0
    while d0 in dayset:
        streak += 1
        d0 -= dt.timedelta(days=1)
    apps: dict[str, int] = {}
    for e in sel:
        a = "Notes" if is_note(e) else app_label(e.get("app", ""))
        apps[a] = apps.get(a, 0) + int(e.get("words", 0))
    top = sorted(apps.items(), key=lambda kv: -kv[1])[:5]
    total = sum(int(e.get("words", 0)) for e in ok)
    rank, nxt, need = D.rank_for(total)
    lo = max(n for n, name in D.RANKS if name == rank)
    hi = next((n for n, name in D.RANKS if name == nxt), None)
    recent = [{"ts": e["ts"], "time": D.local(times[id(e)]).strftime("%d %b, %H:%M"), "app": "Notes" if is_note(e) else app_label(e.get("app", "")),
               "text": e.get("text", "")} for e in reversed(ok[-6:])]
    week = [{"d": (today - dt.timedelta(days=i)).strftime("%a %d %b"), "on": (today - dt.timedelta(days=i)) in dayset}
            for i in range(6, -1, -1)]
    return {"range": days, "words": words, "dictations": len(sel), "saved_min": round(saved_min, 1), "week": week,
            "wpm": round(wpm), "streak": streak, "top_apps": [{"app": a, "words": w} for a, w in top],
            "total_words": total, "rank": rank, "next_rank": nxt, "need": need,
            "rank_progress": (total - lo) / (hi - lo) if hi else 1.0, "recent": recent,
            "theme": "dictator" if D.themed(app.cfg) else "plain",
            "hold_key": D.key_label(D.hold_bindings(app.cfg)[0])}


def meeting_row(e: dict) -> dict | None:
    """What a Meetings row shows: read from meetings\\<id>.json (title and names can be edited later)."""
    import meeting as M
    try:
        rec = M.load(e.get("meeting_id", ""))
    except ValueError:
        rec = None
    if not rec:
        return None
    n = rec.get("notes") or {}
    first = (n.get("summary") or [""])[0] or (rec["lines"][0]["text"] if rec.get("lines") else "")
    return {"mid": rec["id"], "title": rec.get("title") or M.default_title(rec), "first": first,
            "actions": len(n.get("actions") or []), "lines": len(rec.get("lines") or []),
            "failed": len(rec.get("failed") or []), "local": rec.get("local_pieces", 0),
            "search": " ".join([rec.get("title", ""), rec.get("them", "")] + list(n.get("summary") or [])
                               + [x["text"] for x in rec.get("lines") or []]).lower()}


def notes_data(q: str = "", limit: int = 600, kind: str = "all", app=None) -> dict:
    """kind: all (notes + dictations) | note (quick notes) | dictation (pasted dictations) | flagged | meeting.
    Meetings have their own page (kind=meeting): no other kind lists them."""
    kind = kind if kind in ("note", "dictation", "flagged", "meeting") else "all"
    rows = history_rows()
    flags = flags_read()
    retried = {e.get("retry_of") for _, e, _ in rows if e.get("retry_of")}
    q = q.strip().lower()
    out = []
    seen_meetings: set[str] = set()
    for i, e, t0 in reversed(rows):
        if e.get("unsaved"):
            continue  # "Save what I dictate" was off: counted on Home, never listed
        failed = e.get("status") == "failed"
        if failed and e["ts"] in retried:
            continue
        k = "meeting" if e.get("kind") == "meeting" else "note" if is_note(e) else "dictation"
        flagged = e["ts"] in flags
        if kind == "flagged" and not flagged or kind in ("note", "dictation", "meeting") and k != kind \
                or kind != "meeting" and k == "meeting":
            continue
        mrow = None
        if k == "meeting":
            mrow = meeting_row(e)
            if mrow is None or mrow["mid"] in seen_meetings:
                continue
            seen_meetings.add(mrow["mid"])
        text = e.get("text", "") if not failed else ""
        if q and q not in text.lower() and q not in app_label(e.get("app", "")).lower() and \
                not (mrow and q in mrow["search"]):
            continue
        if mrow:
            mrow.pop("search")
        t = D.local(t0)
        out.append({"id": i, "ts": e["ts"], "day": t.strftime("%Y-%m-%d"), "time": t.strftime("%H:%M"),
                    "app": app_label(e.get("app", "")), "kind": k, "text": text, "words": e.get("words", 0),
                    "failed": failed, "can_retry": failed and os.path.exists(e.get("audio", "") or ""),
                    "secs": e.get("secs", 0), "engine": "" if failed else engine_label(e), "flagged": flagged,
                    "has_audio": not failed and k != "meeting" and audio_path(e, flags) is not None,
                    **({"meeting": mrow} if mrow else {})})
    total = len(out)
    today = D.local().date()
    live = meeting_live(app) if app is not None and kind == "meeting" else None
    return {"notes": out[:limit], "total": total, "capped": total > limit, "limit": limit, "live": live,
            "today": today.isoformat(), "yesterday": (today - dt.timedelta(days=1)).isoformat()}


def meeting_live(app) -> dict | None:
    """The meeting being recorded right now (Meetings shows it on top, with Stop)."""
    m = getattr(app, "meeting", None)
    if m is None or (m.state != "on" and not getattr(app, "meeting_busy", False)):
        return None
    st = m.stop_at
    return {"id": m.id, "secs": round(m.prev_secs + m.elapsed()), "app": m.app_name,
            "busy": bool(getattr(app, "meeting_busy", False)), "lines": len(m.lines), "engine": m.engine.desc,
            "stopping": max(0, round(st - time.time())) if st else None}


def meeting_data(app, mid: str) -> dict:
    import meeting as M
    m = getattr(app, "meeting", None)
    if m is not None and m.id == mid and m.state in ("on", "finishing"):
        rec = {**m._record("recording"), "live": True, "finishing": m.state == "finishing", **m.sound()}
    else:
        rec = M.load(mid)
        if not rec:
            raise ValueError("that meeting is not there any more")
    out = dict(rec)
    out["lines"] = [{**x, "clock": M.clock(rec, x["t"]), "label": M.who_label(rec, x["who"])} for x in rec.get("lines", [])]
    out["failed"] = [{"who": f["who"], "clock": M.clock(rec, f["t"]), "error": f.get("error", ""),
                      "kept": os.path.isfile(f.get("path", ""))} for f in rec.get("failed") or []]
    t = to_local(rec.get("started", ""))
    out["when"] = t.strftime("%a %d %b %Y, %H:%M")
    out["cost"] = M.cost_line(rec)
    out["templates"] = [[k, v[0]] for k, v in M.TEMPLATES.items()]
    out["template"] = rec.get("template") or app.cfg.get("meeting_template", "auto")
    if rec.get("live"):  # polled every second while the call runs: the heavy parts only once it is saved
        out["can_online"], out["md"] = False, ""
        return out
    out["can_online"] = rec.get("kind") == "local" and M.online_engine(app.cfg) is not None
    out["can_resume"] = rec.get("status") == "done" and not getattr(app, "meeting_busy", False) and not (
        m is not None and m.state == "on")
    out["transcript"] = M.transcript_text(rec)
    out["md"] = meeting_md(rec)
    return out


def meeting_md(rec: dict) -> str:
    import meeting as M
    n = rec.get("notes") or {}
    t = to_local(rec.get("started", ""))
    out = [f"# {rec.get('title') or M.default_title(rec)}", "",
           f"{t.strftime('%d %b %Y, %H:%M')} · {round((rec.get('secs') or 0) / 60)} min"
           + (f" · {rec['app']}" if rec.get("app") else ""), ""]
    if (rec.get("my_notes") or "").strip():
        out += ["## My notes", "", rec["my_notes"].strip(), ""]
    if n.get("topics"):
        if n.get("tldr"):
            out += ["## TL;DR", "", n["tldr"], ""]
        for tp in n["topics"]:
            out += [f"## {tp['name']}", ""] + [f"- {x}" for x in tp.get("points") or []] + [""]
    elif n.get("summary"):
        out += ["## Summary", ""] + [f"- {x}" for x in n["summary"]] + [""]
    if n.get("decisions"):
        out += ["## Decisions", ""] + [f"- {x}" for x in n["decisions"]] + [""]
    if n.get("actions"):
        out += ["## Next steps", ""]
        for a in n["actions"]:
            out.append(("- [x] " if a.get("done") else "- [ ] ") + (f"**{a['who']}**: " if a.get("who") else "") + a["what"]
                       + (f" ({a['when']})" if a.get("when") else ""))
        out.append("")
    if n.get("open_questions"):
        out += ["## Open questions", ""] + [f"- {x}" for x in n["open_questions"]] + [""]
    out += ["## Transcript", ""] + [ln for ln in M.transcript_text(rec).splitlines()]
    return "\n".join(out) + "\n"


def _meeting_job(app, fn, *args) -> None:
    """Long meeting work (retry, summary) off the request thread; the page polls the meeting."""
    def run():
        try:
            fn(*args)
        except Exception as e:
            D.log(f"meeting job failed: {e}")
        finally:
            app.meeting_jobs.discard(args[0])
    app.meeting_jobs = getattr(app, "meeting_jobs", set())
    if args[0] in app.meeting_jobs:
        raise ValueError("already working on that meeting")
    app.meeting_jobs.add(args[0])
    threading.Thread(target=run, daemon=True).start()


def _short_model(m: str) -> str:
    m = re.sub(r"^[\w.-]+/", "", re.sub(r"^@cf/", "", str(m)))  # "@cf/meta/llama-..." -> "llama-..."
    return re.sub(r"(-instruct)?(-fp8)?(-fast)?$", "", m)


def engine_label(e: dict) -> str:
    """Which engine heard a dictation, which model cleaned it up and how long it took, e.g.
    "Cloudflare nova3 · clean-up llama-3.3-70b · 0.9 s". "" for old entries that did not record it."""
    eng, stt = str(e.get("engine") or ""), str(e.get("cloud_stt") or "")
    if stt == "parakeet-local":
        head = "Parakeet on this PC (offline fallback)"
    elif eng.startswith(("Cloudflare", "Groq")):
        head = eng.split(" ", 1)[0] + " " + _short_model(stt or eng.split(" ", 1)[-1])
    else:
        head = eng
    if not head:
        return ""
    parts = [head]
    if eng.startswith(("Cloudflare", "Groq")) and stt != "parakeet-local":
        m = e.get("cloud_model")
        parts.append("no clean-up" if m in (None, "", "rules", "off") else "clean-up " + _short_model(m))
    if e.get("stt_ms"):
        parts.append(f"{int(e['stt_ms']) / 1000:.1f} s")
    return " · ".join(parts)


def flags_read() -> dict:
    try:
        with open(FLAGS_PATH, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _inside(path: str, folder: str) -> bool:
    try:
        return os.path.commonpath([os.path.realpath(path), os.path.realpath(folder)]) == os.path.realpath(folder)
    except ValueError:
        return False


def audio_path(e: dict, flags: dict | None = None) -> str | None:
    """The kept recording of a history entry (the flagged copy outlives the 24 h one), only inside the recordings
    folder."""
    f = (flags if flags is not None else flags_read()).get(e.get("ts"), {})
    for pth in (e.get("audio") or "", f.get("audio") or ""):
        if pth and os.path.isfile(pth) and _inside(pth, D.REC_DIR):
            return pth
    return None


def delete_entries(row_id: int | None = None, everything: bool = False) -> int:
    """Delete one Notes row (dictation, quick note or failed one), or every dictation and quick note ("Clear all";
    meetings stay, they live on the Meetings page). Their recordings and flags go too. Returns how many."""
    if everything:
        gone = D.history_forget(lambda i, e: e.get("kind") != "meeting")
    else:
        if not isinstance(row_id, int) or row_id < 0:
            raise ValueError("that dictation is not there any more")
        gone = D.history_forget(lambda i, e: i == row_id and e.get("kind") != "meeting")
        if not gone:
            raise ValueError("that dictation is not there any more")
    flags = flags_read()
    changed = False
    for e in gone:
        f = flags.pop(e.get("ts"), None)
        if f is not None:
            changed = True
            if f.get("audio") and _inside(f["audio"], FLAG_DIR):
                try:
                    os.remove(f["audio"])
                except OSError:
                    pass
    if changed:
        with open(FLAGS_PATH, "w", encoding="utf-8") as fh:
            json.dump(flags, fh, ensure_ascii=False, indent=1)
    D.log(f"deleted {len(gone)} row(s) from Notes" + (" (clear all)" if everything else ""))
    return len(gone)


def flag_entry(row_id: int, on: bool) -> dict:
    """Flag a dictation that came out wrong (or unflag it). The flag keeps what was heard and written, and a copy of
    the recording while it still exists, for checking the engines later."""
    hist = D.history_read()
    e = hist[row_id] if isinstance(row_id, int) and 0 <= row_id < len(hist) else None
    if not isinstance(e, dict) or e.get("status") != "ok" or not e.get("ts"):
        raise ValueError("that dictation is not there any more")
    flags = flags_read()
    old = flags.pop(e["ts"], None)
    if old and old.get("audio") and _inside(old["audio"], FLAG_DIR):
        try:
            os.remove(old["audio"])
        except OSError:
            pass
    if on:
        rec = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "app": e.get("app", ""),
               "raw": e.get("raw", ""), "text": e.get("text", ""), "engine": engine_label(e)}
        src = e.get("audio") or ""
        if src and os.path.isfile(src) and _inside(src, D.REC_DIR):
            os.makedirs(FLAG_DIR, exist_ok=True)
            dst = os.path.join(FLAG_DIR, os.path.basename(src))
            shutil.copyfile(src, dst)
            rec["audio"] = dst
        flags[e["ts"]] = rec
    tmp = FLAGS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(flags, f, ensure_ascii=False, indent=1)
    os.replace(tmp, FLAGS_PATH)
    return {"ok": True, "flagged": bool(on), "kept_audio": bool(on and flags[e["ts"]].get("audio"))}


def check_snippets(value, cfg: dict) -> dict:
    """Quick inserts: up to 100, each phrase 2-60 characters with a letter or digit, each text 1-4,000 characters,
    no two phrases that sound the same, none that is already a Dictionary entry."""
    if not isinstance(value, dict):
        raise ValueError("quick inserts must be an object")
    out: dict[str, str] = {}
    seen: set[str] = set()
    dict_keys = {D.snippet_key(k) for k in (cfg.get("dictionary") or {})}
    for k, v in value.items():
        say, text = re.sub(r"\s+", " ", str(k)).strip(), str(v).replace("\r\n", "\n").strip()
        if not say and not text:
            continue
        key = D.snippet_key(say)
        if not text:
            raise ValueError(f'"{say}" has no text to put in')
        if len(say) > D.MAX_SNIPPET_SAY or len(key) < 2 or not re.search(r"\w", key):
            raise ValueError(f"a phrase is 2 to {D.MAX_SNIPPET_SAY} characters")
        if len(text) > D.MAX_SNIPPET_TEXT:
            raise ValueError(f"keep each text to {D.MAX_SNIPPET_TEXT:,} characters")
        if key in seen:
            raise ValueError(f'"{say}" is there twice')
        if key in dict_keys:
            raise ValueError(f'"{say}" is already in the Dictionary')
        seen.add(key)
        out[say] = text
    if len(out) > D.MAX_SNIPPETS:
        raise ValueError(f"up to {D.MAX_SNIPPETS} quick inserts")
    return out


def check_tones(value) -> dict:
    if not isinstance(value, dict):
        raise ValueError("tones must be an object")
    out = {}
    for g in D.APP_GROUPS:
        t = str(value.get(g, "formal"))
        if t not in D.TONES:
            raise ValueError(f"tone must be one of {', '.join(D.TONES)}")
        out[g] = t
    return out


def _binding_list(cfg: dict, key: str) -> list[str]:
    return D.hold_bindings(cfg) if key == "hold_keys" else [str(x).upper() for x in cfg.get(key) or []]


def settings_data(app) -> dict:
    cfg = app.cfg
    return {"values": {k: cfg.get(k, D.DEFAULTS.get(k)) for k in SETTINGS},
            "start_at_login": login_enabled(), "mics": mic_options(),
            "shortcuts": {k: [{"name": n, "label": D.key_label(n)} for n in names] for k, names in
                          (("hold_keys", D.hold_bindings(cfg)),
                           ("handsfree_toggle", _binding_list(cfg, "handsfree_toggle")),
                           ("note_keys", _binding_list(cfg, "note_keys")))},
            "handsfree": " ".join(cfg.get("handsfree_start", [])), "handsfree_stop": " ".join(cfg.get("handsfree_stop", [])),
            "data_dir": D.APP_DIR, "bar_dock": cfg.get("bar_dock") or "bottom", "version": D.VERSION,
            "altgr_conflict": D.altgr_conflict(cfg),
            "learned": [{"word": x["word"], "said": list(x.get("said") or [])} for x in cfg.get("learned") or []
                        if isinstance(x, dict) and x.get("word")
                        and any(str(v).casefold() == x["word"].casefold() for v in cfg.get("vocabulary") or [])]}


def apply_setting(app, key: str, value):
    if key == "start_at_login":
        set_login(bool(value))
        return login_enabled()
    if key not in SETTINGS:
        raise ValueError(f"unknown setting {key}")
    typ, allowed = SETTINGS[key]
    if typ is bool:
        value = bool(value)
    elif typ is int:
        value = int(value)
    elif typ is str:
        value = str(value)
        if key == "meeting_custom_instructions":
            value = value.strip()[:1500]
    elif typ is list:
        value = check_vocabulary(value) if key == "vocabulary" else check_bindings(app, key, value)
    elif key == "snippets":
        value = check_snippets(value, app.cfg)
    elif key == "tones":
        value = check_tones(value)
    elif typ is dict:
        if not isinstance(value, dict):
            raise ValueError("dictionary must be an object")
        value = {str(k).strip(): str(v).strip() for k, v in value.items() if str(k).strip()}
        clash = {D.snippet_key(k) for k in value} & {D.snippet_key(k) for k in (app.cfg.get("snippets") or {})}
        if clash:
            raise ValueError(f'"{sorted(clash)[0]}" is already a quick insert')
    if allowed is not None and value not in allowed:
        raise ValueError(f"{key} must be one of {allowed}")
    cfg = app.cfg
    if key in BINDING_KEYS:
        cfg[key] = value
        app.apply_bindings()
        if key == "hold_keys":
            cfg.pop("hold_key", None)
            D.save_config_key("hold_key", None)
    elif key == "mic_device":
        app.rec.device = value or None
    elif key == "mic_warm_seconds" and getattr(app, "rec", None) is not None:
        app.rec.warm_s = float(value)
        if not value:
            app.rec.warm_until = 0.0  # a warm mic closes on the next idle tick
    elif key == "engine" and value != cfg.get("engine"):
        if app.state != D.IDLE or app.pending:
            raise ValueError("finish the dictation first")
        import setup_tools as S
        if value == "groq" and not S.groq_key_saved():
            raise ValueError("no Groq key saved yet: set it up with Open setup")
        if value == "cloud" and not S.cloud_saved():
            raise ValueError("no Cloudflare server on this PC yet: set it up with Open setup")
        if value not in ("groq", "cloud", "parakeet", "whisper"):
            raise ValueError("pick an engine")
        # build the new engine first: if that fails, nothing has changed
        new = D.make_engine(cfg, value)  # cfg["engine"] still holds the old value here
        with app.slock:
            if app.state != D.IDLE or app.pending:
                raise ValueError("finish the dictation first")
            app.engine = new
            cfg["engine"] = value
        threading.Thread(target=app._warm, daemon=True).start()  # load the model off the request thread
    cfg[key] = value
    D.save_config_key(key, value)
    D.log(f"setting {key} changed from the main window")
    return value


def check_bindings(app, key: str, value) -> list[str]:
    """A shortcut list: 0 to 3 known keys or mouse buttons 3/4/5, none that would break typing, no duplicates
    across the three lists (hold, hands-free toggle, note). Hold needs at least one."""
    if not isinstance(value, list):
        raise ValueError("shortcuts must be a list")
    out = []
    for n in value:
        n = str(n).upper().strip()
        if n not in D.MOUSE_NAMES:
            if n in D.UNBINDABLE:
                raise ValueError(f"{D.key_label(n)} is needed for typing; pick another key")
            D.vk(n)  # raises on an unknown name
        if n not in out:
            out.append(n)
    if len(out) > MAX_BINDINGS:
        raise ValueError(f"up to {MAX_BINDINGS} shortcuts")
    if key == "hold_keys" and not out:
        raise ValueError("keep at least one key to hold")
    taken: dict[str, str] = {}
    for other in BINDING_KEYS:
        if other != key:
            for n in _binding_list(app.cfg, other):
                taken.setdefault(n, other)
    clash = [n for n in out if n in taken]
    if clash:
        what = {"hold_keys": "dictating", "handsfree_toggle": "hands-free", "note_keys": "notes"}[taken[clash[0]]]
        raise ValueError(f"{D.key_label(clash[0])} is already used for {what}")
    return out


def check_vocabulary(value) -> list[str]:
    """Words to spell right: up to 40 words or phrases of at most 40 characters, trimmed, no case-insensitive duplicates."""
    if not isinstance(value, list):
        raise ValueError("vocabulary must be a list")
    out: list[str] = []
    seen: set[str] = set()
    for w in value:
        if not isinstance(w, str):
            raise ValueError("each word must be text")
        w = re.sub(r"\s+", " ", w).strip()
        if not w:
            continue
        if len(w) > MAX_VOCAB_LEN:
            raise ValueError(f"keep each word or phrase to {MAX_VOCAB_LEN} characters")
        if w.casefold() not in seen:
            seen.add(w.casefold())
            out.append(w)
    if len(out) > MAX_VOCAB:
        raise ValueError(f"up to {MAX_VOCAB} words: a short list works best")
    return out


def capture_into(app, key: str) -> dict:
    """Settings "Add": the next key or mouse button pressed anywhere is added to the list."""
    if key not in BINDING_KEYS:
        raise ValueError("unknown shortcut list")
    if app.state != D.IDLE:
        raise ValueError("finish the dictation first")
    name = app.capture_binding(10.0)
    if not name:
        return {"ok": False, "cancelled": True}
    cur = _binding_list(app.cfg, key)
    if name in cur:
        return {"ok": True, "name": name, "label": D.key_label(name), "list": cur}
    new = apply_setting(app, key, cur + [name])
    return {"ok": True, "name": name, "label": D.key_label(name), "list": new}


_retry_lock = threading.Lock()


def retry_entry(app, row_id: int) -> str:
    if not _retry_lock.acquire(blocking=False):
        raise ValueError("already retrying")
    try:
        if app.pending:
            raise ValueError("a dictation is still being transcribed: try again in a moment")
        hist = D.history_read()
        e = hist[row_id] if isinstance(row_id, int) and 0 <= row_id < len(hist) else None
        if not e or e.get("status") != "failed" or not os.path.exists(e.get("audio", "") or ""):
            raise ValueError("that recording is no longer kept")
        audio = D._read_wav_16k(e["audio"])
        note = is_note(e)
        group = "other" if note else e.get("group") or D.app_group(e.get("app", ""))
        tone = "formal" if note else D.tone_for(app.cfg, group)
        if isinstance(app.engine, D.CloudEngine):
            raw, clean, _ = app.engine.dictate(audio, "" if note else e.get("app", ""),
                                               "" if note else D.style_line(group, tone))
            text = clean or raw
        else:
            segs, _ = app.engine.transcribe(audio)
            text = " ".join(s.text.strip() for s in segs)
        text, _n = D.finish_text(text, app.cfg, tone)
        if not text:
            raise ValueError("nothing heard in that recording")
        entry = {k: v for k, v in e.items() if k != "error"}  # the new entry succeeded: drop the old failure reason
        D.history_append({**entry, "status": "ok", "text": text, "words": len(text.split()), "retry_of": e["ts"],
                          "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "insert": "clipboard"})
        D.clipboard_set_text(text)
        return text
    finally:
        _retry_lock.release()


# ---------------------------------------------------------------- file transcription jobs (one at a time: CPU)

class Jobs:
    def __init__(self):
        self.jobs: dict[str, dict] = {}
        self.order: list[str] = []
        self.lock = threading.Lock()
        self.cv = threading.Condition(self.lock)
        self.proc: subprocess.Popen | None = None
        self.stopping = False
        self.sweep()
        threading.Thread(target=self._loop, daemon=True, name="transcribe-jobs").start()

    @staticmethod
    def sweep() -> None:
        """Uploads are deleted when their job ends; whatever is left in the folder is from a run that was killed."""
        try:
            for n in os.listdir(TRANS_DIR):
                try:
                    os.remove(os.path.join(TRANS_DIR, n))
                except OSError:
                    pass
        except OSError:
            pass

    def add(self, name: str, path: str) -> str:
        jid = secrets.token_hex(4)
        with self.cv:
            self.jobs[jid] = {"id": jid, "name": name, "path": path, "status": "queued", "added": time.time(),
                              "size": os.path.getsize(path)}
            self.order.append(jid)
            self.cv.notify()
        return jid

    def list(self) -> list[dict]:
        with self.lock:
            return [{k: v for k, v in self.jobs[j].items() if k not in ("result", "path")} |
                    {"elapsed": round((self.jobs[j].get("ended") or time.time()) - self.jobs[j].get("started", time.time()), 1)}
                    for j in reversed(self.order)]

    def result(self, jid: str) -> dict | None:
        with self.lock:
            j = self.jobs.get(jid)
            return j.get("result") if j else None

    def stop(self) -> None:
        """Server.stop(): end a running transcription child so it does not outlive the app."""
        self.stopping = True
        p = self.proc
        if p and p.poll() is None:
            try:
                p.kill()
            except OSError:
                pass

    def _loop(self):
        while True:
            with self.cv:
                while not any(self.jobs[j]["status"] == "queued" for j in self.order):
                    self.cv.wait()
                jid = next(j for j in self.order if self.jobs[j]["status"] == "queued")
                job = self.jobs[jid]
                job["status"], job["started"] = "running", time.time()
            if self.stopping:
                return
            py = os.path.join(os.path.dirname(sys.executable), "python.exe")
            py = py if os.path.exists(py) else sys.executable
            try:
                self.proc = subprocess.Popen([py, os.path.join(HERE, "dictator.py"), "transcribe", job["path"], "--json"],
                                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                             encoding="utf-8", errors="replace", creationflags=0x08000000)
                try:
                    out, err = self.proc.communicate(timeout=3 * 3600)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.communicate()
                    raise RuntimeError("took longer than 3 hours")
                if self.proc.returncode != 0:
                    raise RuntimeError((err.strip().splitlines() or ["failed"])[-1])
                res = json.loads(out)
                with self.lock:
                    job.update(status="done", result=res, duration=res.get("duration"),
                               words=len(res.get("text", "").split()))
            except Exception as e:
                D.log(f"window: transcribe {job['name']} failed: {e}")
                with self.lock:
                    job.update(status="failed", error=str(e)[:300])
            finally:
                job["ended"] = time.time()
                self.proc = None
                try:  # the upload is only needed while it runs
                    os.remove(job["path"])
                except OSError:
                    pass


# ---------------------------------------------------------------- the server

class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "Dictator"
    protocol_version = "HTTP/1.1"

    CSP = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src blob:; base-uri 'none'; "
           "form-action 'none'; frame-ancestors 'none'")

    def log_message(self, *a):  # quiet
        pass

    @property
    def S(self) -> "Server":
        return self.server.owner  # type: ignore[attr-defined]

    def _send(self, code: int, body: bytes, ctype: str, cache: bool = False) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", self.CSP)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _reject(self, code: int, body: bytes = b"forbidden", ctype: str = "text/plain") -> None:
        """An answer sent without reading the request body: drop the connection so the unread body is not parsed as
        the next request."""
        self.close_connection = True
        self._send(code, body, ctype)

    def _ok_host(self) -> bool:
        return self.headers.get("Host", "") in (f"127.0.0.1:{self.S.port}", f"localhost:{self.S.port}")

    def _ok_token(self, qs: dict) -> bool:
        """The token travels in a header only. (The page at "/" is served without it; app.js reads the ?t= the window is
        launched with once and moves it to sessionStorage.)"""
        t = self.headers.get("X-Dictator-Token") or ""
        try:
            return secrets.compare_digest(t.encode("utf-8"), self.S.token.encode("utf-8"))
        except Exception:
            return False

    def _length(self) -> int:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0:
            self.close_connection = True
            raise ValueError("bad Content-Length")
        return n

    def _body(self, limit: int = 1 << 20) -> bytes:
        n = self._length()
        if n > limit:
            self.close_connection = True
            raise ValueError("too large")
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(u.query)
        if not self._ok_host():
            return self._send(403, b"forbidden", "text/plain")
        p = u.path
        if p in ("/", "/index.html"):
            return self._index()  # the page holds no data; every /api call still needs the token header
        statics = {"/favicon.ico": (os.path.join(HERE, "design", "dictator.ico"), "image/x-icon"),
                   "/icon-32.png": (os.path.join(HERE, "design", "icon", "dictator-32.png"), "image/png"),
                   "/icon-64.png": (os.path.join(HERE, "design", "icon", "dictator-64.png"), "image/png"),
                   "/icon-256.png": (os.path.join(HERE, "design", "icon", "dictator-256.png"), "image/png"),
                   "/app.css": (os.path.join(UI, "app.css"), "text/css; charset=utf-8"),
                   "/app.js": (os.path.join(UI, "app.js"), "text/javascript; charset=utf-8"),
                   "/fonts/LeagueGothic.ttf": (os.path.join(HERE, "design", "fonts", "LeagueGothic-Regular.ttf"),
                                               "font/ttf")}
        if p in statics:
            return self._file(*statics[p], cache=p.startswith("/icon") or p.startswith("/fonts"))
        if not p.startswith("/api/"):
            return self._send(404, b"not found", "text/plain")
        if not self._ok_token(qs):
            return self._json({"error": "bad token"}, 403)
        app = self.S.app
        try:
            if p == "/api/home":
                r = (qs.get("range") or ["7"])[0]
                return self._json(home_data(app, None if r == "all" else int(r)))
            if p == "/api/notes":
                return self._json(notes_data((qs.get("q") or [""])[0], kind=(qs.get("kind") or ["all"])[0], app=app))
            if p == "/api/meeting":
                mid = (qs.get("id") or [""])[0]
                return self._json({**meeting_data(app, mid), "working": mid in getattr(app, "meeting_jobs", set())})
            if p == "/api/settings":
                return self._json(settings_data(app))
            if p == "/api/audio":
                try:
                    rid = int((qs.get("id") or ["-1"])[0])
                except ValueError:
                    rid = -1
                hist = D.history_read()
                e = hist[rid] if 0 <= rid < len(hist) and isinstance(hist[rid], dict) else {}
                pth = audio_path(e) if e.get("status") == "ok" else None
                if not pth:
                    return self._json({"error": "that recording is no longer kept"}, 404)
                with open(pth, "rb") as f:
                    return self._send(200, f.read(), "audio/wav")
            if p == "/api/setup":
                return self._json(self.S.setup.status())
            if p == "/api/jobs":
                return self._json({"jobs": self.S.jobs.list()})
            if p == "/api/job":
                res = self.S.jobs.result((qs.get("id") or [""])[0])
                return self._json(res if res else {"error": "not ready"}, 200 if res else 404)
            if p == "/api/poll":
                self.S.last_poll = time.time()
                nav, self.S.nav = self.S.nav, None
                try:
                    st = os.stat(D.HISTORY_PATH)
                    stamp = f"{st.st_mtime_ns}:{st.st_size}"
                except OSError:
                    stamp = "0"
                return self._json({"nav": nav, "stamp": stamp, "theme": "dictator" if D.themed(app.cfg) else "plain",
                                   "paused": bool(getattr(app, "paused", False)), "meeting": meeting_live(app)})
        except ValueError as e:  # a bad id or a meeting that is gone: the page shows the plain message
            return self._json({"error": str(e)}, 400)
        except Exception as e:
            D.log(f"window: GET {p} failed: {e}")
            return self._json({"error": str(e)}, 500)
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(u.query)
        if not self._ok_host():
            return self._reject(403)
        if not self._ok_token(qs):
            return self._reject(403, b'{"error": "bad token"}', "application/json; charset=utf-8")
        app, p = self.S.app, u.path
        try:
            if p == "/api/transcribe":
                return self._upload(qs)
            body = json.loads(self._body() or b"{}")
            if p == "/api/settings":
                return self._json({"ok": True, "value": apply_setting(app, body["key"], body.get("value"))})
            if p == "/api/capture":
                return self._json(capture_into(app, str(body.get("key", ""))))
            if p == "/api/reset_bar":
                app.reset_bar()
                return self._json({"ok": True})
            if p == "/api/copy":
                D.clipboard_set_text(str(body.get("text", "")))
                return self._json({"ok": True})
            if p == "/api/retry":
                rid = body.get("id")
                return self._json({"ok": True, "text": retry_entry(app, rid if isinstance(rid, int) else -1)})
            if p == "/api/unlearn":
                changes = D.unlearn_word(app.cfg, str(body.get("word", "")))
                D.apply_learned(app.cfg, changes)
                D.log("a learned word was undone from the main window")
                return self._json({"ok": True})
            if p == "/api/delete":
                rid = body.get("id")
                n = delete_entries(rid if isinstance(rid, int) else None, everything=body.get("all") is True)
                return self._json({"ok": True, "deleted": n})
            if p == "/api/flag":
                rid = body.get("id")
                return self._json(flag_entry(rid if isinstance(rid, int) else -1, bool(body.get("on", True))))
            if p == "/api/meeting/start":
                err = app.meeting_start()
                if err:
                    raise ValueError(err)
                return self._json({"ok": True, "id": app.meeting.id})
            if p == "/api/meeting/stop":
                if not app.meeting_on():
                    raise ValueError("no meeting notes are being taken")
                mid = app.meeting.id
                threading.Thread(target=app.meeting_stop, daemon=True).start()
                return self._json({"ok": True, "id": mid})
            if p == "/api/meeting/edit":
                import meeting as M
                M.edit(str(body.get("id", "")), body.get("title"), body.get("them"))
                return self._json({"ok": True})
            if p == "/api/meeting/note":  # the person's own notes, typed during or after the call (autosaved)
                import meeting as M
                mid, text = str(body.get("id", "")), str(body.get("text", ""))
                m = getattr(app, "meeting", None)
                if m is not None and m.id == mid and m.state in ("on", "finishing"):
                    m.set_notes(text)
                else:
                    M.edit(mid, my_notes=text)
                return self._json({"ok": True})
            if p == "/api/meeting/action":
                import meeting as M
                i = body.get("i")
                M.edit(str(body.get("id", "")), action=i if isinstance(i, int) else -1, done=bool(body.get("done")))
                return self._json({"ok": True})
            if p == "/api/meeting/line":
                import meeting as M
                M.edit_line(str(body.get("id", "")), float(body.get("t", -1)), str(body.get("who", "")),
                            body.get("text"), delete=body.get("delete") is True)
                return self._json({"ok": True})
            if p == "/api/meeting/delete":
                import meeting as M
                mid = str(body.get("id", ""))
                m = getattr(app, "meeting", None)
                if m is not None and m.id == mid and m.state in ("on", "finishing") or \
                        mid in getattr(app, "meeting_jobs", set()):
                    raise ValueError("stop the notes first")
                M.delete(mid)
                return self._json({"ok": True})
            if p == "/api/meeting/resume":
                err = app.meeting_start(resume_id=str(body.get("id", "")))
                if err:
                    raise ValueError(err)
                return self._json({"ok": True, "id": app.meeting.id})
            if p == "/api/meeting/keep":
                if not app.meeting_keep_going():
                    raise ValueError("the notes are not stopping")
                return self._json({"ok": True})
            if p in ("/api/meeting/retry", "/api/meeting/summarise"):
                import meeting as M
                mid = str(body.get("id", ""))
                rec = M.load(mid)
                if not rec or rec.get("status") != "done":
                    raise ValueError("that meeting is not saved yet")
                if p.endswith("retry"):  # the notes are written again only on an online engine
                    _meeting_job(app, M.redo, mid, app.cfg, app.engine, True,
                                 M.engine_kind(app.engine) in ("groq", "cloud"))
                else:  # Summarise online: a meeting heard on this PC sends its transcript TEXT, after this click only
                    eng = app.engine if rec.get("kind") in ("groq", "cloud") else M.online_engine(app.cfg)
                    if eng is None or M.engine_kind(eng) not in ("groq", "cloud"):
                        raise ValueError("no online engine is set up (Setup: Groq or your own Cloudflare)")
                    tpl = body.get("template")
                    _meeting_job(app, M.redo, mid, app.cfg, eng, False, True, tpl if tpl in M.TEMPLATES else None)
                return self._json({"ok": True})
            if p == "/api/feedback":
                D.open_feedback()
                return self._json({"ok": True})
            if p == "/api/open_data":
                os.startfile(D.APP_DIR)
                return self._json({"ok": True})
            if p.startswith("/api/setup/"):
                st, step = self.S.setup, p.rsplit("/", 1)[1]
                if step == "check":
                    return self._json(st.check(str(body.get("lang", "en"))))
                if step == "groq_key":
                    return self._json(st.save_groq_key(body.get("key", "")))
                if step == "node":
                    return self._json(st.install_node())
                if step == "cloudflare":
                    acct = str(body.get("account", "")).strip()
                    if acct and not re.fullmatch(r"[0-9a-f]{32}", acct):
                        raise ValueError("an account ID is 32 letters and digits")
                    return self._json(st.cloudflare(acct, bool(body.get("replace"))))
                if step == "gpu":
                    return self._json(st.gpu_libs())
                if step == "use":
                    return self._json(st.use(str(body.get("name", "")), str(body.get("lang", ""))))
                if step == "finish":
                    return self._json(st.finish())
                if step == "open_url":
                    url = str(body.get("url", ""))
                    if not url.startswith(OPEN_OK):
                        raise ValueError("not an allowed address")
                    os.startfile(url)
                    return self._json({"ok": True})
            if p == "/api/quit":  # `dictator.cmd stop` / `update`: quit the way the tray does (meeting notes saved)
                self.S.app.quit_requested = True
                return self._json({"ok": True})
            if p == "/api/open":
                page = body.get("page")
                threading.Thread(target=self.S.open, args=(page if isinstance(page, str) else None,),
                                 daemon=True).start()
                return self._json({"ok": True})
        except (ValueError, KeyError) as e:
            return self._json({"error": str(e)}, 400)
        except Exception as e:
            D.log(f"window: POST {p} failed: {e}")
            return self._json({"error": str(e)}, 500)
        return self._json({"error": "not found"}, 404)

    def _upload(self, qs):
        name = os.path.basename((qs.get("name") or ["audio"])[0])[:120]
        safe = re.sub(r"[^\w.\- ]", "_", name) or "audio"
        n = self._length()
        if n <= 0 or n > 4 << 30:
            self.close_connection = True  # the body is not read
            return self._json({"error": "empty or larger than 4 GB"}, 400)
        os.makedirs(TRANS_DIR, exist_ok=True)
        path = os.path.join(TRANS_DIR, f"{D.local():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}-{safe}")
        left = n
        try:
            with open(path, "wb") as f:
                while left > 0:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            if left:
                raise ValueError("upload cut short")
            return self._json({"ok": True, "id": self.S.jobs.add(name, path)})
        except BaseException:
            try:  # a partial or rejected upload must not stay on disk
                os.remove(path)
            except OSError:
                pass
            self.close_connection = True
            raise

    def _file(self, path: str, ctype: str, cache: bool = False):
        if not os.path.exists(path):
            return self._send(404, b"not found", "text/plain")
        with open(path, "rb") as f:
            self._send(200, f.read(), ctype, cache)

    def _index(self):
        """index.html with the current theme already on <body>, so the page does not flash the wrong look."""
        path = os.path.join(UI, "index.html")
        try:
            with open(path, encoding="utf-8") as f:
                html = f.read()
        except OSError:
            return self._send(404, b"not found", "text/plain")
        theme = "dictator" if D.themed(self.S.app.cfg) else "plain"
        html = html.replace('<body data-theme="dictator">', f'<body data-theme="{theme}">', 1)
        if not os.path.exists(os.path.join(HERE, "design", "fonts", "LeagueGothic-Regular.ttf")):
            # the font file is not shipped in this copy: no preload (it would 404); the rank falls back to Bahnschrift
            html = re.sub(r'<link rel="preload"[^>]*LeagueGothic[^>]*>\n?', "", html)
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")



# ---------------------------------------------------------------- setup page (engine choice; the owner decides)

OPEN_OK = ("https://console.groq.com/", "https://dash.cloudflare.com/", "https://nodejs.org/")


def _dir_mb(path: str) -> float:
    total = 0
    for d, _s, fs in os.walk(path):
        for f in fs:
            try:
                total += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
    return total / 2 ** 20


def _hf_cache() -> str:
    try:
        from huggingface_hub import constants
        return constants.HF_HUB_CACHE
    except Exception:
        return os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")


class Setup:
    """One setup job at a time (PC check, Node.js install, Cloudflare deploy, GPU libraries, engine test), run in a
    thread; the page polls /api/setup for its lines and result. Nothing here ever picks an engine on its own: the
    page calls `use` only after the owner clicks an option. Keys never go into a line, a log or a result."""

    def __init__(self, app):
        self.app = app
        self.lock = threading.Lock()
        self.job: dict | None = None
        self.hw: dict | None = None

    def busy(self) -> bool:
        return bool(self.job and self.job["status"] == "running")

    def _start(self, kind: str, fn) -> dict:
        with self.lock:
            if self.busy():
                raise ValueError("another setup step is still running")
            job = {"kind": kind, "status": "running", "lines": [], "result": None, "started": time.time(),
                   "progress": ""}
            self.job = job

        def say(*a, **_k):
            job["lines"] = (job["lines"] + [" ".join(str(x) for x in a)])[-60:]
        say.progress = lambda text: job.__setitem__("progress", text)  # one live line (e.g. download size)

        def run():
            try:
                job["result"] = fn(say)
                job["status"] = "done" if (job["result"] or {}).get("ok", True) else "failed"
            except Exception as e:
                job["result"] = {"ok": False, "error": str(e)}
                job["status"] = "failed"
                D.log(f"setup {kind} failed: {e}")
        threading.Thread(target=run, daemon=True, name=f"setup-{kind}").start()
        return self.status()

    def status(self) -> dict:
        import setup_tools as S
        j = self.job
        cfg = self.app.cfg
        return {"engine": cfg.get("engine"), "whisper_device": cfg.get("whisper_device", "cpu"),
                "language": cfg.get("language", "en"), "setup_done": bool(cfg.get("setup_done")),
                "groq_key": S.groq_key_saved(), "cloud_saved": S.cloud_saved(),
                "cloud_ours": S.cloud_env_ours(D.read_env_file(os.path.join(D.APP_DIR, "cloud.env"))),
                "node": bool(S.find_npx()), "gpu_libs": S.gpu_libs_ready(), "hw": self.hw,
                "job": None if not j else {k: j[k] for k in ("kind", "status", "lines", "result", "progress")}
                | {"secs": round(time.time() - j["started"])}}

    def check(self, lang: str) -> dict:
        import setup_tools as S
        lang = "hi" if lang == "hi" else "en"

        def fn(say):
            say("Checking this PC...")
            hw = S.hardware()
            opts = S.assess(hw)
            rec = S.recommend(hw, lang)
            for o in opts:
                if o["id"] == rec["id"]:
                    o["fit"] = "recommended"
                elif o["fit"] == "recommended":
                    o["fit"] = "ok"
            self.hw = {"hardware": hw, "suggested": rec, "options": opts, "lang": lang,
                       "at": D.local().strftime("%d %b %H:%M")}
            return {"ok": True}
        return self._start("check", fn)

    def save_groq_key(self, key: str) -> dict:
        import setup_tools as S
        ok, msg = S.save_groq_key(str(key or ""))
        if not ok:
            raise ValueError(msg)
        return {"ok": True, "message": msg}

    def install_node(self) -> dict:
        def fn(say):
            import setup_tools as S
            winget = shutil.which("winget")
            if not winget:
                return {"ok": False, "error": "This PC has no winget (the Windows app installer). Install Node.js "
                                              "(LTS) from https://nodejs.org, then come back here."}
            say("Installing Node.js (LTS) with winget. Windows may ask you to allow it...")
            try:
                r = subprocess.run([winget, "install", "--id", "OpenJS.NodeJS.LTS", "-e", "--accept-package-agreements",
                                    "--accept-source-agreements"], capture_output=True, text=True, timeout=900,
                                   creationflags=0x08000000)
            except subprocess.TimeoutExpired:
                return {"ok": False, "error": "The Node.js install took too long. Install it from https://nodejs.org "
                                              "(LTS), then come back here."}
            if not S.find_npx():
                for ln in (r.stdout + r.stderr).splitlines()[-6:]:
                    say(ln)
                return {"ok": False, "error": "Node.js did not install. Install it from https://nodejs.org (LTS), then try again."}
            say("Node.js is installed.")
            return {"ok": True}
        return self._start("node", fn)

    def cloudflare(self, account: str = "", replace: bool = False) -> dict:
        import setup_tools as S

        def fn(say):
            # --replace only when the owner confirmed it on the page, and setup_cloudflare itself never replaces a
            # server it did not make. The engine changes only when the owner then clicks "Use my Cloudflare".
            args = (["--replace"] if replace else []) + ([f"--account={account}"] if account else [])
            rc = S.setup_cloudflare(args, say, set_engine=False)
            return {"ok": rc == 0}
        return self._start("cloudflare", fn)

    def gpu_libs(self) -> dict:
        import setup_tools as S

        def fn(say):
            say("Installing the graphics-card libraries (about 1.5 GB). This takes a few minutes...")
            r = subprocess.run([S.console_python(), "-m", "pip", "install", *S.GPU_PIP], capture_output=True,
                               text=True, timeout=3600, creationflags=0x08000000)
            if r.returncode != 0:
                for ln in (r.stdout + r.stderr).splitlines()[-6:]:
                    say(ln)
                return {"ok": False, "error": "pip could not install the libraries"}
            import importlib
            importlib.invalidate_caches()
            say("Libraries installed.")
            return {"ok": True}
        return self._start("gpu", fn)

    def use(self, name: str, lang: str = "") -> dict:
        """The owner clicked an option: test it on the built-in clip first, and switch to it only if the test works
        (a failed test leaves the engine they had). lang "hi" = Hindi/Hinglish too (saved as auto-detect)."""
        import setup_tools as S
        if name not in S.ENGINES or name == "cloud":
            raise ValueError("unknown option")
        if name == "groq" and not S.groq_key_saved():
            raise ValueError("save your Groq key first")
        if name == "cloudflare" and not S.cloud_saved():
            raise ValueError("set up your Cloudflare first")
        if name == "whisper-gpu" and not S.gpu_libs_ready():
            raise ValueError("install the graphics-card libraries first")
        app = self.app
        if app.state != D.IDLE or app.pending:
            raise ValueError("finish the dictation first")
        vals = dict(S.ENGINES[name])
        if lang in ("en", "hi"):
            vals["language"] = S.LANGS[lang]

        def fn(say):
            local = name in ("parakeet", "whisper-gpu")
            say("Testing with a short built-in recording" + (" (the first time downloads the model; this can take a "
                                                             "few minutes)..." if local else "..."))
            # the test clip is English: test with English, keep the chosen language for real dictation
            eng = D.make_engine({**app.cfg, **vals, "language": "en"})
            stop = threading.Event()
            if local:
                cache, base = _hf_cache(), _dir_mb(_hf_cache())

                def watch():
                    while not stop.wait(2):
                        got = _dir_mb(cache) - base
                        if got > 5:
                            say.progress(f"Downloaded {got:,.0f} MB" + (" of about 650 MB" if name == "parakeet"
                                                                       else " of about 1,600 MB"))
                threading.Thread(target=watch, daemon=True).start()
            try:
                r = S.engine_test(eng)
            finally:
                stop.set()
                say.progress("")
            if not r.get("ok"):
                say("Nothing was changed: Dictator keeps the way it used before.")
                return r
            with app.slock:
                for k, v in vals.items():
                    app.cfg[k] = v
                    D.save_config_key(k, v)
                eng.cfg = app.cfg  # the tested engine (model already loaded) becomes the live one
                app.engine = eng
                app.cfg["setup_done"] = True
                D.save_config_key("setup_done", True)
            say(f"Heard: {r['text']}")
            return r
        return self._start("use", fn)

    def finish(self) -> dict:
        self.app.cfg["setup_done"] = True
        D.save_config_key("setup_done", True)
        return {"ok": True}


def needs_setup(cfg: dict) -> bool:
    """First run: the owner has not picked an engine yet (a new install starts with none)."""
    return not cfg.get("setup_done") and not cfg.get("engine")


class _TCP(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = False


class Server:
    def __init__(self, app):
        self.app = app
        self.token = secrets.token_urlsafe(24)
        self.httpd = _TCP(("127.0.0.1", 0), Handler)
        self.httpd.owner = self  # type: ignore[attr-defined]
        self.port = self.httpd.server_address[1]
        self.nav: str | None = None
        self.last_poll = 0.0  # when the open window last asked /api/poll (proof it points at this run)
        self.jobs = Jobs()
        self.setup = Setup(app)
        self._open_lock = threading.Lock()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/?t={self.token}"

    def start(self) -> None:
        close_window()  # a window left over from an earlier run points at a dead port and token
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="window-http").start()
        with open(STATE_PATH, "w", encoding="utf-8") as f:
            json.dump({"port": self.port, "token": self.token, "pid": os.getpid()}, f)
        D.log(f"main window served on 127.0.0.1:{self.port}")

    def stop(self) -> None:
        close_window()
        self.jobs.stop()
        try:
            self.httpd.shutdown()
        except Exception:
            pass
        try:
            if json.load(open(STATE_PATH, encoding="utf-8")).get("pid") == os.getpid():
                os.remove(STATE_PATH)
        except Exception:
            pass

    def _answers(self) -> bool:
        """Is the open window talking to this run? Yes if it polled in the last 5 s; a hidden or minimised window
        polls rarely, so after a focus give it 2.5 s (it polls at once when it becomes visible)."""
        t0 = time.time()
        if self.last_poll > t0 - 5:
            return True
        for _ in range(17):
            time.sleep(0.15)
            if self.last_poll >= t0:
                return True
        return False

    def open(self, page: str | None = None) -> None:
        """page None: just focus the window (it opens at Home if there is none). A page name switches the window to it."""
        page = valid_page(page)
        with self._open_lock:
            try:
                h = find_window()
                if h:
                    if page:
                        self.nav = page
                    focus(h)
                    if self._answers():
                        return
                    D.log("window: the open window does not answer (an older run?); replacing it")
                    self.nav = None
                    close_window(h)
                    for _ in range(20):  # let it go before the new one takes its title
                        time.sleep(0.1)
                        if not find_window():
                            break
                if not launch_edge(f"{self.url}#{page or 'home'}"):
                    return
                if not edge_path():
                    return  # the default browser has no window we can find
                for _ in range(100):  # bring it to the front once it exists (Edge can open behind the active app), ~15 s
                    time.sleep(0.15)
                    h = find_window()
                    if h:
                        focus(h)
                        break
            except Exception as e:
                D.log(f"window: open failed: {e}")
