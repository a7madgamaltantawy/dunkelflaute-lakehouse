"""Animated architecture explainer for the Dunkelflaute Risk Lakehouse README.

Draws every frame with Pillow and pipes each scene to ffmpeg as one encoded file.
Usage: python make_video.py [--still SCENE T]   (--still writes one PNG for checking)
"""
import math
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1280, 720, 30
OUT = os.path.dirname(os.path.abspath(__file__))

BG = (14, 24, 46)
PANEL = (24, 38, 68)
LINE = (70, 92, 130)
TEXT = (236, 240, 246)
MUTED = (150, 166, 192)
TEAL = (46, 196, 182)
AMBER = (246, 174, 45)
BLUE = (96, 150, 255)

F = "/usr/share/fonts/opentype/inter/"
def font(name, size):
    return ImageFont.truetype(F + name, size)

H1 = font("InterDisplay-Bold.otf", 58)
H2 = font("InterDisplay-SemiBold.otf", 38)
H3 = font("Inter-SemiBold.otf", 24)
B = font("Inter-Regular.otf", 22)
BS = font("Inter-Regular.otf", 18)
SM = font("Inter-Medium.otf", 15)
MONO = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 22)


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def mix(c1, c2, a):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * a) for i in range(3))


def fade_alpha(t, dur, f=0.45):
    """Scene-level fade from and to the background."""
    return ease(t / f) * ease((dur - t) / f)


def text_c(d, xy, s, fnt, fill, anchor="mm"):
    d.text(xy, s, font=fnt, fill=fill, anchor=anchor)


def box(d, x, y, w, h, outline, fill=PANEL, width=2, r=14):
    d.rounded_rectangle([x, y, x + w, y + h], radius=r, fill=fill, outline=outline, width=width)


def arrow(d, x0, y0, x1, y1, col, w=3):
    d.line([x0, y0, x1, y1], fill=col, width=w)
    ang = math.atan2(y1 - y0, x1 - x0)
    a = 11
    d.polygon([(x1, y1),
               (x1 - a * math.cos(ang - 0.45), y1 - a * math.sin(ang - 0.45)),
               (x1 - a * math.cos(ang + 0.45), y1 - a * math.sin(ang + 0.45))], fill=col)


def caption(d, s, a=1.0):
    text_c(d, (W // 2, H - 44), s, B, mix(BG, MUTED, a))


def header(d, kicker, title, a):
    d.text((80, 64), kicker.upper(), font=SM, fill=mix(BG, TEAL, a))
    d.text((80, 88), title, font=H2, fill=mix(BG, TEXT, a))


# ------------------------------------------------------------------ scenes

def s_title(d, t, dur):
    a = fade_alpha(t, dur)
    p = ease((t - 0.2) / 1.0)
    text_c(d, (W // 2, 270 + 20 * (1 - p)), "Dunkelflaute Risk Lakehouse", H1, mix(BG, TEXT, a * p))
    p2 = ease((t - 0.9) / 1.0)
    text_c(d, (W // 2, 345), "How long can Europe's power system run short of wind and sun?", H3, mix(BG, MUTED, a * p2))
    p3 = ease((t - 1.8) / 1.0)
    text_c(d, (W // 2, 430), "PECD climate data  ×  ENTSO-E market data  ·  built on Databricks", B, mix(BG, TEAL, a * p3))
    # thin animated bar
    bw = int(520 * ease((t - 0.4) / 1.6))
    d.rectangle([W // 2 - bw // 2, 385, W // 2 + bw // 2, 388], fill=mix(BG, AMBER, a))


def s_sources(d, t, dur):
    a = fade_alpha(t, dur)
    header(d, "1 · The data", "Two open sources, one question", a)
    cards = [
        (110, "PECD v4.2  ·  Copernicus", TEAL,
         ["Hourly wind & solar capacity factors", "per bidding zone", "Every weather year since 1950", "The weather side, and the big dataset"]),
        (690, "ENTSO-E Transparency", AMBER,
         ["Load, installed capacity,", "generation, day-ahead prices", "Since 2015, hourly", "Today's system and real market"]),
    ]
    for i, (x, title, col, lines) in enumerate(cards):
        p = ease((t - 0.5 - i * 0.9) / 0.8)
        if p <= 0:
            continue
        y = 200 + 30 * (1 - p)
        box(d, x, y, 480, 300, mix(BG, col, a * p), fill=mix(BG, PANEL, a * p))
        d.text((x + 28, y + 28), title, font=H3, fill=mix(BG, col, a * p))
        for j, ln in enumerate(lines):
            d.text((x + 28, y + 84 + j * 44), ln, font=B, fill=mix(BG, TEXT if j < 3 else MUTED, a * p))
    p = ease((t - 2.6) / 0.8)
    text_c(d, (W // 2, 350), "+", H1, mix(BG, TEXT, a * p))
    caption(d, "Replay today's system under every past weather year", a * ease((t - 3.2) / 0.8))


STAGES = [
    ("Fetch", ["Python scripts", "local / GitHub Actions"], MUTED),
    ("Landing", ["UC volume", "raw CSV + XML"], MUTED),
    ("Bronze", ["Auto Loader", "raw + metadata"], BLUE),
    ("Silver", ["typed · UTC · hourly", "MERGE on keys"], BLUE),
    ("Gold", ["residual load", "events · risk"], AMBER),
    ("Dashboard", ["AI/BI", "3 pages"], TEAL),
]
NOTES = [
    "Free Edition blocks most outbound internet, so downloads run outside the workspace",
    "Raw files are kept exactly as received, so any step can be reprocessed",
    "Auto Loader reads only new files, then stops: batch, no Kafka",
    "One zone key, UTC timestamps, MERGE so ENTSO-E revisions replace old values",
    "Today's load and capacity replayed under 45 weather years; events detected",
    "Reads only from gold, so every tile traces back to one table",
]


def s_arch(d, t, dur):
    a = fade_alpha(t, dur)
    header(d, "2 · Architecture", "A batch medallion lakehouse", a)
    bw, bh, gap, y = 170, 120, 26, 250
    x0 = (W - (6 * bw + 5 * gap)) // 2
    step = 2.4
    active = min(5, int(max(0, t - 0.8) // step))
    # Databricks container
    pc = ease((t - 0.6) / 0.8)
    cx0 = x0 + 2 * (bw + gap) - 14 - (bw + gap) + 0
    d.rounded_rectangle([x0 + (bw + gap) - 14, y - 50, x0 + 6 * bw + 5 * gap + 14, y + bh + 24],
                        radius=18, outline=mix(BG, LINE, a * pc), width=2)
    d.text((x0 + (bw + gap), y - 40), "Databricks · Unity Catalog", font=SM, fill=mix(BG, MUTED, a * pc))
    for i, (name, lines, col) in enumerate(STAGES):
        p = ease((t - 0.8 - i * step) / 0.6)
        x = x0 + i * (bw + gap)
        on = i == active and t > 0.8
        oc = col if on else LINE
        fillc = mix(PANEL, col, 0.18) if on else PANEL
        box(d, x, y, bw, bh, mix(BG, oc, a * max(p, 0.25)), fill=mix(BG, fillc, a * max(p, 0.25)), width=3 if on else 2)
        tc = TEXT if p > 0 else MUTED
        text_c(d, (x + bw // 2, y + 36), name, H3, mix(BG, tc, a * max(p, 0.3)))
        for j, ln in enumerate(lines):
            text_c(d, (x + bw // 2, y + 72 + j * 24), ln, SM, mix(BG, MUTED, a * max(p, 0.3)))
        if i < 5:
            pa = ease((t - 0.8 - (i + 1) * step) / 0.5)
            arrow(d, x + bw + 3, y + bh // 2, x + bw + gap - 3, y + bh // 2, mix(BG, MUTED, a * max(pa, 0.25)), 2)
    # moving data packet along the active arrow
    if t > 0.8:
        local = ((t - 0.8) % step) / step
        i = active
        if i < 5 and t < 0.8 + 6 * step:
            px = x0 + i * (bw + gap) + bw + local * gap
            d.ellipse([px - 6, y + bh // 2 - 6, px + 6, y + bh // 2 + 6], fill=mix(BG, AMBER, a))
    # job band
    pj = ease((t - 0.8 - 5 * step - 0.6) / 0.8)
    if pj > 0:
        jx0, jx1 = x0 + 2 * (bw + gap), x0 + 5 * (bw + gap) + bw
        d.rounded_rectangle([jx0, y + bh + 50, jx1, y + bh + 96], radius=12,
                            fill=mix(BG, (40, 56, 90), a * pj), outline=mix(BG, LINE, a * pj))
        text_c(d, ((jx0 + jx1) // 2, y + bh + 73), "Lakeflow Job · bronze → silver → gold → DQ checks · daily 06:15",
               BS, mix(BG, TEXT, a * pj))
    # note for the active stage
    na = ease(((t - 0.8) % step) / 0.4) if t > 0.8 else 0
    if t > 0.8 + 6 * step:
        caption(d, "Deployed from Git as a Databricks Asset Bundle", a * pj)
    else:
        caption(d, NOTES[active], a * na)


def s_method(d, t, dur):
    a = fade_alpha(t, dur)
    header(d, "3 · Method", "Find the longest renewable drought", a)
    p = ease((t - 0.4) / 0.8)
    d.text((80, 170), "residual load = load − Σ (capacity factor × installed capacity)", font=MONO, fill=mix(BG, TEXT, a * p))
    d.text((80, 205), "event = ≥ 48 h where the 24 h mean renewable output < 50 % of normal", font=MONO,
           fill=mix(BG, TEXT, a * ease((t - 1.0) / 0.8)))
    # illustrative synthetic series
    gx0, gx1, gy0, gy1 = 80, 1200, 280, 590
    d.line([gx0, gy1, gx1, gy1], fill=mix(BG, LINE, a), width=2)
    d.line([gx0, gy0, gx0, gy1], fill=mix(BG, LINE, a), width=2)
    n = 240
    mean_y = gy1 - 0.55 * (gy1 - gy0)
    thr_y = gy1 - 0.275 * (gy1 - gy0)
    pts = []
    for h in range(n):
        v = 0.55 + 0.22 * math.sin(h / 9.0) + 0.12 * math.sin(h / 3.1 + 1.3)
        low = 0.10 + 0.04 * math.sin(h / 2.7)
        w_in = ease((h - 112) / 14) * ease((182 - h) / 14)  # smooth ramp into and out of the lull
        v = v * (1 - w_in) + low * w_in
        v = max(0.03, min(0.98, v))
        pts.append((gx0 + (gx1 - gx0) * h / (n - 1), gy1 - v * (gy1 - gy0)))
    draw_n = int(n * ease((t - 1.6) / 3.0))
    # event shading
    pe = ease((t - 4.8) / 0.8)
    if pe > 0:
        ex0, ex1 = pts[124][0], pts[176][0]
        d.rectangle([ex0, gy0, ex1, gy1], fill=mix(BG, (90, 60, 20), a * pe))
        text_c(d, ((ex0 + ex1) / 2, gy0 + 20), "Dunkelflaute: 52 h", H3, mix(BG, AMBER, a * pe))
    d.line([gx0, thr_y, gx1, thr_y], fill=mix(BG, (150, 90, 40), a * ease((t - 1.4) / 0.6)), width=2)
    d.text((gx0 + 12, thr_y + 6), "50 % threshold", font=SM, fill=mix(BG, AMBER, a * ease((t - 1.4) / 0.6)))
    if draw_n > 1:
        d.line(pts[:draw_n], fill=mix(BG, TEAL, a), width=3)
    d.text((gx0 + 8, gy0 - 22), "renewable output index", font=SM, fill=mix(BG, MUTED, a))
    d.text((gx1 - 90, gy1 + 8), "hours", font=SM, fill=mix(BG, MUTED, a))
    d.text((gx0, gy1 + 30), "Illustration with synthetic data", font=SM, fill=mix(BG, MUTED, a))
    caption(d, "Repeated for every zone × weather year, then ranked into return periods", a * ease((t - 6.0) / 0.8))


DECISIONS = [
    ("Batch, not Kafka", "sources update at most daily"),
    ("Raw files + untouched bronze", "reprocess without downloading again"),
    ("One zone key, UTC, MERGE", "simple joins, idempotent re-runs"),
    ("Logic in a tested package", "14 pytest tests run in CI"),
    ("Data-quality gate", "a failed check stops the dashboard refresh"),
    ("Infrastructure as code", "job deployed from Git with Asset Bundles"),
]


def s_decisions(d, t, dur):
    a = fade_alpha(t, dur)
    header(d, "4 · Design decisions", "Why it is built this way", a)
    for i, (k, v) in enumerate(DECISIONS):
        p = ease((t - 0.5 - i * 1.1) / 0.6)
        if p <= 0:
            continue
        y = 200 + (i % 3) * 120
        x = (80 if i < 3 else 660) + 30 * (1 - p)
        d.rounded_rectangle([x, y, x + 8, y + 50], radius=4, fill=mix(BG, TEAL, a * p))
        d.text((x + 28, y), k, font=H3, fill=mix(BG, TEXT, a * p))
        d.text((x + 28, y + 30), v, font=BS, fill=mix(BG, MUTED, a * p))
    caption(d, "Full rationale: docs/design-decisions.md", a * ease((t - 7.2) / 0.8))


def s_outro(d, t, dur):
    a = fade_alpha(t, dur)
    p = ease((t - 0.2) / 0.8)
    text_c(d, (W // 2, 250), "Dunkelflaute Risk Lakehouse", H2, mix(BG, TEXT, a * p))
    rows = ["PySpark · Delta Lake · Auto Loader · Unity Catalog",
            "Lakeflow Jobs · Asset Bundles · AI/BI dashboards · pytest",
            "Docs: docs/   ·   Code: notebooks/, src/   ·   Queries: dashboards/"]
    for i, r in enumerate(rows):
        pr = ease((t - 0.8 - i * 0.5) / 0.7)
        text_c(d, (W // 2, 330 + i * 46), r, B, mix(BG, TEAL if i < 2 else MUTED, a * pr))
    text_c(d, (W // 2, 520), "Ahmed Tantawy", H3, mix(BG, TEXT, a * ease((t - 2.4) / 0.8)))


SCENES = [
    ("01_title", s_title, 5.0),
    ("02_sources", s_sources, 7.5),
    ("03_arch", s_arch, 0.8 + 6 * 2.4 + 3.2),
    ("04_method", s_method, 9.0),
    ("05_decisions", s_decisions, 9.5),
    ("06_outro", s_outro, 5.0),
]


def frame(fn, t, dur):
    img = Image.new("RGB", (W, H), BG)
    fn(ImageDraw.Draw(img), t, dur)
    return img


def render(name, fn, dur):
    n = int(round(dur * FPS))
    tmp = os.path.join(OUT, f"{name}.part.mp4")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
           "-pix_fmt", "yuv420p", "-movflags", "+faststart", tmp]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for k in range(n):
        p.stdin.write(frame(fn, k / FPS, dur).tobytes())
    p.stdin.close()
    if p.wait() == 0:
        os.replace(tmp, os.path.join(OUT, f"{name}.mp4"))
    else:
        sys.exit(f"ffmpeg failed on {name}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--still":
        idx, t = int(sys.argv[2]), float(sys.argv[3])
        name, fn, dur = SCENES[idx]
        frame(fn, t, dur).save(os.path.join(OUT, f"still_{name}_{t}.png"))
    else:
        for name, fn, dur in SCENES:
            render(name, fn, dur)
            print("rendered", name)
