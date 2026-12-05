"""Times follow the PC's own time zone (Windows setting), not a fixed one: clock times, day grouping, streaks, the
Cloudflare free-limit message, the MCP text and the window's number and date formats. No network, temporary APPDATA.

    python tests\\check_timezone.py
"""
import datetime as dt
import json
import os
import sys
import tempfile
import types

TMP = tempfile.mkdtemp(prefix="dictator-tz-")
os.environ["APPDATA"] = TMP  # BEFORE importing dictator: it reads APPDATA at import
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import dictator as D  # noqa: E402
import window as W  # noqa: E402

fails = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + extra) if extra else ''}")


assert D.APP_DIR.startswith(TMP), D.APP_DIR
UTC = dt.timezone.utc

# 1. by default: the Windows zone, exactly what Python's own local conversion gives
D.set_time_zone("")
t = dt.datetime(2026, 7, 1, 3, 0, tzinfo=UTC)
check("default = the PC's own zone", D.local(t).utcoffset() == t.astimezone().utcoffset(), str(D.local(t)))
check("'auto' = the PC's own zone too", (D.set_time_zone("auto"), D.TZ_OVERRIDE)[1] is None)
check("now() is aware and in the PC's zone", D.local().tzinfo is not None
      and abs((D.local() - dt.datetime.now(UTC)).total_seconds()) < 5)
check("a naive time is read as UTC", D.local(dt.datetime(2026, 7, 1, 3, 0)) == D.local(t))

# 2. a fixed zone (config "time_zone"), e.g. New York in winter
D.set_time_zone("-05:00")
t = dt.datetime(2026, 12, 5, 3, 0, tzinfo=UTC)
check("-05:00: 03:00 UTC is 22:00 the day before", D.local(t).strftime("%Y-%m-%d %H:%M") == "2026-12-04 22:00", str(D.local(t)))
check("-05:00: Cloudflare limit comes back at 19:00", D.quota_reset_local() == "19:00", D.quota_reset_local())
msg = D.short_error(RuntimeError("Workers AI error 4006: daily free allocation used"))
check("the free-limit message names the local time, no IST", msg == "Cloudflare free limit reached: Try again after 19:00"
      and "IST" not in msg, msg)
D.set_time_zone("+05:30")
check("+05:30: limit comes back at 05:30", D.quota_reset_local() == "05:30")
D.set_time_zone("UTC+1")
check("'UTC+1' is read too", D.TZ_OVERRIDE == dt.timezone(dt.timedelta(hours=1)))
for bad in ("Asia/Kolkata", "+25:00", "soon", None):
    D.set_time_zone(bad)
    check(f"{bad!r} falls back to the PC's zone", D.TZ_OVERRIDE is None)

# 3. config.json "time_zone" is applied when the config is read
os.makedirs(D.APP_DIR, exist_ok=True)
with open(D.CONFIG_PATH, "w", encoding="utf-8") as f:
    json.dump({"time_zone": "-08:00"}, f)
D.load_config()
check("config time_zone applies", D.TZ_OVERRIDE == dt.timezone(dt.timedelta(hours=-8)))

# 4. log lines and notes carry the local offset, never a hard-coded IST
D.log("tz check line")
with open(D.LOG_PATH, encoding="utf-8") as f:
    last = f.read().strip().splitlines()[-1]
check("log line stamped with the local offset", " -0800  tz check line" in last and "IST" not in last, last)
check("notes CLI time is local", D.local_str("2026-12-05T03:00:00+00:00") == "2026-12-04 19:00")

# 5. the window: day grouping, today/yesterday and the streak use the same zone
D.set_time_zone("-05:00")
now = dt.datetime.now(UTC)
late = (now - dt.timedelta(days=1)).replace(hour=2, minute=0, second=0, microsecond=0)  # 02:00 UTC = 21:00 the day before
D.history_append({"ts": late.isoformat(timespec="seconds"), "secs": 2.0, "app": "notepad.exe", "status": "ok",
                  "raw": "late one", "text": "Late one.", "words": 2})
nd = W.notes_data()
row = nd["notes"][0]
check("Notes: the row's day and time are local", row["day"] == (late - dt.timedelta(hours=5)).strftime("%Y-%m-%d")
      and row["time"] == "21:00", f"{row['day']} {row['time']}")
check("Notes: today is the local today", nd["today"] == D.local().date().isoformat(), nd["today"])
hd = W.home_data(types.SimpleNamespace(cfg=D.load_config(), engine=None), None)
check("Home: recent times carry no IST label", all("IST" not in r.get("time", "") for r in hd.get("recent", [])),
      str(hd.get("recent", [])[:1]))

# 6. the window page and the MCP server name no fixed zone
js = open(os.path.join(ROOT, "ui", "app.js"), encoding="utf-8").read()
check("app.js: no fixed zone or locale", "Asia/Kolkata" not in js and "en-IN" not in js and "+05:30" not in js)
mcp = open(os.path.join(ROOT, "mcp_server.py"), encoding="utf-8").read()
check("MCP text: no IST", " IST" not in mcp and "(IST" not in mcp)

print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
