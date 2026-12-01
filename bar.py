"""Dictator's on-screen bar, built to design/bar-spec.json v2 and design/DESIGN-LANGUAGE.md (27 Nov 2026).

One black capsule that changes size: resting 44 x 8, hover hint, a 13-bar live level meter while
recording, hands-free ✕ / ■, a round-nosed rocket (dictator) or travelling dots (plain) while transcribing, then a
short word. Shapes are drawn with Pillow at 3x supersampling and box-reduced; text is drawn at final device
resolution on whole pixels; the shadow is blurred once per height and three-sliced; frames are pushed to a
per-pixel-alpha layered window (UpdateLayeredWindow). Every motion is a function of real elapsed time (springs and
timed fades), so a late frame skips ahead instead of slowing down. When nothing moves, no frames are drawn.

    b = Bar(scale=1.0); b.update(Inputs(state="hold", level=0.05), now); img = b.render(now)
    Bar.still("hold", theme="dictator", scale=2) -> a finished still for docs and tests
"""
from __future__ import annotations

import collections
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "design", "bar-spec.json"), encoding="utf-8") as _f:
    SPEC = json.load(_f)

SS = 3
WIN_W, WIN_H, MARGIN = SPEC["window"]["w"], SPEC["window"]["h"], SPEC["window"]["margin"]
CAP_BOTTOM = WIN_H - MARGIN            # capsule bottom edge inside the window (epx)
MAX_W = SPEC["window"]["max_capsule_w"]
ST = SPEC["states"]
LB = SPEC["level_bars"]
MO = SPEC["motion"]
SPRINGS = MO["springs"]
DK = SPEC["docks"]
DOCKS = tuple(DK["names"])                     # bottom | left | right (28 Nov: no free placement)
STRIP = {k: tuple(v) for k, v in DK["strip"]["sizes_along_x_across"].items()}
GLYPH_KINDS = tuple(DK["strip"]["glyph_kinds"])
CARD_KINDS = ("hint", "notice", "ok", "salute", "cancel", "error", "prompt", "meeting_card")


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


PAL = {name: {k: _rgb(v) for k, v in p.items()} for name, p in SPEC["palettes"].items() if name != "notes"}
EDGE_BOOST = {"dictator": 3.0, "plain": 1.0}  # emerald contour reads at 3x the white contour's alpha
ROCKET = {"body": _rgb("#F4EEDD"), "red": _rgb("#D8432F"), "port": _rgb("#2B6F9E"), "ring": _rgb("#D7D1C3"),
          "flame": _rgb("#F08A2E"), "flame_in": _rgb("#E3B341")}


def _c(rgb, a: float = 1.0) -> tuple[int, int, int, int]:
    return rgb[0], rgb[1], rgb[2], max(0, min(255, int(round(255 * a))))


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def decel(p):  # Windows "fast-in" (0,0,0,1), close enough as a cubic ease-out
    p = clamp(p)
    return 1 - (1 - p) ** 3


def accel(p):  # (1,0,1,1)
    p = clamp(p)
    return p ** 3


# ---------------------------------------------------------------- fonts (Segoe UI Variable, read at run time)

_FONTS: dict = {}


def font(role: str, px: int) -> ImageFont.FreeTypeFont:
    t = SPEC["type"][role]
    key = (role, px)
    if key in _FONTS:
        return _FONTS[key]
    inst = t["pillow_instance"]
    f = None
    try:
        f = ImageFont.truetype(r"C:\Windows\Fonts\SegUIVar.ttf", px)
        try:
            f.set_variation_by_name(inst)
        except Exception:
            f.set_variation_by_name(inst.encode())
    except Exception:
        f = None
    if f is None:
        name = "seguisb.ttf" if "Semibold" in inst else "segoeui.ttf"
        try:
            f = ImageFont.truetype(rf"C:\Windows\Fonts\{name}", px)
        except OSError:
            f = ImageFont.load_default()
    _FONTS[key] = f
    return f


# ---------------------------------------------------------------- motion primitives

class Spring:
    """Apple-style spring (duration, bounce), mass 1, semi-implicit Euler in 4 ms sub-steps; keeps its velocity
    when retargeted, so interrupted animations never kink."""

    def __init__(self, v: float):
        self.v = self.t = float(v)
        self.vel = 0.0
        self.k, self.c = 631.7, 50.27

    def to(self, target: float, name: str) -> None:
        if target == self.t:
            return
        sp = SPRINGS[name]
        d = sp["duration_ms"] / 1000
        self.k = (2 * math.pi / d) ** 2
        self.c = 4 * math.pi * (1 - sp["bounce"]) / d
        self.t = float(target)

    def snap(self, v: float) -> None:
        self.v = self.t = float(v)
        self.vel = 0.0

    def step(self, dt: float) -> None:
        if not self.moving:
            return
        dt = min(dt, 0.05)
        n = max(1, int(math.ceil(dt / 0.004)))
        h = dt / n
        for _ in range(n):
            a = -self.k * (self.v - self.t) - self.c * self.vel
            self.vel += a * h
            self.v += self.vel * h
        if abs(self.v - self.t) < 0.05 and abs(self.vel) < 0.5:
            self.v, self.vel = self.t, 0.0

    @property
    def moving(self) -> bool:
        return self.v != self.t or self.vel != 0.0


class Tween:
    """A value (float or tuple) that moves to a new target over a fixed time with the decelerate curve."""

    def __init__(self, v, dur: float = 0.167):
        self.a = self.b = v
        self.t0 = -1e9
        self.dur = dur

    def to(self, v, now: float) -> None:
        if v == self.b:
            return
        self.a, self.b, self.t0 = self.value(now), v, now

    def value(self, now: float):
        p = decel((now - self.t0) / self.dur)
        if isinstance(self.b, tuple):
            return tuple(x + (y - x) * p for x, y in zip(self.a, self.b))
        return self.a + (self.b - self.a) * p

    def busy(self, now: float) -> bool:
        return now - self.t0 < self.dur


class Meter:
    """Live level meter (not a scrolling history): dBFS map, envelope follower (attack 30 ms, release 180 ms),
    150 ms of history so a syllable ripples out from the centre bar."""

    def __init__(self):
        lv = SPEC["level"]
        self.floor, self.range, self.gamma = lv["floor_db"], lv["range_db"], lv["gamma"]
        self.att = lv["follower"]["attack_ms"] / 1000
        self.rel = lv["follower"]["release_ms"] / 1000
        self.shape = lv["shape"]
        self.hz, self.ph = lv["wobble"]["hz"], lv["wobble"]["phase_rad"]
        self.reset(0.0)

    def reset(self, now: float) -> None:
        self.L = 0.0
        self.last = now
        self.hist: collections.deque = collections.deque()
        self.quiet_since = now

    def feed(self, rms: float, now: float) -> None:
        dt = clamp(now - self.last, 0.0, 0.05)
        self.last = now
        db = 20 * math.log10(max(rms, 1e-7))
        x = clamp((db - self.floor) / self.range) ** self.gamma
        tau = self.att if x > self.L else self.rel
        if dt > 0:
            self.L += (x - self.L) * (1 - math.exp(-dt / tau))
        self.hist.append((now, self.L))
        while self.hist and now - self.hist[0][0] > 0.2:
            self.hist.popleft()
        if self.L >= 0.03:
            self.quiet_since = None
        elif self.quiet_since is None:
            self.quiet_since = now

    def at(self, t: float) -> float:
        for ts, v in reversed(self.hist):
            if ts <= t:
                return v
        return self.hist[0][1] if self.hist else self.L

    def heights(self, now: float, lo: float, hi: float, still: bool = False) -> list[float]:
        """Live bars. Under them runs a soft "listening" wave (his ask, 28 Nov 00:24 IST: in silence the flat dots
        looked like the recording had stopped): two travelling sines, 14-30% of the range, that the voice level
        takes over the moment it is louder. Reduced motion keeps a still, gently raised shape."""
        out = []
        for i in range(13):
            L = self.at(now - 0.012 * abs(i - 6))
            n = 1.0
            if L > 0.05 and not still:
                n = 0.82 + 0.18 * math.sin(2 * math.pi * self.hz[i] * now + self.ph[i])
            if still:
                alive = 0.12 * self.shape[i]
            else:
                alive = (0.14 + 0.10 * (0.5 + 0.5 * math.sin(2 * math.pi * 0.85 * now - i * 0.62))
                         + 0.06 * (0.5 + 0.5 * math.sin(2 * math.pi * 1.9 * now + i * 0.41))) * (0.55 + 0.45 * self.shape[i])
            out.append(lo + (hi - lo) * clamp(max(L * self.shape[i] * n, alive)))
        return out

    def silent(self, now: float) -> bool:
        return self.quiet_since is not None and now - self.quiet_since > 2.5


# ---------------------------------------------------------------- inputs and layout

@dataclass
class Inputs:
    state: str = "idle"            # idle | hold | handsfree | busy
    note: str = ""                 # message text ("" = none)
    kind: str = "notice"           # notice | ok | error | cancel | salute
    theme: str = "dictator"        # dictator | plain
    key: str = "Right Alt"         # hold key, for the hover hint
    level: float = 0.0             # latest mic RMS (0..1)
    hover: bool = False            # pointer is over the capsule
    mouse: tuple | None = None     # pointer in window px, for button hover
    pressed: str | None = None     # "cancel" | "stop" while the mouse is down on one
    dragging: bool = False
    always: bool = True            # pill_always: the resting bar stays on screen
    meeting: float = -1.0          # meeting notes on: seconds since they started (-1 = off)
    prompt: str = ""               # a call app is using the mic: its name, while the bar asks "take notes?"
    prompt_q: str = ""             # another question on the same card ("Notes stop in 25 s: call ended?")
    prompt_chip: str = ""          # its button ("Keep going"); "" = "Take notes"


def _even_up(x: float) -> float:
    return float(int(math.ceil(x / 2.0)) * 2)


# ---------------------------------------------------------------- docks (pure maths: no window needed, tested)
# work = (left, top, right, bottom) of a monitor's work area in screen px; s = display scale (dpi / 96)

def window_size(dock: str, s: float = 1.0) -> tuple[int, int]:
    """The layered window's size for a dock: 408 x 88 at the bottom, 456 x 220 on a side (epx, scaled)."""
    if dock in ("left", "right"):
        return int(round(DK["side_window"]["w"] * s)), int(round(DK["side_window"]["h"] * s))
    return int(round(WIN_W * s)), int(round(WIN_H * s))


def anchor_in_window(dock: str, s: float = 1.0) -> tuple[float, float]:
    """Where the dock's anchor point sits inside the window: bottom = capsule bottom-centre, left = capsule left edge
    (vertical middle), right = capsule right edge."""
    W, H = window_size(dock, s)
    if dock == "left":
        return MARGIN * s, H / 2
    if dock == "right":
        return W - MARGIN * s, H / 2
    return W / 2, CAP_BOTTOM * s


def dock_anchor(dock: str, work, s: float = 1.0) -> tuple[float, float]:
    """The anchor point on screen for a dock on one monitor's work area."""
    l, t, r, b = work
    if dock == "left":
        return l + DK["side_gap"] * s, (t + b) / 2
    if dock == "right":
        return r - DK["side_gap"] * s, (t + b) / 2
    return (l + r) / 2, b - SPEC["window"]["bottom_gap"] * s


def window_origin(dock: str, anchor, s: float = 1.0) -> tuple[int, int]:
    ax, ay = anchor_in_window(dock, s)
    return int(round(anchor[0] - ax)), int(round(anchor[1] - ay))


def slot_centre(dock: str, work, s: float = 1.0) -> tuple[float, float]:
    """Centre of a dock's landing slot = the centre of the resting bar when it sits there."""
    ax, ay = dock_anchor(dock, work, s)
    half = ST["rest"]["h"] * s / 2
    if dock == "left":
        return ax + half, ay
    if dock == "right":
        return ax - half, ay
    return ax, ay - half


def nearest_dock(pt, work, s: float = 1.0) -> str:
    """The dock whose slot centre is nearest a drop point (ties go to bottom, then left)."""
    return min(DOCKS, key=lambda d: (math.dist(pt, slot_centre(d, work, s)), DOCKS.index(d)))


def migrate_bar_pos(pos, work, s: float = 1.0) -> str:
    """Before 1.4.0 the bar could sit anywhere (`bar_pos` = capsule bottom-centre): the nearest dock to that spot."""
    return nearest_dock((float(pos[0]), float(pos[1]) - ST["rest"]["h"] * s / 2), work, s)


def resolve_dock(cfg: dict, work_at, s: float = 1.0) -> tuple[str, list | None, bool]:
    """(dock, screen point or None for the main monitor, migrated?) from config. work_at(x, y) -> work area of the
    monitor nearest a point. A valid bar_dock wins; otherwise an old bar_pos is mapped to its nearest dock."""
    dock, scr = cfg.get("bar_dock"), cfg.get("bar_screen")
    if not (isinstance(scr, (list, tuple)) and len(scr) == 2 and all(isinstance(v, (int, float)) for v in scr)):
        scr = None
    pos = cfg.get("bar_pos")
    if dock not in DOCKS and isinstance(pos, (list, tuple)) and len(pos) == 2 and \
            all(isinstance(v, (int, float)) for v in pos):
        work = work_at(pos[0], pos[1] - 10)
        return migrate_bar_pos(pos, work, s), [round((work[0] + work[2]) / 2), round((work[1] + work[3]) / 2)], True
    if dock not in DOCKS:
        dock = "bottom"
    return dock, (list(scr) if scr else None), "bar_pos" in cfg


def slot_window(dock: str, s: float = 1.0) -> tuple[int, int]:
    sl = DK["drag"]["slot"]
    a = int(math.ceil((sl["along"] * sl["lit_scale"] + 2 * sl["pad"]) * s))
    c = int(math.ceil((sl["across"] * sl["lit_scale"] + 2 * sl["pad"]) * s))
    return (c, a) if dock in ("left", "right") else (a, c)


def slot_image(dock: str, s: float = 1.0, lit: float = 0.0, appear: float = 1.0, theme: str = "dictator",
               contrast: bool = False) -> Image.Image:
    """A landing slot shown while dragging: a soft capsule with a ghost of the resting bar inside. lit 0..1 (the
    nearest one), appear 0..1 (fade in/out). Centred in a slot_window()-sized image."""
    sl = DK["drag"]["slot"]
    W, H = slot_window(dock, s)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if appear <= 0.004:
        return out
    pal = PAL.get(theme, PAL["dictator"])
    lit = clamp(lit)
    vertical = dock in ("left", "right")
    sc = (0.92 + 0.08 * decel(appear)) * (1 + (sl["lit_scale"] - 1) * lit)
    along, across = sl["along"] * s * sc, sl["across"] * s * sc
    zw, zh = (across, along) if vertical else (along, across)
    lerp = lambda lo_hi: lo_hi[0] + (lo_hi[1] - lo_hi[0]) * lit  # noqa: E731
    W3, H3 = W * SS, H * SS
    cx, cy = W3 / 2, H3 / 2
    zone = (cx - zw * SS / 2, cy - zh * SS / 2, cx + zw * SS / 2, cy + zh * SS / 2)
    r = min(zw, zh) * SS / 2
    m = Image.new("L", (W3, H3), 0)
    ImageDraw.Draw(m).rounded_rectangle(_snap_box(zone), radius=r, fill=255)
    fill = Image.new("RGBA", (W3, H3), _c((0, 0, 0) if contrast else pal["ink"]))
    fill.putalpha(m.point(lambda v, a=lerp(sl["fill_alpha"]) * appear: int(v * a)))
    # edge, inside the shape
    t = lerp(sl["edge_width"]) * SS * max(1.0, s)
    ring = Image.new("L", (W3, H3), 0)
    rd = ImageDraw.Draw(ring)
    rd.rounded_rectangle(_snap_box(zone), radius=r, fill=255)
    rd.rounded_rectangle(_snap_box((zone[0] + t, zone[1] + t, zone[2] - t, zone[3] - t)), radius=max(0, r - t), fill=0)
    ecol = pal["edge"] if theme == "dictator" else pal["content"]
    ea = lerp(sl["edge_alpha"]) * appear
    er = Image.new("RGBA", (W3, H3), _c(ecol))
    er.putalpha(ring.point(lambda v, a=ea: int(v * a)))
    fill.alpha_composite(er)
    # the ghost of the resting bar, where it will sit
    gw, gh = ST["rest"]["w"] * s * SS, ST["rest"]["h"] * s * SS
    if vertical:
        gw, gh = gh, gw
    gm = Image.new("L", (W3, H3), 0)
    ImageDraw.Draw(gm).rounded_rectangle(_snap_box((cx - gw / 2, cy - gh / 2, cx + gw / 2, cy + gh / 2)),
                                         radius=min(gw, gh) / 2, fill=255)
    ghost = Image.new("RGBA", (W3, H3), _c(pal["content"]))
    ghost.putalpha(gm.point(lambda v, a=lerp(sl["ghost_alpha"]) * appear: int(v * a)))
    fill.alpha_composite(ghost)
    out.alpha_composite(fill.reduce(SS))
    return out


class Bar:
    def __init__(self, scale: float = 1.0, reduced: bool = False, contrast: bool = False, dock: str = "bottom"):
        self.s = scale
        self.dock = dock if dock in DOCKS else "bottom"
        self.W, self.H = window_size(self.dock, scale)
        self.reduced, self.contrast = reduced, contrast
        self.rot = Spring(0.0 if self.dock == "bottom" else 100.0)  # the turn, 0 (horizontal) .. 100 (vertical)
        self._relayout = False
        # the card beside a vertical strip (side docks): its own size springs and a fade
        self.card_kind, self.card_view, self.t_card = None, {}, -1e9
        self.card_prev, self.card_prev_view, self.t_card_prev = None, {}, -1e9
        self.cw, self.ch = Spring(0.0), Spring(0.0)
        self.card_a = Tween(0.0, 0.12)
        self.w, self.h = Spring(ST["rest"]["w"]), Spring(ST["rest"]["h"])
        self.drag = Spring(1.0)
        self.vis = Tween(1.0)
        self.fill_a = Tween(SPEC["capsule"]["fill_alpha"]["rest"])
        self.edge = Tween((255.0, 255.0, 255.0, SPEC["capsule"]["edge"]["alpha"]["rest"], 1.0))
        self.meter = Meter()
        self.inp = Inputs()
        self.kind, self.view = "rest", {"w": ST["rest"]["w"], "h": ST["rest"]["h"]}
        self.t_kind = -1e9
        self.prev, self.prev_view, self.t_prev = None, {}, -1e9
        self.hover_since, self.hover_on, self.hover_off_since = None, False, None
        self.busy_since = None
        self.busy_len = 1.0
        self.collapse_from: list[float] = [LB["min_h"]] * 13
        self.last_heights: list[float] = [LB["min_h"]] * 13
        self.btn_in = -1e9
        self._last_now = None
        self._shadow_cache: dict = {}

    # ---- state ----
    def _kind_for(self, i: Inputs, now: float) -> str:
        if i.note:
            if i.kind == "salute":
                return "salute" if i.theme == "dictator" else "notice"
            if i.kind == "ok":
                return "ok"
            return i.kind if i.kind in ("error", "cancel") else "notice"
        if i.state in ("hold", "handsfree", "busy"):
            return i.state
        if i.prompt:
            return "prompt"
        if i.meeting >= 0:
            return "meeting"   # always on screen while notes are taken (even with the bar set to hide when idle)
        # hover: only from rest, after the pointer has rested 80 ms; leave after a 120 ms grace
        if i.hover and not i.dragging:
            self.hover_off_since = None
            if self.hover_since is None:
                self.hover_since = now
            if now - self.hover_since >= ST["hover"]["enter_after_ms"] / 1000:
                self.hover_on = True
        else:
            self.hover_since = None
            if self.hover_on:
                if self.hover_off_since is None:
                    self.hover_off_since = now
                if now - self.hover_off_since >= ST["hover"]["leave_grace_ms"] / 1000:
                    self.hover_on = False
                    self.hover_off_since = None
        if self.hover_on and self.kind in ("rest", "hover", "hidden"):
            return "hover"
        return "rest" if i.always else "hidden"

    def _layout(self, kind: str, i: Inputs) -> dict:
        """Target size (epx: w along the capsule, h across it) and the content snapshot for a kind on this dock."""
        if self.dock != "bottom":
            return self._strip_layout(kind, i)
        return self._hlayout(kind, i)

    def _strip_layout(self, kind: str, i: Inputs) -> dict:
        """The vertical strip on a side dock; words go to the card (_card_for)."""
        if kind in ("rest", "hidden"):
            return {"w": STRIP["rest"][0], "h": STRIP["rest"][1]}
        if kind == "hover":
            return {"w": STRIP["hover"][0], "h": STRIP["hover"][1], "strip": True}
        if kind in ("hold", "handsfree"):
            return {"w": STRIP[kind][0], "h": STRIP[kind][1]}
        if kind == "busy":
            return {"w": STRIP["busy"][0], "h": STRIP["busy"][1], "theme": i.theme, "strip": True}
        if kind == "meeting":
            return {"w": STRIP["meeting"][0], "h": STRIP["meeting"][1], "strip": True,
                    "blink": int(i.meeting) % 2 == 0}
        return {"w": STRIP["glyph"][0], "h": STRIP["glyph"][1], "strip": True, "glyph": kind, "theme": i.theme}

    def _card_for(self, kind: str, i: Inputs) -> tuple[str | None, dict | None]:
        """(card kind, card view) beside the strip on a side dock, or (None, None). The card is a horizontal capsule
        drawn by the same code as the bottom bar."""
        if self.dock == "bottom":
            return None, None
        fn = font("notice", round(SPEC["type"]["notice"]["size"]))
        if kind == "hover":
            return "hint", {"w": ST["hover"]["w"], "h": ST["hover"]["h"], "key": i.key}
        if kind == "busy" and self.view.get("long"):
            txt = ST["busy"]["long"]["text"]
            tw = font("still_transcribing", round(SPEC["type"]["still_transcribing"]["size"])).getlength(txt)
            return "notice", {"w": _even_up(tw + 28), "h": 28, "spans": [(txt, "still_transcribing", "content2")]}
        if kind == "meeting":
            tw = fn.getlength("Notes 00:00" if i.meeting < 3600 else "Notes 0:00:00")
            return "meeting_card", {"w": _even_up(tw + 28), "h": 32,
                                    "spans": [("Notes " + clock_label(i.meeting), "notice", "content")]}
        if kind == "ok":
            return ("ok", self._hlayout("ok", i)) if i.theme == "dictator" else (None, None)
        if kind in ("salute", "notice", "cancel", "error", "prompt"):
            return kind, self._hlayout(kind, i)
        return None, None

    def _hlayout(self, kind: str, i: Inputs) -> dict:
        """The horizontal capsule (bottom dock, and the card on a side)."""
        th = i.theme
        if kind in ("rest", "hidden"):
            return {"w": ST["rest"]["w"], "h": ST["rest"]["h"]}
        if kind == "hover":  # the hint, plus the notes button on the right
            return {"w": ST["hover"]["w"] + NOTES_BTN, "h": ST["hover"]["h"], "key": i.key}
        if kind == "meeting":
            label = "Notes " + clock_label(i.meeting)
            tw = font("notice", round(SPEC["type"]["notice"]["size"])).getlength("Notes 00:00" if i.meeting < 3600
                                                                                  else "Notes 0:00:00")
            return {"w": _even_up(14 + 8 + 8 + tw + 10 + 24 + 6), "h": 32, "label": label,
                    "blink": int(i.meeting) % 2 == 0}
        if kind == "prompt":
            q = i.prompt_q or f"Call in {i.prompt}: take notes?"
            chip = i.prompt_chip or "Take notes"
            f = font("notice", round(SPEC["type"]["notice"]["size"]))
            return {"w": min(MAX_W, _even_up(14 + f.getlength(q) + 10 + f.getlength(chip) + 20 + 6 + 24 + 6)),
                    "h": 32, "q": q, "app": i.prompt, "chip": chip}
        if kind in ("hold", "handsfree"):
            return {"w": ST[kind]["w"], "h": ST[kind]["h"]}
        if kind == "busy":
            return {"w": ST["busy"]["w"], "h": ST["busy"]["h"], "theme": th}
        if kind == "ok":
            o = ST["ok"][th]
            return {"w": o["w"], "h": o["h"], "theme": th}
        if kind == "salute":
            return {"w": ST["salute"]["w"], "h": ST["salute"]["h"]}
        spans = self._spans(kind, i)
        tw = self._spans_w(spans, 1.0)
        if kind == "error":
            w = min(MAX_W, _even_up(tw + 46))
        else:
            w = min(MAX_W, max(104, _even_up(tw + 32)))
        return {"w": w, "h": 32, "spans": spans}

    def _spans(self, kind: str, i: Inputs) -> list[tuple[str, str, str]]:
        """[(text, type role, colour role)]. In the dictator theme a leading "Aladeen!" is the gold status word."""
        text = i.note
        if kind == "cancel":
            text = "Aladeen. Cancelled." if i.theme == "dictator" else "Cancelled"
            return [(text, "notice", "content")]
        if i.theme == "dictator" and text.startswith("Aladeen!"):
            rest = text[len("Aladeen!"):]
            out = [("Aladeen!", "status_word", "accent")]
            if rest.strip():
                out.append((rest, "notice", "content"))
            return out
        if text.startswith("Aladeen! "):
            text = text[len("Aladeen! "):]
        return [(text, "notice", "content")]

    def _spans_w(self, spans, s: float) -> float:
        return sum(font(role, max(1, round(SPEC["type"][role]["size"] * s))).getlength(t) for t, role, _ in spans)

    def update(self, i: Inputs, now: float) -> None:
        dt = 0.0 if self._last_now is None else now - self._last_now
        self._last_now = now
        self.inp = i
        if i.state in ("hold", "handsfree"):
            self.meter.feed(i.level, now)
        kind = self._kind_for(i, now)
        view = self._layout(kind, i)
        if self._relayout and kind == self.kind:  # the dock changed: same state, the new dock's shape
            self.view = view
            self.w.to(view["w"], "drag_settle")
            self.h.to(view["h"], "drag_settle")
        self._relayout = False
        if kind == self.kind == "meeting" and view != self.view:
            self.view = view  # the clock ticks and the dot blinks: no crossfade (the stop button must not dip)
            self.w.to(view["w"], "to_notice")
        elif kind != self.kind or (kind in ("notice", "error", "cancel", "ok", "prompt") and view != self.view):
            self._change(kind, view, now)
        if self.kind == "busy" and self.busy_since is not None and not self.view.get("long") and \
                now - self.busy_since > ST["busy"]["long"]["after_ms"] / 1000:
            if self.dock == "bottom":
                tw = font("still_transcribing", round(SPEC["type"]["still_transcribing"]["size"])).getlength(
                    ST["busy"]["long"]["text"])
                self.view = dict(self.view, long=True, w=_even_up(14 + 76 + 8 + tw + 14))
                self.w.to(self.view["w"], "to_busy")
            else:  # the strip keeps its size; the words go to the card
                self.view = dict(self.view, long=True)
        self._card_update(i, now)
        # capsule style
        cap = SPEC["capsule"]
        mode = "drag" if i.dragging else "rest" if self.kind in ("rest", "hidden") else "active"
        self.fill_a.to(cap["fill_alpha"][mode], now)
        e = cap["edge"]
        if self.kind == "salute":
            edge = (*map(float, PAL["dictator"]["accent"]), 1.0, e["salute"]["width"])
        elif self.kind == "error":
            edge = (*map(float, PAL[i.theme]["error"]), e["error"]["alpha"], 1.0)
        else:
            a = e["alpha"]["drag"] if i.dragging else e["alpha"]["hover"] if self.kind == "hover" else \
                e["alpha"]["rest"] if mode == "rest" else e["alpha"]["active"]
            boost = EDGE_BOOST.get(i.theme, 1.0)
            edge = (*map(float, PAL[i.theme]["edge"]), min(0.6, a * boost), 1.0)
        self.edge.to(edge, now)
        self.vis.to(0.0 if self.kind == "hidden" else 1.0, now)
        self.drag.to(1.04 if i.dragging else 1.0, "hover" if i.dragging else "drag_settle")
        for sp in (self.w, self.h, self.drag, self.rot, self.cw, self.ch):
            sp.step(dt)
        if self.reduced:
            for sp in (self.w, self.h, self.rot, self.cw, self.ch):
                sp.snap(sp.t)

    def _card_update(self, i: Inputs, now: float) -> None:
        ck, cv = self._card_for(self.kind, i)
        if ck != self.card_kind:
            if self.card_kind is None:  # a new card grows out of the strip, from a dot
                self.cw.snap(cv["h"] * 0.6)
                self.ch.snap(cv["h"] * 0.6)
            self.card_prev, self.card_prev_view, self.t_card_prev = self.card_kind, self.card_view, now
            self.card_kind, self.t_card = ck, now
        if ck is not None:
            if cv != self.card_view:
                self.card_view = cv
            self.cw.to(cv["w"], "to_notice")
            self.ch.to(cv["h"], "to_notice")
        elif self.card_view:  # leaving: shrink toward a circle while it fades
            self.cw.to(self.card_view["h"], "to_rest")
        self.card_a.to(1.0 if ck is not None else 0.0, now)

    def set_dock(self, dock: str) -> tuple[float, float]:
        """Move to another dock's layout (the window size changes with it). Returns (dx, dy): add it to the window's
        anchor point on screen so the capsule does not jump at the switch; the caller then springs the anchor to the
        new dock while the capsule turns."""
        if dock not in DOCKS or dock == self.dock:
            return 0.0, 0.0
        bx, by = self.centre_offset()
        self.dock = dock
        self.W, self.H = window_size(dock, self.s)
        self.rot.to(0.0 if dock == "bottom" else 100.0, "drag_settle")
        if self.reduced:
            self.rot.snap(self.rot.t)
        self._relayout = True
        ax, ay = self.centre_offset()
        return bx - ax, by - ay

    def centre_offset(self) -> tuple[float, float]:
        """Capsule centre minus the anchor point, in window px (independent of the window's place on screen)."""
        cx, cy, _, _ = self._main_geom()
        ax, ay = anchor_in_window(self.dock, self.s)
        return cx - ax, cy - ay

    def turn(self) -> float:
        return clamp(self.rot.v / 100)

    def _main_geom(self) -> tuple[float, float, float, float]:
        """(centre x, centre y, w, h) of the capsule in window px. The drag lift scales it about its centre; the
        turn swaps its long axis from horizontal to vertical."""
        s, k, r = self.s, self.drag.v, self.turn()
        L, T = self.w.v * s, self.h.v * s
        w0, h0 = L + (T - L) * r, T + (L - T) * r
        ax, ay = anchor_in_window(self.dock, s)
        if self.dock == "left":
            cx, cy = ax + w0 / 2, ay
        elif self.dock == "right":
            cx, cy = ax - w0 / 2, ay
        else:
            cx, cy = ax, ay - h0 / 2
        return cx, cy, w0 * k, h0 * k

    def vertical(self) -> bool:
        _, _, w, h = self._main_geom()
        return h > w + 0.01 or (abs(h - w) <= 0.01 and self.turn() > 0.5)

    def _card_geom(self) -> tuple[float, float, float, float] | None:
        if self.dock == "bottom" or (self.card_kind is None and not self.card_view) or self.cw.v < 1:
            return None
        s = self.s
        cw, ch = self.cw.v * s, self.ch.v * s
        cw = max(cw, ch)
        x0, y0, x1, y1 = self.capsule_rect()
        gap = DK["card_gap"] * s
        cx = x1 + gap + cw / 2 if self.dock == "left" else x0 - gap - cw / 2
        return cx, (y0 + y1) / 2, cw, ch

    def card_rect(self) -> tuple[float, float, float, float] | None:
        """The card beside a vertical strip, while it is showing (for hit tests)."""
        if self.card_kind is None:
            return None
        g = self._card_geom()
        if g is None:
            return None
        cx, cy, w, h = g
        return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2

    def _change(self, kind: str, view: dict, now: float) -> None:
        old = self.kind
        spring = {"hold": "expand_to_hold", "handsfree": "to_handsfree", "busy": "to_busy", "salute": "salute",
                  "rest": "to_rest", "hidden": "to_rest", "hover": "hover"}.get(kind, "to_notice")
        if old == "hover" and kind == "rest":
            spring = "hover"
        if old == "hold" and kind == "rest" and now - self.t_kind < 0.3:
            spring = "hover"  # an ignored tap: straight back, 200 ms
        if old in ("hold", "handsfree") and kind == "busy":
            self.collapse_from = list(self.last_heights)
        if kind == "busy" and old != "busy":
            self.busy_since = now
        if old == "busy" and kind != "busy" and self.busy_since is not None:
            self.busy_len = now - self.busy_since  # a short one still gets its nose sharpened on the way out
        if kind != "busy":
            self.busy_since = None
        if kind == "hold" and old not in ("hold", "handsfree"):
            self.meter.reset(now)
        if kind == "handsfree" and old != "handsfree":
            self.btn_in = now
        self.prev, self.prev_view, self.t_prev = old, self.view, now
        self.kind, self.view, self.t_kind = kind, view, now
        self.w.to(view["w"], spring)
        self.h.to(view["h"], spring)

    # ---- timing ----
    def animating(self, now: float) -> bool:
        if self.w.moving or self.h.moving or self.drag.moving or self.rot.moving or self.cw.moving or self.ch.moving:
            return True
        if self.vis.busy(now) or self.fill_a.busy(now) or self.edge.busy(now) or self.card_a.busy(now):
            return True
        if now - self.t_card < 0.4 or now - self.t_card_prev < 0.2:
            return True
        if self.kind in ("hold", "handsfree", "busy"):
            return True
        if now - self.t_kind < 0.4:
            return True
        if self.kind == "salute" and now - self.t_kind < 1.7:
            return True
        if self.hover_since is not None and not self.hover_on:
            return True
        if self.hover_off_since is not None and self.hover_on:
            return True
        return False

    def capsule_rect(self) -> tuple[float, float, float, float]:
        """Capsule (the strip, on a side) in window pixels (for hit testing)."""
        cx, cy, w, h = self._main_geom()
        return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2

    def hit_rect(self) -> tuple[float, float, float, float]:
        """The capsule, a little larger: a thin resting bar is grown to 20 px away from the screen edge."""
        x0, y0, x1, y1 = self.capsule_rect()
        s = self.s
        if self.dock == "left":
            return x0 - 2, y0 - 6 * s, x1 + max(0.0, 20 * s - (x1 - x0)), y1 + 6 * s
        if self.dock == "right":
            return x0 - max(0.0, 20 * s - (x1 - x0)), y0 - 6 * s, x1 + 2, y1 + 6 * s
        grow = max(0.0, 20 * s - (y1 - y0))
        return x0 - 6 * s, y0 - grow, x1 + 6 * s, y1 + 2

    def hit(self, x: float, y: float) -> bool:
        """Is a window point over the bar (capsule or its card)? Everywhere else the window is click-through."""
        x0, y0, x1, y1 = self.hit_rect()
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
        cr = self.card_rect()
        return bool(cr and cr[0] - 2 <= x <= cr[2] + 2 and cr[1] - 2 <= y <= cr[3] + 2)

    def button_at(self, x: float, y: float) -> str | None:
        s = self.s
        cr = self.card_rect()
        if cr and cr[0] <= x <= cr[2] and cr[1] <= y <= cr[3]:  # the card beside a side strip
            if self.card_kind == "prompt":
                return self._prompt_btn(x - cr[0], cr[2] - cr[0])
            if self.card_kind == "meeting_card":
                return "meet_open"
            return None
        x0, y0, x1, y1 = self.capsule_rect()
        if not (y0 <= y <= y1 and x0 <= x <= x1):
            return None
        # u = distance along the capsule from its start: the left end, or on a vertical strip the bottom end
        # (the strip is the horizontal capsule turned counter-clockwise, so its right end is the top)
        if self.vertical():
            u, L = y1 - y, y1 - y0
        else:
            u, L = x - x0, x1 - x0
        if self.kind == "handsfree":
            if u <= 32 * s:
                return "cancel"
            if u >= L - 32 * s:
                return "stop"
        elif self.kind == "hover":
            if u >= L - (NOTES_BTN + 4) * s:
                return "meet_start"
        elif self.kind == "meeting":
            return "meet_stop" if u >= L - 34 * s else "meet_open"
        elif self.kind == "prompt" and not self.view.get("strip"):
            return self._prompt_btn(u, L)
        return None

    def _prompt_btn(self, u: float, L: float) -> str | None:
        s = self.s
        if u >= L - 34 * s:
            return "prompt_no"
        if u >= L - (34 + 6 + self._chip_w()) * s:
            return "prompt_yes"
        return None

    def _chip_w(self) -> float:
        v = self.card_view if self.card_kind == "prompt" and self.card_view else self.view
        chip = (v or {}).get("chip") or "Take notes"
        return font("notice", round(SPEC["type"]["notice"]["size"])).getlength(chip) + 20

    # ---- drawing ----
    def render(self, now: float) -> Image.Image:
        s = self.s
        i = self.inp
        out = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        vis = self.vis.value(now)
        if vis <= 0.004:
            return out
        cx, cy, w, h = self._main_geom()
        if w < 1 or h < 1:
            return out
        dx = self._shake(now) if self.kind == "error" and self.dock == "bottom" else 0.0
        mode = "drag" if i.dragging else "rest" if self.kind in ("rest", "hidden") else "active"
        pal = PAL[i.theme]
        fa = 1.0 if self.contrast else self.fill_a.value(now)
        # content is drawn only near either end of the turn (in the frame it belongs to)
        r = self.turn()
        ca = clamp(1 - min(r, 1 - r) * 5)
        self._piece(out, cx + dx, cy, w, h, mode, vis, fa, now, pal, self.vertical(), ca,
                    lambda layer, texts, geo: self._content(layer, texts, geo, now, pal), self.kind == "salute",
                    self.drag.v)
        # the card beside a vertical strip
        cg = self._card_geom()
        a = self.card_a.value(now)
        if cg is not None and a > 0.004:
            ccx, ccy, cw, ch = cg
            if self.card_kind == "error":
                ccx += self._shake(now)
            self._piece(out, ccx, ccy, cw, ch, "active", vis * a,
                        1.0 if self.contrast else SPEC["capsule"]["fill_alpha"]["active"], now, pal, False, 1.0,
                        lambda layer, texts, geo: self._card_content(layer, texts, geo, now, pal),
                        self.card_kind == "salute")
        return out

    def _shake(self, now: float) -> float:
        if self.reduced:
            return 0.0
        p = (now - self.t_kind) / 0.24
        return 4 * self.s * math.sin(2 * math.pi * 2 * p) * (1 - p) if p < 1 else 0.0

    def _piece(self, out, cx, cy, sw, sh, mode, vis, fa, now, pal, vertical, ca, content, sweep, zoom=1.0):
        """One capsule on screen (centre cx, cy; sw x sh window px): shadow, fill, content, text, contour. Drawn in its
        long-axis frame (along x across); a vertical one is then turned 90 degrees counter-clockwise (a lossless
        transpose, so the right end becomes the top and nothing is resampled)."""
        s = self.s
        # 1. shadow (cached, three-sliced), always in screen space so the key light stays below
        if not self.contrast:
            img, pad = self._shadow(sw, sh, mode)
            if vis < 1:
                img = _scale_alpha(img, vis)
            _paste(out, img, int(round(cx - sw / 2 - pad)), int(round(cy - sh / 2 - pad)))

        # 2. capsule region (screen px), and the frame it is drawn in
        X0, Y0 = int(math.floor(cx - sw / 2)) - 2, int(math.floor(cy - sh / 2)) - 2
        RW, RH = int(math.ceil(sw)) + 5, int(math.ceil(sh)) + 5
        ax, by = cx - sw / 2 - X0, cy - sh / 2 - Y0
        if vertical:
            rw, rh, w, h = RH, RW, sh, sw
            fx, fy = rw - by - sh, ax  # where the frame's capsule sits so the turn lands it on (ax, by)
        else:
            rw, rh, w, h = RW, RH, sw, sh
            fx, fy = ax, by
        ox, oy = fx * SS, fy * SS
        W3, H3 = rw * SS, rh * SS
        box = (ox, oy, ox + w * SS, oy + h * SS)
        rad = min(w, h) * SS / 2
        mask = Image.new("L", (W3, H3), 0)
        ImageDraw.Draw(mask).rounded_rectangle(_snap_box(box), radius=rad, fill=255)
        ink = (0, 0, 0) if self.contrast else pal["ink"]
        reg = Image.new("RGBA", (W3, H3), _c(ink, 1.0))
        reg.putalpha(mask.point(lambda v, a=fa: int(v * a)))

        texts: list = []
        if ca > 0.003:
            layer = Image.new("RGBA", (W3, H3), (0, 0, 0, 0))
            geo = {"cx": ox + w * SS / 2, "cy": oy + h * SS / 2, "w": w * SS, "h": h * SS,
                   "k": SS * s * zoom, "x0": ox, "x1": ox + w * SS}
            content(layer, texts, geo)
            if layer.getbbox():
                if ca < 1:
                    layer = _scale_alpha(layer, ca)
                layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
                reg.alpha_composite(layer)
        small = reg.reduce(SS)

        # 3. text at final resolution, clipped to the capsule
        if texts:
            tl = Image.new("RGBA", small.size, (0, 0, 0, 0))
            for fn in texts:
                fn(tl, (geo["cx"] / SS, geo["cy"] / SS), pal)
            if ca < 1:
                tl = _scale_alpha(tl, ca)
            tl.putalpha(ImageChops.multiply(tl.getchannel("A"), mask.reduce(SS)))
            small.alpha_composite(tl)

        # 4. the contour on top, inside the edge
        er, eg, eb, ea, ew = self.edge.value(now)
        if self.contrast:
            er, eg, eb, ea, ew = 255, 255, 255, 1.0, 2.0
        ring = Image.new("L", (W3, H3), 0)
        rd = ImageDraw.Draw(ring)
        rd.rounded_rectangle(_snap_box(box), radius=rad, fill=255)
        t = ew * SS * max(1.0, s)
        inner = (box[0] + t, box[1] + t, box[2] - t, box[3] - t)
        if inner[2] > inner[0] and inner[3] > inner[1]:
            rd.rounded_rectangle(_snap_box(inner), radius=max(0, rad - t), fill=0)
        ring = ring.point(lambda v, a=ea: int(v * a))
        if sweep:
            self._sweep(ring, box, rad, t, now)
        ring_rgba = Image.new("RGBA", (W3, H3), (int(er), int(eg), int(eb), 255))
        ring_rgba.putalpha(ring)
        small.alpha_composite(ring_rgba.reduce(SS))

        if vertical:
            small = small.transpose(Image.Transpose.ROTATE_90)
        if vis < 1:
            small = _scale_alpha(small, vis)
        _paste(out, small, X0, Y0)

    def _card_content(self, layer, texts, g, now, pal):
        """The card's words (and the call card's buttons): the old card fades out in 83 ms, the new one fades in
        after 40 ms, gated by its width like the main capsule."""
        if self.card_prev and now - self.t_card_prev < 0.1 and self.card_prev_view:
            p = (now - self.t_card_prev) / (MO["content"]["crossfade"]["out"] / 1000)
            if p < 1:
                self._draw_kind(self.card_prev, self.card_prev_view, layer, texts, g, now, pal, 1 - p)
        if self.card_kind:
            tw = self.card_view.get("w", 0)
            gate = clamp((self.cw.v - 0.8 * tw) / (0.2 * tw)) if tw else 1.0
            a = clamp((now - self.t_card - 0.04) / 0.083) * gate
            if a > 0.003:
                self._draw_kind(self.card_kind, self.card_view, layer, texts, g, now, pal, a)

    def _shadow(self, w: float, h: float, mode: str):
        """Shadow for a w x h capsule: a blurred circle of height h, built once per height, stretched (three-slice).
        A vertical capsule gets the same, stretched downward, each layer offset by its own y."""
        if h > w + 0.5:
            return self._shadow_v(w, h, mode)
        hi = max(2, int(round(h)))
        key = (hi, mode)
        layers = SPEC["capsule"]["shadow"][mode]
        if key not in self._shadow_cache:
            pad = int(max(l["blur"] + abs(l["y"]) for l in layers) * self.s) + 4
            size = (hi + 2 * pad, hi + 2 * pad)
            acc = Image.new("RGBA", size, (0, 0, 0, 0))
            for l in layers:
                m = Image.new("L", size, 0)
                dy = l["y"] * self.s
                ImageDraw.Draw(m).ellipse((pad, pad + dy, pad + hi - 1, pad + hi - 1 + dy),
                                          fill=int(255 * l["alpha"]))
                if l["blur"]:
                    m = m.filter(ImageFilter.GaussianBlur(l["blur"] * self.s / 2))
                one = Image.new("RGBA", size, (0, 0, 0, 255))
                one.putalpha(m)
                acc.alpha_composite(one)
            self._shadow_cache[key] = (acc, pad)
        acc, pad = self._shadow_cache[key]
        wi = max(hi, int(round(w)))
        half = pad + hi // 2
        total = wi + 2 * pad
        out = Image.new("RGBA", (total, acc.height), (0, 0, 0, 0))
        out.paste(acc.crop((0, 0, half, acc.height)), (0, 0))
        mid = total - 2 * half
        if mid > 0:
            out.paste(acc.crop((half, 0, half + 1, acc.height)).resize((mid, acc.height)), (half, 0))
        out.paste(acc.crop((acc.width - half, 0, acc.width, acc.height)), (total - half, 0))
        return out, pad

    def _shadow_v(self, w: float, h: float, mode: str):
        wi = max(2, int(round(w)))
        key = (wi, mode, "v")
        layers = SPEC["capsule"]["shadow"][mode]
        if key not in self._shadow_cache:
            pad = int(max(l["blur"] + abs(l["y"]) for l in layers) * self.s) + 4
            size = wi + 2 * pad
            circles = []
            for l in layers:
                m = Image.new("L", (size, size), 0)
                ImageDraw.Draw(m).ellipse((pad, pad, pad + wi - 1, pad + wi - 1), fill=int(255 * l["alpha"]))
                if l["blur"]:
                    m = m.filter(ImageFilter.GaussianBlur(l["blur"] * self.s / 2))
                circles.append((m, int(round(l["y"] * self.s))))
            self._shadow_cache[key] = (circles, pad)
        circles, pad = self._shadow_cache[key]
        size = wi + 2 * pad
        hi = max(wi, int(round(h)))
        half = pad + wi // 2
        total = hi + 2 * pad
        mid = total - 2 * half
        acc = Image.new("L", (size, total), 0)
        for m, dy in circles:
            one = Image.new("L", (size, total), 0)
            one.paste(m.crop((0, 0, size, half)), (0, dy))
            if mid > 0:
                one.paste(m.crop((0, half, size, half + 1)).resize((size, mid)), (0, half + dy))
            one.paste(m.crop((0, size - half, size, size)), (0, total - half + dy))
            acc = ImageChops.screen(acc, one)  # alpha "over" for black on black
        out = Image.new("RGBA", (size, total), (0, 0, 0, 255))
        out.putalpha(acc)
        return out, pad

    # ---- content ----
    def _gate(self, view: dict) -> float:
        tw = view.get("w", 0)
        if not tw:
            return 1.0
        return clamp((self.w.v - 0.8 * tw) / (0.2 * tw))

    def _content(self, layer, texts, g, now, pal):
        fade = MO["content"]["crossfade"]["out"] / 1000
        # outgoing content
        if self.prev and now - self.t_prev < 0.2 and self.prev not in ("rest", "hidden"):
            p = (now - self.t_prev) / fade
            if self.prev == "busy" and self.kind == "ok" and self.prev_view.get("theme") == "dictator":
                pe = (now - self.t_prev) / 0.167
                if pe < 1:
                    self._draw_kind("busy", self.prev_view, layer, texts, g, now, pal, 1 - pe * 0.3,
                                    exit_dx=64 * accel(pe))
            elif self.prev in ("hold", "handsfree") and self.kind == "busy":
                if self.prev == "handsfree" and p < 1:
                    self._buttons(layer, g, now, pal, 1 - p)
            elif self.prev == "hold" and self.kind == "handsfree":
                pass
            elif p < 1:
                self._draw_kind(self.prev, self.prev_view, layer, texts, g, now, pal, 1 - p)
        # incoming content
        k = self.kind
        if k in ("rest", "hidden"):
            return
        t = now - self.t_kind
        if k == "hover":
            a = clamp((t - 0.06) / 0.083)
        elif k == "hold":
            a = clamp((t - 0.05) / 0.083)
        elif k in ("handsfree", "busy"):
            a = 1.0
        else:
            a = clamp((t - (0.04 if self.prev not in ("rest", "hidden") else 0.06)) / 0.083)
        a *= self._gate(self.view)
        if a > 0.003:
            self._draw_kind(k, self.view, layer, texts, g, now, pal, a)

    def _draw_kind(self, k, view, layer, texts, g, now, pal, a, exit_dx=0.0):
        if view.get("glyph"):
            self._glyph(layer, g, now, pal, a, view)
        elif k == "hover" and view.get("strip"):  # side strip: notes button at the top, a grip at the bottom
            self._notes_btn(layer, g, pal, a)
            self._grip(layer, g, pal, a)
        elif k == "hover":
            texts.append(lambda tl, c, p, v=view, a=a: self._hint(tl, (c[0] - NOTES_BTN * self.s / 2, c[1]), p, v, a))
            self._notes_btn(layer, g, pal, a)
        elif k == "hint":  # the card beside a side strip
            texts.append(lambda tl, c, p, v=view, a=a: self._hint(tl, c, p, v, a))
        elif k == "meeting_card":
            texts.append(lambda tl, c, p, sp=view["spans"], a=a: self._spans_draw(tl, c, p, sp, a))
        elif k == "meeting":
            self._meeting(layer, texts, g, pal, a, view)
        elif k == "prompt":
            self._prompt(layer, texts, g, pal, a, view)
        elif k in ("hold", "handsfree"):
            hi = LB["max_h"]["handsfree" if k == "handsfree" else "hold"]
            hs = self.meter.heights(now, LB["min_h"], hi, still=self.reduced)
            self.last_heights = hs
            silent = self.meter.silent(now)
            self._bars(layer, g, hs, pal, a * (max(LB["silent_alpha"], 0.8) if silent else 1.0))  # dim a little, never "off"
            if k == "handsfree":
                bi = decel((now - self.btn_in) / 0.167)
                self._buttons(layer, g, now, pal, a * bi, 0.6 + 0.4 * bi)
        elif k == "busy":
            self._busy(layer, texts, g, now, pal, a, view, exit_dx)
        elif k == "ok":
            if view.get("theme") == "plain":
                self._check(layer, g, now, pal, a)
            else:
                texts.append(lambda tl, c, p, a=a: self._spans_draw(
                    tl, c, p, [("Aladeen!", "status_word", "accent")], a))
        elif k == "salute":
            self._salute(layer, texts, g, now, pal, a)
        elif k in ("notice", "cancel"):
            texts.append(lambda tl, c, p, sp=view["spans"], a=a: self._spans_draw(tl, c, p, sp, a))
        elif k == "error":
            sp = view["spans"]
            tw = self._spans_w(sp, self.s)
            total = (6 + 8) * self.s + tw
            left = g["cx"] - total * SS / 2
            r = 3 * self.s * SS
            ImageDraw.Draw(layer).ellipse((left, g["cy"] - r, left + 2 * r, g["cy"] + r), fill=_c(pal["error"], a))
            texts.append(lambda tl, c, p, sp=sp, a=a, off=(6 + 8) * self.s / 2: self._spans_draw(
                tl, (c[0] + off, c[1]), p, sp, a))

    def _bars(self, layer, g, hs, pal, a):
        d = ImageDraw.Draw(layer)
        k = g["k"]
        bw = LB["w"] * k
        x = g["cx"] - LB["group_w"] / 2 * k
        col = _c(pal["content"], a)
        for h in hs:
            hh = h * k
            d.rounded_rectangle((x, g["cy"] - hh / 2, x + bw, g["cy"] + hh / 2), radius=bw / 2, fill=col)
            x += LB["pitch"] * k

    def _buttons(self, layer, g, now, pal, a, sc=1.0):
        if a <= 0.003:
            return
        hf = ST["handsfree"]
        k = g["k"]
        hov = self.button_at(*self.inp.mouse) if self.inp.mouse is not None else None
        tmp = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(tmp)
        r = hf["cancel"]["d"] / 2 * k
        cy = g["cy"]
        # ✕ cancel
        cx = g["x0"] + (hf["cancel"]["inset"] + hf["cancel"]["d"] / 2) * k
        rr = r * sc * (hf["pressed_scale"] if self.inp.pressed == "cancel" else 1.0)
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr),
                  fill=_c((255, 255, 255), 0.14) if hov == "cancel" else _c(pal["raised"]))
        gc = _c(pal["content"] if hov == "cancel" else pal["content2"])
        q = 4 * k * sc
        lw = max(1, int(round(1.5 * k)))
        for (ax, ay, bx, by) in ((-q, -q, q, q), (q, -q, -q, q)):
            d.line((cx + ax, cy + ay, cx + bx, cy + by), fill=gc, width=lw)
            for px, py in ((cx + ax, cy + ay), (cx + bx, cy + by)):
                d.ellipse((px - lw / 2, py - lw / 2, px + lw / 2, py + lw / 2), fill=gc)
        # ■ stop
        sx = g["x1"] - (hf["stop"]["inset"] + hf["stop"]["d"] / 2) * k
        rr = r * sc * (hf["pressed_scale"] if self.inp.pressed == "stop" else 1.0)
        d.ellipse((sx - rr, cy - rr, sx + rr, cy + rr), fill=_c(pal["stop_hover"] if hov == "stop" else pal["stop"]))
        sq = 4 * k * sc
        d.rounded_rectangle((sx - sq, cy - sq, sx + sq, cy + sq), radius=2 * k * sc, fill=(255, 255, 255, 255))
        layer.alpha_composite(_scale_alpha(tmp, a))

    def _busy(self, layer, texts, g, now, pal, a, view, exit_dx=0.0):
        start = self.busy_since if self.busy_since is not None else self.t_prev
        t = now - start
        fail = self.kind == "error" and self.prev == "busy"  # it failed: the nose goes back round, no flame
        k = g["k"]
        long_ = view.get("long") and not view.get("strip")  # on a side the words go to the card
        gx = g["x0"] + (14 + 38) * k if long_ else g["cx"]
        geo = dict(g, cx=gx)
        from_bars = self.prev in ("hold", "handsfree") or exit_dx
        hs = None
        if t < 0.12 and self.prev in ("hold", "handsfree"):
            p = decel(t / 0.12)
            hs = [h + (LB["dot_h_transcribing"] - h) * p for h in self.collapse_from]
        if view.get("theme") == "dictator":
            dots_a = (1 - clamp((t - 0.12) / 0.12)) if self.prev in ("hold", "handsfree") else 0.0
            if dots_a > 0 and not exit_dx:
                self._bars(layer, geo, hs or [LB["dot_h_transcribing"]] * 13, pal, a * dots_a)
            ra = clamp((t - 0.12) / 0.167) if from_bars and not exit_dx else 1.0 if exit_dx else clamp(t / 0.167)
            if exit_dx:  # paste landed: always leave pointy (a quick one sharpens on the way out)
                sharp, flash = 1.0, (now - self.t_prev) if self.busy_len < SHARPEN_AT else -1.0
            elif fail:
                sharp, flash = 0.0, -1.0
            else:
                sharp = 1.0 if self.reduced and t >= SHARPEN_AT else decel((t - SHARPEN_AT) / 0.12)
                flash = t - (SHARPEN_AT - 0.04)
            self._rocket(layer, geo, now, a * ra, 0.85 + 0.15 * decel(ra), exit_dx, sharp, flash, fail)
        else:
            if hs is not None:
                self._bars(layer, geo, hs, pal, a)
            else:
                self._shimmer(layer, geo, now, pal, a)
        if long_:
            txt = ST["busy"]["long"]["text"]

            def draw(tl, c, p, a=a, txt=txt):
                f = font("still_transcribing", round(SPEC["type"]["still_transcribing"]["size"] * self.s))
                x = round(g["x0"] / SS + (14 + 76 + 8) * self.s)
                self._text_at(tl, x, c[1], txt, f, _c(p["content2"], a))
            texts.append(draw)

    def _shimmer(self, layer, g, now, pal, a):
        sh = SPEC["shimmer"]
        period = (sh["cross_ms"] + sh["gap_ms"]) / 1000
        p = (now % period) / (sh["cross_ms"] / 1000)
        c = sh["c_from"] + (sh["c_to"] - sh["c_from"]) * clamp(p) if p <= 1 else 1e9
        d = ImageDraw.Draw(layer)
        k = g["k"]
        bw = LB["w"] * k
        x = g["cx"] - LB["group_w"] / 2 * k
        for i in range(13):
            gg = 0.0 if self.reduced else math.exp(-0.5 * ((i - c) / sh["sigma"]) ** 2)
            al = 0.7 if self.reduced else 0.35 + 0.65 * gg
            hh = (3 + gg) * k
            d.rounded_rectangle((x, g["cy"] - hh / 2, x + bw, g["cy"] + hh / 2), radius=bw / 2,
                                fill=_c(pal["content"], a * al))
            x += LB["pitch"] * k

    def _rocket(self, layer, g, now, a, sc=1.0, exit_dx=0.0, sharp=1.0, flash=-1.0, fail=False):
        if a <= 0.003:
            return
        rk = SPEC["rocket"]
        k0 = g["k"]
        k = k0 * sc
        bob = 0.0 if self.reduced else math.sin(2 * math.pi * now / 1.3) * 1.0
        ox = g["cx"] + (2 + exit_dx) * k0
        oy = g["cy"] + bob * k0
        tmp = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(tmp)

        def P(x, y):
            return ox + x * k, oy + y * k
        # speed lines (behind; the world moves, not the rocket)
        if not self.reduced and not exit_dx:
            sl = rk["speed_lines"]
            for L, y, x0 in zip(sl["len"], sl["y"], sl["start_x"]):
                x = (x0 - sl["speed_px_s"] * now + 38) % 76 - 38
                edge = clamp((x + 38) / 10) * clamp((38 - (x + L)) / 10)
                for j in range(6):
                    fa = (1 - j / 6) * sl["alpha"] * edge
                    xa, xb = x + L * j / 6, x + L * (j + 1) / 6
                    yy = g["cy"] + y * k0
                    d.line((g["cx"] + xa * k0, yy, g["cx"] + xb * k0, yy), fill=_c((245, 243, 236), fa),
                           width=max(1, int(round(k0))))
        # flame (behind the fins)
        n = 0.0 if self.reduced else (math.sin(2 * math.pi * 8.7 * now) + math.sin(2 * math.pi * 13.1 * now + 1.3)) / 2
        if sharp < 1:  # still round: a sputtering little flame (it will not fly like that)
            sp = 0.0 if self.reduced else abs(math.sin(2 * math.pi * 5.3 * now)) * (0.5 + 0.5 * abs(n))
            L = (3 + 2.5 * sp) + (7 + 2 * n - 3 - 2.5 * sp) * sharp
        else:
            L = 7 + 2 * n
        if fail:
            L = 0.0
        for scl, col in ((1.0, ROCKET["flame"]), (rk["flame"]["inner"]["scale"], ROCKET["flame_in"])):
            if L <= 0.5:
                break
            pts = _teardrop(rk["flame"]["nozzle_x"], rk["flame"]["half_w"] * scl, L * scl)
            d.polygon([P(x, y) for x, y in pts], fill=_c(col))
        # fins (behind the body), tips softened
        lw = rk["fins"]["stroke_w"] * k
        for sgn in (1, -1):
            pts = [P(x, y * sgn) for x, y in rk["fins"]["top"]]
            d.polygon(pts, fill=_c(ROCKET["red"]))
            d.line(pts + [pts[0]], fill=_c(ROCKET["red"]), width=max(1, int(round(lw))), joint="curve")
            for px, py in pts:
                d.ellipse((px - lw / 2, py - lw / 2, px + lw / 2, py + lw / 2), fill=_c(ROCKET["red"]))
        # body: rear corners r 2, square front hidden under the nose
        x0b, y0b = P(-9, -4.5)
        x1b, y1b = P(5, 4.5)
        d.rounded_rectangle((x0b, y0b, x1b, y1b), radius=2 * k, fill=_c(ROCKET["body"]))
        d.rectangle((P(1, 0)[0], y0b, x1b, y1b), fill=_c(ROCKET["body"]))
        # nose: starts as the engineer's round dome, gets sharpened to the point the leader ordered
        d.polygon([P(x, y) for x, y in nose_points(sharp)], fill=_c(ROCKET["red"]))
        # porthole with a thin ring
        pc = P(0, 0)
        pr = rk["porthole"]["r"] * k
        rw = rk["porthole"]["ring"]["width"] * k
        d.ellipse((pc[0] - pr - rw, pc[1] - pr - rw, pc[0] + pr + rw, pc[1] + pr + rw), fill=_c(ROCKET["ring"]))
        d.ellipse((pc[0] - pr, pc[1] - pr, pc[0] + pr, pc[1] + pr), fill=_c(ROCKET["port"]))
        # the moment it turns pointy: a small gold four-point glint at the tip
        if 0 <= flash < 0.22 and not self.reduced:
            q = flash / 0.22
            tx, ty = P(5 + 4.5 + 4.5 * min(1.0, sharp), 0)
            R = (2.5 + 4.5 * decel(q)) * k
            ga = (1 - q) ** 1.5
            col = _c(PAL["dictator"]["accent_bright"], ga)
            w = 0.9 * k
            d.polygon([(tx, ty - R), (tx + w, ty - w), (tx + R, ty), (tx + w, ty + w), (tx, ty + R), (tx - w, ty + w),
                       (tx - R, ty), (tx - w, ty - w)], fill=col)
        layer.alpha_composite(_scale_alpha(tmp, a))

    def _check(self, layer, g, now, pal, a, upright=False):
        ck = ST["ok"]["plain"]["check"]
        pts = [(-5, 0.2), (-1.7, 3.5), (5, -3.3)]
        if upright:  # drawn on a strip that is turned counter-clockwise afterwards: pre-turn it clockwise
            pts = [(-y, x) for x, y in pts]
        p = clamp((now - self.t_kind) / 0.15)
        segs = [math.dist(pts[0], pts[1]), math.dist(pts[1], pts[2])]
        L = sum(segs) * decel(p)
        out = [pts[0]]
        for (ax, ay), (bx, by), sl in zip(pts, pts[1:], segs):
            if L <= 0:
                break
            f = min(1.0, L / sl)
            out.append((ax + (bx - ax) * f, ay + (by - ay) * f))
            L -= sl
        k = g["k"]
        xy = [(g["cx"] + x * k, g["cy"] + y * k) for x, y in out]
        lw = max(1, int(round(ck["stroke"] * k)))
        col = _c(pal["content"], a)
        d = ImageDraw.Draw(layer)
        if len(xy) > 1:
            d.line(xy, fill=col, width=lw, joint="curve")
        for px, py in (xy[0], xy[-1]):
            d.ellipse((px - lw / 2, py - lw / 2, px + lw / 2, py + lw / 2), fill=col)

    def _salute(self, layer, texts, g, now, pal, a):
        t = now - self.t_kind
        sp = [("Aladeen! Aladeen!", "status_word", "accent")]
        tw = self._spans_w(sp, self.s)
        total = (6 + 8) * self.s + tw
        left = g["cx"] - total * SS / 2
        pulse = 1.0
        if t < 0.6 and not self.reduced:
            q = (t % 0.3) / 0.3
            pulse = 1 + 0.35 * (0.5 - 0.5 * math.cos(2 * math.pi * q))
        r = 3 * self.s * SS * pulse
        cxd = left + 3 * self.s * SS
        ImageDraw.Draw(layer).ellipse((cxd - r, g["cy"] - r, cxd + r, g["cy"] + r),
                                      fill=_c(PAL["dictator"]["accent"], a))
        texts.append(lambda tl, c, p, a=a, off=(6 + 8) * self.s / 2: self._spans_draw(
            tl, (c[0] + off, c[1]), p, sp, a))

    def _sweep(self, ring, box, r, t, now):
        """The salute's bright highlight travelling once round the outline (700 ms), measured along the path."""
        p = (now - self.t_kind) / 0.7
        if p >= 1 or self.reduced:
            return
        x0, y0, x1, y1 = box
        straight = max(0.0, (x1 - x0) - 2 * r)
        per = 2 * straight + 2 * math.pi * r
        centre = (per * p + straight / 2) % per  # starts top centre, clockwise

        def pt(sv):
            sv %= per
            if sv < straight:
                return x0 + r + sv, y0 + t / 2
            sv -= straight
            if sv < math.pi * r:
                ang = -math.pi / 2 + sv / r
                return x1 - r + (r - t / 2) * math.cos(ang), (y0 + y1) / 2 + (r - t / 2) * math.sin(ang)
            sv -= math.pi * r
            if sv < straight:
                return x1 - r - sv, y1 - t / 2
            sv -= straight
            ang = math.pi / 2 + sv / r
            return x0 + r + (r - t / 2) * math.cos(ang), (y0 + y1) / 2 + (r - t / 2) * math.sin(ang)
        d = ImageDraw.Draw(ring)
        for ln in (40, 24, 10):
            half = ln / 360 * per / 2
            pts = [pt(centre - half + j * (2 * half) / 12) for j in range(13)]
            d.line(pts, fill=255, width=max(1, int(round(t * 1.2))), joint="curve")

    # ---- text (final resolution, whole pixels) ----
    def _hov(self) -> str | None:
        return self.button_at(*self.inp.mouse) if self.inp.mouse is not None else None

    def _notes_btn(self, layer, g, pal, a):
        """Hover: a round button at the right end that starts meeting notes (a red record dot)."""
        k = g["k"]
        d = ImageDraw.Draw(layer)
        cx, cy, r = g["x1"] - (4 + 11) * k, g["cy"], 10 * k
        hov = self._hov() == "meet_start"
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_c((255, 255, 255), 0.16 * a) if hov else _c(pal["raised"], a))
        rr = 3.6 * k
        d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=_c(REC_RED, a))

    def _glyph(self, layer, g, now, pal, a, view):
        """The small sign on a side strip while its words show in the card: gold dot (ok, salute), check (plain ok),
        dot (notice), cross (cancel), red dot (error), record dot (call card)."""
        k = g["k"]
        d = ImageDraw.Draw(layer)
        cx, cy = g["cx"], g["cy"]
        kind = view["glyph"]
        if kind == "ok" and view.get("theme") == "plain":
            self._check(layer, g, now, pal, a, upright=True)
            return
        if kind in ("ok", "salute"):
            r = 3.5 * k
            t = now - self.t_kind
            if kind == "salute" and t < 0.6 and not self.reduced:
                r *= 1 + 0.35 * (0.5 - 0.5 * math.cos(2 * math.pi * ((t % 0.3) / 0.3)))
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_c(PAL["dictator"]["accent"] if view.get("theme") ==
                                                                "dictator" else pal["content"], a))
        elif kind == "cancel":
            q, lw = 4 * k, max(1, int(round(1.5 * k)))
            for (ax, ay, bx, by) in ((-q, -q, q, q), (q, -q, -q, q)):
                d.line((cx + ax, cy + ay, cx + bx, cy + by), fill=_c(pal["content2"], a), width=lw)
        elif kind == "error":
            r = 3.5 * k
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_c(pal["error"], a))
        elif kind == "prompt":
            r, rr = 10 * k, 3.6 * k
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_c(pal["raised"], a))
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=_c(REC_RED, a))
        else:  # notice
            r = 3 * k
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_c(pal["content2"], a))

    def _grip(self, layer, g, pal, a):
        """Three short strokes at the strip's lower end (they read as a grip once the strip is turned upright)."""
        k = g["k"]
        d = ImageDraw.Draw(layer)
        x = g["x0"] + 13 * k
        for j in (-1, 0, 1):
            xx = x + j * 4 * k
            d.rounded_rectangle((xx - 0.75 * k, g["cy"] - 5 * k, xx + 0.75 * k, g["cy"] + 5 * k), radius=0.75 * k,
                                fill=_c(pal["content2"], a * 0.8))

    def _meeting(self, layer, texts, g, pal, a, view):
        """Notes are on: a red dot (blinks once a second), "Notes 12:34", and a stop button. Never hidden. On a side
        strip only the dot and the stop button; the time is in the card."""
        k = g["k"]
        d = ImageDraw.Draw(layer)
        x = g["x0"] + 14 * k
        r = 4 * k
        d.ellipse((x, g["cy"] - r, x + 2 * r, g["cy"] + r), fill=_c(REC_RED, a * (1.0 if view.get("blink") else 0.45)))
        hov = self._hov()
        sx = g["x1"] - (6 + 12) * k
        rr = 12 * k * (ST["handsfree"]["pressed_scale"] if self.inp.pressed == "meet_stop" else 1.0)
        d.ellipse((sx - rr, g["cy"] - rr, sx + rr, g["cy"] + rr),
                  fill=_c(pal["stop_hover"] if hov == "meet_stop" else pal["stop"], a))
        sq = 4 * k
        d.rounded_rectangle((sx - sq, g["cy"] - sq, sx + sq, g["cy"] + sq), radius=2 * k, fill=_c((255, 255, 255), a))
        if view.get("strip"):
            return
        s = self.s
        texts.append(lambda tl, c, p, lab=view["label"], a=a, x0=g["x0"] / SS: self._text_at(
            tl, round(x0 + (14 + 8 + 8) * s), c[1], lab, font("notice", round(SPEC["type"]["notice"]["size"] * s)),
            _c(p["content"], a)))

    def _prompt(self, layer, texts, g, pal, a, view):
        """A call app is using the mic: "Call in Zoom: take notes?" [Take notes] [x]. Nothing starts by itself."""
        k = g["k"]
        s = self.s
        d = ImageDraw.Draw(layer)
        hov = self._hov()
        # x (not now)
        cx = g["x1"] - (6 + 12) * k
        r = 12 * k
        d.ellipse((cx - r, g["cy"] - r, cx + r, g["cy"] + r),
                  fill=_c((255, 255, 255), 0.14 * a) if hov == "prompt_no" else _c(pal["raised"], a))
        q = 4 * k
        lw = max(1, int(round(1.5 * k)))
        gc = _c(pal["content"] if hov == "prompt_no" else pal["content2"], a)
        for (ax, ay, bx, by) in ((-q, -q, q, q), (q, -q, -q, q)):
            d.line((cx + ax, g["cy"] + ay, cx + bx, g["cy"] + by), fill=gc, width=lw)
        # [Take notes] chip
        cw = self._chip_w() * k
        x1 = g["x1"] - (6 + 24 + 6) * k
        x0 = x1 - cw
        hh = 11 * k
        acc = pal["accent"] if self.inp.theme == "dictator" else pal["content"]
        d.rounded_rectangle((x0, g["cy"] - hh, x1, g["cy"] + hh), radius=hh,
                            fill=_c(acc, a * (1.0 if hov == "prompt_yes" else 0.88)))
        f = font("notice", round(SPEC["type"]["notice"]["size"] * s))
        chip = view.get("chip") or "Take notes"
        texts.append(lambda tl, c, p, a=a, x0=x0 / SS, cw=cw / SS, chip=chip: self._text_at(
            tl, round(x0 + (cw - f.getlength(chip)) / 2), c[1], chip, f, _c(p["ink"], a)))
        texts.append(lambda tl, c, p, a=a, gx=g["x0"] / SS, q=view["q"]: self._text_at(
            tl, round(gx + 14 * s), c[1], q, f, _c(p["content"], a)))

    def _text_at(self, tl, x, cy, txt, f, fill):
        cap = -f.getbbox("H", anchor="ls")[1]
        base = int(round(cy + cap / 2))
        layer = Image.new("RGBA", tl.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((int(round(x)), base), txt, font=f, fill=fill[:3] + (255,), anchor="ls")
        tl.alpha_composite(_scale_alpha(layer, fill[3] / 255))

    def _spans_draw(self, tl, c, pal, spans, a):
        s = self.s
        fs = [font(role, round(SPEC["type"][role]["size"] * s)) for _, role, _ in spans]
        widths = [f.getlength(t) for f, (t, _, _) in zip(fs, spans)]
        x = c[0] - sum(widths) / 2
        for f, (t, role, colr), wdt in zip(fs, spans, widths):
            self._text_at(tl, x, c[1], t, f, _c(pal[colr], a))
            x += wdt

    def _hint(self, tl, c, pal, view, a):
        s = self.s
        hv = ST["hover"]
        f = font("hint", round(SPEC["type"]["hint"]["size"] * s))
        fk = font("keycap", round(SPEC["type"]["keycap"]["size"] * s))
        key = view.get("key", "Right Alt")
        w1, w2, wk = f.getlength("Hold"), f.getlength("to dictate"), fk.getlength(key)
        chip_w = round(wk + 2 * hv["chip"]["pad_x"] * s)
        gap = hv["gap"] * s
        total = w1 + gap + chip_w + gap + w2
        x = round(c[0] - total / 2)
        self._text_at(tl, x, c[1], "Hold", f, _c(pal["content2"], a))
        x = round(x + w1 + gap)
        ch = round(hv["chip"]["h"] * s)
        top = round(c[1] - ch / 2)
        cl = Image.new("RGBA", tl.size, (0, 0, 0, 0))
        ImageDraw.Draw(cl).rounded_rectangle((x, top, x + chip_w - 1, top + ch - 1),
                                             radius=hv["chip"]["radius"] * s, fill=_c(pal["raised"]))
        tl.alpha_composite(_scale_alpha(cl, a))
        self._text_at(tl, x + (chip_w - wk) / 2, c[1], key, fk, _c(pal["content"], a))
        x = round(x + chip_w + gap)
        self._text_at(tl, x, c[1], "to dictate", f, _c(pal["content2"], a))

    # ---- stills ----
    @classmethod
    def still(cls, kind: str, theme: str = "dictator", scale: float = 1.0, t: float = 1.0,
              note: str = "", level: float = 0.06, dock: str = "bottom", bar_out: list | None = None) -> Image.Image:
        """A settled frame of one state on a dock, for docs and tests (no window needed). bar_out, if given, gets
        the Bar appended (for hit tests on the same frame)."""
        b = cls(scale, dock=dock)
        if bar_out is not None:
            bar_out.append(b)
        i = Inputs(theme=theme)
        if kind == "busy_long":  # "Still transcribing" (6 s in)
            kind, t = "busy@6.5", 6.5
        now = 100.0
        pre: Inputs | None = None
        if kind == "hover":
            i.hover = True
        elif kind in ("hold", "handsfree"):
            i.state = kind
        elif kind == "busy":
            pre = Inputs(theme=theme, state="hold", level=level)
            i.state = "busy"
        elif kind == "ok":
            i.note, i.kind = ("Aladeen!" if theme == "dictator" else "Done"), "ok"
        elif kind == "salute":
            i.note, i.kind = "Aladeen! Aladeen!", "salute"
        elif kind == "error":
            i.note, i.kind = note or (("Aladeen! " if theme == "dictator" else "") + "Mic is silent: muted?"), "error"
        elif kind == "notice":
            i.note = note or "Offline: local model"
        elif kind == "cancel":
            i.note, i.kind = "Cancelled", "cancel"
        elif kind == "meeting":
            i.meeting = 754.0
        elif kind == "prompt":
            i.prompt = note or "Zoom"
        elif kind.startswith("busy@"):  # busy@0.2: the rocket that many seconds in (round, flash, pointy)
            pre = Inputs(theme=theme, state="hold", level=level)
            i.state = "busy"
            t = float(kind.split("@", 1)[1])
        if pre is not None:
            for _ in range(40):
                b.update(pre, now)
                now += 0.016
        for _ in range(int(t / 0.016) + 1):
            if kind in ("hold", "handsfree"):
                i.level = level * (0.6 + 0.4 * math.sin(now * 9))
            b.update(i, now)
            now += 0.016
        return b.render(now)


NOTES_BTN = 26          # epx the hover capsule grows for its notes button
REC_RED = (232, 72, 60)
SHARPEN_AT = 0.45        # s into transcribing when the round nose is sharpened to a point


def clock_label(secs: float) -> str:
    s = max(0, int(secs))
    h, m, x = s // 3600, (s % 3600) // 60, s % 60
    return f"{h}:{m:02d}:{x:02d}" if h else f"{m}:{x:02d}"


def nose_points(sharp: float, n: int = 24) -> list[tuple[float, float]]:
    """The nose outline, from (5, -4.5) round the front to (5, 4.5). sharp 0 = the half-circle dome (centre (5, 0),
    r 4.5); 1 = a point at (14, 0). In between, each point slides from the dome to the cone."""
    pts = [(5.0, -4.5)]
    for j in range(n + 1):
        t = j / n
        ang = -math.pi / 2 + math.pi * t
        dome = (5 + 4.5 * math.cos(ang), 4.5 * math.sin(ang))
        u = 2 * t if t <= 0.5 else 2 * (1 - t)  # 0 at the base corners, 1 at the tip
        cone = (5 + 9.0 * u, -4.5 * (1 - u) if t <= 0.5 else 4.5 * (1 - u))
        pts.append((dome[0] + (cone[0] - dome[0]) * sharp, dome[1] + (cone[1] - dome[1]) * sharp))
    pts.append((5.0, 4.5))
    return pts


def _snap_box(b):
    return b[0], b[1], b[2] - 1, b[3] - 1


def _paste(dst: Image.Image, img: Image.Image, x: int, y: int) -> None:
    """alpha_composite that also takes a negative destination (the part outside is cut off)."""
    if x < 0 or y < 0:
        cx, cy = max(0, -x), max(0, -y)
        if cx >= img.width or cy >= img.height:
            return
        img = img.crop((cx, cy, img.width, img.height))
        x, y = max(0, x), max(0, y)
    if x >= dst.width or y >= dst.height:
        return
    dst.alpha_composite(img, (x, y))


def _scale_alpha(img: Image.Image, a: float) -> Image.Image:
    if a >= 0.999:
        return img
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda v, a=a: int(v * a)))
    return out


def _teardrop(x0, hw, L):
    """Flame teardrop from bar-spec.json: two cubic curves from the nozzle back to the tip."""
    def cubic(p0, p1, p2, p3, n=10):
        return [((1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t ** 2 * p2[0] + t ** 3 * p3[0],
                 (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t ** 2 * p2[1] + t ** 3 * p3[1])
                for t in (j / n for j in range(n + 1))]
    a = cubic((x0, -hw), (x0 - 0.45 * L, -hw), (x0 - 0.8 * L, -0.45 * hw), (x0 - L, 0))
    b = cubic((x0 - L, 0), (x0 - 0.8 * L, 0.45 * hw), (x0 - 0.45 * L, hw), (x0, hw))
    return a + b[1:]


def reduced_motion() -> bool:
    v = ctypes.c_int(1)
    try:
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(v), 0)  # SPI_GETCLIENTAREAANIMATION
    except Exception:
        return False
    return not v.value


def high_contrast() -> bool:
    class HC(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("dwFlags", wt.DWORD), ("lpszDefaultScheme", wt.LPWSTR)]
    hc = HC(ctypes.sizeof(HC), 0, None)
    try:
        ctypes.windll.user32.SystemParametersInfoW(0x0042, ctypes.sizeof(HC), ctypes.byref(hc), 0)
    except Exception:
        return False
    return bool(hc.dwFlags & 1)


# ---------------------------------------------------------------- layered window plumbing

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE,
                                   wt.DWORD]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]
user32.GetDC.restype = wt.HDC
user32.GetDC.argtypes = [wt.HWND]
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE), wt.HDC,
                                       ctypes.POINTER(wt.POINT), wt.COLORREF, ctypes.POINTER(BLENDFUNCTION), wt.DWORD]


class Layered:
    """Push RGBA frames to a WS_EX_LAYERED window with per-pixel alpha. One DIB section for the window's life."""

    def __init__(self, hwnd: int, w: int, h: int):
        self.hwnd, self.w, self.h = hwnd, w, h
        screen = user32.GetDC(None)
        self.mem = gdi32.CreateCompatibleDC(screen)
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        self.bits = ctypes.c_void_p()
        self.bmp = gdi32.CreateDIBSection(screen, ctypes.byref(bi), 0, ctypes.byref(self.bits), None, 0)
        self.old = gdi32.SelectObject(self.mem, self.bmp)
        user32.ReleaseDC(None, screen)

    def push(self, img: Image.Image, x: int, y: int) -> None:
        data = img.convert("RGBa").tobytes("raw", "BGRa")  # premultiplied, as UpdateLayeredWindow wants
        ctypes.memmove(self.bits, data, len(data))
        screen = user32.GetDC(None)
        pt, size, src = wt.POINT(x, y), wt.SIZE(self.w, self.h), wt.POINT(0, 0)
        blend = BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, AC_SRC_ALPHA
        user32.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(pt), ctypes.byref(size), self.mem,
                                   ctypes.byref(src), 0, ctypes.byref(blend), 2)  # ULW_ALPHA
        user32.ReleaseDC(None, screen)

    def close(self) -> None:
        gdi32.SelectObject(self.mem, self.old)
        gdi32.DeleteObject(self.bmp)
        gdi32.DeleteDC(self.mem)
