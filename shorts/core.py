"""Tüm video türlerinin ortak parçaları: yazı, top görselleri, ekranlar, ses, kodlayıcı."""
import math
import os
import random
import subprocess
import sys
import wave
from functools import lru_cache

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
import imageio_ffmpeg

W, H, FPS = 1080, 1920, 60
HERE = os.path.dirname(os.path.abspath(__file__))
GOLD = (255, 209, 102)
GREEN = (110, 230, 140)
GREY = (190, 200, 220)
COUNTDOWN = 2.4

PALETTES = [
    dict(bg=(14, 21, 38), bg2=(17, 27, 48), wall=(7, 11, 20), neon=(63, 167, 255), accent=(255, 61, 127)),
    dict(bg=(28, 14, 40), bg2=(36, 18, 52), wall=(12, 6, 18), neon=(190, 110, 255), accent=(255, 200, 60)),
    dict(bg=(10, 30, 24), bg2=(12, 38, 30), wall=(4, 14, 10), neon=(80, 230, 160), accent=(255, 120, 60)),
    dict(bg=(38, 14, 18), bg2=(48, 18, 24), wall=(16, 6, 8), neon=(255, 110, 90), accent=(80, 200, 255)),
]


# ---------------------------------------------------------------- yazı
def _find_font():
    for p in (os.path.join(HERE, "fonts", "font.ttf"),
              os.path.join(HERE, "..", "quiz", "assets", "fonts", "LilitaOne-Regular.ttf"),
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


# Lilita One'da Ğ, Ş, İ yok: harfin gövdesi yazılır, işareti elle çizilir.
_FIX = str.maketrans("ĞğŞşİ", "GgSsI") if "Lilita" in FONT_PATH else {}


def _marks(s, f):
    """Eksik Türkçe işaretler: (tür, x merkezi, y, boy) – yazının sol/taban çizgisine göre."""
    out = []
    u = f.size
    for k, ch in enumerate(s):
        if ch not in "ĞğŞşİ":
            continue
        base = ch.translate(_FIX)
        x = f.getlength(s[:k].translate(_FIX)) + f.getlength(base) / 2
        top = f.getbbox(base, anchor="ls")[1]
        out.append((ch, x, top if ch in "Ğğİ" else 0, u))
    return out


def _draw_mark(d, m, x0, y0, col, grow=0):
    ch, x, y, u = m
    x, y = x0 + x, y0 + y
    if ch == "İ":
        r = u * 0.085 + grow
        cy = y - u * 0.13
        d.ellipse((x - r, cy - r, x + r, cy + r), fill=col)
    elif ch in "Ğğ":
        r, w = u * 0.15, u * 0.085
        cy = y - u * 0.2
        d.arc((x - r - grow, cy - r - grow, x + r + grow, cy + r + grow), 15, 165, fill=col,
              width=max(1, int(w + 2 * grow)))
    else:
        r = u * 0.075 + grow
        cy = y + u * 0.1
        d.ellipse((x - r, cy - r, x + r, cy + r), fill=col)
        d.rectangle((x - u * 0.03 - grow, y - u * 0.03, x + u * 0.03 + grow, cy), fill=col)


def txt(d, xy, s, size, fill=(255, 255, 255), anchor="mm", stroke=4, sfill=(0, 0, 0)):
    f, stroke = F(size), int(stroke)
    marks = _marks(s, f) if _FIX else []
    b = s.translate(_FIX) if _FIX else s
    if marks:
        x0 = xy[0] - {"l": 0, "m": 0.5, "r": 1}[anchor[0]] * f.getlength(b)
        asc, desc = f.getmetrics()
        y0 = xy[1] + {"m": (asc - desc) / 2, "s": 0, "a": asc}[anchor[1]]
        if stroke:
            for m in marks:
                _draw_mark(d, m, x0, y0, sfill, stroke)
    d.text(xy, b, font=f, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=sfill)
    for m in marks:
        _draw_mark(d, m, x0, y0, fill)


def ease_out(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def ease_back(x):
    x = min(1.0, max(0.0, x)) - 1
    return 1 + 2.70158 * x ** 3 + 1.70158 * x ** 2


@lru_cache(maxsize=1024)
def fit(s, max_w, size):
    """Yazının max_w genişliğe sığdığı en büyük punto."""
    s = s.translate(_FIX)
    while size > 8 and F(size).getlength(s) > max_w:
        size -= 2
    return size


# ---------------------------------------------------------------- top görselleri
BASE_R = 300


def _shade(img, c, rr):
    """Düz diske küre hissi: sol üst ışık, kenar gölgesi, parlama."""
    n = img.width
    g = (np.arange(n, dtype=np.float32) + 0.5 - c) / rr
    dx, dy = g[None, :], g[:, None]
    light = np.clip(1.16 - 0.5 * np.sqrt((dx + 0.35) ** 2 + (dy + 0.45) ** 2) ** 1.6, 0.45, 1.16)
    spec = np.clip(1 - np.sqrt(((dx + 0.36) / 0.42) ** 2 + ((dy + 0.55) / 0.24) ** 2), 0, 1) ** 0.8 * 150
    a = np.asarray(img).astype(np.float32)
    a[..., :3] = a[..., :3] * light[..., None] + spec[..., None]
    return Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")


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
    img = _shade(img, c, rr)
    d = ImageDraw.Draw(img)
    d.ellipse(box, outline=(255, 255, 255), width=int(max(2, r * 0.09) * s))
    label = item.get("short") or item["name"][:4].upper()
    fs = fit(label, int(1.5 * rr), int(rr * 0.8))
    txt(d, (c, c + s), label, fs, stroke=max(2, int(fs * 0.12)))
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
    """Neon ışık lekeli geçişli zemin + ince çapraz doku."""
    k = 8
    yy, xx = np.mgrid[0:h // k + 1, 0:W // k + 1].astype(np.float32) * k
    a = np.empty(yy.shape + (3,), np.float32)
    a[:] = np.array(pal["bg"], np.float32) * 1.15
    for j, y0 in enumerate(range(260, h + 500, 760)):
        col = np.array(pal["neon"] if j % 2 == 0 else pal["accent"], np.float32)
        x0 = W * (0.12 if j % 2 == 0 else 0.9)
        a += np.exp(-((xx - x0) ** 2 + (yy - y0) ** 2) / (2 * 340.0 ** 2))[..., None] * col * 0.34
    img = Image.fromarray(a.clip(0, 255).astype(np.uint8)).resize((W, h), Image.BICUBIC)
    d = ImageDraw.Draw(img, "RGBA")
    for x in range(-h, W, 120):
        d.line((x, h, x + h, 0), fill=(255, 255, 255, 9), width=34)
    return img


def arena(bg, cx, cy, R, pal):
    """Parlayan neon kenarlı yuvarlak arena çizer (bg üzerine)."""
    n = 2 * R + 160
    c = n / 2
    glow = Image.new("RGBA", (n, n), pal["neon"] + (0,))
    ImageDraw.Draw(glow).ellipse((c - R, c - R, c + R, c + R), outline=pal["neon"] + (255,), width=26)
    glow = glow.filter(ImageFilter.GaussianBlur(20))
    S = 2
    lay = Image.new("RGBA", (n * S, n * S), (0, 0, 0, 0))
    box = ((c - R) * S, (c - R) * S, (c + R) * S, (c + R) * S)
    ImageDraw.Draw(lay).ellipse(box, fill=pal["wall"] + (205,), outline=(255, 255, 255, 255), width=7 * S)
    lay = lay.reduce(S)
    pos = (int(cx - c), int(cy - c))
    bg.paste(lay, pos, lay)
    bg.paste(glow, pos, glow)
    return bg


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
        u = t / COUNTDOWN * 3
        fr = u - int(u)
        r = 130 + 190 * ease_out(fr)
        d.ellipse((W / 2 - r, y - r, W / 2 + r, y + r), outline=GOLD, width=int(1 + 16 * (1 - fr)))
        txt(d, (W / 2, y), str(3 - int(u)), 330 * ease_back(0.55 + fr * 2.2), fill=GOLD, stroke=12)
        txt(d, (W / 2, y + 255), "SEÇİMİNİ YAP!", 76 + 4 * math.sin(t * 9), stroke=7)
    elif t < COUNTDOWN + 0.8:
        u = (t - COUNTDOWN) / 0.8
        txt(d, (W / 2, y), "BAŞLA!", 190 * ease_back(0.4 + u * 3), fill=GREEN, stroke=11)


# ---------------------------------------------------------------- hareket ve vurgu
def trail(frame, pts, r, color, width=1.5):
    """Topun arkasında incelen iz. pts: yeniden eskiye (x, y)."""
    d = ImageDraw.Draw(frame, "RGBA")
    n = len(pts)
    for k in range(n - 1, 0, -1):
        q = 1 - k / n
        w = max(2, int(r * width * q))
        d.line((pts[k], pts[k - 1]), fill=color + (int(120 * q),), width=w)


def history(frames, f, n=9, step=1):
    """Son n karenin (px, py) listeleri, yeniden eskiye."""
    step *= max(1, FPS // 30)
    return [frames[max(0, f - k * step)] for k in range(n)]


class Impact:
    """Şok halkası + ekran sarsıntısı + beyaz parlama."""

    def __init__(self):
        self.ev = []

    def add(self, t, x=None, y=None, color=GOLD, shake=10, flash=0.0, size=260):
        self.ev.append((t, x, y, color, shake, flash, size))

    def rings(self, frame, t, cam=0):
        d = ImageDraw.Draw(frame, "RGBA")
        for t0, x, y, col, _, _, size in self.ev:
            u = (t - t0) / 0.5
            if x is not None and 0 <= u < 1:
                r = size * ease_out(u)
                yy = y - cam
                d.ellipse((x - r, yy - r, x + r, yy + r), outline=col + (int(230 * (1 - u)),),
                          width=int(3 + 20 * (1 - u)))

    def shake(self, frame, t):
        s = fl = 0.0
        for t0, _, _, _, sh, flash, _ in self.ev:
            u = (t - t0) / 0.4
            if 0 <= u < 1:
                s = max(s, sh * (1 - u) ** 2)
                fl = max(fl, flash * (1 - u * 2))
        if s >= 1:
            frame = ImageChops.offset(frame, int(s * math.sin(t * 71)), int(s * math.cos(t * 83)))
        if fl > 0.02:
            frame = Image.blend(frame, Image.new("RGB", frame.size, (255, 255, 255)), min(0.8, fl))
        return frame


class Toasts:
    """Canlı anlatım şeridi: "X ÖNDE!" gibi kısa olaylar; zıplayarak gelir."""

    LIFE = 1.7

    def __init__(self, gap=2.6):
        self.ev, self.gap, self.cache = [], gap, {}

    def add(self, t, text, item=None, color=GOLD, force=False):
        """Yakın zamanda başka olay varsa atlar (force: öncekini kısaltır). Eklendiyse True."""
        if self.ev and t - self.ev[-1][0] < self.gap and not force:
            return False
        self.ev.append((t, text, item, color))
        return True

    def _sprite(self, k):
        if k not in self.cache:
            _, text, item, color = self.ev[k]
            size = fit(text, 760, 60)
            w = int(F(size).getlength(text.translate(_FIX))) + (200 if item else 100)
            im = Image.new("RGBA", (w, 116), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((3, 3, w - 4, 112), radius=54, fill=(10, 12, 26, 235), outline=color, width=6)
            if item:
                b = ball_img(item, 42)
                im.alpha_composite(b, (16, 58 - b.height // 2))
            txt(d, ((w + (84 if item else 0)) / 2, 60), text, size, fill=color, stroke=4)
            self.cache[k] = im
        return self.cache[k]

    def draw(self, frame, t, y):
        for k in range(len(self.ev) - 1, -1, -1):
            u = t - self.ev[k][0]
            if 0 <= u < self.LIFE:
                q = ease_back(u / 0.28) if u < self.LIFE - 0.2 else ease_out((self.LIFE - u) / 0.2)
                if q > 0.05:
                    im = self._sprite(k)
                    paste_c(frame, im.resize((max(1, int(im.width * q)), max(1, int(im.height * q))),
                                             Image.BILINEAR) if abs(q - 1) > 0.004 else im, W / 2, y)
                return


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


def sunburst(frame, cx, cy, t, color=GOLD, alpha=46, n=14):
    """Dönen ışık huzmeleri."""
    d = ImageDraw.Draw(frame, "RGBA")
    R = 2300
    for k in range(n):
        a = t * 0.5 + k / n * 2 * math.pi
        b = a + math.pi / n
        d.polygon(((cx, cy), (cx + R * math.cos(a), cy + R * math.sin(a)),
                   (cx + R * math.cos(b), cy + R * math.sin(b))), fill=color + (alpha,))


def winner_banner(frame, item, sub, title="KAZANAN!", by=640, age=9.0):
    """age: kazanma anından bu yana geçen süre (giriş animasyonu için)."""
    ImageDraw.Draw(frame, "RGBA").rectangle((0, 0, W, H), fill=(0, 0, 0, int(170 * ease_out(age / 0.3))))
    cy = by + 250
    sunburst(frame, W / 2, cy, age)
    q = ease_back(age / 0.4)
    r = max(8, int(165 * q + 7 * math.sin(age * 6) * min(1, age)))
    paste_c(frame, glow_img(170), W / 2, cy) if age > 0.2 else None
    paste_c(frame, ball_img(item, r), W / 2, cy)
    d = ImageDraw.Draw(frame)
    txt(d, (W / 2, by - 10), title, fit(title, 900, 128) * max(0.1, q), fill=GOLD, stroke=9)
    q2 = ease_back((age - 0.15) / 0.35)
    if q2 > 0.1:
        nm = item["name"]
        txt(d, (W / 2, by + 510), nm, fit(nm, 960, 120) * q2, stroke=9)
        if sub:
            txt(d, (W / 2, by + 605), sub, fit(sub, 900, 52), fill=GREY, stroke=5)


class podium_overlay:
    """Sıralama ekranı. rows: [(item, alt_yazı)] en fazla 3; satırlar yandan kayarak gelir."""

    def __init__(self, rows, cta1, cta2="Yorumlara yaz!", title="PODYUM"):
        self.cta1, self.cta2, self.title = cta1, cta2, title
        medals = [(255, 200, 40), (200, 210, 225), (205, 127, 50)]
        self.rows = []
        for k, (item, sub) in enumerate(rows):
            im = Image.new("RGBA", (960, 196), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((2, 2, 957, 193), radius=48, fill=(12, 14, 30, 232), outline=medals[k], width=6)
            d.ellipse((30, 52, 122, 144), fill=medals[k], outline=(255, 255, 255), width=4)
            txt(d, (76, 100), str(k + 1), 58, fill=(30, 30, 30), stroke=0)
            im.alpha_composite(ball_img(item, 70), (148, 26))
            txt(d, (320, 78 if sub else 98), item["name"], fit(item["name"], 600, 68), anchor="lm", stroke=5)
            if sub:
                txt(d, (322, 146), sub, 40, fill=GREY, anchor="lm", stroke=3)
            self.rows.append(im)

    def draw(self, frame, age):
        ImageDraw.Draw(frame, "RGBA").rectangle((0, 0, W, H), fill=(0, 0, 0, int(185 * ease_out(age / 0.25))))
        d = ImageDraw.Draw(frame)
        txt(d, (W / 2, 450), self.title, fit(self.title, 960, 128) * max(0.1, ease_back(age / 0.35)), fill=GOLD,
            stroke=9)
        for k, im in enumerate(self.rows):
            u = ease_back((age - 0.12 * (k + 1)) / 0.4)
            x = W / 2 + (1 - u) * (1100 if k % 2 else -1100)
            paste_c(frame, im, x, 680 + k * 218)
        if age > 0.6:
            q = ease_back((age - 0.6) / 0.35)
            txt(d, (W / 2, 1372), self.cta1, fit(self.cta1, 1000, 62) * max(0.1, q), stroke=6)
            txt(d, (W / 2, 1462), self.cta2, 74 + 4 * math.sin(age * 8), fill=GOLD, stroke=6)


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


def _whoosh():
    n = _noise(0.35, 1, lo=3, hi=30, seed=7)
    t = np.arange(len(n)) / SR
    return n * np.sin(np.pi * t / 0.35) ** 2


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
    "whoosh": lambda p: _whoosh(),
}


class Sound:
    def __init__(self):
        self.ev = []

    def add(self, t, name, gain=1.0, pitch=1.0):
        self.ev.append((t, name, gain, round(pitch, 2)))

    def render(self, total, path, rng, music_from=COUNTDOWN, clear=None, music=None):
        """clear: kare başına 0..1 dizisi (FPS hızında). 0 = müzik boğuk (lowpass), 1 = net.
        music: hazır müzik dosyası; verilmezse telifsiz müzik kodla üretilir."""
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
        if clear is not None:             # efektler net kalsın, sadece müzik boğulsun
            sfx, a = a, np.zeros(n, np.float32)

        # kendi ürettiğimiz arka plan müziği (telifsiz): davul + bas
        bpm = rng.choice([118, 124, 128, 132, 140])
        beat = 60 / bpm
        root = 440 * 2 ** ((rng.randint(-21, -14)) / 12)       # düşük bir kök nota
        prog = rng.choice([[0, 8, 3, 10], [0, 5, 8, 7], [0, 10, 8, 7], [0, 3, 10, 5]])
        kick = _sweep(130, 45, 0.28, 18)
        hat = _noise(0.06, 70, hi=6, seed=3)
        snare = _mix((_noise(0.18, 22, lo=2, seed=4), 0.7), (_tone(190, 0.12, 30), 0.3))
        bass_cache = {}
        lead = [0, 7, 12, 7, 15, 12, 7, 3]
        if music is not None:
            x = load_music(music)[: int((total - music_from) * SR)]
            x[-int(1.5 * SR):] *= np.linspace(1, 0, min(len(x), int(1.5 * SR)), dtype=np.float32)
            add(x, music_from, 1.0)
        tb, k = (total if music is not None else music_from), 0       # dosya varsa üretilen müziği atla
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
            # ilk 8 vuruştan sonra melodi girer, video ilerledikçe güçlenir
            if k >= 8:
                heat = min(1.0, (tb - music_from) / max(1.0, 0.7 * (total - music_from)))
                for h in range(2):
                    f = root * 4 * 2 ** ((semi + lead[(2 * k + h) % 8]) / 12)
                    if f not in bass_cache:
                        bass_cache[f] = _tone(f, beat * 0.45, 9, ((2, 0.25),))
                    add(bass_cache[f], tb + h * beat / 2, (0.035 + 0.045 * heat) * fade)
                    if heat > 0.5:
                        add(hat, tb + h * beat / 2 + beat / 4, 0.05 * fade)
            tb += beat
            k += 1

        if clear is not None:
            m = a
            for _ in range(3):            # 3 kat kutu filtre ≈ 600 Hz lowpass: "duvarın arkasından" ses
                m = np.convolve(m, np.ones(32, np.float32) / 32, "same")
            w = np.interp(np.arange(n) / SR, np.arange(len(clear)) / FPS, clear).astype(np.float32)
            a = m * 1.6 * (1 - w) + a * w + sfx

        a = np.tanh(a * 1.3) * 0.85
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((a * 32767).astype(np.int16).tobytes())


# ---------------------------------------------------------------- kodlayıcı
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def load_music(path, rms=0.11):
    """Müzik dosyasını mono float dizisine çevirir, ses seviyesini eşitler."""
    raw = subprocess.run([FFMPEG, "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32).copy()
    return x * (rms / max(1e-4, float(np.sqrt(np.mean(x ** 2)))))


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
