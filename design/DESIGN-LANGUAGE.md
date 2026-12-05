# Dictator: design language

Written 2026-11-27 23:30 IST. Scope: the on-screen bar (an early build of it looked "8-bit"), the two palettes, type,
motion, sound, the logo, and short guidance for the tray icon and main window. Every number is in effective pixels
(epx) at 100% display scale unless marked; multiply by the monitor's scale factor at draw time.

Build target, fixed: Python on Windows, the bar drawn with Pillow at 3x supersampling and pushed to a per-pixel-alpha
layered window with `UpdateLayeredWindow` at 60 fps, no GPU. Section 9 says how to stay inside that budget.

What is fact and what is a design call: anything cited to a source in section 12 is what that source says. The sizes,
colours and timings of the bar are this project's own design decisions.

---

## 1. Principles

1. **The bar is an instrument, not a window.** It answers one question at a glance (am I being heard, is it working,
   did it land) and otherwise stays out of the way. The best version of it is one you forget is there.
2. **Respond inside one frame.** Key down changes the bar in the same 16 ms. Smoothness comes from time-based motion,
   never from waiting.
3. **One shape, always.** A black capsule that changes size. It never changes colour to shout, never swaps to a
   different widget. Size, content and a 1 px edge carry all state: one object that morphs.
4. **Every edge anti-aliased, every position snapped.** Shapes are supersampled; text and 1 px strokes sit on whole
   device pixels. This is the whole difference between "8-bit" and "smooth".
5. **Motion has a job.** Expanding means listening, a moving level means it hears you, a travelling highlight means
   working. Nothing loops for decoration, nothing bounces unless it is the salute.
6. **The joke is seasoning.** The dictator theme is one word, one small rocket, one colour of gold. The plain theme is
   the same bar with the seasoning removed, not a second design.
7. **Native to Windows.** Windows 11 curves, durations, radii, type and icons, so it looks like it shipped with the PC.

---

## 2. What a good dictation bar does

What we hold the bar to, in our own words:

- **Always there, never in the way.** A small shape at the bottom of the screen that shows resting, recording and
  processing; white moving bars on a dark capsule; it sits above the taskbar and leaves a gap for an auto-hide one.
  It can be set to appear only while speaking (`pill_always: false`).
- **Responsive before decorative.** The bar reacts to the key in the same frame. Partial words are not streamed: the
  clean-up rewrites the sentence after you stop, so there is nothing honest to show mid-speech.
- **Honest about the microphone.** The start sound plays only once the mic is really recording; a still, dim meter
  means "I can't hear you"; a no-audio warning names the microphone.
- **Easy to get out of.** Hands-free shows **✕** (cancel) and **■** (stop), Esc cancels, and a right-click at rest
  offers "Hide for 1 hour".
- **Sounds are optional.** Short cues with a volume setting and an Off switch.
- **The window is a scoreboard and a notebook.** Home counts words, time saved, words per minute, a streak and top
  apps; Notes is newest first with search; Transcribe is a drop zone and a queue.
- **Native to Windows 11 (Fluent).** Curves and durations (section 6), 8 px radius for transient surfaces and 4 px for
  controls and bars, 1 px contour on every elevated surface with a shadow that grows with elevation, Segoe UI Variable
  with a 12 px Regular / 14 px Semibold legibility floor, sentence case, Semibold instead of Bold. Acrylic is for
  transient flyouts, Mica for app windows (none on the bar, see 9.6).
- **Springs for size and position.** They keep position and velocity continuous, so an interrupted animation still
  looks right. Apple's spring guidance: bounce 0 is the general-purpose spring, 0.15 is brisk, 0.3 is noticeably
  bouncy, above about 0.4 is too much for UI.

What makes a bar like this feel premium, in order of weight: (1) latency, the indicator moves before you finish
thinking about it; (2) sub-pixel-smooth edges and consistent radii; (3) motion that keeps velocity through
interruptions; (4) a level meter with fast attack and slow release, so it tracks speech but never flickers;
(5) restraint, one dark shape, white content, one accent; (6) quiet, short sound cues that can be turned off.

---

## 3. Palettes

Both palettes use the same roles, so the renderer reads a palette dict and nothing else changes.

| Role | Dictator | Plain | Used for |
|---|---|---|---|
| `ink` (bar fill) | `#0B0F0D` | `#111113` | capsule body, alpha 0.94 active, 0.72 resting |
| `raised` | `#1A221E` | `#1E1E21` | cancel button, keycap chip, main-window cards |
| `edge` | `#FFFFFF` at 12% | `#FFFFFF` at 12% | 1 px inner contour of the capsule |
| `content` | `#F5F3EC` (glove white) | `#F4F4F5` | level bars, icons, primary text |
| `content-2` | `#A9B0AB` | `#A6A6AD` | hint text, secondary text |
| `accent` | `#E3B341` (braid gold) | Windows accent colour, fallback `#4CC2FF` | success word, salute edge, selected nav item |
| `accent-deep` | `#B8862B` | accent at 70% | gold on light backgrounds, shimmer tail |
| `stop` | `#E5484D` | `#E5484D` | ■ stop button, recording dot in tray |
| `error` | `#FF6B5E` | `#FF6B6B` | error dot and error edge (edge at 55%) |
| `brand` | `#0F5A45` (republic green) | none | logo tile, main-window header strip, rank badge |
| `rocket` | body `#F4EEDD`, nose and fins `#D8432F`, porthole `#2B6F9E`, flame `#E3B341` to `#F08A2E` | not used | transcribing glyph |

Rules:
- The bar is dark in both Windows light and dark mode. The 12% white contour
  keeps it visible on a black wallpaper; the shadow keeps it visible on a white one.
- Gold appears only for a word that means "done" or for the salute. Never gold level bars, never a gold resting bar.
- Red means only two things: the stop button and an error. Recording itself is white, not red.
- All text pairs clear 4.5:1 on `ink`. Do not put `content-2` on `raised` below 12 px.

---

## 4. Typography

| Use | Face | Size / line | Weight | Colour |
|---|---|---|---|---|
| Bar hint ("Hold Right Alt to dictate") | Segoe UI Variable, Small optical size | 12 / 16 | Regular 400 | `content-2` |
| Bar notice and error | Segoe UI Variable, Text | 13 / 16 | Regular 400 | `content` |
| Bar status word ("Aladeen!") | Segoe UI Variable, Text | 13 / 16 | Semibold 600 | `accent` |
| Keycap chip in the hint | Segoe UI Variable, Small | 11 / 14 | Semibold 600 | `content` on `raised` |
| Main window body / strong | Segoe UI Variable, Text | 14 / 20 | 400 / 600 | Windows ramp |
| Main window caption | Segoe UI Variable, Small | 12 / 16 | 400 | Windows ramp |
| Main window page title | Segoe UI Variable, Display | 28 / 36 | Semibold 600 | Windows ramp |
| Big numbers on Home | Segoe UI Variable, Display | 40 / 52 | Semibold 600 | Windows ramp |
| Rank title and wordmark, dictator theme only | **League Gothic** (OFL), capitals, tracking +40 | 20 to 40 | Regular | `accent` |

- Segoe UI Variable is the Windows 11 system face and the right answer for a system-level overlay; it is not being
  chosen as a web default. It is read from `C:\Windows\Fonts\SegUIVar.ttf` at run time and never copied into the repo.
  Fallback when missing (Windows 10): `segoeui.ttf` and `seguisb.ttf`.
- In Pillow the named instances on this PC are `Regular Small`, `Semibold Small`, `Regular` (the Text cut),
  `Semibold Text`, `Regular Display`, `Semibold Display` (checked 2026-11-27 with Pillow 12.3.0:
  `font.set_variation_by_name(b"Semibold Text")`). Axes: Weight 300 to 700, Optical size 5 to 36.
- League Gothic is from the owner's vetted font list (a decree-poster condensed gothic).
  It is the one "costume" face and the plain theme never loads it. No Inter, no mono-as-decoration, per that file.
- Sentence case everywhere. No bold, no italic. Numbers in notices use tabular spacing only if they tick.
- Measured widths at 100% (for sizing): hint 128 px; "Aladeen!" 53 px; "Aladeen! Aladeen!" 110 px;
  "Aladeen! Mic is silent: muted?" 173 px; the longest rare line (42 characters) 265 px.

---

## 5. The bar: exact spec

### 5.1 Shared construction

- **Window:** one layered window, 408 x 88 epx, `WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST`.
  The capsule lives inside it with 24 epx of room on every side for shadow and the drag scale-up.
- **Anchor:** bottom centre of the capsule. The bottom edge sits **10 epx above the work area's bottom edge** (above the
  taskbar) and never moves; the bar grows upward and outward. A saved `pill_pos` moves the anchor, not the rule.
- **Shape:** a capsule, radius = height / 2, in every state. Radius animates with height, so it never shows a
  rounded-rectangle moment. (Fluent's 8 px / 4 px radii apply to the main window and its controls, not to the bar.)
- **Fill:** `ink` at alpha 0.94 (0.72 resting). Flat, no gradient, no gloss.
- **Contour:** 1 device pixel, drawn inside the edge, `#FFFFFF` at 12% (20% on hover and while dragging).
- **Shadow** (two layers, ambient plus key, the same structure Fluent uses): ambient `#000` at 22%, offset 0, blur 2;
  key `#000` at 26%, offset y +4, blur 14. Resting bar: ambient only at 16%. Dragging: key becomes y +8, blur 24, 32%.
- **Content inset:** 14 epx left and right, content vertically centred on the capsule's centre line.

### 5.2 States

| State | Size w x h | Fill alpha | Edge | Content |
|---|---|---|---|---|
| **Resting** | 44 x 8 | 0.72 | white 16% | none |
| **Hover** (pointer over, idle) | 172 x 28 | 0.94 | white 20% | hint text with a keycap chip |
| **Recording** (push-to-talk) | 104 x 32 | 0.94 | white 12% | 13 level bars |
| **Hands-free** | 164 x 36 | 0.94 | white 12% | ✕, 13 level bars, ■ |
| **Transcribing** | 104 x 32 | 0.94 | white 12% | rocket (dictator) or travelling dots (plain) |
| **Success** | 104 x 32 (dictator) / 56 x 32 (plain) | 0.94 | white 12% | "Aladeen!" / check mark |
| **Notice** (any other message) | (text + 32) x 32, min 104, max 360 | 0.94 | white 12% | text |
| **Salute** (spoken "Aladeen") | 164 x 32 | 0.94 | `accent` 1.5 px | gold dot + "Aladeen! Aladeen!" |
| **Error** | (text + 46) x 32, max 360 | 0.94 | `error` at 55% | error dot + text |
| **Dragging** | current size x 1.04 | 0.90 | white 20% | current content |

**Resting.** A quiet 44 x 8 lozenge. No animation at all; a resting bar that breathes becomes a thing you notice all
day. With `pill_always: false` it is absent and the recording state fades in from 60% scale instead.

**Hover.** Grows to 172 x 28 after the pointer has rested on it for 80 ms (so a mouse passing through does not make it
twitch). Content: `Hold` + keycap chip `Right Alt` + `to dictate`. The chip is 18 high, radius 4, fill `raised`, 6 px
side padding, 4 px gaps to the words. The key name comes from config. Cursor: arrow at rest, open hand after 400 ms on
the bar to signal it can be dragged. On leave it collapses after a 120 ms grace period.

**Recording.** On key down the bar goes from resting to 104 x 32 and the 13 level bars fade in. Nothing else: no
text, no red dot, no timer. If the optional max length is on, the last 10 seconds show as the contour draining
clockwise from white 12% to `stop` (one arc, no numbers).

**Hands-free.** Entered by tapping Space while holding. The bar widens from 104 to 164 and grows from 32 to 36; the
buttons scale in from 60%. The bars do not move: they stay exactly centred, which is why the widths were chosen
(6 + 24 + 14.5 + 75 + 14.5 + 24 + 6 = 164).
- **✕ cancel**, left: 24 px circle, fill `raised`, glyph Fluent `dismiss` at 12 px drawn as two 1.5 px round-capped
  strokes in `content-2`. Hover: fill white 14%, glyph `content`. Pressed: scale 0.94.
- **■ stop**, right: 24 px circle, fill `stop`, glyph an 8 x 8 square with 2 px corner radius in white. Hover: fill
  lightened 8%. Pressed: scale 0.94.
- Hit targets are 32 x 36 each (the whole end of the capsule), larger than the drawn circles.
- Esc, the stop chord and both buttons give the same exits as today. Cancel shows the notice "Cancelled" for 1.2 s
  (dictator: "Aladeen. Cancelled."), with no Undo for now.

**Transcribing.** Same 104 x 32 as recording, so releasing the key causes no size jump (hands-free shrinks 164 to 104
as its buttons fade). The level bars first collapse to 3 px dots over 120 ms; that collapse is the visible "got it".
- *Plain:* the 13 dots stay. A soft highlight travels left to right: each dot's alpha is 35% plus 65% times a
  Gaussian (sigma 1.6 dots) centred on a point that crosses the row in 1.1 s, with a 0.25 s gap before the next pass.
  The dot under the peak also grows from 3 to 4 px. Linear travel, no bounce.
- *Dictator:* the dots fade out over 120 ms as the rocket fades in from 85% scale over 167 ms. Section 5.4.
- After 6 s the bar widens to fit "Still transcribing" at 12 px `content-2` to the right of the glyph, so a slow
  network looks slow rather than broken.

**Success.** Dictator: "Aladeen!" in `accent`, 13 px Semibold, centred; holds 900 ms. Plain: a check mark (Fluent
`checkmark`, 14 px, 1.5 px stroke, `content`) drawn on over 150 ms left to right; holds 600 ms. Then collapse to
resting. If another dictation starts during the hold, go straight to recording; never make anyone wait for a flourish.
Rare lines (about 1 in 25) use the notice layout and hold 1.8 s.

**Notice.** Any other short message. One line, never wraps; longer than 360 px is cut with an ellipsis and the full
text goes to the log. Hold time = 1.2 s + 45 ms per character, capped at 5 s.

**Salute.** When the dictation contains "Aladeen". Edge becomes `accent` at 1.5 px; a brighter 40-degree arc of the
edge sweeps once around the capsule in 700 ms; a 6 px gold dot at the left pulses twice (scale 1 to 1.35 to 1, 300 ms
each); text "Aladeen! Aladeen!" in `accent` Semibold. This is the only state allowed to overshoot: it enters with
spring bounce 0.30. Total 1.6 s. Plain theme: this state does not exist.

**Error.** A 6 px `error` dot, 8 px gap, then the text in `content` (dictator prefixes "Aladeen!" in `accent`, since
the word means both). Edge `error` at 55%. On entry the bar shakes horizontally once: 4 px amplitude, two
cycles, 240 ms, decaying. Holds 3.5 s + 45 ms per character, capped at 7 s; hovering pauses the countdown; a click
dismisses. The message always says what to do ("Mic is silent: muted?", and names the microphone).

**Drag and docks** (28 Nov 2026, replaces free placement; numbers in `bar-spec.json` → `docks`). The bar lives on
one of three docks of a monitor: **bottom** centre (horizontal, the default), **left** or **right** edge (10 epx in,
centred on the work area's height). A drag starts after 4 px with the button down (never on a button); the capsule
lifts to 1.04 and its shadow deepens. Three landing slots fade in (120 ms): a soft capsule at each dock with a ghost of
the resting bar where it would sit; the slot nearest the pointer lights up (emerald edge, solid ghost, 8% larger), and
within 160 px of it the bar leans toward it. On release the bar springs into the lit slot (drag_settle, bounce 0.15)
and turns on the way: one orientation spring takes a 44 x 8 bar through a 26 px dot into 8 x 44, content hidden for
the middle of the turn. The dock and monitor are saved; Esc during a drag flies back, nothing saved.

**On a side** the capsule is a vertical strip: the horizontal capsule turned 90 degrees counter-clockwise (so its
right end is the top: hands-free stop on top, cancel below; the rocket points up and flies off the top; the meter's
bars run along the strip). Anything with words opens as a horizontal card beside the strip, toward the middle of the
screen, centred on it, 8 epx away, drawn exactly like the bottom bar (hint, notices, errors with their shake,
"Aladeen!", the salute, "Notes 12:34", the call card with its buttons); the strip meanwhile shows a small sign (gold
dot, check, dot, cross, red dot, record dot). The card grows out of the strip and shrinks back into it.

### 5.3 Level bars

| Property | Value |
|---|---|
| Count | 13 |
| Bar width | 3 px |
| Gap | 3 px (pitch 6 px, group width 75 px) |
| Min height (silence) | 4 px, which reads as a row of dots |
| Max height | 20 px (recording, bar 32 high) / 22 px (hands-free, bar 36 high) |
| Corner radius | 1.5 px, fully round ends |
| Colour | `content`, alpha 100% |
| Vertical alignment | centred on the capsule's centre line, growing both ways |

The bars are **not** a scrolling history (the current build shifts old samples sideways, which is where the jitter
comes from). They are a live meter, shaped like a voice:

1. Every 10 ms the recorder gives an RMS value. Convert to dBFS and map: `x = clamp((dB + 52) / 40, 0, 1)`, so
   -52 dBFS is silence and -12 dBFS is full. Then `x = x ** 0.8` to lift quiet speech.
2. Envelope follower, time-based: attack time constant **30 ms**, release **180 ms**. Per frame:
   `a = 1 - exp(-dt / tau)`, `L += (x - L) * a`, with `tau` = 30 ms when rising and 180 ms when falling.
3. Keep the last 150 ms of `L`. Bar `i` (0 to 12, centre is 6) reads `L` from `12 ms x |i - 6|` ago, so a syllable
   ripples outward from the middle.
4. Shape: `s[i] = 0.35 + 0.65 * cos(pi * (i - 6) / 14) ** 2`, tallest in the centre, about a third at the ends.
5. Life: `n[i] = 0.82 + 0.18 * sin(2*pi*(2.9 + 0.37*i) * t + 1.7*i)`, a slow per-bar wobble so neighbours never move
   in lockstep. It multiplies height only when `L > 0.05`, so silence is perfectly still.
6. Height = `min + (max - min) * L_delayed * s[i] * n[i]`, rounded to the supersampled grid, not to whole pixels.
7. If `L` stays under 0.03 for 2.5 s while recording, the dots drop to 55% alpha: a still, dim row means "I can't
   hear you" before any error appears.

### 5.4 The rocket (dictator theme, transcribing)

A side-on rocket flying right, 30 x 12 px, centred 2 px right of the capsule centre. Drawn from primitives at 3x, so
it is smooth, flat and tiny, an icon, not an illustration.

| Part | Geometry (origin = rocket centre, px) | Fill |
|---|---|---|
| Body | rounded rectangle x -9 to +5, y -4.5 to +4.5, corner radius 2 | `#F4EEDD` |
| Nose | a full half-circle, centre x +5, radius 4.5 (so the front is a dome, never a point) | `#D8432F` |
| Fins | two triangles with 1 px rounded corners, root x -9 to -4 on the body edge, tip at x -12, y +/-8 | `#D8432F` |
| Porthole | circle, centre x 0, radius 1.75, with a 0.75 px ring of `#F4EEDD` darkened 12% | `#2B6F9E` |
| Flame | teardrop from x -9 back to x -(14 to 18), widest 5 px at the nozzle; inner teardrop 60% the size | `#F08A2E`, inner `#E3B341` |

Motion, all time-based:
- **Bob:** the whole rocket moves up and down 1 px, sine, 1.3 s period.
- **Flame:** length = 7 px + 2 px x smooth noise at about 9 Hz (sum of two sines, 8.7 and 13.1 Hz). Not `abs(sin)`
  at 23 Hz as now; that is the flicker that reads as pixel noise.
- **Speed lines:** three 1 px lines in `content` at 30% alpha, lengths 6, 4 and 8 px, at y -9, +2 and +9, moving
  right to left at 90 px/s across the inner width and fading in and out over the last 10 px at each end.
- The rocket itself does not travel across the bar. It holds position and the world moves, which loops cleanly for
  0.3 s or for 10 s.
- **Exit:** when the text is pasted, the rocket accelerates right and out over 167 ms (accelerate curve) while
  "Aladeen!" fades in behind it. On an error it simply fades.
- With animations off in Windows: static rocket, no lines.

### 5.5 State changes

| Change | Geometry | Content |
|---|---|---|
| Resting to recording (key down) | spring, 220 ms, bounce 0.10 | bars fade in over 83 ms, starting at 50 ms |
| Recording to hands-free | spring, 250 ms, bounce 0.10 | buttons scale 0.6 to 1 and fade in, 167 ms decelerate |
| Recording or hands-free to transcribing | spring, 250 ms, bounce 0 | bars collapse to dots, 120 ms |
| Transcribing to success / notice / error | spring, 250 ms, bounce 0 (salute 0.30) | cross-fade: out 83 ms, in 83 ms |
| Anything back to resting | spring, 300 ms, bounce 0 | content fades out in the first 83 ms |
| Resting to hover, and back | spring, 200 ms, bounce 0 | hint fades in 83 ms from 60 ms; out 60 ms |
| Recording released under 0.3 s (ignored tap) | straight back to resting, 200 ms | no notice |

Content is never drawn while the capsule is too small for it: clip content to the capsule and fade it by
`clamp((w - 0.8 * w_target) / (0.2 * w_target), 0, 1)` as well as by its own timer.

---

## 6. Motion system

**Curves** (Windows 11 values):

| Name | Cubic bezier | Used for |
|---|---|---|
| decelerate (Windows "Fast-in") | `(0, 0, 0, 1)` | things appearing, buttons scaling in |
| point-to-point | `(0.55, 0.55, 0, 1)` | main-window moves, list reorders |
| accelerate (Windows "Soft-out") | `(1, 0, 1, 1)` | things leaving (rocket exit) |
| linear | `(0, 0, 1, 1)` | opacity only, and the plain-theme travelling highlight |

**Durations:** 83 ms (fades), 167 ms (small things entering or leaving), 250 ms (the bar changing size), 333 ms (the
largest moves in the main window). Nothing on the bar takes longer than 300 ms except the salute.

**Springs for the capsule's width, height and position.** A bezier restarted mid-flight shows a kink; a spring keeps
its velocity, and people often tap the key again mid-animation. Use Apple's two-parameter form: perceptual duration
`d` and `bounce`, with mass 1, `stiffness = (2*pi/d)**2`, `damping = 4*pi*(1 - bounce)/d`. Integrate with fixed
4 ms sub-steps (semi-implicit Euler) driven by real elapsed time, clamp `dt` to 50 ms, and stop when both the offset
is under 0.05 px and the speed under 0.5 px/s. Bounce values: 0 for collapsing, 0.10 for expanding, 0.15 for the drag
settle, 0.30 for the salute only.

**Rules**
- All animation is a function of elapsed time (`perf_counter`), never "move 35% of the way each frame" (the current
  `k = 0.35`, which runs at a different speed whenever a frame is late).
- When `SPI_GETCLIENTAREAANIMATION` reports animations off: size changes are instant, fades stay at 83 ms, no shake, no
  bob, no speed lines, no travelling highlight (the dots sit at 70% alpha instead).
- When high contrast is on: fill pure black alpha 1.0, 2 px white contour, no shadow, accent colours replaced by white.

---

## 7. Sound cues

Off by default (`"sounds": "off" | "simple"`), because a dictation tool is used in calls and next to other people.
When on:

| Cue | When | Sound |
|---|---|---|
| Start | the moment the microphone is actually delivering audio, not on key down | one soft rising tick: 660 to 880 Hz sine glide, 70 ms, 8 ms fade in and out |
| Stop | key released, audio handed off | the mirror: 880 to 660 Hz, 60 ms, 4 dB quieter |
| Cancel | Esc or ✕ | one 440 Hz tick, 50 ms |
| Error | error notice appears | two ticks, 520 then 390 Hz, 60 ms each, 40 ms apart |
| Salute (dictator only) | spoken "Aladeen" | two rising ticks a fifth apart, 660 then 990 Hz |

- Peak level about -18 dBFS, with a volume setting. Synthesised by us with a few lines of numpy at first run and
  written as WAV files to `%APPDATA%\dictator\sounds\`; play with `winsound.PlaySound(path, SND_FILENAME | SND_ASYNC)`
  (`SND_MEMORY` cannot be combined with `SND_ASYNC` in Python).
- The start tick plays after the stream opens and is short enough to end before the first word; never delay the
  microphone for a sound (a cue played before the stream opens can add most of a second to start-up).
- No music, no fanfare, no anthem, no sampled audio from any film or any other app.

---

## 8. Assets and references we may use

Not legal advice; these are the conservative rules for this project.

| Asset | Licence | Rule |
|---|---|---|
| **Fluent UI System Icons** (`microsoft/fluentui-system-icons`) | MIT | Use freely, including in a shipped build. Copy the SVGs we use into `design\icons\` with the MIT licence text beside them. Regular style at rest, Filled when selected. Needed: `mic`, `dismiss`, `stop`, `checkmark`, `error_circle`, `home`, `note`, `document_arrow_up` (Transcribe), `settings`, `copy`, `arrow_counterclockwise` (retry), `search`. For the bar, redraw the three tiny glyphs from primitives to the same proportions rather than rasterising SVG. |
| **Segoe UI Variable, Segoe UI, Segoe Fluent Icons** | Windows system fonts | Use them as installed, at run time. Microsoft's FAQ allows images and logos made with them, and forbids redistributing, embedding in an app, converting to another format, or baking a bitmap font. So: load from `C:\Windows\Fonts`, never commit the files, never pre-render a glyph atlas into the repo. Segoe UI Variable cannot be licensed for other platforms at all. |
| **League Gothic** and any other OFL font | SIL OFL 1.1 | May be bundled; keep the licence file next to it in `design\fonts\`; do not sell the font itself. |
| **Our own drawings** (rocket, glove mark, sounds) | Ours | Draw from scratch; nothing traced. |
| **Gemini images in `design\gemini\`** | Generated in the Gemini app | Treat as concept sketches. They are 1024 px rasters with a baked background and Gemini's sparkle mark in the corner, so they cannot be the icon as-is. Logo A was kept as drawn and ships as `design\gemini\logo-a-crisp.png` (the icon's source); the rest stay local. |
| **Films, shows and real people** | Belong to their owners | Allowed: colours, a general mock-military mood, single-word nods ("Aladeen"), a round-nosed rocket, generic rank words. Never: stills, poster or title art, logos or lettering, anyone's face or costume likeness (beard, sunglasses, uniform as a portrait), music or audio, or quoted dialogue. |
| **Other apps** | All rights reserved | Nothing taken: no screenshots traced, no icons, no sounds, no copy, no brand names. |
| **Microsoft design docs** | Reference | Curves, durations, radii and the type ramp are facts and free to use. |

---

## 9. Building it with Pillow and a layered window

1. **Scale.** Make the process per-monitor DPI aware (v2). `s` = monitor DPI / 96. Supersample factor `SS` = 3 when
   `s` is 1.5 or less, 2 above that. The 408 x 88 window is then at most about 1,224 x 264 supersampled pixels at 100%,
   which Pillow fills in about a millisecond.
2. **Per frame:** draw shapes (capsule, bars, buttons, rocket) on an RGBA image at `s * SS`; downscale with
   `Image.reduce(SS)` (an exact box filter, faster than LANCZOS and just as clean for an integer factor); then draw
   **text at final device resolution** on the reduced image with FreeType anti-aliasing, baseline snapped to a whole
   pixel. Supersampled-then-shrunk text goes soft.
3. **Shadow.** Never blur per frame. Blur one capsule shadow per height at start-up and stretch it with a three-slice
   (left cap, 1 px middle column, right cap), or cache the finished shadow keyed by `(w, h)` rounded to the pixel.
4. **Push.** Convert with `im.convert("RGBa").tobytes("raw", "BGRa")` (premultiplied BGRA, top-down 32-bit DIB
   section), then `UpdateLayeredWindow` with `ULW_ALPHA`, `AC_SRC_OVER`, `AC_SRC_ALPHA`, `SourceConstantAlpha` 255.
   Keep one DIB section and one memory DC alive for the life of the window; write into its bits instead of
   reallocating. The docs note the call always updates the whole window and that the window should be as small as
   possible, which is why the window is 408 x 88 and not screen-wide.
5. **Clock.** Render on its own thread. While something is animating, call `DwmFlush()` once per frame to wake on
   the compositor's refresh (steadier than Tk's `after(16)`, which lands on the 15.6 ms system timer). When nothing is
   moving, draw **zero** frames: resting, hover-settled and held notices are static images. Recording, transcribing
   and transitions are the only 60 fps periods.
6. **No Acrylic or Mica behind the bar.** Backdrop blur cannot be combined with a per-pixel-alpha shaped window
   without a GPU path, and Fluent reserves Acrylic for flyouts anyway. The bar is near-opaque black. Mica belongs to the main window (section 11).
7. **Hit testing.** Handle `WM_NCHITTEST`: return `HTTRANSPARENT` anywhere outside the capsule (so the shadow and the
   empty margin pass clicks through) and `HTCLIENT` inside. Hover uses `TrackMouseEvent` with `TME_LEAVE`. Never
   activate: keep `WS_EX_NOACTIVATE` and answer `WM_MOUSEACTIVATE` with `MA_NOACTIVATE`.
8. **Budget.** Under 4 ms of CPU per frame at 100% and under 8 ms at 200% on this PC, measured, and under 2% of one
   core averaged over a recording. If a frame is late, the time-based motion simply skips ahead.
9. **A golden check.** `pill-demo --shot` should render each state at 100%, 150% and 200% to PNG so the look can be
   reviewed and diffed without touching the keyboard.

---

## 10. Logo and icon

Viewed all three at 1024 px and scaled to 16, 24, 32 and 48 px on a light and a dark taskbar colour.

| Option | 256 px | 32 px | 16 px | Verdict |
|---|---|---|---|---|
| **A**: green tile, gold rim, white glove with the index finger up, gold-braid cuff | Clear, calm, strong figure against ground. The radial glow and soft gradients are the "AI icon" look. | Reads well: white finger on green. Cuff is a gold smudge. | Still reads as a raised finger, the only one of the three that does. Gold rim turns muddy, cuff becomes noise. | **Pick.** |
| **B**: gold tile, glove pointing sideways, green speed lines | Friendly, but white on pale gold is low contrast and the tile has almost no edge. | Hand is a white blob; speed lines are specks. | Unreadable: a pale square with a smear. | Reject. A sideways pointing hand also reads as the web "link" cursor, which says nothing about speaking or decrees. |
| **C**: navy tile, gold rim, glove finger up with rocket fins and an exhaust cloud | The most charming and the most "Dictator": gesture plus rocket in one. | Busy: finger, fist, cuff, fins and flame fight for 32 pixels. | A dark tile on a dark taskbar disappears; what is left is a grey stick over an orange dot. | Reject as the icon. Keep the idea for a splash or the About page. |

**Recommendation: A**, redrawn as our own vector, because the icon's hardest job is the 16 px tray and the 24 px
taskbar, and A is the only one that survives there; the green also sets it apart from the blue, black and white icons
that fill a Windows tray. The rocket from C stays where it already lives: in the bar while transcribing.

**What to fix in A**
1. Redraw from scratch in SVG (start from `design\logo-a.svg`), flat shapes only. Remove the radial glow, the inner
   shadowing and the soft gradients. Allow at most one linear gradient on the tile, 6% lighter at the top.
2. Tile: `#0F5A45`, corner radius 22% of the side, transparent outside it. The gold rim only at 48 px and above, as a
   crisp 2% stroke in `#E3B341`; no rim below that.
3. Make the hand bigger: from wrist to fingertip about 72% of the tile height (now about 62%), optically centred
   slightly above the middle.
4. Simplify the glove to three shapes: finger, fist block, thumb. Knuckle lines only at 48 px and above, in
   `#0F5A45` at 35%, not outlines.
5. Cuff: one flat gold band, no braid, no buttons, at 32 px and above. Braid texture only at 256 px. No cuff at
   16 to 24 px.
6. Hand-tuned small sizes, snapped to the pixel grid, not downscales: at 16 px the finger is 2 px wide and 7 px tall
   on a 9 x 5 px fist; at 24 px, 3 x 10 on 12 x 7.
7. Glove white `#F5F3EC`, not pure white, so it matches the bar's `content`.
8. Ship `dictator.ico` with 16, 20, 24, 32, 40, 48, 64 and 256 px images (Microsoft's minimum is 16, 24, 32, 48, 256).
9. A one-colour mark (the glove alone, no tile) for the tray and for the salute. Test it at 16 px in white and in
   near-black before calling the logo done.
10. Check once more that nothing in it resembles a poster or a real person: a plain white glove with a
    raised index finger is generic, and it must stay generic.

---

## 11. Tray icon and main window (short guidance)

**Tray icon**
- The one-colour glove mark, no tile: white on a dark taskbar, `#1A1A1A` on a light one (read
  `SystemUsesLightTheme`). Sizes 16, 20, 24, 32 px, each pixel-tuned. A tile at 16 px wastes half the pixels on
  background.
- State is a 6 px dot at the bottom right with a 1 px gap ring: none = idle; `stop` red = recording; `accent` =
  transcribing; hollow white = offline (Parakeet fallback); `error` = last dictation failed. The glyph never animates.
- Tooltip: "Dictator: hold Right Alt". Left click opens the main window. Right click menu, in this order: Open
  Dictator, Paste last dictation, Pause dictation, Microphone (submenu), Theme (Dictator / Plain), Hide bar for
  1 hour, Reset bar position, Quit.
- The bar gets the same right-click menu at rest, minus Open.

**Main window**
- A real Windows 11 window, not a styled overlay: system title bar, 8 px corners from DWM, Mica backdrop
  (`DWMWA_SYSTEMBACKDROP_TYPE`) with dark mode following the system. 960 x 640 default, 760 x 520 minimum.
  Layout is two layers as Fluent describes: a base layer with the navigation, a content layer on top.
- Left navigation, 200 px: **Home, Notes, Transcribe, Settings**, 36 px rows, 4 px radius, Fluent icon 20 px
  (Regular, Filled when selected) plus a 3 px accent pill at the left of the selected row. Settings sits at the
  bottom.
- **Home** is the scoreboard: words dictated, time saved against typing, words per minute, day streak,
  with a 7 / 30 / 90 day / all-time switch; top apps; recent dictations. Four number cards, 8 px radius, `raised`
  fill, 1 px contour, 40 px Semibold numbers, 12 px captions. Dictator theme adds the rank in League Gothic with a
  thin progress line to the next rank; plain theme shows the same card as "Total words".
- **Notes:** newest first, grouped by day, times in IST, a search field at the top, copy and "paste again" on hover,
  and a "Couldn't transcribe" group with Try again. 14 / 20 body text, 60 to 70 characters wide at most.
- **Transcribe:** one large dashed drop zone (8 px radius, Fluent `document_arrow_up` 32 px, one line of text), then
  a queue with a thin 4 px-radius progress bar per file and Save as TXT / SRT / JSON.
- **Settings:** grouped like Windows Settings: Dictation (hold key, hands-free keys, end with a period), Microphone,
  Bar (always show, sounds, reset position), Theme, Engine, Dictionary, Data. Standard controls, 4 px radius, no
  custom toggles.
- Motion: page changes slide up 8 px and fade in, 167 ms decelerate. Nothing else moves.
- Voice: plain, short, sentence case. The theme may change one word per screen ("Aladeen!" on a saved setting), never
  a whole sentence, and never an error's instructions.
- Toolkit is the builder's call (the design does not depend on it). Whatever is used must give real Windows text
  rendering and the DWM backdrop; a Tk canvas does not, which is the same problem the bar has today.

---

## 12. Sources

All retrieved 2026-11-27.

**Apple**
- WWDC23, Animate with springs: https://developer.apple.com/videos/play/wwdc2023/10158/

**Windows 11 and Fluent**
- Motion (curves and timings table): https://learn.microsoft.com/en-us/windows/apps/design/signature-experiences/motion
- Geometry (8 px / 4 px radii): https://learn.microsoft.com/en-us/windows/apps/design/signature-experiences/geometry
- Typography (Segoe UI Variable, type ramp, minimum sizes): https://learn.microsoft.com/en-us/windows/apps/design/signature-experiences/typography
- Layering and elevation (elevation values, 1 px stroke): https://learn.microsoft.com/en-us/windows/apps/design/signature-experiences/layering
- Materials (Mica, Acrylic, Smoke): https://learn.microsoft.com/en-us/windows/apps/design/signature-experiences/materials
- Fluent 2 motion: https://fluent2.microsoft.design/motion
- Fluent 2 duration tokens (50 to 500 ms): https://raw.githubusercontent.com/microsoft/fluentui/master/packages/tokens/src/global/durations.ts
- Fluent 2 curve tokens: https://raw.githubusercontent.com/microsoft/fluentui/master/packages/tokens/src/global/curves.ts
- Fluent 2 shadow tokens (two-layer ambient plus key structure): https://raw.githubusercontent.com/microsoft/fluentui/master/packages/tokens/src/utils/shadows.ts
- App icon construction (icon sizes per scale factor): https://learn.microsoft.com/en-us/windows/apps/design/style/iconography/app-icon-construction
- UpdateLayeredWindow: https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-updatelayeredwindow

**Licences**
- Fluent UI System Icons (MIT): https://github.com/microsoft/fluentui-system-icons
- Microsoft font redistribution FAQ: https://learn.microsoft.com/en-us/typography/fonts/font-faq

The sizes, radii, colours and animation timings in sections 3 to 7 are this project's own.
