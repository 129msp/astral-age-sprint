#!/usr/bin/env python3
"""Astral Age — One Minute of Star Magic.

A fully procedural generator for a 60-second vertical 80s New Age space
magic fantasy video. Every pixel and every sound is synthesized by this
program: nebula skies, chrome geometry, glowing sigils, and a hooded
traveller who opens the video on a ridge and returns to it at the end.
No image, clip, music or artwork from anywhere else is used.

Output: video.mp4 (1080x1920, 24 fps, H.264 + AAC, 60 s) and the
keyframes.jpg contact sheet (built with the kit's exact ffmpeg commands).

Run:  python3 generate.py            # full 60 s render
        python3 generate.py --test    # 6 s smoke test (first 3 s of shot 1 + shot 3)
"""
import math
import os
import random
import subprocess
import sys

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

W, H = 1080, 1920
FPS = 24
DUR = 60.0
SHOTS = 8
SHOT_LEN = DUR / SHOTS            # 7.5 s per shot
NFRAMES = int(DUR * FPS)          # 1440

RNG = random.Random(20261208)
NP_RNG = np.random.default_rng(20261208)

# ---------------------------------------------------------------- palette
INK      = (10, 6, 24)            # near-black violet (silhouettes, void)
DEEP     = (26, 11, 46)           # deep indigo sky top
VIOLET   = (74, 26, 110)          # violet mid sky
MAGENTA  = (214, 74, 160)         # pink nebula
PINK     = (255, 94, 138)         # hot pink nebula core
CYAN     = (89, 247, 255)         # cyan glow accent
TEAL     = (64, 190, 210)
GOLD     = (255, 217, 122)        # gold sigil
CREAM    = (255, 240, 214)
CHROME_L = (235, 238, 245)        # chrome highlight
CHROME_M = (150, 158, 178)        # chrome mid
CHROME_D = (70, 76, 100)          # chrome shadow
RIM      = (150, 110, 255)        # violet rim light on the traveller


def lerp(a, b, t):
    return a + (b - a) * t


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


# ------------------------------------------------------------------ layers
def vgrad(stops):
    """Vertical gradient, stops = [(pos, (r,g,b)), ...]; returns float32 HxWx3."""
    ys = np.linspace(0.0, 1.0, H, dtype=np.float32)
    cols = np.zeros((H, 3), dtype=np.float32)
    pos = np.array([s[0] for s in stops], dtype=np.float32)
    for c in range(3):
        vals = np.array([s[1][c] for s in stops], dtype=np.float32)
        cols[:, c] = np.interp(ys, pos, vals)
    return np.repeat(cols[:, None, :], W, axis=1)


def add_cloud(img, cx, cy, rx, ry, color, peak):
    """Add one soft elliptical nebula cloud (additive) to a float32 canvas."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx = (xx - cx) / rx
    dy = (yy - cy) / ry
    d2 = dx * dx + dy * dy
    fall = np.exp(-d2 * 2.2) * peak
    col = np.array(color, dtype=np.float32)
    img += fall[..., None] * col[None, None, :]
    return img


def add_glow_disc(img, cx, cy, r, color, peak):
    """Add one soft radial glow disc (additive) to a float32 canvas."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / r
    fall = np.clip(1.0 - d, 0.0, 1.0) ** 2 * peak
    col = np.array(color, dtype=np.float32)
    img += fall[..., None] * col[None, None, :]
    return img


def to_pil(arr):
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def make_stars(n, ymin=0, ymax=1500, seed=7):
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        x = rng.uniform(0, W)
        y = rng.uniform(ymin, ymax)
        r = rng.choice([1, 1, 1, 2, 2, 3])
        b = rng.uniform(90, 255)
        out.append((x, y, r, b))
    return out


def draw_stars(dr, stars, t, twinkle=0.0):
    for (x, y, r, b) in stars:
        if twinkle:
            b2 = b * (0.75 + 0.25 * math.sin(t * 1.7 + x * 0.05 + y * 0.03))
        else:
            b2 = b
        v = int(clamp(b2, 0, 255))
        dr.ellipse([x - r, y - r, x + r, y + r], fill=(v, v, min(255, v + 20)))


def make_ridge(base_y, jag, seed):
    """Precomputed jagged ridge points (static per shot, else it would
    wiggle every frame)."""
    rng = random.Random(seed)
    pts = [(0, H)]
    x = 0
    while x < W:
        step = rng.uniform(60, 170)
        pts.append((x, base_y + rng.uniform(-jag, jag)))
        x += step
    pts.append((W, H))
    return pts


# one ridge per shot that has one; shots 1 and 8 share theirs (same framing)
RIDGES = {
    0: make_ridge(1560, 90, 101),
    3: make_ridge(1620, 70, 103),
    5: make_ridge(1500, 60, 105),
    6: make_ridge(1580, 80, 106),
    7: make_ridge(1560, 90, 101),
}


def gradient_fill_poly(base_img, pts, top_col, bot_col):
    """Fill a polygon with a vertical gradient (chrome look)."""
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).polygon(pts, fill=255)
    grad = np.zeros((H, W, 3), dtype=np.float32)
    ys = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    top = np.array(top_col, dtype=np.float32)
    bot = np.array(bot_col, dtype=np.float32)
    col = top[None, None, :] * (1 - ys) + bot[None, None, :] * ys
    grad = np.repeat(col, W, axis=1)
    grad_img = Image.fromarray(np.clip(grad, 0, 255).astype(np.uint8), "RGB")
    base_img.paste(grad_img, (0, 0), mask)

# ------------------------------------------------------- drawn elements
def draw_sigil(dr, glow, cx, cy, r, rot, color, alpha=255, flare=1.0):
    """Concentric glowing sigil: rings, radial ticks, rune diamonds, inner star."""
    a = max(12, int(alpha * flare))
    edge = tuple(list(color) + [a])
    # outer + inner rings
    for rr, wdt in ((r, 6), (r * 0.78, 3), (r * 0.45, 3)):
        dr.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=edge, width=wdt)
    # radial ticks on the outer ring
    for k in range(24):
        ang = rot + k * math.pi / 12
        x1 = cx + math.cos(ang) * r * 0.86
        y1 = cy + math.sin(ang) * r * 0.86
        x2 = cx + math.cos(ang) * r * 0.98
        y2 = cy + math.sin(ang) * r * 0.98
        dr.line([x1, y1, x2, y2], fill=edge, width=3)
    # rune diamonds on the middle ring
    for k in range(8):
        ang = rot * 0.6 + k * math.pi / 4
        x = cx + math.cos(ang) * r * 0.78
        y = cy + math.sin(ang) * r * 0.78
        s = r * 0.055
        dr.polygon([(x, y - s), (x + s, y), (x, y + s), (x - s, y)], fill=edge)
    # inner four-point star
    s = r * 0.34
    dr.polygon(
        [(cx, cy - s), (cx + s * 0.28, cy - s * 0.28), (cx + s, cy),
         (cx + s * 0.28, cy + s * 0.28), (cx, cy + s),
         (cx - s * 0.28, cy + s * 0.28), (cx - s, cy),
         (cx - s * 0.28, cy - s * 0.28)],
        fill=edge,
    )
    # soft core glow
    g = ImageDraw.Draw(glow)
    g.ellipse([cx - r * 0.5, cy - r * 0.5, cx + r * 0.5, cy + r * 0.5],
              fill=tuple(list(color) + [int(46 * flare)]))


def draw_traveller(dr, glow, x, y, s, t, staff=True, rim=True):
    """The hooded traveller: dark cloak silhouette, pointed hood, staff
    with a glowing orb. (x, y) is the ground point; s is the height."""
    bob = math.sin(t * 1.4) * 0.015 * s
    y = y + bob
    hip_y = y - 0.52 * s
    sh_y = y - 0.82 * s
    head_y = y - 0.94 * s
    # cloak: flared trapezoid with a wavy hem
    hem = [(x - 0.30 * s, y), (x - 0.20 * s, y - 6), (x - 0.08 * s, y),
           (x + 0.06 * s, y - 7), (x + 0.18 * s, y), (x + 0.30 * s, y - 5)]
    cloak = [(x - 0.13 * s, sh_y), (x + 0.13 * s, sh_y)] + hem[::-1]
    dr.polygon(cloak, fill=INK + (255,))
    # hood: pointed cowl over the head
    dr.polygon([(x - 0.11 * s, sh_y + 4), (x, head_y - 0.16 * s),
                (x + 0.11 * s, sh_y + 4)], fill=INK + (255,))
    dr.ellipse([x - 0.085 * s, head_y - 0.06 * s,
                x + 0.085 * s, head_y + 0.10 * s], fill=INK + (255,))
    # face shadow: a darker hollow under the hood
    dr.ellipse([x - 0.05 * s, head_y - 0.01 * s,
                x + 0.05 * s, head_y + 0.08 * s], fill=(0, 0, 0, 255))
    # violet rim light on the traveller's left edge
    if rim:
        dr.line([x - 0.12 * s, sh_y + 2, x - 0.27 * s, y - 8],
                fill=RIM + (200,), width=3)
        dr.arc([x - 0.12 * s, head_y - 0.15 * s,
                x + 0.02 * s, head_y + 0.10 * s],
               start=100, end=260, fill=RIM + (200,), width=3)
    # staff in the right hand, orb glowing at its tip
    if staff:
        sx = x + 0.20 * s
        dr.line([sx, y, sx + 0.04 * s, y - 1.02 * s],
                fill=(24, 16, 40, 255), width=max(3, int(0.02 * s)))
        ox, oy = sx + 0.04 * s, y - 1.06 * s
        g = ImageDraw.Draw(glow)
        g.ellipse([ox - 26, oy - 26, ox + 26, oy + 26],
                  fill=tuple(list(GOLD) + [90]))
        dr.ellipse([ox - 9, oy - 9, ox + 9, oy + 9], fill=GOLD + (255,))
        dr.ellipse([ox - 4, oy - 4, ox + 4, oy + 4], fill=CREAM + (255,))


def draw_octahedron(img, dr, cx, cy, r, rot, shade=1.0):
    """Floating chrome octahedron: two shaded faces + bright edges."""
    a = rot
    top = (cx, cy - r)
    bot = (cx, cy + r)
    left = (cx - r * 0.82, cy + r * 0.18 * math.sin(a))
    right = (cx + r * 0.82, cy - r * 0.18 * math.sin(a))
    mid_l = (cx - r * 0.82, cy)
    mid_r = (cx + r * 0.82, cy)
    gradient_fill_poly(img, [top, right, bot], CHROME_L, CHROME_M)
    gradient_fill_poly(img, [top, bot, left], CHROME_M, CHROME_D)
    for p, q in ((top, right), (right, bot), (bot, left), (left, top),
                 (top, mid_r), (top, mid_l)):
        dr.line([p, q], fill=(255, 255, 255, 220), width=3)


def draw_planet(img, dr, cx, cy, r):
    """Big chrome planet with bands and a thin ring."""
    gradient_fill_poly(img, _circle_pts(cx, cy, r), (210, 214, 228), (88, 92, 122))
    dr.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255, 160), width=3)
    # horizontal bands
    for fy, fw in ((-0.45, 0.88), (-0.1, 0.97), (0.3, 0.9)):
        y = cy + fy * r
        wdt = fw * r
        dr.line([cx - wdt, y, cx + wdt, y], fill=(60, 62, 90, 130), width=max(4, int(r * 0.05)))
    # ring: two arcs, front lower half brighter
    dr.arc([cx - r * 1.45, cy - r * 0.28, cx + r * 1.45, cy + r * 0.28],
           start=180, end=360, fill=(220, 225, 240, 200), width=5)
    dr.arc([cx - r * 1.45, cy - r * 0.28, cx + r * 1.45, cy + r * 0.28],
           start=0, end=180, fill=(150, 155, 185, 110), width=4)


def _circle_pts(cx, cy, r, n=48):
    return [(cx + r * math.cos(2 * math.pi * k / n),
             cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]


def draw_monolith(img, dr, x, base_y, wdt, hgt, runes_on):
    """Tall chrome slab with a column of glowing rune dashes."""
    pts = [(x, base_y), (x, base_y - hgt), (x + wdt, base_y - hgt),
           (x + wdt, base_y)]
    gradient_fill_poly(img, pts, CHROME_L, CHROME_D)
    dr.line([pts[1], pts[2]], fill=(255, 255, 255, 200), width=3)
    dr.line([pts[1], pts[0]], fill=(255, 255, 255, 110), width=2)
    if runes_on:
        for k in range(5):
            ry = base_y - hgt * (0.16 + 0.16 * k)
            dr.line([x + wdt * 0.28, ry, x + wdt * 0.72, ry],
                    fill=CYAN + (230,), width=4)


def draw_beam(glow, dr, x, top, bot, wdt, color, pulse):
    """Vertical light beam with soft edges."""
    g = ImageDraw.Draw(glow)
    g.polygon([(x - wdt, bot), (x - wdt * 0.4, top),
               (x + wdt * 0.4, top), (x + wdt, bot)],
              fill=tuple(list(color) + [int(70 * pulse)]))
    dr.line([x, top, x, bot], fill=tuple(list(color) + [int(200 * pulse)]), width=4)

# ------------------------------------------------------------- backgrounds
def build_background(i):
    """Static sky for shot i: gradient + nebula clouds + stars."""
    if i == 0:
        arr = vgrad([(0.0, DEEP), (0.55, VIOLET), (1.0, (20, 9, 38))])
        add_cloud(arr, 540, 520, 620, 300, MAGENTA, 0.55)
        add_cloud(arr, 240, 300, 420, 220, PINK, 0.45)
        add_cloud(arr, 860, 700, 480, 260, (150, 60, 200), 0.5)
        add_glow_disc(arr, 540, 480, 260, PINK, 0.35)
        stars = make_stars(260, 0, 1400, seed=11)
    elif i == 1:
        arr = vgrad([(0.0, (20, 8, 40)), (0.6, (50, 20, 90)), (1.0, (16, 8, 34))])
        add_cloud(arr, 540, 420, 700, 260, (120, 40, 170), 0.5)
        add_cloud(arr, 900, 260, 380, 200, MAGENTA, 0.4)
        stars = make_stars(200, 0, 1200, seed=12)
    elif i == 2:
        arr = vgrad([(0.0, (30, 12, 54)), (0.5, (80, 28, 112)), (1.0, (20, 10, 40))])
        add_cloud(arr, 540, 900, 700, 420, MAGENTA, 0.5)
        add_cloud(arr, 300, 500, 420, 300, PINK, 0.4)
        add_glow_disc(arr, 540, 900, 420, PINK, 0.4)
        stars = make_stars(150, 0, 1100, seed=13)
    elif i == 3:
        arr = vgrad([(0.0, (12, 6, 28)), (0.55, (40, 18, 80)), (1.0, (10, 6, 26))])
        add_cloud(arr, 540, 700, 760, 300, MAGENTA, 0.5)
        add_cloud(arr, 200, 350, 400, 220, (140, 60, 190), 0.45)
        stars = make_stars(320, 0, 1500, seed=14)
    elif i == 4:
        arr = vgrad([(0.0, (8, 5, 20)), (0.6, (18, 10, 38)), (1.0, (6, 4, 16))])
        add_cloud(arr, 540, 500, 700, 300, (90, 40, 150), 0.35)
        stars = make_stars(380, 0, 1600, seed=15)
    elif i == 5:
        arr = vgrad([(0.0, (24, 10, 44)), (0.55, (66, 24, 100)), (1.0, (18, 8, 32))])
        add_cloud(arr, 540, 480, 700, 280, (130, 50, 180), 0.5)
        add_cloud(arr, 150, 300, 380, 200, MAGENTA, 0.4)
        stars = make_stars(200, 0, 1200, seed=16)
    elif i == 6:
        arr = vgrad([(0.0, (16, 8, 36)), (0.5, (58, 22, 96)), (1.0, (12, 6, 28))])
        add_cloud(arr, 540, 600, 720, 320, PINK, 0.5)
        add_cloud(arr, 880, 300, 420, 240, MAGENTA, 0.45)
        stars = make_stars(240, 0, 1300, seed=17)
    else:
        arr = vgrad([(0.0, (34, 14, 58)), (0.55, (96, 34, 128)), (1.0, (30, 12, 48))])
        add_cloud(arr, 540, 520, 640, 320, PINK, 0.65)
        add_cloud(arr, 240, 300, 420, 220, GOLD, 0.3)
        add_cloud(arr, 860, 700, 480, 260, MAGENTA, 0.55)
        add_glow_disc(arr, 540, 480, 300, GOLD, 0.3)
        stars = make_stars(260, 0, 1400, seed=18)
    img = to_pil(arr)
    dr = ImageDraw.Draw(img)
    draw_stars(dr, stars, 0.0)
    return img


BACKGROUNDS = [build_background(i) for i in range(SHOTS)]


# ------------------------------------------------------------------- shots
def shot_frame(i, lt, tg):
    """One frame of shot i at local time lt (0..7.5). Returns PIL RGB."""
    img = BACKGROUNDS[i].copy()
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    p = clamp(lt / SHOT_LEN)          # 0..1 progress through the shot
    if i == 0:
        # Ridge opening: traveller under the nebula, sigil ring above.
        dr.polygon(RIDGES[0], fill=INK)
        draw_sigil(dr, glow, 540, 620, 210, tg * 0.12, CYAN, alpha=200)
        draw_traveller(dr, glow, 540, 1560, 430, tg)
        add = ImageDraw.Draw(glow)
        add.ellipse([470, 1490, 610, 1560], fill=tuple(list(CYAN) + [40]))
    elif i == 1:
        # Chrome octahedra drift over a dark floor; traveller walks by.
        dr.rectangle([0, 1420, W, H], fill=(12, 7, 26, 255))
        # neon perspective grid on the floor (80s chrome-floor feel)
        for k in range(-6, 7):
            dr.line([540 + k * 40, 1420, 540 + k * 190, 1920],
                    fill=CYAN + (50,), width=2)
        for yy in (1460, 1520, 1600, 1700, 1820):
            dr.line([0, yy, W, yy], fill=CYAN + (45,), width=2)
        for k, (ox, oy, rr, sp) in enumerate(
                ((300, 700, 150, 0.25), (760, 520, 200, -0.18), (540, 880, 120, 0.3))):
            yy = oy + math.sin(tg * 0.5 + k * 2.1) * 26
            draw_octahedron(img, dr, ox, yy, rr, tg * sp + k)
            g = ImageDraw.Draw(glow)
            g.ellipse([ox - rr, 1420, ox + rr, 1480],
                      fill=tuple(list(CYAN) + [26]))
        tx = 180 + p * 720
        draw_traveller(dr, glow, tx, 1420, 300, tg)
    elif i == 2:
        # Close on the sigil: the traveller below gazes up as it flares.
        flare = 1.0 + 0.9 * math.exp(-((lt - 3.8) ** 2) / 0.5)
        draw_sigil(dr, glow, 540, 880, 430, tg * 0.1, GOLD, alpha=230, flare=flare)
        draw_traveller(dr, glow, 540, 1920, 260, tg)
        if lt > 3.8:
            rr = 430 + (lt - 3.8) * 260
            a = max(0, int(200 * (1 - (lt - 3.8) / 1.6)))
            dr.ellipse([540 - rr, 880 - rr, 540 + rr, 880 + rr],
                       outline=GOLD + (a,), width=5)
    elif i == 3:
        # Chrome planet rises over the horizon.
        cy = 1560 - p * 420
        draw_planet(img, dr, 540, cy, 380)
        dr.polygon(RIDGES[3], fill=INK)
        draw_traveller(dr, glow, 830, 1540, 240, tg, staff=False)
    elif i == 4:
        # Light bridge over the void; the traveller crosses it.
        for k in range(9):
            bx = 540 + (k - 4) * 0
            by = 700 + k * 105
            wdt = 26 + k * 26
            lit = p * 9 > k
            col = CYAN + (235,) if lit else (70, 90, 130, 140)
            dr.polygon([(540 - wdt, by), (540 + wdt, by),
                        (540 + wdt + 26, by + 84), (540 - wdt - 26, by + 84)],
                       fill=col)
        tx = 540
        ty = 700 + p * 8 * 105
        ts = 150 + p * 220
        draw_traveller(dr, glow, tx, min(ty, 1640), ts, tg)
    elif i == 5:
        # Circle of rune monoliths; the traveller stands in the middle.
        dr.polygon(RIDGES[5], fill=INK)
        mono = [(150, 620, 150), (390, 760, 190), (640, 820, 210),
                (890, 760, 190), (1080, 620, 150)]
        for k, (mx, mh, mw) in enumerate(mono):
            on = (int(tg * 2.2) % 5) == k
            draw_monolith(img, dr, mx - mw // 2, 1500, mw, mh, on)
        g = ImageDraw.Draw(glow)
        g.ellipse([400, 1420, 680, 1520], fill=tuple(list(CYAN) + [46]))
        draw_traveller(dr, glow, 540, 1500, 330, tg)
    elif i == 6:
        # The staff rises; a beam opens the sky; sigils orbit.
        dr.polygon(RIDGES[6], fill=INK)
        pulse = 0.75 + 0.25 * math.sin(tg * 2.0)
        draw_beam(glow, dr, 540, 120, 1580, 90, CREAM, pulse)
        draw_traveller(dr, glow, 540, 1580, 460, tg)
        for k, (rr, sp, ph, yoff) in enumerate(
                ((300, 0.5, 0.0, 0), (420, -0.35, 2.1, -150),
                 (240, 0.8, 4.0, 140))):
            ang = tg * sp + ph
            sx = 540 + math.cos(ang) * rr
            sy = 1120 + yoff + math.sin(ang) * rr * 0.5
            draw_sigil(dr, glow, sx, sy, 74, tg * 0.4, CYAN, alpha=190)
    else:
        # Return to the ridge: same framing as shot 1, brighter, sigil gold.
        dr.polygon(RIDGES[7], fill=INK)
        draw_sigil(dr, glow, 540, 620, 230, tg * 0.12, GOLD, alpha=230)
        draw_traveller(dr, glow, 540, 1560, 430, tg)
        add = ImageDraw.Draw(glow)
        add.ellipse([460, 1480, 620, 1560], fill=tuple(list(GOLD) + [52]))
    # glow pass: blur the glow layer, screen it on, then crisp overlay
    glow_blur = glow.filter(ImageFilter.GaussianBlur(22)).convert("RGB")
    img = ImageChops.screen(img, glow_blur)
    img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    # slow camera zoom (per shot)
    zooms = [(1.00, 1.07), (1.00, 1.04), (1.02, 1.08), (1.00, 1.05),
             (1.00, 1.04), (1.00, 1.05), (1.00, 1.06), (1.07, 1.00)]
    z0, z1 = zooms[i]
    z = z0 + (z1 - z0) * p
    cw, ch = int(W / z), int(H / z)
    x0, y0 = (W - cw) // 2, (H - ch) // 2
    img = img.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.LANCZOS)
    return img


def frame_at(tg):
    """Frame at global time tg (0..60), with 0.5 s dissolves between shots."""
    i = min(SHOTS - 1, int(tg / SHOT_LEN))
    lt = tg - i * SHOT_LEN
    img = shot_frame(i, lt, tg)
    if i > 0 and lt < 0.5:
        prev = shot_frame(i - 1, SHOT_LEN - 0.5 + lt, tg)
        img = Image.blend(prev, img, lt / 0.5)
    return img

# -------------------------------------------------------------------- audio
SR = 44100


def _tone(freq, dur, harmonics=(1.0, 0.5, 0.25), detune=1.003):
    """One soft synth voice: summed sines with a slow decay envelope."""
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float32) / SR
    env = np.exp(-t * 1.1)
    sig = np.zeros(n, dtype=np.float32)
    for h, g in enumerate(harmonics, start=1):
        sig += g * np.sin(2 * np.pi * freq * h * t)
        sig += g * 0.4 * np.sin(2 * np.pi * freq * detune * h * t)
    return sig * env


def synth_audio(path):
    """60 s of original synth pads + sparse bells. Returns the WAV path."""
    n = int(DUR * SR)
    mix = np.zeros((n, 2), dtype=np.float32)
    # pad chords: Am9 - Fmaj7 - Cmaj7 - G6, 15 s each, crossfading
    chords = [
        [110.00, 130.81, 164.81, 196.00, 246.94],   # Am9
        [87.31, 110.00, 130.81, 164.81],           # Fmaj7
        [130.81, 164.81, 196.00, 246.94],          # Cmaj7
        [98.00, 123.47, 146.83, 164.81],           # G6
    ]
    for ci, notes in enumerate(chords):
        start = int(ci * 15 * SR)
        seg = int(18 * SR)                          # 3 s overlap into next
        tt = np.arange(seg, dtype=np.float32) / SR
        attack = np.clip(tt / 2.5, 0, 1)
        release = np.clip((seg / SR - tt) / 3.0, 0, 1)
        env = np.minimum(attack, release) ** 1.5
        for fi, f in enumerate(notes):
            voice = np.zeros(seg, dtype=np.float32)
            for h, g in ((1, 1.0), (2, 0.45), (3, 0.2)):
                voice += g * np.sin(2 * np.pi * f * h * tt)
                voice += g * 0.35 * np.sin(2 * np.pi * f * 1.003 * h * tt)
            voice *= env * 0.05
            lo = start
            hi = min(n, start + seg)
            mix[lo:hi, 0] += voice[:hi - lo]
            mix[lo:hi, 1] += voice[:hi - lo] * 0.98
        # low drone on the chord root
        root = notes[0] / 2
        drone = 0.06 * np.sin(2 * np.pi * root * tt) * env
        mix[start:min(n, start + seg), 0] += drone[:min(seg, n - start)]
        mix[start:min(n, start + seg), 1] += drone[:min(seg, n - start)]
    # sparse pentatonic bells
    scale = [440.00, 523.25, 587.33, 659.25, 783.99, 880.00]
    bell_times = [4.0, 8.5, 13.0, 19.0, 24.5, 29.0, 34.5, 39.0,
                  44.0, 49.5, 54.0, 57.5]
    for bi, bt in enumerate(bell_times):
        f = scale[(bi * 2 + 1) % len(scale)]
        sig = _tone(f, 3.0, harmonics=(1.0, 0.4, 0.15))
        s0 = int(bt * SR)
        s1 = min(n, s0 + len(sig))
        mix[s0:s1, 0] += sig[:s1 - s0] * 0.16
        mix[s0:s1, 1] += sig[:s1 - s0] * 0.16
        # one soft echo
        e0 = int((bt + 0.35) * SR)
        e1 = min(n, e0 + len(sig))
        mix[e0:e1, 0] += sig[:e1 - e0] * 0.05
        mix[e0:e1, 1] += sig[:e1 - e0] * 0.05
    # master fades + normalize
    t = np.arange(n, dtype=np.float32) / SR
    mix *= np.clip(t / 2.0, 0, 1)[:, None]
    mix *= np.clip((DUR - t) / 3.0, 0, 1)[:, None]
    peak = np.max(np.abs(mix))
    if peak > 0:
        mix *= 0.85 / peak
    import wave
    pcm = (mix * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return path


# ------------------------------------------------------------------- build
SHEET_CMDS = r"""
D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 video.mp4)
for i in 0 1 2 3 4 5 6 7; do
  T=$(awk -v i=$i -v d="$D" 'BEGIN { printf "%.3f", (i + 0.5) * d / 8 }')
  ffmpeg -v error -y -ss "$T" -i video.mp4 -frames:v 1 \
    -vf "scale=248:441:force_original_aspect_ratio=decrease,pad=248:441:(ow-iw)/2:(oh-ih)/2:black" still-$i.png
done
ffmpeg -v error -y -i still-%d.png -vf "tile=4x2:padding=4:color=black" -frames:v 1 -q:v 3 keyframes.jpg
"""


def make_sheet(repo_dir):
    subprocess.run(["bash", "-c", SHEET_CMDS], cwd=repo_dir, check=True)
    for i in range(8):
        p = os.path.join(repo_dir, f"still-{i}.png")
        if os.path.exists(p):
            os.remove(p)


def render_video(repo_dir, test=False):
    audio = os.path.join(repo_dir, "audio.wav")
    synth_audio(audio)
    out = os.path.join(repo_dir, "video.mp4")
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
           "-i", audio, "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
           "-preset", "medium", "-c:a", "aac", "-b:a", "160k",
           "-movflags", "+faststart", "-t", str(int(DUR)), out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for f in range(NFRAMES):
            tg = f / FPS
            frame = frame_at(tg)
            proc.stdin.write(frame.tobytes())
            if f % 240 == 0:
                print(f"frame {f}/{NFRAMES} ({tg:.1f}s)", flush=True)
    finally:
        proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed with code {proc.returncode}")
    os.remove(audio)
    return out


def test_stills(repo_dir):
    """Render the 8 sheet sample times (middles of the 8 shots)."""
    for k in range(8):
        tg = (k + 0.5) * SHOT_LEN
        frame_at(tg).save(os.path.join(repo_dir, f"probe-{k+1}.png"))
        print("wrote", f"probe-{k+1}.png", flush=True)


def main():
    repo_dir = os.path.dirname(os.path.abspath(__file__))
    if "--test" in sys.argv:
        test_stills(repo_dir)
        return
    print("rendering video...", flush=True)
    out = render_video(repo_dir)
    print("making keyframes sheet...", flush=True)
    make_sheet(repo_dir)
    size = os.path.getsize(out)
    sheet = os.path.getsize(os.path.join(repo_dir, "keyframes.jpg"))
    print(f"done: {out} ({size/1e6:.1f} MB), keyframes.jpg ({sheet/1e3:.0f} KB)")


if __name__ == "__main__":
    main()
