"""Offline checks for the bar's three docks (1.4.0): dock maths on several monitor work areas, the snap choice from
drop points, vertical strips and their cards for every state, button_at on every dock, the old `bar_pos` migration,
and the Pill's drag / drop / Esc / reset logic (no window is opened: a stand-in root, fake monitors, a temporary
APPDATA for config.json).

    python tests\\check_bar_dock.py
"""
import json
import math
import os
import sys
import tempfile
import time

TMP = tempfile.mkdtemp(prefix="dictator-dock-")
os.environ["APPDATA"] = TMP
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import bar  # noqa: E402
import dictator as D  # noqa: E402

fails = 0


def check(name, ok, extra=""):
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + extra) if extra else ''}")


def near(a, b, tol=0.51):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


MAIN = (0, 0, 1920, 1032)            # 1080p, 48 px taskbar
WIDE = (1920, -200, 4480, 1240)      # 1440p to the right, higher up
TALL = (-1080, -400, 0, 1520)        # portrait to the left
MONITORS = [MAIN, WIDE, TALL]


def work_of(x, y):
    for m in MONITORS:
        if m[0] <= x < m[2] and m[1] <= y < m[3]:
            return m
    return min(MONITORS, key=lambda m: math.dist((x, y), ((m[0] + m[2]) / 2, (m[1] + m[3]) / 2)))


def settle(b, inp, frames=90, t0=100.0):
    now = t0
    for _ in range(frames):
        b.update(inp, now)
        now += 0.016
    return now


# ---------------------------------------------------------------- 1. dock maths
for s in (1.0, 1.5):
    for m in MONITORS:
        l, t, r, bt = m
        exp = {"bottom": ((l + r) / 2, bt - 10 * s), "left": (l + 10 * s, (t + bt) / 2),
               "right": (r - 10 * s, (t + bt) / 2)}
        ok = all(near(bar.dock_anchor(d, m, s), exp[d]) for d in bar.DOCKS)
        rt = all(near(tuple(o + a for o, a in zip(bar.window_origin(d, bar.dock_anchor(d, m, s), s),
                                                 bar.anchor_in_window(d, s))), bar.dock_anchor(d, m, s))
                 for d in bar.DOCKS)
        check(f"dock anchors on {m} at {s}x (and the window lands round them)", ok and rt)
        # the resting bar on each dock: inside the work area, its outer edge 10 epx from the screen edge, centred
        good = True
        for d in bar.DOCKS:
            b = bar.Bar(s, dock=d)
            settle(b, bar.Inputs())
            ox, oy = bar.window_origin(d, bar.dock_anchor(d, m, s), s)
            x0, y0, x1, y1 = b.capsule_rect()
            x0, y0, x1, y1 = x0 + ox, y0 + oy, x1 + ox, y1 + oy
            inside = l <= x0 and x1 <= r and t <= y0 and y1 <= bt
            if d == "bottom":
                gap, cen = bt - y1, ((x0 + x1) / 2, (l + r) / 2)
            elif d == "left":
                gap, cen = x0 - l, ((y0 + y1) / 2, (t + bt) / 2)
            else:
                gap, cen = r - x1, ((y0 + y1) / 2, (t + bt) / 2)
            vert = (y1 - y0) > (x1 - x0)
            good &= inside and abs(gap - 10 * s) <= 1.0 and abs(cen[0] - cen[1]) <= 1.0 and vert == (d != "bottom")
        check(f"resting bar sits 10 epx in, centred, vertical on the sides ({m}, {s}x)", good)
check("window sizes: bottom 408 x 88, sides 456 x 220 (scaled)",
      bar.window_size("bottom", 1.5) == (612, 132) and bar.window_size("left", 1.5) == (684, 330)
      and bar.window_size("right", 1.0) == (456, 220))

# ---------------------------------------------------------------- 2. snap choice from drop points
cases = [((960, 516), MAIN, "bottom"), ((200, 900), MAIN, "left"), ((1850, 300), MAIN, "right"),
         ((960, 40), MAIN, "bottom"), ((700, 1000), MAIN, "bottom"), ((30, 30), MAIN, "left"),
         ((1900, 1020), MAIN, "right"), ((4400, 520), WIDE, "right"), ((1950, 520), WIDE, "left"),
         ((3200, 1200), WIDE, "bottom"), ((-540, 1400), TALL, "bottom"), ((-1000, 300), TALL, "left")]
bad = [(p, want, bar.nearest_dock(p, w)) for p, w, want in cases if bar.nearest_dock(p, w) != want]
check("drop points snap to the nearest dock (12 points, 3 monitors)", not bad, str(bad) if bad else "")
check("slot centres = where the resting bar sits", near(bar.slot_centre("bottom", MAIN), (960, 1018))
      and near(bar.slot_centre("left", MAIN), (14, 516)) and near(bar.slot_centre("right", MAIN), (1906, 516)))

# ---------------------------------------------------------------- 3. old bar_pos -> nearest dock
mig = [((960, 1022), "bottom"), ((60, 600), "left"), ((1880, 500), "right"), ((960, 300), "bottom"),
       ((400, 700), "left")]
bad = [(p, want, bar.migrate_bar_pos(p, MAIN)) for p, want in mig if bar.migrate_bar_pos(p, MAIN) != want]
check("old bar_pos maps to its nearest dock", not bad, str(bad) if bad else "")
r1 = bar.resolve_dock({}, work_of)
r2 = bar.resolve_dock({"bar_dock": "left"}, work_of)
r3 = bar.resolve_dock({"bar_dock": "top", "bar_screen": "x"}, work_of)
r4 = bar.resolve_dock({"bar_pos": [60, 600]}, work_of)
r5 = bar.resolve_dock({"bar_pos": [4400, 500]}, work_of)
r6 = bar.resolve_dock({"bar_dock": "right", "bar_screen": [3200, 520], "bar_pos": [60, 600]}, work_of)
r7 = bar.resolve_dock({"bar_pos": "junk"}, work_of)
check("config: no key = bottom of the main monitor", r1 == ("bottom", None, False))
check("config: bar_dock kept; bad dock / screen fall back", r2 == ("left", None, False) and r3 == ("bottom", None, False))
check("config: bar_pos on the main monitor -> left dock there", r4 == ("left", [960, 516], True), str(r4))
check("config: bar_pos on the right-hand monitor -> its right dock", r5 == ("right", [3200, 520], True), str(r5))
check("config: a saved dock wins over a stale bar_pos (which is then dropped)", r6 == ("right", [3200, 520], True), str(r6))
check("config: junk bar_pos ignored", r7 == ("bottom", None, True))

# ---------------------------------------------------------------- 4. vertical strips and cards, every state
KINDS = ["rest", "hover", "hold", "handsfree", "busy", "busy_long", "ok", "salute", "notice", "cancel", "error",
         "meeting", "prompt"]
CARD = {"hover": "hint", "busy_long": "notice", "ok": "ok", "salute": "salute", "notice": "notice", "cancel": "cancel",
        "error": "error", "meeting": "meeting_card", "prompt": "prompt"}
LONG_ERR = "Aladeen! Couldn't reach your Cloudflare: check the Wi-Fi and try again"
for theme in ("dictator", "plain"):
    for d in bar.DOCKS:
        probs = []
        for k in KINDS:
            if theme == "plain" and k == "salute":
                continue
            got = []
            note = LONG_ERR if k == "error" else ""
            im = bar.Bar.still(k, theme=theme, dock=d, bar_out=got, note=note,
                               t=0.25 if k == "salute" else 1.0)
            b = got[0]
            x0, y0, x1, y1 = b.capsule_rect()
            w, h = x1 - x0, y1 - y0
            if im.size != (b.W, b.H) or im.getchannel("A").getbbox() is None:
                probs.append(f"{k}: empty or wrong size")
            if not (0 <= x0 and x1 <= b.W and 0 <= y0 and y1 <= b.H):
                probs.append(f"{k}: capsule outside the window")
            want_card = CARD.get(k) if d != "bottom" else None
            if want_card == "ok" and theme == "plain":
                want_card = None
            if d == "bottom":
                if not w > h:
                    probs.append(f"{k}: not horizontal")
                if b.card_rect() is not None:
                    probs.append(f"{k}: card on the bottom dock")
                continue
            sk = "glyph" if k in ("ok", "salute", "notice", "cancel", "error", "prompt") else \
                "busy" if k == "busy_long" else k
            along, across = bar.STRIP[sk]
            if not (abs(h - along) < 0.6 and abs(w - across) < 0.6):
                probs.append(f"{k}: strip {w:.1f} x {h:.1f}, want {across} x {along}")
            cr = b.card_rect()
            if (b.card_kind if cr else None) != want_card:
                probs.append(f"{k}: card {b.card_kind if cr else None}, want {want_card}")
            if cr:
                cx0, cy0, cx1, cy1 = cr
                if d == "left" and not cx0 >= x1 + 8 - 0.6:
                    probs.append(f"{k}: card not right of the strip")
                if d == "right" and not cx1 <= x0 - 8 + 0.6:
                    probs.append(f"{k}: card not left of the strip")
                if abs((cy0 + cy1) / 2 - (y0 + y1) / 2) > 0.6:
                    probs.append(f"{k}: card not centred on the strip")
                if not (0 <= cx0 and cx1 <= b.W and 0 <= cy0 and cy1 <= b.H):
                    probs.append(f"{k}: card outside the window")
                if cx1 - cx0 > bar.MAX_W + 0.6:
                    probs.append(f"{k}: card wider than {bar.MAX_W}")
                # the words fit: card width covers the text (hint, spans) with room either side
                v = b.card_view
                if "spans" in v:
                    tw = b._spans_w(v["spans"], 1.0)
                    room = (cx1 - cx0) - tw - (14 if b.card_kind == "error" else 0)
                    if room < 20 and not (cx1 - cx0) >= bar.MAX_W - 0.6:
                        probs.append(f"{k}: text {tw:.0f} px in a {cx1 - cx0:.0f} px card")
                # and is actually drawn: ink inside the card region of the frame
                box = tuple(int(round(v)) for v in cr)
                if im.crop(box).getchannel("A").getextrema()[1] < 200:
                    probs.append(f"{k}: card not drawn")
        check(f"{theme} / {d}: every state's shape, card and place" + (" (all horizontal)" if d == "bottom" else ""),
              not probs, "; ".join(probs[:4]))

# ---------------------------------------------------------------- 5. button_at on every dock
def at(b, u, v):
    """A point by fractions along / across the capsule (u 0 = start: left end, or bottom of a vertical strip)."""
    x0, y0, x1, y1 = b.capsule_rect()
    if b.vertical():
        return x0 + v * (x1 - x0), y1 - u * (y1 - y0)
    return x0 + u * (x1 - x0), y0 + v * (y1 - y0)


def mk(dock, **kw):
    b = bar.Bar(1.0, dock=dock)
    settle(b, bar.Inputs(**kw))
    return b


for d in bar.DOCKS:
    b = mk(d, state="handsfree")
    check(f"{d}: hands-free cancel at the start, stop at the end, nothing between",
          b.button_at(*at(b, 0.06, 0.5)) == "cancel" and b.button_at(*at(b, 0.94, 0.5)) == "stop"
          and b.button_at(*at(b, 0.5, 0.5)) is None)
    b = mk(d, hover=True)
    check(f"{d}: hover notes button at the end (top on a side)",
          b.kind == "hover" and b.button_at(*at(b, 0.9, 0.5)) == "meet_start" and b.button_at(*at(b, 0.15, 0.5)) is None)
    b = mk(d, meeting=75.0)
    ok = b.button_at(*at(b, 0.92, 0.5)) == "meet_stop" and b.button_at(*at(b, 0.12, 0.5)) == "meet_open"
    if d != "bottom":
        cr = b.card_rect()
        ok = ok and cr is not None and b.button_at((cr[0] + cr[2]) / 2, (cr[1] + cr[3]) / 2) == "meet_open"
        ok = ok and b.card_view["spans"][0][0] == "Notes 1:15"
    else:
        ok = ok and b.view["label"] == "Notes 1:15"
    check(f"{d}: meeting stop / open (card opens Meetings on a side)", ok)
    b = mk(d, prompt="Zoom")
    if d == "bottom":
        x0, y0, x1, y1 = b.capsule_rect()
        cy = (y0 + y1) / 2
        ok = b.button_at(x1 - 10, cy) == "prompt_no" and b.button_at(x1 - 60, cy) == "prompt_yes" \
            and b.button_at(x0 + 20, cy) is None
    else:
        cr = b.card_rect()
        cy = (cr[1] + cr[3]) / 2
        ok = b.button_at(cr[2] - 10, cy) == "prompt_no" and b.button_at(cr[2] - 60, cy) == "prompt_yes" \
            and b.button_at(cr[0] + 20, cy) is None and b.button_at(*at(b, 0.5, 0.5)) is None
    check(f"{d}: call card Take notes / not now", ok)
    # click-through outside: far corners are not the bar; the strip / capsule and the card are
    b = mk(d, note="Offline: local model")
    cr = b.card_rect()
    x0, y0, x1, y1 = b.capsule_rect()
    ok = b.hit((x0 + x1) / 2, (y0 + y1) / 2) and not b.hit(2, 2) and not b.hit(b.W - 2, 2)
    if d != "bottom":
        ok = ok and b.hit((cr[0] + cr[2]) / 2, (cr[1] + cr[3]) / 2)
    check(f"{d}: hit test = capsule (+ card); the rest stays click-through", ok)
    b = mk(d)
    x0, y0, x1, y1 = b.hit_rect()
    thin = (x1 - x0) if d != "bottom" else (y1 - y0)
    check(f"{d}: the thin resting bar is easy to grab (>= 20 px across)", thin >= 20)

# ---------------------------------------------------------------- 6. the turn and the dock switch
b = bar.Bar(1.0)
now = settle(b, bar.Inputs())
c0 = b.centre_offset()
dx, dy = b.set_dock("right")
c1 = b.centre_offset()
check("dock switch keeps the capsule where it is (anchor shift returned)",
      near((c0[0], c0[1]), (c1[0] + dx, c1[1] + dy), 0.01) and (b.W, b.H) == bar.window_size("right"))
gap = 99.0
for _ in range(60):
    b.update(bar.Inputs(), now)
    now += 0.016
    _, _, w, h = b._main_geom()
    gap = min(gap, abs(w - h))
x0, y0, x1, y1 = b.capsule_rect()
check("the turn passes through a round dot and ends as a vertical 8 x 44",
      gap < 6 and abs((x1 - x0) - 8) < 0.6 and abs((y1 - y0) - 44) < 0.6, f"closest {gap:.1f}")
im = b.render(now)
check("after the turn the window is the side size and draws", im.size == bar.window_size("right")
      and im.getchannel("A").getbbox() is not None)

# frame cost: a recording frame on a side dock (update + render + the bytes pushed to the window)
for d in ("bottom", "right"):
    b = bar.Bar(1.5, dock=d)
    now = settle(b, bar.Inputs(state="hold", level=0.08), 30)
    t0 = time.perf_counter()
    for _ in range(40):
        b.update(bar.Inputs(state="hold", level=0.08), now)
        b.render(now).convert("RGBa").tobytes("raw", "BGRa")
        now += 0.016
    ms = (time.perf_counter() - t0) / 40 * 1000
    check(f"{d}: a live recording frame at 1.5x stays light", ms < 10, f"{ms:.1f} ms")

for d in bar.DOCKS:
    im = bar.slot_image(d, 1.5, 1.0, 1.0)
    im0 = bar.slot_image(d, 1.5, 0.0, 1.0)
    a1, a0 = im.getchannel("A").getextrema()[1], im0.getchannel("A").getextrema()[1]
    w, h = im.size
    check(f"{d}: landing slot draws, lit one stronger, shaped for its dock", a1 > a0 > 0 and ((h > w) == (d != "bottom")))

# ---------------------------------------------------------------- 7. the Pill: drag, drop, Esc, reset (no window)
D.work_area = lambda x, y: D.RECT(*work_of(x, y))


class Root:
    def geometry(self, *_):
        pass


class FakeApp:
    def __init__(self):
        self.cfg = {}
        self.bar_reset_requested = False


def cfg_file():
    try:
        with open(D.CONFIG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def make_pill(dock="bottom", screen=None):
    p = object.__new__(D.Pill)
    p.bar_mod = bar
    p.app = FakeApp()
    p.scale = 1.0
    p.root = Root()
    p.hwnd = 0
    p.bar = bar.Bar(1.0, dock=dock)
    p.W, p.H = p.bar.W, p.bar.H
    p.layer = bar.Layered(0, p.W, p.H)
    p.dock, p.screen = dock, screen
    p.ax, p.ay = p._dock_point(dock, screen)
    p._press, p._dragging, p._drag_from, p._drag_work, p._lit, p._fly = None, False, None, None, None, None
    p._ghosts, p._ghost_a, p._ghost_lit, p._ghost_img, p._key, p._last = {}, bar.Tween(0.0, 0.12), \
        {d: bar.Spring(0.0) for d in bar.DOCKS}, {}, None, None
    settle(p.bar, bar.Inputs())
    return p


def fly(p, frames=90):
    now = 200.0
    while frames and (p._fly or p.bar.animating(now)):
        p.bar.update(bar.Inputs(), now)
        if p._fly:
            sx, sy = p._fly
            sx.step(0.016)
            sy.step(0.016)
            p.ax, p.ay = sx.v, sy.v
            if not (sx.moving or sy.moving):
                p._fly = None
        now += 0.016
        frames -= 1


def screen_centre(p):
    ox, oy = p.bar.centre_offset()
    return p.ax + ox, p.ay + oy


os.makedirs(D.APP_DIR, exist_ok=True)
p = make_pill()
p._drag_from = (p.dock, p.screen)
p._dragging = True
ox, oy = p.bar.centre_offset()
p._drag_to(1820, 520, 1820 - ox, 520 - oy)  # the bar held right under the pointer, 86 px from the right slot
lean = screen_centre(p)
check("dragging: the slot nearest the pointer lights up, and the bar leans toward it",
      p._lit == "right" and 1825 < lean[0] < 1906, f"{lean}")
p._drop(1820, 520)
fly(p)
x0, y0, x1, y1 = p.bar.capsule_rect()
ox, oy = bar.window_origin("right", (p.ax, p.ay), 1.0)
check("drop near the right edge: springs into the right dock, vertical, 10 epx in, centred",
      p.dock == "right" and p.bar.dock == "right" and (p.W, p.H) == bar.window_size("right")
      and abs((MAIN[2] - (x1 + ox)) - 10) < 1 and abs((y0 + y1) / 2 + oy - 516) < 1 and (y1 - y0) > (x1 - x0))
check("the dock is saved (bar_dock right, main monitor = no bar_screen)",
      cfg_file().get("bar_dock") == "right" and "bar_screen" not in cfg_file() and p.app.cfg.get("bar_dock") == "right")

p._drag_from = (p.dock, p.screen)
p._dragging = True
p._drag_to(3000, 1100, p.ax + 100, p.ay + 100)  # over the right-hand monitor, near its bottom
p._drop(3000, 1100)
fly(p)
ok = p.dock == "bottom" and cfg_file().get("bar_dock") == "bottom" and cfg_file().get("bar_screen") == [3200, 520]
c = screen_centre(p)
check("drop on another monitor: its bottom dock, and that monitor is remembered",
      ok and abs(c[0] - 3200) < 1 and abs(c[1] - (1240 - 10 - 4)) < 1, f"{cfg_file()} {c}")

before = cfg_file()
p._drag_from = (p.dock, p.screen)
p._dragging = True
p._drag_to(100, 500, 100, 500)
p._cancel_drag()
fly(p)
c = screen_centre(p)
check("Esc during a drag: back where it was, nothing saved",
      p.dock == "bottom" and cfg_file() == before and abs(c[0] - 3200) < 1 and not p._dragging)

D.App.reset_bar(p.app)
p.app.cfg = dict(cfg_file())
check("Reset bar position clears bar_dock / bar_screen / bar_pos",
      not any(k in cfg_file() for k in ("bar_dock", "bar_screen", "bar_pos")) and p.app.bar_reset_requested)
p.app.bar_reset_requested = False
p._go_to("bottom", None, save=False)
fly(p)
c = screen_centre(p)
check("...and the bar springs back to the bottom of the main monitor", abs(c[0] - 960) < 1 and abs(c[1] - 1018) < 1)

# a click on a button never starts a drag; plain clicks still reach the buttons
p = make_pill("left")
settle(p.bar, bar.Inputs(state="handsfree"))
bx, by = at(p.bar, 0.94, 0.5)
p._press = (0, 0, p.ax, p.ay, p.bar.button_at(bx, by))
p._dragging = False


class E:
    x_root, y_root = 40, 40


p._on_motion(E())
check("pressing the stop button and moving does not drag the bar", not p._dragging and p._press[4] == "stop")

print()
print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
