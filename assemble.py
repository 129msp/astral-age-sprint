#!/usr/bin/env python3
"""Assemble the cinematic v2 video from the 8 restyled stills.

The stills were restyled from the v1 procedural frames into a cinematic,
photorealistic fantasy look (detailed nebula, rocky cliffs, fabric cloak,
rim light, god rays, embers). This program turns them into a 60-second
vertical video with the motion the brief asks for:

- slow dolly-in per shot (shot 8 dollies out, mirroring shot 1)
- gentle vertical tilt drift
- twinkling stars, drifting dust and embers
- a slow breathing glow pulse on each shot's light source
- match-cut transitions through a white-gold light flash
- 35mm film grain + vignette

The synth-pad audio is reused from v1 (same program, same chords).
Output: video-v2.mp4 (1080x1920, 24 fps, H.264 + AAC, 60 s).
"""
import math
import os
import random
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 1920
FPS = 24
SHOT_LEN = 7.5
FRAMES_PER_SHOT = int(SHOT_LEN * FPS)      # 180
SHOTS = 8
TOTAL = SHOTS * FRAMES_PER_SHOT            # 1440

REPO = os.path.dirname(os.path.abspath(__file__))

STILLS = [
    "stills/restyle-1.png",
    "stills/restyle-2.png",
    "stills/restyle-3.png",
    "stills/restyle-4.png",
    "stills/restyle-5.png",
    "stills/restyle-6.png",
    "stills/restyle-7.png",
    "stills/restyle-8.png",
]

# breathing glow pulse: (relative x, relative y, color) per shot
PULSES = [
    (0.50, 0.30, (89, 247, 255)),    # cyan sigil
    (0.62, 0.26, (190, 230, 255)),   # crystals
    (0.50, 0.44, (255, 217, 122)),   # gold sigil
    (0.50, 0.58, (200, 210, 235)),   # planet
    (0.50, 0.52, (89, 247, 255)),   # stairs
    (0.13, 0.58, (89, 247, 255)),   # rune monolith
    (0.50, 0.28, (255, 240, 214)),   # beam
    (0.50, 0.30, (255, 217, 122)),   # gold sigil
]

_rng = random.Random(20261208)
# twinkling stars (sky region only) and rising embers, per shot
TWINKLES = []
EMBERS = []
for _ in range(SHOTS):
    TWINKLES.append([
        (_rng.uniform(0, W), _rng.uniform(0, H * 0.55),
         _rng.uniform(1, 2.6), _rng.uniform(0.4, 1.4), _rng.uniform(0, 6.28))
        for _ in range(46)
    ])
    EMBERS.append([
        (_rng.uniform(0, W), _rng.uniform(H * 0.25, H),
         _rng.uniform(1.2, 3.2), _rng.uniform(6, 16), _rng.uniform(0, 6.28))
        for _ in range(34)
    ])

# vignette mask (edges darkened to ~0.80)
_yy, _xx = np.mgrid[0:H, 0:W].astype(np.float32)
_dx = (_xx - W / 2) / (W / 2)
_dy = (_yy - H / 2) / (H / 2)
VIGNETTE = (1.0 - 0.20 * np.clip(_dx ** 2 + _dy ** 2 - 0.55, 0, 1) ** 1.5)
VIGNETTE = VIGNETTE[..., None].astype(np.float32)
_grain_rng = np.random.default_rng(99)


def load_stills():
    out = []
    for name in STILLS:
        im = Image.open(os.path.join(REPO, name)).convert("RGB")
        out.append(im.resize((W, H), Image.LANCZOS))
    return out


BASE = load_stills()


def shot_frame(i, lf):
    """One frame of shot i at local frame lf (0..179)."""
    p = lf / (FRAMES_PER_SHOT - 1)
    tg = (i * FRAMES_PER_SHOT + lf) / FPS
    # dolly-in (shot 8 dollies out to mirror shot 1)
    z = (1.08 - 0.08 * p) if i == 7 else (1.00 + 0.08 * p)
    cw, ch = int(W / z), int(H / z)
    x0 = (W - cw) // 2
    y0 = int((H - ch) // 2 + math.sin(p * math.pi) * 12 - 6)
    img = BASE[i].crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.LANCZOS)
    # breathing glow on the shot's light source
    px, py, col = PULSES[i]
    cx, cy = px * W, py * H
    arr = np.asarray(img).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / 420.0
    pulse = 0.10 + 0.08 * math.sin(tg * 1.1)
    fall = np.clip(1.0 - d, 0.0, 1.0) ** 2 * pulse
    arr += fall[..., None] * np.array(col, dtype=np.float32)[None, None, :]
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    # twinkles + embers overlay
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    for (x, y, r, f, ph) in TWINKLES[i]:
        a = 0.45 + 0.55 * math.sin(tg * f * 2.0 + ph)
        v = int(200 * max(0.0, a))
        dr.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, v))
    for (x, y, r, sp, ph) in EMBERS[i]:
        yy2 = (y - tg * sp * 14) % H
        xx2 = x + math.sin(tg * 0.7 + ph) * 12
        a = 0.35 + 0.30 * math.sin(tg * 2.2 + ph)
        v = int(255 * max(0.0, a))
        warm = (255, 190, 120, v) if (int(ph * 10) % 2 == 0) else (160, 220, 255, v)
        dr.ellipse([xx2 - r, yy2 - r, xx2 + r, yy2 + r], fill=warm)
    glow = ov.filter(ImageFilter.GaussianBlur(2))
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
    # film grain + vignette
    arr = np.asarray(img).astype(np.int16)
    grain = _grain_rng.integers(-6, 7, size=(H, W, 1)).astype(np.int16)
    arr = np.clip((arr + grain).astype(np.float32) * VIGNETTE, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def render():
    audio = os.path.join(REPO, "audio-v1.aac")
    if not os.path.exists(audio):
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", os.path.join(REPO, "video.mp4"),
             "-vn", "-c:a", "copy", audio],
            check=True)
    out = os.path.join(REPO, "video-v2.mp4")
    cmd = ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
           "-i", audio, "-map", "0:v", "-map", "1:a",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19",
           "-preset", "medium", "-c:a", "aac", "-b:a", "160k",
           "-movflags", "+faststart", "-t", "60", out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for f in range(TOTAL):
            i = min(SHOTS - 1, f // FRAMES_PER_SHOT)
            lf = f % FRAMES_PER_SHOT
            frame = shot_frame(i, lf)
            # match-cut transition: last 12 frames blend into the next
            # shot through a white-gold light flash
            if i < SHOTS - 1 and lf >= FRAMES_PER_SHOT - 12:
                q = (lf - (FRAMES_PER_SHOT - 12)) / 12.0
                nxt = shot_frame(i + 1, lf - (FRAMES_PER_SHOT - 12))
                frame = Image.blend(frame, nxt, q)
                flash = Image.new("RGB", (W, H),
                                  (255, 240, 200))
                frame = Image.blend(frame, flash, math.sin(math.pi * q) * 0.28)
            proc.stdin.write(frame.tobytes())
            if f % 240 == 0:
                print(f"frame {f}/{TOTAL}", flush=True)
    finally:
        proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed with code {proc.returncode}")
    print("done:", out, os.path.getsize(out) / 1e6, "MB")


if __name__ == "__main__":
    render()
