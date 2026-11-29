"""Draw the Dictator logo options as original vector art (no tracing).

  python design\\make_logos.py         writes design\\logo-a.svg, logo-b.svg, logo-c.svg
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
INK, GLOVE, SHADE, GOLD, GREEN, RED = "#1b1d1a", "#fffaf0", "#e9dfca", "#f0b429", "#1e6b47", "#e4572e"

# A white-gloved hand, index finger raised: the commanding "one decree" gesture. The fingertip is round,
# never pointy. Drawn on a 256 box, finger up, cuff at the bottom.
HAND = f"""
<g stroke="{INK}" stroke-width="7" stroke-linejoin="round" stroke-linecap="round">
  <rect x="88" y="116" width="88" height="90" rx="28" fill="{GLOVE}"/>
  <rect x="138" y="116" width="46" height="28" rx="14" fill="{SHADE}"/>
  <rect x="138" y="142" width="44" height="28" rx="14" fill="{SHADE}"/>
  <rect x="136" y="168" width="40" height="26" rx="13" fill="{SHADE}"/>
  <path d="M112 140 V60 a18 18 0 0 1 36 0 V140 Z" fill="{GLOVE}"/>
  <path d="M120 66 V112" stroke="{SHADE}" stroke-width="5"/>
  <rect x="80" y="150" width="74" height="26" rx="13" fill="{GLOVE}" transform="rotate(-14 84 166)"/>
  <rect x="80" y="202" width="104" height="34" rx="6" fill="{GOLD}"/>
  <path d="M84 214 H180 M84 224 H180" stroke="{INK}" stroke-width="3"/>
  <circle cx="104" cy="219" r="4" fill="{INK}" stroke="none"/>
  <circle cx="132" cy="219" r="4" fill="{INK}" stroke="none"/>
  <circle cx="160" cy="219" r="4" fill="{INK}" stroke="none"/>
</g>"""


def svg(body: str) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">{body}</svg>\n'


LOGOS = {
    # A: "Decree" - finger up on a green roundel with a gold ring.
    "logo-a.svg": svg(f"""
<circle cx="128" cy="128" r="122" fill="{GREEN}"/>
<circle cx="128" cy="128" r="112" fill="none" stroke="{GOLD}" stroke-width="4"/>
<g transform="translate(-4 -8)">{HAND}</g>"""),
    # B: "Order!" - finger pointing straight at you (well, to the right), with three command lines.
    "logo-b.svg": svg(f"""
<rect x="6" y="6" width="244" height="244" rx="56" fill="{GOLD}"/>
<g transform="translate(-14 4) rotate(90 128 128)">{HAND.replace(GOLD, GREEN)}</g>
<g stroke="{INK}" stroke-width="7" stroke-linecap="round">
  <path d="M214 92 L230 80"/><path d="M220 128 H238"/><path d="M214 164 L230 176"/>
</g>"""),
    # C: "Not pointy" - the hand launches like the round-nosed rocket: fins on the cuff, flame below.
    "logo-c.svg": svg(f"""
<circle cx="128" cy="128" r="122" fill="{INK}"/>
<g transform="translate(128 126) scale(0.8) translate(-130 -158)">
  <path d="M128 232 q-24 30 0 62 q24 -32 0 -62 Z" fill="{RED}"/>
  <path d="M128 238 q-12 18 0 36 q12 -18 0 -36 Z" fill="{GOLD}"/>
  <path d="M84 206 L54 246 L84 236 Z M180 206 L210 246 L180 236 Z" fill="{RED}" stroke="{GLOVE}" stroke-width="5"
        stroke-linejoin="round"/>
  {HAND.replace(INK, "#0d0e0c")}
  <circle cx="130" cy="74" r="7" fill="{RED}" stroke="#0d0e0c" stroke-width="4"/>
</g>"""),
}

for name, text in LOGOS.items():
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote", name)
