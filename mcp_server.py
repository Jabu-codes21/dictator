"""Dictator MCP server: lets any MCP client (Claude Code, Claude desktop, Cursor, other agents) use Dictator.

Transport: stdio, newline-delimited JSON-RPC 2.0 (MCP protocol 2025-06-18). Logs go to stderr only; stdout carries
nothing but protocol messages. No packages beyond Dictator's own (it imports dictator.py for the read helpers).

Run it by hand to see it start:   python mcp_server.py        (then paste JSON lines; Ctrl+Z Enter to quit)
Register it in a client:           see README.md "Agents (MCP)" and INSTALL-FOR-AGENTS.md.

What it touches: %APPDATA%\\dictator\\history.jsonl (reads; add_note appends one line) and config.json (add_word,
add_vocabulary write one key each through dictator.save_config_key). transcribe_file runs the local Parakeet model in a
subprocess: the audio never leaves the PC. The running Dictator app reads config.json only when it starts (or when the
Settings window changes it), so words added here apply after a restart of the app or a change in Settings.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PROTOCOL = "2025-06-18"
SUPPORTED = ("2025-06-18", "2025-03-26", "2024-11-05")
VERSION = "0.1.0"
TYPING_WPM = 40

_out = sys.stdout.buffer  # the real stdout, kept for protocol messages
sys.stdout = sys.stderr  # anything that prints by accident goes to stderr, never into the protocol stream

try:
    sys.stdin.reconfigure(encoding="utf-8")
except Exception:
    pass


def elog(msg: str) -> None:
    print(f"[dictator-mcp] {msg}", file=sys.stderr, flush=True)


try:
    import dictator as D  # read helpers only; importing never starts the app (no hooks, no mutex)
except Exception as e:  # pragma: no cover
    elog(f"cannot import dictator.py: {e}")
    raise SystemExit(1)

APPLY_NOTE = ("The running Dictator app reads its settings when it starts, so this applies after you restart "
              "the app (tray > Quit, then open it again) or change that setting in the Settings window.")


# ------------------------------------------------------------------ data helpers

def read_entries() -> list[tuple[int, dict]]:
    """[(line index in history.jsonl, entry)], keeping the real line numbers even when a line is unreadable."""
    out = []
    p = D.HISTORY_PATH
    if not os.path.exists(p):
        return out
    with open(p, encoding="utf-8") as f:
        for i, line in enumerate(f):
            line = line.strip()
            if not line:
                continue
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(e, dict):
                out.append((i, e))
    return out


def kind_of(e: dict) -> str:
    return e.get("kind") if e.get("kind") in ("note", "meeting") else "dictation"


def meeting_full(e: dict) -> str:
    """A meeting row's whole transcript (meetings\\<id>.json), for get_note."""
    try:
        import meeting as M
        rec = M.load(e.get("meeting_id", ""))
    except Exception:
        rec = None
    if not rec:
        return ""
    return "\n\ntranscript (local time):\n" + M.transcript_text(rec)


def when(e: dict) -> str:
    try:
        return D.local_str(e["ts"])
    except Exception:
        return "unknown time"


def body(e: dict) -> str:
    return (e.get("text") or e.get("raw") or "").strip()


def fmt(i: int, e: dict, full: bool = True) -> str:
    t = body(e)
    if not full and len(t) > 300:
        t = t[:300].rstrip() + "..."
    flag = "" if e.get("status", "ok") == "ok" else f" [{e.get('status')}]"
    return f"#{i} | {when(e)} | {kind_of(e)} | {e.get('app') or '-'} | {e.get('words', len(t.split()))} words{flag}\n{t}"


def num(args: dict, key: str, default: int, lo: int, hi: int) -> int:
    v = args.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float, str)):
        raise ValueError(f"'{key}' must be a number")
    try:
        v = int(v)
    except ValueError:
        raise ValueError(f"'{key}' must be a number")
    return max(lo, min(hi, v))


def text_arg(args: dict, key: str, maxlen: int = 20000) -> str:
    v = args.get(key)
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"'{key}' is required and must be a non-empty string")
    if len(v) > maxlen:
        raise ValueError(f"'{key}' is too long (max {maxlen} characters)")
    return v.strip()


# ------------------------------------------------------------------ tools

def t_search_notes(a: dict) -> str:
    q = text_arg(a, "query", 500).lower()
    limit = num(a, "limit", 20, 1, 100)
    words = q.split()
    hits = [(i, e) for i, e in read_entries()
            if e.get("status", "ok") == "ok" and all(w in (body(e) + " " + (e.get("raw") or "")).lower() for w in words)]
    hits.sort(key=lambda x: x[1].get("ts", ""), reverse=True)
    if not hits:
        return f"No notes or dictations match '{q}'."
    shown = hits[:limit]
    head = f"{len(hits)} match(es) for '{q}' (newest first, showing {len(shown)}). Times are this PC's local time.\n\n"
    return head + "\n\n".join(fmt(i, e, full=False) for i, e in shown)


def t_recent_notes(a: dict) -> str:
    limit = num(a, "limit", 20, 1, 100)
    kind = str(a.get("kind", "all")).lower()
    if kind not in ("all", "note", "dictation", "meeting"):
        raise ValueError("'kind' must be one of: all, note, dictation, meeting")
    rows = [(i, e) for i, e in read_entries() if e.get("status", "ok") == "ok" and body(e)
            and (kind == "all" or kind_of(e) == kind)]
    rows.sort(key=lambda x: x[1].get("ts", ""), reverse=True)
    if not rows:
        return "Nothing saved yet."
    return f"Latest {min(limit, len(rows))} (newest first, local time):\n\n" + "\n\n".join(fmt(i, e, full=False) for i, e in rows[:limit])


def t_get_note(a: dict) -> str:
    nid = a.get("id")
    if isinstance(nid, bool) or not isinstance(nid, (int, str)) or not str(nid).lstrip("-").isdigit():
        raise ValueError("'id' must be the number shown as #id in search_notes / recent_notes")
    nid = int(nid)
    for i, e in read_entries():
        if i == nid:
            extra = f"\nraw transcript: {e['raw']}" if e.get("raw") and e.get("raw") != body(e) else ""
            if e.get("kind") == "meeting":
                extra = meeting_full(e)
            return fmt(i, e) + extra
    raise ValueError(f"no entry with id {nid}")


def t_add_note(a: dict) -> str:
    text = text_arg(a, "text")
    entry = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "status": "ok", "kind": "note",
             "text": text, "words": len(text.split()), "app": "mcp"}
    D.history_append(entry)
    ents = read_entries()
    nid = ents[-1][0] if ents else 0
    return f"Saved note #{nid} ({entry['words']} words) at {when(entry)}. It shows in Dictator's Notes page."


def t_get_stats(a: dict) -> str:
    rng = str(a.get("range", "7")).lower()
    if rng not in ("7", "30", "90", "all"):
        raise ValueError("'range' must be one of: 7, 30, 90, all")
    ok = []
    for _, e in read_entries():
        if e.get("status", "ok") != "ok" or kind_of(e) != "dictation" or e.get("app") == "mcp":
            continue
        try:
            t = dt.datetime.fromisoformat(e["ts"])
        except Exception:
            continue
        ok.append((t, e))
    now = dt.datetime.now(dt.timezone.utc)
    sel = [e for t, e in ok if rng == "all" or now - t <= dt.timedelta(days=int(rng))]
    words = sum(int(e.get("words", 0)) for e in sel)
    secs = sum(float(e.get("secs", 0)) for e in sel)
    saved = max(words / TYPING_WPM - secs / 60, 0.0)
    wpm = words / (secs / 60) if secs > 1 else 0.0
    days = {D.local(t).date() for t, _ in ok}
    today = D.local().date()
    d0 = today if today in days else today - dt.timedelta(days=1)
    streak = 0
    while d0 in days:
        streak += 1
        d0 -= dt.timedelta(days=1)
    total = sum(int(e.get("words", 0)) for _, e in ok)
    rank, nxt, need = D.rank_for(total)
    label = "all time" if rng == "all" else f"last {rng} days"
    lines = [f"Dictator stats, {label} (local days):",
             f"- dictations: {len(sel)}", f"- words: {words}", f"- spoken pace: {wpm:.0f} words per minute",
             f"- time saved vs typing at {TYPING_WPM} wpm: {saved:.0f} minutes",
             f"- day streak: {streak}", f"- rank (all-time words {total:,}): {rank}"
             + (f", {need:,} words to {nxt}" if nxt else " (the top)"),
             "Notes added through MCP are not counted."]
    return "\n".join(lines)


def t_get_dictionary(_a: dict) -> str:
    cfg = D.load_config()
    d = cfg.get("dictionary") or {}
    v = cfg.get("vocabulary") or []
    lines = ["Dictionary (replace what is heard with what is written; case-insensitive, whole words):"]
    lines += [f'- "{k}" -> "{w}"' for k, w in d.items()] or ["- (none)"]
    lines += ["", "Vocabulary (spelling hints sent to the speech-to-text and the clean-up step):"]
    lines += [f"- {w}" for w in v] or ["- (none)"]
    return "\n".join(lines)


def t_add_word(a: dict) -> str:
    say, write = text_arg(a, "say", 200), text_arg(a, "write", 200)
    cfg = D.load_config()
    d = dict(cfg.get("dictionary") or {})
    old = d.get(say)
    d[say] = write
    D.save_config_key("dictionary", d)
    verb = "Updated" if old is not None else "Added"
    return f'{verb} dictionary entry: "{say}" -> "{write}". {APPLY_NOTE}'


def t_add_vocabulary(a: dict) -> str:
    word = text_arg(a, "word", 200)
    cfg = D.load_config()
    v = list(cfg.get("vocabulary") or [])
    if any(w.lower() == word.lower() for w in v):
        return f'"{word}" is already in the vocabulary. Nothing changed.'
    v.append(word)
    D.save_config_key("vocabulary", v)
    return f'Added "{word}" to the vocabulary ({len(v)} words). {APPLY_NOTE}'


def t_transcribe_file(a: dict) -> str:
    path = text_arg(a, "path", 1000)
    fmt_ = str(a.get("format", "txt")).lower()
    if fmt_ not in ("txt", "srt", "json"):
        raise ValueError("'format' must be one of: txt, srt, json")
    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        raise ValueError(f"no such file: {path}")
    cmd = [sys.executable, os.path.join(HERE, "dictator.py"), "transcribe", path]
    if fmt_ != "txt":
        cmd.append("--" + fmt_)
    elog(f"transcribing {path} ({fmt_})")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                           cwd=HERE)
    except subprocess.TimeoutExpired:
        raise RuntimeError("transcription took longer than 15 minutes and was stopped")
    if r.returncode != 0:
        tail = (r.stderr or "").strip().splitlines()[-3:]
        raise RuntimeError("transcription failed: " + " | ".join(tail))
    out = r.stdout.strip()
    if not out:
        return "No speech found in the file."
    return out


STR = {"type": "string"}
TOOLS = [
    {"name": "search_notes",
     "description": "Search the user's Dictator notes and dictations (everything they have said into Dictator) for words. "
                    "All words in the query must appear. Returns newest first, with an id usable in get_note. Times in the PC's local time.",
     "inputSchema": {"type": "object", "properties": {
         "query": {**STR, "description": "Words to look for, e.g. 'invoice friday'."},
         "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20}}, "required": ["query"]},
     "fn": t_search_notes, "ro": True},
    {"name": "recent_notes",
     "description": "List the latest things the user dictated or saved as notes, newest first (local time). Use kind='note' for "
                    "quick notes only, 'dictation' for pasted dictations only.",
     "inputSchema": {"type": "object", "properties": {
         "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
         "kind": {"type": "string", "enum": ["all", "note", "dictation", "meeting"], "default": "all"}}},
     "fn": t_recent_notes, "ro": True},
    {"name": "get_note",
     "description": "Get one note or dictation in full, including the raw transcript when it differs. The id is the number "
                    "after # in search_notes / recent_notes (the line index in history.jsonl).",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "integer", "minimum": 0}}, "required": ["id"]},
     "fn": t_get_note, "ro": True},
    {"name": "add_note",
     "description": "Save a text note into the user's Dictator history (it appears on the Notes page, marked as coming from MCP). "
                    "Appends only; it never changes or deletes existing entries.",
     "inputSchema": {"type": "object", "properties": {"text": {**STR, "description": "The note text."}}, "required": ["text"]},
     "fn": t_add_note, "ro": False},
    {"name": "get_stats",
     "description": "Dictation statistics: dictations, words, spoken pace, minutes saved versus typing at 40 words per minute, "
                    "day streak (local days) and rank. Notes added through MCP are not counted.",
     "inputSchema": {"type": "object", "properties": {
         "range": {"type": "string", "enum": ["7", "30", "90", "all"], "default": "7", "description": "Days back, or all."}}},
     "fn": t_get_stats, "ro": True},
    {"name": "get_dictionary",
     "description": "Show the user's dictionary (heard -> written replacements) and vocabulary (spelling hints for names and terms).",
     "inputSchema": {"type": "object", "properties": {}},
     "fn": t_get_dictionary, "ro": True},
    {"name": "add_word",
     "description": "Add or update a dictionary replacement: whenever the speech-to-text hears 'say' (whole word or phrase, any case), "
                    "Dictator writes 'write'. Use it for a word that keeps coming out wrong, e.g. say='fig ma', write='Figma'. "
                    "The running app picks it up after a restart or a change in its Settings.",
     "inputSchema": {"type": "object", "properties": {
         "say": {**STR, "description": "What the transcript wrongly contains."},
         "write": {**STR, "description": "What should be written instead."}}, "required": ["say", "write"]},
     "fn": t_add_word, "ro": False},
    {"name": "add_vocabulary",
     "description": "Add a name or term to the vocabulary: a spelling hint sent to the speech-to-text and clean-up step "
                    "(brand names, people, jargon: 'Supabase', 'Figma'). Keep the list short (under about 40 words). "
                    "The running app picks it up after a restart or a change in its Settings.",
     "inputSchema": {"type": "object", "properties": {"word": {**STR, "description": "The word or short phrase, spelled correctly."}},
                     "required": ["word"]},
     "fn": t_add_vocabulary, "ro": False},
    {"name": "transcribe_file",
     "description": "Transcribe an audio or video file with Dictator's local Parakeet model (offline: nothing is uploaded; the first run "
                    "may download a 650 MB model). Returns plain text, SRT subtitles or JSON with segments and word times. "
                    "Takes a few seconds per minute of audio.",
     "inputSchema": {"type": "object", "properties": {
         "path": {**STR, "description": "Absolute path to the audio or video file."},
         "format": {"type": "string", "enum": ["txt", "srt", "json"], "default": "txt"}}, "required": ["path"]},
     "fn": t_transcribe_file, "ro": True},
]
BY_NAME = {t["name"]: t for t in TOOLS}


def tool_list() -> list[dict]:
    out = []
    for t in TOOLS:
        out.append({"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"],
                    "annotations": {"readOnlyHint": t["ro"], "destructiveHint": False, "openWorldHint": False}})
    return out


# ------------------------------------------------------------------ JSON-RPC

class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def send(obj: dict) -> None:
    _out.write((json.dumps(obj, ensure_ascii=True) + "\n").encode("ascii"))
    _out.flush()


def handle(method: str, params: dict):
    if method == "initialize":
        want = params.get("protocolVersion")
        return {"protocolVersion": want if want in SUPPORTED else PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "dictator", "title": "Dictator", "version": VERSION},
                "instructions": "Dictator is the user's hold-to-talk dictation app. Use these tools to search or add their dictated "
                                "notes, read their stats, improve spelling (add_word, add_vocabulary) or transcribe a file locally. "
                                "All times are the PC's local time."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": tool_list()}
    if method == "tools/call":
        name = params.get("name")
        tool = BY_NAME.get(name)
        if tool is None:
            raise RpcError(-32602, f"Unknown tool: {name}")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            raise RpcError(-32602, "'arguments' must be an object")
        try:
            return {"content": [{"type": "text", "text": tool["fn"](args)}], "isError": False}
        except ValueError as e:  # bad arguments: tell the model so it can retry
            return {"content": [{"type": "text", "text": f"Invalid arguments: {e}"}], "isError": True}
        except Exception as e:
            elog(f"tool {name} failed: {e!r}")
            return {"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True}
    raise RpcError(-32601, f"Method not found: {method}")


def process(msg) -> None:
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method", ""), str):
        if isinstance(msg, dict) and "id" in msg and "method" not in msg:
            return  # a response to something we never asked: ignore
        send({"jsonrpc": "2.0", "id": msg.get("id") if isinstance(msg, dict) else None,
              "error": {"code": -32600, "message": "Invalid Request"}})
        return
    method, mid = msg.get("method"), msg.get("id")
    if method is None:
        return
    is_note = "id" not in msg
    params = msg.get("params") or {}
    if not isinstance(params, dict):
        if not is_note:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "'params' must be an object"}})
        return
    if is_note:  # notifications/initialized, notifications/cancelled ...: nothing to answer
        return
    try:
        send({"jsonrpc": "2.0", "id": mid, "result": handle(method, params)})
    except RpcError as e:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": e.code, "message": e.message}})
    except Exception as e:
        elog(f"internal error in {method}: {e!r}")
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"Internal error: {e}"}})


def main() -> int:
    elog(f"started (protocol {PROTOCOL}); data folder {D.APP_DIR}")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            continue
        for m in (msg if isinstance(msg, list) else [msg]):  # batches were dropped in 2025-06-18; tolerate them anyway
            process(m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
