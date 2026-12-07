"""Tüm video türlerinin ortak parçaları: yazı, top görselleri, ekranlar, ses, kodlayıcı."""
import math
import os
import random
import subprocess
import sys
import wave
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

W, H, FPS = 1080, 1920, 30
HERE = os.path.dirname(os.path.abspath(__file__))
GOLD = (255, 209, 102)
GREEN = (110, 230, 140)
GREY = (190, 200, 220)
COUNTDOWN = 3.0

PALETTES = [
    dict(bg=(14, 21, 38), bg2=(17, 27, 48), wall=(7, 11, 20), neon=(63, 167, 255), accent=(255, 61, 127)),
    dict(bg=(28, 14, 40), bg2=(36, 18, 52), wall=(12, 6, 18), neon=(190, 110, 255), accent=(255, 200, 60)),
    dict(bg=(10, 30, 24), bg2=(12, 38, 30), wall=(4, 14, 10), neon=(80, 230, 160), accent=(255, 120, 60)),
    dict(bg=(38, 14, 18), bg2=(48, 18, 24), wall=(16, 6, 8), neon=(255, 110, 90), accent=(80, 200, 255)),
]


# ---------------------------------------------------------------- yazı
def _find_font():
    for p in (os.path.join(HERE, "fonts", "font.ttf"),
              r"C:\Windows\Fonts\segoeuib.ttf",
              r"C:\Windows\Fonts\arialbd.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
              "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        if os.path.exists(p):
            return p
    sys.exit("Kalın bir TTF yazı tipi bulunamadı (fonts/font.ttf koyun).")


FONT_PATH = _find_font()


@lru_cache(maxsize=256)
def F(size):
    return ImageFont.truetype(FONT_PATH, max(6, int(size)))


def hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def txt(d, xy, s, size, fill=(255, 255, 255), anchor="mm", stroke=4, sfill=(0, 0, 0)):
    d.text(xy, s, font=F(size), fill=fill, anchor=anchor, stroke_width=int(stroke), stroke_fill=sfill)


@lru_cache(maxsize=1024)
def fit(s, max_w, size):
    """Yazının max_w genişliğe sığdığı en büyük punto."""
    while size > 8 and F(size).getlength(s) > max_w:
        size -= 2
    return size


# ---------------------------------------------------------------- top görselleri
BASE_R = 300


def _draw_ball(item, r, s=2):
    size = (2 * r + 4) * s
    c = size / 2
    rr = r * s
    box = (c - rr, c - rr, c + rr, c + rr)
    cols = [hex2rgb(x) for x in (item["colors"] if "colors" in item else [item["c1"], item["c2"]])]
    c1, c2 = cols[0], cols[1]
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    pat = item.get("pattern", "ring")
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse(box, fill=255)
    if pat in ("half", "stripes", "bands_h", "bands_v"):
        layer = Image.new("RGBA", (size, size), c1)
        ld = ImageDraw.Draw(layer)
        if pat == "half":
            ld.rectangle((c, 0, size, size), fill=c2)
        elif pat == "stripes":
            sw = 2 * rr / 5
            for k in range(1, 5, 2):
                ld.rectangle((c - rr + k * sw, 0, c - rr + (k + 1) * sw, size), fill=c2)
        else:
            n = len(cols)
            for k, col in enumerate(cols):
                a0, a1 = c - rr + 2 * rr * k / n, c - rr + 2 * rr * (k + 1) / n
                if pat == "bands_h":
                    ld.rectangle((0, a0, size, a1 + 1), fill=col)
                else:
                    ld.rectangle((a0, 0, a1 + 1, size), fill=col)
        img.paste(layer, (0, 0), mask)
    elif pat == "disc":
        d.ellipse(box, fill=c1)
        ir = rr * 0.42
        d.ellipse((c - ir, c - ir, c + ir, c + ir), fill=c2)
    else:
        d.ellipse(box, fill=c2)
        ir = rr * 0.76
        d.ellipse((c - ir, c - ir, c + ir, c + ir), fill=c1)
    d.ellipse(box, outline=(255, 255, 255), width=int(max(2, r * 0.09) * s))
    label = item.get("short") or item["name"][:4].upper()
    fs = fit(label, int(1.5 * rr), int(rr * 0.8))
    d.text((c, c + s), label, font=F(fs), fill=(255, 255, 255), anchor="mm",
           stroke_width=max(2, int(fs * 0.12)), stroke_fill=(0, 0, 0))
    return img


@lru_cache(maxsize=64)
def _base(key):
    return _draw_ball(_ITEMS[key], BASE_R)


_ITEMS = {}


def ball_img(item, r):
    """Verilen yarıçapta top görseli (önbellekli)."""
    key = item["name"]
    _ITEMS[key] = item
    return _ball_sized(key, int(round(r)))


@lru_cache(maxsize=4096)
def _ball_sized(key, r):
    if r <= 70:
        return _draw_ball(_ITEMS[key], r, s=4).resize((2 * r + 4, 2 * r + 4), Image.LANCZOS)
    return _base(key).resize((2 * r + 4, 2 * r + 4), Image.LANCZOS)


@lru_cache(maxsize=256)
def glow_img(r, color=GOLD):
    s = 4
    size = (2 * r + 40) * s
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = size / 2
    for k in range(10, 0, -1):
        rr = (r + 4 + k * 1.6) * s
        d.ellipse((c - rr, c - rr, c + rr, c + rr), fill=color + (int(14 + (10 - k) * 9),))
    return img.resize((2 * r + 40, 2 * r + 40), Image.LANCZOS)


def paste_c(frame, im, x, y):
    frame.paste(im, (int(x - im.width / 2), int(y - im.height / 2)), im)


def panel(w, h, alpha=175, radius=24):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=(8, 12, 24, alpha),
                                         outline=(255, 255, 255, 60), width=2)
    return im


def bar_sprite(L, t=14, color=(255, 61, 127)):
    s = 4
    w, h = (L + 4) * s, (t + 4) * s
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((2 * s, 2 * s, w - 2 * s, h - 2 * s), radius=t * s / 2,
                                         fill=color, outline=(255, 230, 240), width=2 * s)
    return im.resize((L + 4, t + 4), Image.LANCZOS)


def hub_sprite(color=(255, 61, 127), r=12):
    s = 4
    size = (2 * r + 4) * s
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    c = size / 2
    ImageDraw.Draw(im).ellipse((c - r * s, c - r * s, c + r * s, c + r * s), fill=(255, 255, 255),
                               outline=color, width=4 * s)
    return im.resize((2 * r + 4, 2 * r + 4), Image.LANCZOS)


def background(pal, h=H):
    img = Image.new("RGB", (W, h), pal["bg"])
    d = ImageDraw.Draw(img)
    for y in range(0, h, 240):
        if (y // 240) % 2:
            d.rectangle((0, y, W, y + 240), fill=pal["bg2"])
    return img


# ---------------------------------------------------------------- ekran parçaları
def header(title, subtitle, h=300):
    a = np.zeros((h, W, 4), np.uint8)
    a[..., 3] = np.linspace(210, 0, h).astype(np.uint8)[:, None]
    im = Image.fromarray(a, "RGBA")
    d = ImageDraw.Draw(im)
    txt(d, (W / 2, 140), title, fit(title, 1000, 74), fill=GOLD, stroke=6)
    if subtitle:
        txt(d, (W / 2, 218), subtitle, fit(subtitle, 1000, 42), stroke=4)
    return im


def draw_countdown(d, t, y=1260):
    if t < COUNTDOWN:
        k = 3 - int(t)
        fr = t - int(t)
        txt(d, (W / 2, y), str(k), 300 * (1.25 - 0.25 * min(1, fr * 4)), fill=GOLD, stroke=10)
    elif t < COUNTDOWN + 0.9:
        txt(d, (W / 2, y), "BAŞLA!", 170, fill=GREEN, stroke=10)


def leaderboard(frame, rows, title, right_text="", x0=24, y0=280, w=384):
    """rows: [(item, sağ_yazı_veya_None, bitti_mi)]"""
    p = panel(w, len(rows) * 56 + 74)
    frame.paste(p, (x0, y0), p)
    d = ImageDraw.Draw(frame)
    txt(d, (x0 + 22, y0 + 36), title, 25, fill=GOLD, anchor="lm", stroke=0)
    if right_text:
        txt(d, (x0 + w - 24, y0 + 36), right_text, 25, fill=GREY, anchor="rm", stroke=0)
    for k, (item, rt, done) in enumerate(rows):
        yy = y0 + 92 + k * 56
        txt(d, (x0 + 34, yy), str(k + 1), 32, fill=GOLD if k == 0 else (255, 255, 255), stroke=3)
        b = ball_img(item, 19)
        frame.paste(b, (x0 + 62, yy - b.height // 2), b)
        nm = item["name"]
        lim = w - 140 - (70 if rt else 0)
        txt(d, (x0 + 118, yy), nm, fit(nm, lim, 30), anchor="lm", stroke=3)
        if rt:
            txt(d, (x0 + w - 24, yy), rt, 26, fill=GREY, anchor="rm", stroke=2)
        elif done:
            d.ellipse((x0 + w - 38, yy - 8, x0 + w - 22, yy + 8), fill=GREEN)


def winner_banner(frame, item, sub, title="KAZANAN!", by=640):
    p = panel(W - 80, 520, alpha=200, radius=36)
    frame.paste(p, (40, by), p)
    d = ImageDraw.Draw(frame)
    txt(d, (W / 2, by + 80), title, fit(title, 900, 88), fill=GOLD, stroke=6)
    paste_c(frame, ball_img(item, 95), W / 2, by + 237)
    txt(d, (W / 2, by + 420), item["name"], fit(item["name"], 940, 84), stroke=6)
    if sub:
        txt(d, (W / 2, by + 486), sub, 38, fill=GREY, stroke=3)


def podium_overlay(rows, cta1, cta2="Yorumlara yaz!", title="PODYUM"):
    """rows: [(item, alt_yazı)] en fazla 3."""
    pod = Image.new("RGBA", (W, H), (0, 0, 0, 180))
    pd = ImageDraw.Draw(pod)
    txt(pd, (W / 2, 470), title, fit(title, 960, 104), fill=GOLD, stroke=7)
    medals = [(255, 200, 40), (200, 210, 225), (205, 127, 50)]
    for k, (item, sub) in enumerate(rows):
        y = 690 + k * 220
        pd.ellipse((90, y - 46, 182, y + 46), fill=medals[k], outline=(255, 255, 255), width=4)
        txt(pd, (136, y + 2), str(k + 1), 54, fill=(30, 30, 30), stroke=0)
        b = ball_img(item, 64)
        pod.paste(b, (215, y - b.height // 2), b)
        txt(pd, (370, y - 22), item["name"], fit(item["name"], 670, 62), anchor="lm", stroke=5)
        if sub:
            txt(pd, (372, y + 40), sub, 38, fill=GREY, anchor="lm", stroke=3)
    txt(pd, (W / 2, 1390), cta1, fit(cta1, 1000, 54), stroke=5)
    txt(pd, (W / 2, 1462), cta2, 60, fill=GOLD, stroke=5)
    return pod


def paste_fade(frame, ov, k):
    if k >= 1:
        frame.paste(ov, (0, 0), ov)
    elif k > 0:
        o = ov.copy()
        o.putalpha(o.getchannel("A").point(lambda v: int(v * k)))
        frame.paste(o, (0, 0), o)


class Confetti:
    def __init__(self, colors, rng, n=170):
        self.p = [(rng.uniform(0, W), rng.uniform(-900, -20), rng.uniform(-60, 60), rng.uniform(150, 420),
                   rng.uniform(0, 6.28), rng.uniform(-6, 6), rng.choice(colors), rng.uniform(0, 6.28))
                  for _ in range(n)]

    def draw(self, d, dt):
        for x0, y0, vx, vy, ph, spn, col, rot0 in self.p:
            yy = y0 + vy * dt + 60 * dt * dt
            if yy < -20 or yy > H + 20:
                continue
            xx = x0 + vx * dt + 30 * math.sin(ph + dt * 3)
            a = rot0 + spn * dt
            ca, sa = math.cos(a) * 9, math.sin(a) * 9
            cb, sb = -math.sin(a) * 5, math.cos(a) * 5
            d.polygon([(xx + ca + cb, yy + sa + sb), (xx - ca + cb, yy - sa + sb),
                       (xx - ca - cb, yy - sa - sb), (xx + ca - cb, yy + sa - sb)], fill=col)


class Particles:
    """Patlama/kırılma parçacıkları (ekran koordinatı)."""

    def __init__(self):
        self.p = []

    def burst(self, t, x, y, color, rng, n=18, speed=500, life=0.8):
        for _ in range(n):
            a = rng.uniform(0, 2 * math.pi)
            v = rng.uniform(0.3, 1.0) * speed
            self.p.append((t, x, y, math.cos(a) * v, math.sin(a) * v, color, life, rng.uniform(3, 7)))

    def draw(self, d, t, cam=0.0):
        keep = []
        for p in self.p:
            t0, x, y, vx, vy, col, life, s = p
            dt = t - t0
            if dt < 0:
                keep.append(p)
                continue
            if dt > life:
                continue
            keep.append(p)
            k = 1 - dt / life
            xx, yy = x + vx * dt, y + vy * dt + 400 * dt * dt - cam
            r = s * k + 1
            d.ellipse((xx - r, yy - r, xx + r, yy + r), fill=col)
        self.p = keep


# ---------------------------------------------------------------- ses
SR = 44100


def _tone(freq, dur, decay, harm=()):
    t = np.arange(int(dur * SR)) / SR
    s = np.sin(2 * np.pi * freq * t)
    for mult, amp in harm:
        s += amp * np.sin(2 * np.pi * freq * mult * t)
    return (s * np.minimum(1.0, t / 0.003) * np.exp(-t * decay)).astype(np.float32)


def _sweep(f0, f1, dur, decay):
    t = np.arange(int(dur * SR)) / SR
    ph = 2 * np.pi * np.cumsum(f0 + (f1 - f0) * t / dur) / SR
    return (np.sin(ph) * np.exp(-t * decay)).astype(np.float32)


def _noise(dur, decay, lo=1, hi=None, seed=0):
    n = np.random.default_rng(seed).standard_normal(int(dur * SR)).astype(np.float32)
    if lo > 1:
        n = np.convolve(n, np.ones(lo) / lo, "same")
    if hi:
        n = n - np.convolve(n, np.ones(hi) / hi, "same")
    t = np.arange(len(n)) / SR
    return (n * np.exp(-t * decay)).astype(np.float32)


def _mix(*parts):
    """Farklı uzunluktaki sesleri (ses, kazanç) çiftleri olarak toplar."""
    n = max(len(s) for s, g in parts)
    out = np.zeros(n, np.float32)
    for s, g in parts:
        out[:len(s)] += s * g
    return out


def _whistle():
    out = np.zeros(int(1.1 * SR), np.float32)
    for st, dur in ((0, 0.14), (0.22, 0.14), (0.44, 0.55)):
        tt = np.arange(int(dur * SR)) / SR
        ph = 2 * np.pi * (2900 * tt + 80 / (2 * np.pi * 32) * np.sin(2 * np.pi * 32 * tt))
        s = np.sin(ph) * np.minimum(1, tt / 0.01) * np.minimum(1, (dur - tt) / 0.02)
        i = int(st * SR)
        out[i:i + len(s)] += s
    return out


def _crowd():
    n = np.random.default_rng(5).standard_normal(int(3.5 * SR)).astype(np.float32)
    n = np.convolve(n, np.ones(12) / 12, "same") - np.convolve(n, np.ones(120) / 120, "same")
    t = np.arange(len(n)) / SR
    return n * np.minimum(1, t / 0.3) * np.exp(-t * 0.9) * 2.2


def _fanfare():
    out = np.zeros(int(1.6 * SR), np.float32)
    for k, fr in enumerate((523, 659, 784, 1047)):
        s = _tone(fr, 0.5 if k < 3 else 1.0, 5, ((2, 0.3),))
        i = int(k * 0.12 * SR)
        out[i:i + len(s)] += s
    return out


SOUNDS = {
    "tick": lambda p: _tone(1100 * p, 0.06, 95, ((2, 0.3),)),
    "boing": lambda p: _sweep(560 * p, 240 * p, 0.22, 16),
    "thud": lambda p: _tone(210 * p, 0.09, 55, ((2.01, 0.4),)),
    "beep": lambda p: _tone(660 * p, 0.18, 14),
    "go": lambda p: _tone(990 * p, 0.45, 6, ((2, 0.25),)),
    "ding": lambda p: _tone(1320 * p, 0.5, 7, ((1.5, 0.5),)),
    "pop": lambda p: _mix((_tone(1700 * p, 0.05, 120), 1.0), (_noise(0.04, 120, hi=4), 0.5)),
    "grow": lambda p: _sweep(380 * p, 820 * p, 0.12, 14),
    "split": lambda p: _sweep(900 * p, 1500 * p, 0.07, 30),
    "boom": lambda p: _mix((_sweep(140 * p, 40 * p, 0.35, 9), 1.0), (_noise(0.35, 10, lo=8), 0.6)),
    "shatter": lambda p: _mix((_noise(0.35, 9, lo=2, hi=12), 0.8), (_tone(2400 * p, 0.2, 25), 0.4)),
    "whistle": lambda p: _whistle(),
    "crowd": lambda p: _crowd(),
    "fanfare": lambda p: _fanfare(),
}


class Sound:
    def __init__(self):
        self.ev = []

    def add(self, t, name, gain=1.0, pitch=1.0):
        self.ev.append((t, name, gain, round(pitch, 2)))

    def render(self, total, path, rng, music_from=COUNTDOWN):
        n = int((total + 1) * SR)
        a = np.zeros(n, np.float32)
        cache = {}

        def add(sig, t, g):
            i = int(t * SR)
            if i >= n or i < 0:
                return
            j = min(n, i + len(sig))
            a[i:j] += sig[: j - i] * g

        for t, name, g, p in self.ev:
            key = (name, p)
            if key not in cache:
                cache[key] = SOUNDS[name](p).astype(np.float32)
            add(cache[key], t, g)

        # kendi ürettiğimiz arka plan müziği (telifsiz): davul + bas
        bpm = rng.choice([118, 124, 128, 132, 140])
        beat = 60 / bpm
        root = 440 * 2 ** ((rng.randint(-21, -14)) / 12)       # düşük bir kök nota
        prog = rng.choice([[0, 8, 3, 10], [0, 5, 8, 7], [0, 10, 8, 7], [0, 3, 10, 5]])
        kick = _sweep(130, 45, 0.28, 18)
        hat = _noise(0.06, 70, hi=6, seed=3)
        snare = _mix((_noise(0.18, 22, lo=2, seed=4), 0.7), (_tone(190, 0.12, 30), 0.3))
        bass_cache = {}
        tb, k = music_from, 0
        while tb < total - 0.2:
            fade = min(1.0, (total - tb) / 1.5)
            add(kick, tb, 0.30 * fade)
            add(hat, tb + beat / 2, 0.09 * fade)
            if k % 2 == 1:
                add(snare, tb, 0.16 * fade)
            semi = prog[(k // 4) % 4]
            for h in (0, 0.5):
                f = root * 2 ** (semi / 12) * (2 if (k % 2 and h) else 1)
                if f not in bass_cache:
                    bass_cache[f] = _tone(f, beat * 0.5, 7, ((2, 0.5), (3, 0.25)))
                add(bass_cache[f], tb + h * beat, 0.16 * fade)
            tb += beat
            k += 1

        a = np.tanh(a * 1.3) * 0.85
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((a * 32767).astype(np.int16).tobytes())


# ---------------------------------------------------------------- kodlayıcı
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


class Encoder:
    def __init__(self, path):
        self.p = subprocess.Popen(
            [FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "medium",
             "-crf", "20", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)

    def write(self, img):
        self.p.stdin.write(img.tobytes())

    def close(self):
        self.p.stdin.close()
        self.p.wait()
        if self.p.returncode != 0:
            sys.exit("FFmpeg hata verdi.")


def mux(video, wav, out):
    r = subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", video, "-i", wav, "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", out])
    if r.returncode != 0:
        sys.exit("Ses-görüntü birleştirme başarısız.")


def collide_capsule(x, y, ux, uy, r, x1, y1, sx, sy, l2, rad, e, fr, svx=0.0, svy=0.0):
    """Top ile kalın çizgi çarpışması. (x, y, ux, uy, çarpma_hızı) döndürür; çarpmadıysa None."""
    u = ((x - x1) * sx + (y - y1) * sy) / l2
    u = 0.0 if u < 0 else (1.0 if u > 1 else u)
    qx, qy = x1 + sx * u, y1 + sy * u
    dx, dy = x - qx, y - qy
    rr = r + rad
    d2 = dx * dx + dy * dy
    if d2 >= rr * rr or d2 < 1e-6:
        return None
    d = math.sqrt(d2)
    nx, ny = dx / d, dy / d
    x += nx * (rr - d)
    y += ny * (rr - d)
    rx, ry = ux - svx, uy - svy
    vn = rx * nx + ry * ny
    if vn < 0:
        tx, ty = rx - vn * nx, ry - vn * ny
        vn2 = -e * vn
        rx = tx * (1 - fr) + vn2 * nx
        ry = ty * (1 - fr) + vn2 * ny
        ux, uy = rx + svx, ry + svy
    return x, y, ux, uy, vn, qx, qy
