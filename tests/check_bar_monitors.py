"""Several monitors: the bar follows the screen you work on and is never left off-screen when a monitor comes or goes.
Part 1 is pure logic (bar_monitor_choice). Part 2 opens the real bar (a few seconds, never takes focus) on this PC's
monitors and fakes "you are working on monitor N" and "a monitor was pulled out" to check where the window lands.
Temporary APPDATA; nothing is typed or recorded.

    python tests\\check_bar_monitors.py
"""
import os
import sys
import tempfile
import types
import collections
import ctypes
import time

TMP = tempfile.mkdtemp(prefix="dictator-mon-")
os.environ["APPDATA"] = TMP  # BEFORE importing dictator: it reads APPDATA at import
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import dictator as D  # noqa: E402

fails = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + extra) if extra else ''}")


# ---------------------------------------------------------------- 1. the choice, pure
A, B, C = (0, 0, 1920, 1032), (-1920, 0, 0, 1032), (1920, 0, 3840, 1032)
ch = D.bar_monitor_choice
check("one monitor: stays", ch([A], A, A, A, False, True) is None)
check("first look: goes to the screen you work on", ch([A, B], A, B, None, False, True) == B)
check("you move to another screen: follows", ch([A, B, C], A, C, A, False, True) == C)
check("same screen as before, nothing new: stays (a bar you dragged stays put)", ch([A, B], B, A, A, False, True) is None)
check("start dictating on another screen: follows", ch([A, B], B, A, A, True, True) == A)
check("follow off: stays where it was dragged", ch([A, B], B, A, None, True, False) is None)
check("its monitor pulled out: back to the main one", ch([A], B, A, A, False, False) == A)
check("pulled out while following: to the screen you work on", ch([A, C], B, C, None, False, True) == C)
check("active screen unknown: stays", ch([A, B], B, None, None, True, True) is None)
check("no monitors read: stays", ch([], A, A, None, False, True) is None)

# ---------------------------------------------------------------- 2. the real bar on this PC's monitors
mons = D.monitors()
print(f"this PC: {len(mons)} monitor(s): {mons}")
check("monitors are read, main first", bool(mons) and mons[0] == D._rect(D.work_area(0, 0)), str(mons[:1]))
act = D.active_monitor(os.getpid())
check("the active monitor is one of them", act in mons, str(act))

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass
cfg = D.load_config()
cfg.update(bar_dock="bottom", show_pill=True, pill_always=True, bar_follow=True)
app = types.SimpleNamespace(cfg=cfg, state=D.IDLE, pending=0, notice=("", 0.0), flourish=0.0,
                            rec=types.SimpleNamespace(levels=collections.deque([0.0] * 28, maxlen=28)))
real_monitors, real_active = D.monitors, D.active_monitor
fake = {"active": mons[0], "mons": list(mons)}
D.active_monitor = lambda pid=None: fake["active"]
D.monitors = lambda: list(fake["mons"])
p = D.Pill(app)


def settle(n: int = 12) -> None:
    for _ in range(n):
        p._follow_at = 0.0
        p._mons_at = 0.0
        p.draw()
        p.root.update()


def window_monitor() -> tuple:
    r = D.RECT()
    D.user32.GetWindowRect(p.hwnd, ctypes.byref(r))
    cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    return D._rect(D.work_area(cx, cy)), (r.left, r.top, r.right, r.bottom)


def on(work, rect) -> bool:
    """The window's centre and the bar's anchor (the capsule's edge) are on that monitor (the transparent window
    itself has margins that may reach past the work area, over the taskbar)."""
    l, t, r, b = rect
    cx, cy = (l + r) / 2, (t + b) / 2
    inside = lambda x, y: work[0] - 2 <= x <= work[2] + 2 and work[1] - 2 <= y <= work[3] + 2  # noqa: E731
    return inside(cx, cy) and inside(p.ax, p.ay)


settle()
wm, rect = window_monitor()
check("starts on the screen you work on (main)", wm == mons[0] and on(mons[0], rect), f"{rect} on {wm}")
for i, m in enumerate(mons[1:], 2):
    fake["active"] = m
    settle()
    wm, rect = window_monitor()
    check(f"you switch to monitor {i}: the bar is there", wm == m and on(m, rect), f"{rect} on {wm}")
for dock in ("left", "right", "bottom"):
    p._go_to(dock, None, save=False)
    for _ in range(300):  # let the spring into the dock finish (placement waits for it)
        p.draw()
        p.root.update()
        if not p._fly:
            break
        time.sleep(0.016)
    fake["active"] = mons[-1]
    p._active_prev = None
    settle()
    wm, rect = window_monitor()
    check(f"{dock} dock follows to the last monitor", wm == mons[-1] and on(mons[-1], rect), f"{rect} on {wm}")
fake["active"] = mons[0]
p._active_prev = mons[0]
settle()
if len(mons) > 1:
    fake["active"] = mons[-1]
    settle()
    # the bar's monitor is pulled out: the layout no longer has it, and you are on the main one
    fake["mons"] = [mons[0]]
    fake["active"] = mons[0]
    settle()
    wm, rect = window_monitor()
    check("its monitor pulled out: the bar comes to the main monitor, on-screen", wm == mons[0] and on(mons[0], rect),
          f"{rect} on {wm}")
    fake["mons"] = list(mons)
    fake["active"] = mons[-1]
    settle()
    wm, rect = window_monitor()
    check("plugged back in and you work there: the bar goes back", wm == mons[-1], f"{rect} on {wm}")
else:
    print("SKIP  unplug checks: only one monitor connected")
# an anchor left somewhere no monitor is (an old layout): pulled back on screen
p.ax, p.ay = -50000, -50000
fake["active"] = None
settle()
wm, rect = window_monitor()
check("never left off-screen", any(on(m, rect) for m in mons), f"{rect}")
app.cfg["bar_follow"] = False
fake["active"] = mons[0]
p._jump(((mons[-1][0] + mons[-1][2]) // 2, (mons[-1][1] + mons[-1][3]) // 2))
app.state = D.HOLD
settle()
wm, _ = window_monitor()
check("follow off: stays where it is while you dictate elsewhere", wm == mons[-1])
p.root.destroy()
D.monitors, D.active_monitor = real_monitors, real_active

print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
