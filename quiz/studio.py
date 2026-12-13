#!/usr/bin/env python3
"""FaturQ – animasyonlu, seslendirmeli quiz videoları (v2).

  python quiz/studio.py --format long  [--topic math|geo] [--seed N] [--count N] [--voice af_heart]
  python quiz/studio.py --format short [--topic math|geo]

  * 16:9 uzun video (~11 dk, 50 soru, Easy -> Expert) veya 9:16 Shorts (5 soru)
  * Motion grafik: kayan desenli arka plan, zıplayarak gelen şıklar, ikon binen zaman çubuğu, konfeti
  * İkonlar: Microsoft Fluent Emoji 3D (MIT) – quiz/assets/emoji
  * Yazı tipi: Lilita One (OFL) – quiz/assets/fonts
  * Seslendirme: Kokoro TTS (Apache-2.0, ücretsiz, çevrimdışı) – quiz/models (fetch_assets.py indirir)
  * Müzik ve efektler kodla üretilir (telifsiz)
"""
import argparse
import json
import math
import os
import random
import subprocess
import sys
import time
import wave
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "shorts"))
sys.path.insert(0, HERE)
from core import FFMPEG, _tone, _sweep, _noise, _mix  # noqa: E402
import make_quiz as geo  # noqa: E402
from flags import flag_card  # noqa: E402

FPS = 60
SR = 44100
OUT = os.path.join(HERE, "output")
STATE = os.path.join(HERE, "state", "history_v2.json")
FONT = os.path.join(HERE, "assets", "fonts", "LilitaOne-Regular.ttf")
EMO_DIR = os.path.join(HERE, "assets", "emoji")
MODEL = os.path.join(HERE, "models", "kokoro-v1.0.onnx")
VOICES = os.path.join(HERE, "models", "voices-v1.0.bin")

WHITE = (255, 255, 255)
INK = (24, 22, 58)
GOLDY = (255, 222, 40)
GREEN = (34, 197, 94)

LEVELS = {
    1: dict(name="EASY", top=(74, 222, 128), bot=(21, 128, 61), dark=(20, 83, 45), emo="smile"),
    2: dict(name="MEDIUM", top=(251, 146, 60), bot=(194, 65, 12), dark=(124, 45, 18), emo="thinking"),
    3: dict(name="HARD", top=(96, 165, 250), bot=(29, 78, 216), dark=(30, 58, 138), emo="sweat"),
    4: dict(name="EXPERT", top=(192, 132, 252), bot=(107, 33, 168), dark=(59, 7, 100), emo="exploding"),
}

HOOKS = [("TEST YOUR", "BRAIN"), ("CAN YOU", "SOLVE THIS?"), ("THINK", "FAST!"), ("ONLY GENIUSES", "KNOW THIS"),
         ("DON'T GET IT", "WRONG!"), ("ARE YOU A", "GENIUS?"), ("QUICK,", "ANSWER!"), ("PROVE YOU'RE", "SMART")]


# ================================================================== yardımcılar
@lru_cache(maxsize=256)
def FF(size):
    return ImageFont.truetype(FONT, max(8, int(size)))


@lru_cache(maxsize=512)
def emo(key, size):
    im = Image.open(os.path.join(EMO_DIR, key + ".png")).convert("RGBA")
    return im.resize((int(size), int(size)), Image.LANCZOS)


def fit(text, max_w, size):
    while size > 14 and FF(size).getlength(text) > max_w:
        size -= 2
    return size


def ease_out(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def ease_back(x):
    x = min(1.0, max(0.0, x))
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def shadow_sprite(img, off=(0, 8), blur=10, alpha=110):
    """RGBA sprite'a yumuşak gölge ekler (kenar payı ile)."""
    pad = blur * 2 + max(abs(off[0]), abs(off[1]))
    W, H = img.width + pad * 2, img.height + pad * 2
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    a = img.getchannel("A").point(lambda v: v * alpha // 255)
    sh = Image.new("RGBA", img.size, (0, 0, 0, 255))
    sh.putalpha(a)
    tmp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    tmp.alpha_composite(sh, (pad + off[0], pad + off[1]))
    out.alpha_composite(tmp.filter(ImageFilter.GaussianBlur(blur)))
    out.alpha_composite(img, (pad, pad))
    return out


def text_sprite(text, size, fill=WHITE, stroke=0, sfill=INK, shadow=True, max_w=None):
    if max_w:
        size = fit(text, max_w, size)
    f = FF(size)
    l, t, r, b = f.getbbox(text, stroke_width=stroke)
    img = Image.new("RGBA", (r - l + 4, b - t + 4), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((2 - l, 2 - t), text, font=f, fill=fill, stroke_width=stroke, stroke_fill=sfill)
    return shadow_sprite(img, (0, int(size * 0.07)), int(size * 0.08), 120) if shadow else img


def two_tone(a, b, size, max_w, ca=WHITE, cb=GOLDY, stroke=6):
    size = fit(a + " " + b, max_w, size)
    f = FF(size)
    wa, ws = f.getlength(a), f.getlength(" ")
    l, t, r, bb = f.getbbox(a + " " + b, stroke_width=stroke)
    img = Image.new("RGBA", (r - l + 8, bb - t + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.text((4 - l, 4 - t), a, font=f, fill=ca, stroke_width=stroke, stroke_fill=INK)
    d.text((4 - l + wa + ws, 4 - t), b, font=f, fill=cb, stroke_width=stroke, stroke_fill=INK)
    return shadow_sprite(img, (0, 6), 8, 110)


def wrap_lines(text, max_w, size, max_lines):
    while True:
        f = FF(size)
        lines, cur = [], ""
        for w in text.split():
            tt = (cur + " " + w).strip()
            if not cur or f.getlength(tt) <= max_w:
                cur = tt
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) <= max_lines and all(f.getlength(x) <= max_w for x in lines) or size <= 24:
            return lines, size
        size -= 4


def block_sprite(text, size, max_w, max_lines, fill=WHITE, stroke=7):
    lines, size = wrap_lines(text, max_w, size, max_lines)
    f = FF(size)
    lh = int(size * 1.12)
    w = int(max(f.getlength(x) for x in lines)) + stroke * 2 + 8
    h = lh * len(lines) + stroke * 2 + 10
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, x in enumerate(lines):
        d.text((w / 2, stroke + 4 + i * lh + lh / 2), x, font=f, fill=fill, anchor="mm", stroke_width=stroke,
               stroke_fill=INK)
    return shadow_sprite(img, (0, 8), 10, 120)


def equation_sprite(lines, size):
    """Emoji denklemi: '@ad' parçaları ikon, diğerleri yazı."""
    f, es, gap = FF(size), int(size * 1.18), int(size * 0.2)
    lh = int(size * 1.32)
    rows = [[(p, es if p[0] == "@" else int(f.getlength(p))) for p in ln] for ln in lines]
    W = max(sum(w + gap for _, w in r) for r in rows) + 40
    img = Image.new("RGBA", (W, lh * len(rows) + 30), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for k, r in enumerate(rows):
        x, y = (W - sum(w + gap for _, w in r) + gap) / 2, 15 + k * lh + lh / 2
        for p, w in r:
            if p[0] == "@":
                img.alpha_composite(emo(p[1:], es), (int(x), int(y - es / 2)))
            else:
                d.text((x, y), p, font=f, fill=GOLDY if k == len(rows) - 1 else WHITE, anchor="lm",
                       stroke_width=8, stroke_fill=INK)
            x += w + gap
    return shadow_sprite(img, (0, 8), 10, 120)


def sunburst(frame, cx, cy, ang, alpha=30, n=12, color=WHITE):
    d = ImageDraw.Draw(frame, "RGBA")
    R = 2400
    for k in range(n):
        a = ang + k / n * 2 * math.pi
        b = a + math.pi / n
        d.polygon(((cx, cy), (cx + R * math.cos(a), cy + R * math.sin(a)),
                   (cx + R * math.cos(b), cy + R * math.sin(b))), fill=color + (alpha,))


def pill_sprite(text, size, fill, tcol=WHITE, pad=0.9, outline=None):
    f = FF(size)
    w = int(f.getlength(text) + size * pad * 2)
    h = int(size * 1.55)
    img = Image.new("RGBA", (w + 8, h + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 4, w + 4, h + 4), radius=h // 2, fill=fill, outline=outline, width=4 if outline else 0)
    d.text((w / 2 + 4, h / 2 + 4 + size * 0.04), text, font=f, fill=tcol, anchor="mm")
    return shadow_sprite(img, (0, 5), 6, 90)


def lerp(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(len(a)))


class Sprites:
    """Ölçek/saydamlık önbellekli sprite yerleştirme."""

    def __init__(self):
        self.cache = {}

    def variant(self, key, spr, scale, alpha):
        s = round(scale, 2)
        a = round(alpha, 1)
        k = (key, s, a)
        if k not in self.cache:
            im = spr
            if s != 1:
                im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.BILINEAR)
            if a < 1:
                im = im.copy()
                im.putalpha(im.getchannel("A").point(lambda v: int(v * a)))
            if len(self.cache) > 3000:
                self.cache.clear()
            self.cache[k] = im
        return self.cache[k]

    def put(self, frame, key, spr, cx, cy, scale=1.0, alpha=1.0):
        if scale <= 0.01 or alpha <= 0.02:
            return
        im = self.variant(key, spr, scale, alpha)
        frame.paste(im, (int(cx - im.width / 2), int(cy - im.height / 2)), im)


# ================================================================== soru üretimi: matematik
def _distract(rng, ans, extra=()):
    c = set()
    for v in extra:
        if v != ans and v >= 0:
            c.add(v)
    deltas = [1, -1, 2, -2, 10, -10, 3, -3, 5, -5]
    rng.shuffle(deltas)
    for d in deltas:
        if len(c) >= 6:
            break
        v = ans + d
        if v >= 0 and v != ans:
            c.add(v)
    c = list(c)
    rng.shuffle(c)
    # tahmin edilebilir olmasın: farklı yakınlıkta 3 seçenek
    return c[:3]


def math_q(rng, lv):
    """(gösterim, okunuş, cevap, çeldiriciler)"""
    r = rng.randint
    kind = rng.random()
    if lv == 1:
        if kind < 0.35:
            a, b = r(3, 25), r(2, 20)
            return f"{a} + {b}", f"{a} plus {b}", a + b, []
        if kind < 0.6:
            a = r(10, 40)
            b = r(2, a - 1)
            return f"{a} – {b}", f"{a} minus {b}", a - b, []
        a, b = r(2, 10), r(2, 10)
        return f"{a} × {b}", f"{a} times {b}", a * b, [a * (b + 1), a + b]
    if lv == 2:
        if kind < 0.25:
            a, b = r(21, 89), r(12, 69)
            return f"{a} + {b}", f"{a} plus {b}", a + b, [a + b + 10, a + b - 10]
        if kind < 0.5:
            a, b = r(6, 12), r(6, 12)
            return f"{a} × {b}", f"{a} times {b}", a * b, [a * b + a, a * b - b]
        if kind < 0.75:
            b, q = r(3, 12), r(3, 12)
            return f"{b * q} ÷ {b}", f"{b * q} divided by {b}", q, [q + 1, b]
        a, b, c = r(2, 9), r(2, 9), r(2, 15)
        return f"{c} + {a} × {b}", f"{c} plus {a} times {b}", c + a * b, [(c + a) * b]
    if lv == 3:
        if kind < 0.25:
            b, q, c = r(3, 9), r(3, 12), r(2, 15)
            return f"({b * q} ÷ {b}) + {c}", f"{b * q} divided by {b}, plus {c}", q + c, [q + c + 1, b + c]
        if kind < 0.5:
            a, b, c = r(11, 19), r(3, 9), r(5, 40)
            return f"{a} × {b} – {c}", f"{a} times {b}, minus {c}", a * b - c, [a * (b - c) if b > c else a * b - c + 10]
        if kind < 0.75:
            a = r(11, 20)
            return f"{a}²", f"{a} squared", a * a, [a * 2, a * a + a]
        p, n = rng.choice([(10, r(3, 30) * 10), (50, r(2, 40) * 2), (25, r(2, 20) * 4), (20, r(2, 20) * 5)])
        return f"{p}% of {n}", f"{p} percent of {n}", p * n // 100, [n // 2 if p != 50 else n // 4]
    # lv 4
    if kind < 0.25:
        p, n = rng.choice([(15, r(2, 12) * 20), (12, r(2, 10) * 25), (35, r(2, 10) * 20), (75, r(2, 16) * 4)])
        return f"{p}% of {n}", f"{p} percent of {n}", p * n // 100, []
    if kind < 0.5:
        a, b = r(12, 25), r(3, 9)
        c = rng.choice([x for x in (2, 3, 4, 6) if (a * b) % x == 0] or [1])
        if c > 1:
            return f"{a} × {b} ÷ {c}", f"{a} times {b}, divided by {c}", a * b // c, [a * b // c + b]
        d = r(5, 30)
        return f"{a} × {b} – {d}", f"{a} times {b}, minus {d}", a * b - d, [a * b + d]
    if kind < 0.75:
        a = r(21, 35)
        if rng.random() < 0.5:
            return f"{a}²", f"{a} squared", a * a, [a * a + 10, a * a - a]
        return f"{a} × {a} – {a}", f"{a} times {a}, minus {a}", a * a - a, [a * a]
    num, den = rng.choice([(3, 4), (2, 3), (3, 5), (5, 8), (4, 5)])
    n = den * r(4, 16)
    name = {3: "thirds", 4: "quarters", 5: "fifths", 8: "eighths"}[den]
    return f"{num}/{den} of {n}", f"{num} {name} of {n}", num * n // den, [n // den]


PUZZLE_EMO = ["rocket", "star", "heart", "crown", "bell", "globe", "trophy", "alarm", "brain", "books"]


def emoji_puzzle(rng, lv):
    """Emoji denklemi: ilk satırlar değerleri verir, son satır sorulur."""
    a, b, c = rng.sample(PUZZLE_EMO, 3)
    va, vb, vc = rng.sample(range(2, 6 + 2 * lv), 3)
    A, B, C = "@" + a, "@" + b, "@" + c
    if lv == 1:
        lines = [[A, "+", A, "=", str(2 * va)], [A, "+", B, "=", str(va + vb)], [B, "+", B, "= ?"]]
        ans, extra = 2 * vb, [va + vb, vb]
    elif lv == 2:
        lines = [[A, "+", A, "+", A, "=", str(3 * va)], [A, "+", B, "=", str(va + vb)], [A, "×", B, "= ?"]]
        ans, extra = va * vb, [va + vb, va * vb + va]
    else:
        lines = [[A, "+", A, "=", str(2 * va)], [A, "×", B, "=", str(va * vb)], [B, "+", C, "=", str(vb + vc)],
                 [C, "+", A, "×", B, "= ?"]]
        ans, extra = vc + va * vb, [(vc + va) * vb, va + vb + vc]      # işlem önceliği tuzağı
    key = "e:" + "".join(f"{e[0]}{v}" for e, v in ((a, va), (b, vb), (c, vc)))
    return dict(cat="EMOJI PUZZLE", lines=lines, spoken="Solve the emoji puzzle! What is the last line worth?",
                think=3.0), ans, extra, key


def sequence_q(rng, lv):
    r = rng.randint
    kind = rng.choice({1: ["add"], 2: ["add", "mul"], 3: ["mul", "sq", "grow"], 4: ["fib", "grow", "dbl1"]}[lv])
    if kind == "add":
        a, d = r(1, 12), r(2, 5) if lv == 1 else r(6, 15)
        s = [a + d * k for k in range(5)]
    elif kind == "mul":
        a, m = r(1, 4), rng.choice([2, 3])
        s = [a * m ** k for k in range(5)]
    elif kind == "sq":
        a = r(1, 7)
        s = [(a + k) ** 2 for k in range(5)]
    elif kind == "grow":
        a, d = r(1, 9), r(1, 4)
        s = [a + sum(d + j for j in range(k)) for k in range(5)]
    elif kind == "fib":
        s = [r(1, 5), r(2, 8)]
        while len(s) < 6:
            s.append(s[-1] + s[-2])
    else:
        s = [r(2, 6)]
        while len(s) < 5:
            s.append(s[-1] * 2 + 1)
    ans, shown = s[-1], s[:-1]
    txt = ", ".join(map(str, shown))
    return dict(cat="WHAT COMES NEXT?", display=txt + ", ?", spoken=f"What number comes next? {txt}",
                think=2.0 if lv > 2 else 1.0), ans, [ans + s[-2] - s[-3], 2 * s[-2] - s[-3]], "s:" + txt


def missing_q(rng, lv):
    r = rng.randint
    if lv == 1 or (lv == 2 and rng.random() < 0.5):
        a, x = (r(3, 15), r(2, 12)) if lv == 1 else (r(15, 60), r(12, 48))
        disp, sp = f"{a} + ? = {a + x}", f"{a} plus what equals {a + x}?"
    elif lv < 4:
        a, x = (r(3, 9), r(3, 12)) if lv == 2 else (r(6, 14), r(7, 15))
        disp, sp = f"{a} × ? = {a * x}", f"{a} times what equals {a * x}?"
    else:
        a, x, c = r(6, 14), r(6, 15), r(3, 30)
        disp, sp = f"{a} × ? + {c} = {a * x + c}", f"{a} times what, plus {c}, equals {a * x + c}?"
    return dict(cat="MISSING NUMBER", display=disp, spoken=sp, think=1.0 if lv > 2 else 0.0), x, [], "x:" + disp


def make_math(rng, lv, used):
    gen = rng.choices([None, emoji_puzzle, sequence_q, missing_q], [5, 2, 2, 2])[0]
    for _ in range(50 if gen else 0):
        q, ans, extra, key = gen(rng, lv)
        if key in used:
            continue
        opts = [ans] + _distract(rng, ans, extra)
        rng.shuffle(opts)
        return dict(q, type="math", q=None, options=[str(o) for o in opts], answer=opts.index(ans), diff=lv, key=key,
                    fact=None, answer_text=str(ans))
    for _ in range(50):
        disp, spoken, ans, extra = math_q(rng, lv)
        key = "m:" + disp
        if key in used:
            continue
        wrong = _distract(rng, ans, extra)
        opts = [ans] + wrong[:3]
        rng.shuffle(opts)
        return dict(type="math", cat="MATH", display=disp + " = ?", q=None, spoken=f"What is {spoken}?",
                    options=[str(o) for o in opts], answer=opts.index(ans), diff=lv, key=key, fact=None,
                    answer_text=str(ans))
    return None


GEO_EMO = {"capital": "city", "capital_rev": "city", "continent": "globe", "pop": "people", "area": "map",
           "flag": None}


def q_pickflag(rng, diff, used):
    """'Which flag is Japan?' – dört bayraktan seç."""
    q = geo.q_flag(rng, diff, used)
    if not q:
        return None
    return dict(q, type="pickflag", cat="FIND THE FLAG", q=f"Which flag belongs to {q['flag']}?", flag=None,
                flags=True)


geo.GENS["pickflag"] = q_pickflag


def make_geo(rng, lv, used, weights):
    weights = dict(weights, pickflag=3)
    q = None
    types, wts = list(weights), list(weights.values())
    for attempt in range(80):
        typ = rng.choices(types, wts)[0]
        q = geo.GENS[typ](rng, lv, used)
        if q:
            break
    if not q:
        for g in geo.GENS.values():
            q = g(rng, lv, used)
            if q:
                break
    if not q:
        return None
    q["spoken"] = q["q"].replace("MOST", "most").replace("FEWEST", "fewest").replace("BIGGEST", "biggest") \
        .replace("SMALLEST", "smallest")
    q["answer_text"] = q["options"][q["answer"]]
    q["emo"] = GEO_EMO.get(q["type"])
    return q


TOPICS = {
    "math": dict(levels=[1, 2, 3, 4], title=("CAN YOU PASS", "THIS MATH QUIZ?"), word="math",
                 emojis=["brain", "abacus", "alarm", "exploding"],
                 titles=["MATH CHALLENGE ⏰ Can You Pass This Math Quiz? 😱 Easy to Expert",
                         "Only Geniuses Can Pass This Math Quiz 🧠 {n} Questions, Easy to Expert",
                         "Mental Math Quiz 🔢 Can You Solve All {n}? Easy, Medium, Hard, Expert",
                         "How Fast Is Your Brain? 🧠 {n} Question Math Challenge",
                         "Emoji Puzzles, Sequences & Mental Math 🤯 {n} Questions, Easy to Expert",
                         "Will You Survive the EXPERT Level? 😱 {n} Question Math Quiz"]),
    "geo": dict(levels=[1, 2, 3], title=("HOW GOOD IS YOUR", "GEOGRAPHY?"), word="geography",
                emojis=["globe", "flag", "map", "trophy"],
                titles=["GEOGRAPHY QUIZ 🌍 Can You Get {n}/{n}? Easy, Medium, Hard",
                        "Flags, Capitals & Countries Quiz 🌎 {n} Questions – How Smart Are You?",
                        "Only Geography Experts Get {n}/{n} 🌍 Ultimate World Quiz",
                        "Guess the Country, Flag & Capital 🌍 {n} Question Geography Challenge",
                        "Can You Find the Right Flag? 🚩 {n} Question World Quiz (Easy to Hard)"]),
}


def build(rng, topic, diffs, avoid):
    out, used = [], set()
    for lv in diffs:
        q = None
        for attempt in range(3):
            u = used | (avoid if attempt == 0 else set())
            q = make_math(rng, lv, u) if topic == "math" else make_geo(rng, lv, u, geo.LONG_THEMES["mixed"]["w"])
            if q:
                break
        if q:
            used.add(q["key"])
            out.append(q)
    return out


# ================================================================== ses
class Voice:
    def __init__(self, voice):
        self.voice = voice
        self.k = None
        self.cache = {}

    def say(self, text, speed=1.05):
        if text in self.cache:
            return self.cache[text]
        if self.k is None:
            from kokoro_onnx import Kokoro
            self.k = Kokoro(MODEL, VOICES)
        a, sr = self.k.create(text, voice=self.voice, speed=speed, lang="en-us")
        a = np.asarray(a, np.float32)
        # 24 kHz -> 44.1 kHz
        n = int(len(a) * SR / sr)
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
        a = a / (np.abs(a).max() + 1e-6) * 0.9
        self.cache[text] = a
        return a


def sfx_bank():
    def pop():
        return _mix((_sweep(500, 1300, 0.09, 30), 0.7), (_noise(0.05, 80, hi=5, seed=2), 0.25))

    def whoosh():
        n = _noise(0.4, 1, lo=3, hi=30, seed=7)
        t = np.arange(len(n)) / SR
        return (n * np.sin(np.pi * t / 0.4) ** 2).astype(np.float32)

    def correct():
        out = np.zeros(int(1.0 * SR), np.float32)
        for k, f in enumerate((659, 831, 988, 1319)):
            s = _tone(f, 0.7, 6, ((2, 0.25), (3, 0.08)))
            i = int(k * 0.065 * SR)
            out[i:i + len(s)] += s * 0.8
        return out

    def fanfare():
        out = np.zeros(int(1.8 * SR), np.float32)
        for k, f in enumerate((523, 659, 784, 1047, 1319)):
            s = _tone(f, 0.55 if k < 4 else 1.2, 4, ((2, 0.3), (3, 0.12)))
            i = int(k * 0.1 * SR)
            out[i:i + len(s)] += s
        return out

    def riser():
        t = np.arange(int(3.0 * SR)) / SR
        ph = 2 * np.pi * np.cumsum(180 + 420 * (t / 3) ** 2) / SR
        return (np.sin(ph) * (t / 3) ** 2 * 0.5 * (1 + 0.5 * np.sin(2 * np.pi * 9 * t))
                * np.minimum(1, (3 - t) / 0.03)).astype(np.float32)

    def confetti():
        return _mix((_noise(0.5, 6, lo=2, hi=10, seed=9), 0.5), (_sweep(900, 2400, 0.25, 8), 0.2))

    return {"pop": pop(), "whoosh": whoosh(), "tick": _tone(1350, 0.05, 90, ((2, 0.3),)),
            "tock": _tone(900, 0.05, 90), "correct": correct(), "fanfare": fanfare(), "confetti": confetti(),
            "boing": _sweep(300, 700, 0.18, 12), "riser": riser()}


def music(total, rng):
    """Hareketli, telifsiz arka plan müziği (döngü)."""
    bpm = rng.choice([112, 118, 122, 126])
    beat = 60 / bpm
    root = 196 * 2 ** (rng.randint(0, 7) / 12)
    prog = rng.choice([[(0, "M"), (7, "M"), (9, "m"), (5, "M")], [(0, "M"), (5, "M"), (7, "M"), (5, "M")],
                       [(9, "m"), (5, "M"), (0, "M"), (7, "M")], [(0, "M"), (9, "m"), (5, "M"), (7, "M")]])
    bar = beat * 4
    loop = np.zeros(int(bar * 4 * SR), np.float32)

    def put(sig, t, g):
        i = int(t * SR)
        j = min(len(loop), i + len(sig))
        if i < len(loop):
            loop[i:j] += sig[:j - i] * g

    kick = _sweep(120, 42, 0.22, 18)
    snare = _mix((_noise(0.16, 24, lo=2, seed=4), 0.7), (_tone(200, 0.1, 30), 0.3))
    hat = _noise(0.04, 90, hi=5, seed=3)
    for bi, (semi, typ) in enumerate(prog):
        notes = [0, 4 if typ == "M" else 3, 7, 12]
        t0 = bi * bar
        for b in range(4):
            put(kick, t0 + b * beat, 0.5)
            if b % 2 == 1:
                put(snare, t0 + b * beat, 0.28)
            for h in range(2):
                put(hat, t0 + b * beat + h * beat / 2, 0.1 if h else 0.05)
            bf = root / 2 * 2 ** (semi / 12)
            put(_tone(bf, beat * 0.45, 7, ((2, 0.5), (3, 0.2))), t0 + b * beat, 0.32)
            put(_tone(bf, beat * 0.3, 9, ((2, 0.5),)), t0 + b * beat + beat * 0.5, 0.2)
        for e in range(8):
            n = notes[[0, 1, 2, 3, 2, 1, 2, 1][e]]
            put(_tone(root * 2 * 2 ** ((semi + n) / 12), beat * 0.5, 10, ((2, 0.2), (4, 0.05))),
                t0 + e * beat / 2, 0.11)
    reps = int(math.ceil(total / (len(loop) / SR))) + 1
    m = np.tile(loop, reps)[: int(total * SR)]
    tt = np.arange(len(m)) / SR
    return (m * np.minimum(1, tt / 1.5) * np.minimum(1, (total - tt) / 2.5)).astype(np.float32)


# ================================================================== video
class Video:
    def __init__(self, fmt, topic, qs, rng, voice):
        self.long = fmt == "long"
        self.W, self.H = (1920, 1080) if self.long else (1080, 1920)
        self.topic, self.qs, self.rng = topic, qs, rng
        self.n = len(qs)
        self.vo = Voice(voice)
        self.sp = Sprites()
        self.sfx = sfx_bank()
        self.ev = []           # (t, ses, kazanç)
        self.voice_ev = []     # (t, ses)
        self.chapters = []
        self.T_THINK = 6.0 if self.long else 4.0
        self.bgs = {}
        self.logo = self.make_logo(110 if self.long else 120)
        self.frame_i = 0
        self.max_lv = max(q["diff"] for q in qs)

    # ---------- arka plan
    def bg(self, lv):
        if lv not in self.bgs:
            L = LEVELS[lv]
            T = 220
            Wb = self.W + T
            g = np.linspace(0, 1, self.H, dtype=np.float32)[:, None, None]
            arr = np.array(L["top"], np.float32) * (1 - g) + np.array(L["bot"], np.float32) * g
            img = Image.fromarray(np.repeat(arr, Wb, axis=1).clip(0, 255).astype(np.uint8)).convert("RGBA")
            pat = Image.new("RGBA", (T, T), (0, 0, 0, 0))
            d = ImageDraw.Draw(pat)
            d.rounded_rectangle((30, 30, 110, 110), radius=20, outline=(255, 255, 255, 34), width=6)
            d.text((70, 72), "?", font=FF(56), fill=(255, 255, 255, 34), anchor="mm")
            d.polygon([(170, 135), (205, 170), (170, 205), (135, 170)], outline=(255, 255, 255, 30), width=6)
            tile = Image.new("RGBA", (Wb, self.H), (0, 0, 0, 0))
            for y in range(0, self.H, T):
                for x in range(0, Wb, T):
                    tile.alpha_composite(pat, (x, y))
            img.alpha_composite(tile)
            # kenar karartma (vinyet) – sadece dikey, kayma ile bozulmaz
            v = Image.new("RGBA", (Wb, self.H), (0, 0, 0, 0))
            vd = ImageDraw.Draw(v)
            for i in range(60):
                a = int(70 * (1 - i / 60) ** 2)
                vd.line((0, i * 2, Wb, i * 2), fill=(0, 0, 0, a), width=2)
                vd.line((0, self.H - 1 - i * 2, Wb, self.H - 1 - i * 2), fill=(0, 0, 0, a), width=2)
            img.alpha_composite(v)
            self.bgs[lv] = (img.convert("RGB"), T)
        return self.bgs[lv]

    def base(self, lv, t):
        img, T = self.bg(lv)
        ox = int(t * 26) % T
        fr = img.crop((ox, 0, ox + self.W, self.H))
        # derinlik: yavaşça yükselen yarı saydam konu ikonları
        ks = TOPICS[self.topic]["emojis"]
        for k in range(7):
            s = 90 + (k * 37) % 80
            span = self.H + 2 * s
            y = self.H + s - (t * (22 + k * 7 % 25) + k * span / 7 * 1.7) % span
            x = self.W * ((k * 0.37 + 0.06) % 1) + math.sin(t * 0.6 + k) * 40
            self.sp.put(fr, ("float", k), emo(ks[k % len(ks)], s), x, y, 1, 0.2)
        return fr

    def wipe(self, fr, t, total, lv, first=False):
        """Bölümler arası çapraz renkli perde geçişi (kapanış 0.28 sn, açılış 0.28 sn)."""
        D = 0.28
        if t < D and not first:
            k0, k1 = ease_out(t / D), 1.0
        elif t > total - D:
            k0, k1 = 0.0, 1 - ease_out((total - t) / D)
        else:
            return
        sl = self.H * 0.35
        span = self.W + 2 * sl + 120
        d = ImageDraw.Draw(fr)
        for pad, col in ((60, GOLDY), (0, LEVELS[lv]["dark"])):
            a, b = -sl - 60 + span * k0 - pad, -sl - 60 + span * k1 + pad
            if k0 == 0:
                a = -2 * sl - 200
            if k1 == 1:
                b = self.W + 2 * sl + 200
            d.polygon([(a + sl, 0), (b + sl, 0), (b, self.H), (a, self.H)], fill=col)

    # ---------- sabit parçalar
    def make_logo(self, D):
        S = D * 2
        img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        c, R, ring = S * 0.44, S * 0.36, S * 0.09
        d.ellipse((c - R, c - R, c + R, c + R), fill=(30, 110, 220))
        for k in (-0.5, 0, 0.5):
            hw = R * math.sqrt(1 - k * k)
            d.ellipse((c - hw, c + k * R - hw * 0.18, c + hw, c + k * R + hw * 0.18), outline=(170, 230, 255),
                      width=int(S * 0.02))
        d.ellipse((c - R * 0.5, c - R, c + R * 0.5, c + R), outline=(170, 230, 255), width=int(S * 0.02))
        d.ellipse((c - R, c - R, c + R, c + R), outline=INK, width=int(ring + S * 0.04))
        d.line((c + R * 0.45, c + R * 0.45, c + R * 1.15, c + R * 1.15), fill=INK, width=int(ring * 1.3 + S * 0.04))
        d.ellipse((c - R, c - R, c + R, c + R), outline=(255, 196, 36), width=int(ring))
        d.line((c + R * 0.45, c + R * 0.45, c + R * 1.15, c + R * 1.15), fill=(255, 196, 36), width=int(ring * 1.3))
        return shadow_sprite(img.resize((D, D), Image.LANCZOS), (0, 4), 5, 100)

    def badge(self, num):
        D = 118 if self.long else 130
        img = Image.new("RGBA", (D, D), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        pts = [(D / 2 + D * 0.47 * math.cos(math.pi / 6 + k * math.pi / 3),
                D / 2 + D * 0.47 * math.sin(math.pi / 6 + k * math.pi / 3)) for k in range(6)]
        d.polygon(pts, fill=(255, 196, 36), outline=INK, width=5)
        inner = [(D / 2 + D * 0.36 * math.cos(math.pi / 6 + k * math.pi / 3),
                  D / 2 + D * 0.36 * math.sin(math.pi / 6 + k * math.pi / 3)) for k in range(6)]
        d.polygon(inner, fill=(255, 226, 90))
        s = 52 if num < 10 else (44 if num < 100 else 34)
        d.text((D / 2, D / 2 + 2), str(num), font=FF(s), fill=INK, anchor="mm")
        return shadow_sprite(img, (0, 5), 6, 110)

    def ladder(self, lv):
        levels = TOPICS[self.topic]["levels"]
        img = Image.new("RGBA", (250, 60 * len(levels) + 10), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        for i, k in enumerate(sorted(levels, reverse=True)):
            y = 5 + i * 60
            name = LEVELS[k]["name"]
            if k == lv:
                d.rounded_rectangle((4, y, 236, y + 50), radius=25, fill=WHITE, outline=INK, width=4)
                d.text((120, y + 27), name, font=FF(32), fill=LEVELS[k]["bot"], anchor="mm")
            else:
                d.text((120, y + 27), name, font=FF(26), fill=(255, 255, 255, 150), anchor="mm")
        return img

    def flag_sprites(self, q, lv):
        w, h = (320, 250) if self.long else (410, 290)
        out = []
        for i, o in enumerate(q["options"]):
            row = []
            for state in ("n", "ok", "dim"):
                img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                d = ImageDraw.Draw(img)
                d.rounded_rectangle((0, 0, w - 1, h - 1), radius=34, fill=GREEN if state == "ok" else WHITE,
                                    outline=INK, width=5)
                fl = flag_card(o, w - 50, h - 80)
                img.alpha_composite(fl, ((w - fl.width) // 2, max(0, (h - 52 - fl.height) // 2 + 4)))
                tcol = WHITE if state == "ok" else INK
                # cevap açılınca her bayrağın ülkesi yazılır
                s = "ABCD"[i] if state == "n" else o
                d.text((w / 2, h - 32), s, font=FF(fit(s, w - 40, 42)), fill=tcol, anchor="mm")
                spr = shadow_sprite(img, (0, 8), 8, 120)
                if state == "dim":
                    spr.putalpha(spr.getchannel("A").point(lambda v: int(v * 0.6)))
                row.append(spr)
            out.append(row)
        return out

    def option_sprites(self, q, lv):
        if q.get("flags"):
            return self.flag_sprites(q, lv)
        if self.long:
            w, h = 700, 118
        else:
            w, h = 800, 112
        n = len(q["options"])
        size = 54
        for o in q["options"]:
            size = min(size, fit(o, w - 200, 54))
        vals = q.get("values")
        out = []
        for i, o in enumerate(q["options"]):
            row = []
            for state in ("n", "ok", "dim"):
                img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                d = ImageDraw.Draw(img)
                fill = GREEN if state == "ok" else WHITE
                d.rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 2, fill=fill, outline=INK, width=5)
                cx, cy, r = h / 2 + 4, h / 2, h * 0.36
                circ = WHITE if state == "ok" else LEVELS[lv]["bot"]
                d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=circ, outline=INK, width=4)
                d.text((cx, cy + 2), "ABCD"[i], font=FF(int(h * 0.42)),
                       fill=GREEN if state == "ok" else WHITE, anchor="mm")
                tcol = WHITE if state == "ok" else INK
                tx = h + 18 if vals else (w + h) / 2 - 10
                anchor = "lm" if vals else "mm"
                d.text((tx, cy + 3), o, font=FF(size), fill=tcol, anchor=anchor,
                       stroke_width=3 if state == "ok" else 0, stroke_fill=(20, 90, 45))
                if vals and state != "n":
                    d.text((w - 34, cy + 2), vals[i], font=FF(32), fill=tcol if state == "ok" else (90, 90, 120),
                           anchor="rm")
                spr = shadow_sprite(img, (0, 8), 8, 120)
                if state == "dim":
                    spr.putalpha(spr.getchannel("A").point(lambda v: int(v * 0.42)))
                row.append(spr)
            out.append(row)
        return out

    def opt_pos(self, q):
        if q.get("flags"):
            if self.long:
                return [(500 + i * 350, 760) for i in range(4)]
            return [(270 + (i % 2) * 440, 1090 + (i // 2) * 320) for i in range(4)]
        if self.long:
            xs, ys = (690, 1420), (705, 860)
            return [(xs[0], ys[0]), (xs[1], ys[0]), (xs[0], ys[1]), (xs[1], ys[1])]
        return [(480, 1020 + i * 140) for i in range(4)]

    # ---------- kare yazma
    def emit(self, enc, frame):
        enc.stdin.write(frame.tobytes())
        self.frame_i += 1

    @property
    def now(self):
        return self.frame_i / FPS

    def sound(self, name, gain=1.0, at=None):
        self.ev.append((self.now if at is None else at, self.sfx[name], gain))

    def speak(self, text, at=None, speed=1.05):
        a = self.vo.say(text, speed)
        self.voice_ev.append((self.now if at is None else at, a))
        return len(a) / SR

    # ---------- bölümler
    def seg_intro(self, enc):
        T = TOPICS[self.topic]
        top = LEVELS[self.max_lv]["name"].lower()
        line = (f"Welcome to Fatur Q! Can you pass this {T['word']} quiz? There are {self.n} questions, from easy to "
                f"{top}. Answer before the time runs out, and keep score. Let's go!") if self.long else \
            self.rng.choice([f"Can you get all {self.n} right? The last one is the hardest!",
                             f"{self.n} questions, and they keep getting harder. Ready?",
                             f"Only a true genius gets all {self.n}. Let's go!"])
        dur = max(3.0 if self.long else 2.0, self.speak(line, self.now + 0.3) + 0.8)
        a, b = T["title"]
        s1 = text_sprite(a, 130 if self.long else 110, WHITE, 9, max_w=self.W - 160)
        s2 = text_sprite(b, 130 if self.long else 110, GOLDY, 9, max_w=self.W - 160)
        ems = [emo(k, 190 if self.long else 200) for k in T["emojis"]]
        self.sound("whoosh", 0.6)
        cy1, cy2, ey = (300, 450, 760) if self.long else (620, 760, 1080)
        for fi in range(int(dur * FPS)):
            t = fi / FPS
            fr = self.base(1, self.now)
            sunburst(fr, self.W / 2, cy2, t * 0.35)
            self.sp.put(fr, "i1", s1, self.W / 2, cy1, ease_back(t / 0.45))
            self.sp.put(fr, "i2", s2, self.W / 2, cy2, ease_back((t - 0.2) / 0.45))
            gap = 270 if self.long else 240
            for i, e in enumerate(ems):
                k = (t - 0.5 - i * 0.15) / 0.4
                if k > 0 and fi == int((0.5 + i * 0.15) * FPS):
                    self.sound("pop", 0.5)
                bob = math.sin(t * 3 + i) * 8
                x = self.W / 2 + (i - (len(ems) - 1) / 2) * gap
                self.sp.put(fr, ("ie", i), e, x, ey + bob, ease_back(k))
            if not self.long:
                self.sp.put(fr, "logo", self.logo, self.W / 2, 360)
            self.wipe(fr, t, dur, 1, first=True)
            self.emit(enc, fr)

    def seg_level(self, enc, lv, cnt):
        L = LEVELS[lv]
        lines = {1: "Let's warm up!", 2: "Things are getting harder.", 3: "Now it gets tricky!",
                 4: "Only true geniuses survive this level!"}
        line = f"Level {lv}. {L['name'].title()}! {lines[lv]}"
        self.chapters.append((self.now, f"Level {lv} – {L['name'].title()}"))
        self.sound("fanfare", 0.6)
        dur = max(2.6, self.speak(line, self.now + 0.35) + 0.9)
        s1 = text_sprite(f"LEVEL {lv}", 180, WHITE, 10)
        s2 = pill_sprite(L["name"], 80, L["dark"], WHITE, outline=WHITE)
        s3 = text_sprite(f"{cnt} QUESTIONS", 56, WHITE, 6)
        e = emo(L["emo"], 230)
        for fi in range(int(dur * FPS)):
            t = fi / FPS
            fr = self.base(lv, self.now)
            sunburst(fr, self.W / 2, 720, t * 0.5, 38)
            self.sp.put(fr, ("l1", lv), s1, self.W / 2, 290, ease_back(t / 0.45))
            self.sp.put(fr, ("l2", lv), s2, self.W / 2, 480, ease_back((t - 0.15) / 0.45))
            self.sp.put(fr, ("le", lv), e, self.W / 2, 720 + math.sin(t * 4) * 10, ease_back((t - 0.3) / 0.5))
            self.sp.put(fr, ("l3", lv), s3, self.W / 2, 930, ease_out((t - 0.5) / 0.3))
            self.wipe(fr, t, dur, lv)
            self.emit(enc, fr)

    def seg_question(self, enc, i, q):
        lv = q["diff"]
        L = LEVELS[lv]
        long = self.long
        hook = self.rng.choice(HOOKS)
        if q["type"] == "math" and q["cat"] != "MATH":
            a, _, b = q["cat"].rpartition(" ")
            hook = (a, b)
        if i == self.n - 1:
            hook = ("FINAL", "QUESTION!")
        think = self.T_THINK + q.get("think", 0.0)
        s_hook = two_tone(hook[0], hook[1], 64 if long else 70, (1100 if long else 900))
        s_pill = pill_sprite(f"Level: {L['name'].title()}", 32 if long else 38, L["dark"], WHITE)
        s_badge = self.badge(i + 1)
        media = None
        if q.get("flag"):
            media = flag_card(q["flag"], 470 if long else 640, 250 if long else 340)
        elif q.get("emo"):
            media = emo(q["emo"], 170 if long else 220)
        if q.get("lines"):
            n_l = len(q["lines"])
            s_q = equation_sprite(q["lines"], (108 if n_l == 3 else 86) if long else (120 if n_l == 3 else 104))
        elif q["type"] == "math":
            s_q = text_sprite(q["display"], 170 if long else 150, WHITE, 10, max_w=self.W - 200)
        else:
            s_q = block_sprite(q["q"], 72 if long else 70, 1500 if long else 940, 2 if long else 3)
        opts = self.option_sprites(q, lv)
        pos = self.opt_pos(q)
        s_ladder = self.ladder(lv) if long else None
        check = emo("check", 96)
        clock = emo("alarm", 92 if long else 100)
        react = emo(self.rng.choice(["party", "starstruck", "cool", "fire", "hundred"]), 150 if long else 170)

        # yerleşim
        if long:
            y_hook, y_pill, y_badge = 72, 140, (95, 95)
            if media is not None:
                y_media, y_q = 330, 535
            else:
                y_media, y_q = 0, 410
            if q["type"] == "math":
                y_q = 420
            if q.get("flags"):
                y_q = 430
            timer = (520, 1600, 985, 30)
        else:
            y_hook, y_pill, y_badge = 250, 340, (120, 120)
            if media is not None:
                y_media, y_q = 600, 840 if q.get("flag") else 800
            else:
                y_media, y_q = 0, 700
            if q["type"] == "math":
                y_q = 675
            if q.get("flags"):
                y_q = 700
            timer = (110, 840, 1640, 32)

        # ses zamanlaması
        t0 = self.now
        prefix = f"Question {i + 1}. " if long else ""
        if i == self.n - 1:
            prefix = "Final question! "
        elif long and i == self.n // 2:
            prefix = "You're halfway there! " + prefix
        vq = self.speak(prefix + q["spoken"], t0 + 0.35)
        ts = max(1.1, 0.35 + vq + 0.25)
        tr = ts + think
        letter = "ABCD"[q["answer"]]
        ans_line = self.rng.choice([f"The answer is {letter}, {q['answer_text']}!",
                                    f"It's {q['answer_text']}!",
                                    f"Correct answer: {q['answer_text']}."])
        va = self.vo.say(ans_line)
        self.voice_ev.append((t0 + tr + 0.2, va))
        te = tr + max(2.2 if long else 1.8, len(va) / SR + 0.6)
        total = te + 0.3
        self.sound("whoosh", 0.5, t0)
        for k in range(len(opts)):
            self.sound("pop", 0.35, t0 + 0.55 + k * 0.1)
        self.sound("riser", 0.22, t0 + tr - 3.0)
        for s in range(int(think)):
            last = think - s <= 3
            self.sound("tick" if last else "tock", 0.5 if last else 0.22, t0 + ts + s)
        self.sound("correct", 0.65, t0 + tr)
        self.sound("confetti", 0.35, t0 + tr)

        ci = q["answer"]
        cx_ok, cy_ok = pos[ci]
        parts = []
        prng = random.Random(i)
        for _ in range(70):
            a = prng.uniform(0, 2 * math.pi)
            v = prng.uniform(300, 900)
            parts.append((math.cos(a) * v, math.sin(a) * v - 300, prng.choice(
                [(255, 222, 40), (255, 80, 120), (80, 200, 255), (120, 255, 140), WHITE]), prng.uniform(0, 6.28),
                prng.uniform(8, 16)))

        s_sweep = Image.new("RGBA", (46, opts[ci][1].height - 60), (255, 255, 255, 120)) \
            .rotate(-18, expand=True, resample=Image.BICUBIC)
        for fi in range(int(total * FPS)):
            t = fi / FPS
            fr = self.base(lv, self.now)
            alpha = 1
            if t >= tr:
                sunburst(fr, cx_ok, cy_ok, t * 0.6, int(40 * ease_out((t - tr) / 0.3)), color=GOLDY)
            drop = ease_out(t / 0.35)
            self.sp.put(fr, "hook" + str(i), s_hook, self.W / 2, y_hook - (1 - drop) * 140, 1, alpha)
            self.sp.put(fr, "pill" + str(i), s_pill, self.W / 2, y_pill - (1 - drop) * 140, 1, alpha)
            self.sp.put(fr, "badge" + str(i), s_badge, *y_badge, ease_back(t / 0.4), alpha)
            self.sp.put(fr, "logo", self.logo, self.W - y_badge[0], y_badge[1], 1, alpha)
            if s_ladder is not None:
                self.sp.put(fr, ("lad", lv), s_ladder, 150, 1080 - s_ladder.height / 2 - 20, 1, alpha)
            if media is not None:
                bob = math.sin(t * 2.2) * 6 if not q.get("flag") else 0
                self.sp.put(fr, "media" + str(i), media, self.W / 2, y_media + bob, ease_back((t - 0.15) / 0.45),
                            alpha)
            self.sp.put(fr, "q" + str(i), s_q, self.W / 2, y_q, ease_back((t - 0.1) / 0.45), alpha)
            revealed = t >= tr
            urgent = ts < t < tr and tr - t <= 3
            for k, (ox, oy) in enumerate(pos[:len(opts)]):
                inn = ease_back((t - 0.55 - k * 0.1) / 0.4)
                sc = 1.0
                if inn < 1 or t < 1.4:      # şıklar iki yandan kayarak gelir
                    ox += (1 - inn) * (self.W * 0.9) * (1 if ox > self.W / 2 or (not long and k % 2) else -1)
                if urgent:
                    ox += math.sin(t * 46 + k) * 2.5 * (1 - (tr - t) / 3)
                st = 0
                if revealed:
                    st = 1 if k == ci else 2
                    if k == ci:
                        u = (t - tr) / 0.35
                        sc = 1 + 0.16 * math.sin(min(1, u) * math.pi)
                    else:
                        sc = 1 - 0.1 * ease_out((t - tr) / 0.25)
                self.sp.put(fr, ("o", i, k, st), opts[k][st], ox, oy, sc, alpha)
            if revealed and 0.3 < t - tr < 0.8:      # doğru şıkkın üzerinden geçen parıltı
                hw = opts[ci][1].width / 2 - 70
                self.sp.put(fr, ("sweep", i), s_sweep, cx_ok - hw + 2 * hw * (t - tr - 0.3) / 0.5, cy_ok)
            if urgent:      # son 3 saniye: nabız gibi atan kırmızı çerçeve
                p = 1 - ((t - ts) % 1)
                dd = ImageDraw.Draw(fr, "RGBA")
                for g in range(5):
                    dd.rectangle((g * 9, g * 9, self.W - 1 - g * 9, self.H - 1 - g * 9),
                                 outline=(255, 40, 40, int(150 * p * (1 - g / 5))), width=9)
            if not long:      # ilerleme noktaları
                dd = ImageDraw.Draw(fr)
                for k in range(self.n):
                    x = self.W / 2 + (k - (self.n - 1) / 2) * 92
                    dd.rounded_rectangle((x - 40, 112, x + 40, 130), radius=9, outline=INK, width=3,
                                         fill=GREEN if k < i or (k == i and revealed) else GOLDY if k == i else WHITE)
            # zaman çubuğu
            x0, x1, ty, th = timer
            if ts - 0.3 <= t < tr + 0.6 and alpha > 0.05:
                d = ImageDraw.Draw(fr)
                appear = ease_out((t - ts + 0.3) / 0.3)
                yy = ty + (1 - appear) * 60
                d.rounded_rectangle((x0 - 6, yy - 6, x1 + 6, yy + th + 6), radius=(th + 12) // 2, fill=INK)
                d.rounded_rectangle((x0, yy, x1, yy + th), radius=th // 2, fill=(255, 255, 255))
                frac = 1 - min(1, max(0, (t - ts) / think))
                if frac > 0.02:
                    xe = x0 + (x1 - x0) * frac
                    col = lerp((239, 68, 68), (250, 204, 21), min(1, frac * 2)) if frac < 0.5 else \
                        lerp((250, 204, 21), GREEN, (frac - 0.5) * 2)
                    d.rounded_rectangle((x0, yy, max(x0 + th, xe), yy + th), radius=th // 2, fill=col)
                    # parlak şerit
                    d.rounded_rectangle((x0 + 8, yy + 5, max(x0 + th, xe) - 8, yy + 11), radius=3,
                                        fill=lerp(col, WHITE, 0.45))
                else:
                    xe = x0
                left = max(0, math.ceil(think - (t - ts) - 1e-6)) if t >= ts else int(think)
                ang = math.sin(t * 18) * (14 if left <= 3 else 6)
                cl = self.sp.variant(("clk", round(ang)), clock.rotate(round(ang), resample=Image.BICUBIC), 1, 1)
                fr.paste(cl, (int(xe - cl.width / 2), int(yy + th / 2 - cl.height / 2 - 6)), cl)
                if t >= ts and not revealed:
                    pulse = 1 + (0.18 * max(0, 1 - ((t - ts) % 1) / 0.3) if left <= 3 else 0)
                    num = text_sprite(str(left), 64, (255, 90, 90) if left <= 3 else WHITE, 6, shadow=False)
                    self.sp.put(fr, ("num", left, left <= 3), num, x1 + 70, yy + th / 2, pulse)
            # doğru cevap efektleri
            if revealed and alpha > 0.05:
                u = t - tr
                ow = opts[ci][1].width
                self.sp.put(fr, "chk", check, cx_ok + ow / 2 - 10, cy_ok - 20, ease_back(u / 0.35), alpha)
                if long:
                    rx, ry = self.W - 190, 330
                else:
                    rx, ry = self.W - 170, y_hook + 230
                self.sp.put(fr, ("react", i), react, rx, ry + math.sin(u * 5) * 6, ease_back((u - 0.15) / 0.4),
                            alpha)
                if u < 1.4:
                    d = ImageDraw.Draw(fr)
                    for vx, vy, col, ph, sz in parts:
                        px = cx_ok + vx * u
                        py = cy_ok + vy * u + 900 * u * u
                        rot = ph + u * 8
                        dx, dy = math.cos(rot) * sz, math.sin(rot) * sz * 0.5
                        d.polygon([(px - dx, py - dy), (px + dy, py - dx * 0.6), (px + dx, py + dy),
                                   (px - dy, py + dx * 0.6)], fill=col)
            self.wipe(fr, t, total, lv)
            self.emit(enc, fr)

    def seg_outro(self, enc):
        n = self.n
        line = ("That's the end of the quiz! How many did you get right? Tell us your score in the comments, "
                "and subscribe for a new quiz every day!") if self.long else \
            "How many did you get? Comment your score, and follow for more!"
        self.chapters.append((self.now, "Results"))
        self.sound("fanfare", 0.6)
        dur = max(6.0 if self.long else 3.0, self.speak(line, self.now + 0.3) + 1.2)
        lv = self.max_lv
        if self.long:
            c1, c2, c3 = int(n * 0.4), int(n * 0.7), int(n * 0.9)
            tiers = [(f"{c3}–{n}", "GENIUS", "crown"), (f"{c2}–{c3 - 1}", "EXPERT", "nerd"),
                     (f"{c1}–{c2 - 1}", "SMART", "smile"), (f"0–{c1 - 1}", "KEEP TRYING", "sweat")]
            rows = []
            for rng_, name, ek in tiers:
                img = Image.new("RGBA", (900, 110), (0, 0, 0, 0))
                d = ImageDraw.Draw(img)
                d.rounded_rectangle((0, 0, 899, 109), radius=55, fill=WHITE, outline=INK, width=5)
                d.text((150, 58), rng_, font=FF(52), fill=LEVELS[lv]["bot"], anchor="lm")
                d.text((860, 58), name, font=FF(52), fill=INK, anchor="rm")
                img.alpha_composite(emo(ek, 90), (35, 10))
                rows.append(shadow_sprite(img, (0, 8), 8, 110))
            title = text_sprite("HOW MANY DID YOU GET?", 110, GOLDY, 9)
            sub = text_sprite("COMMENT YOUR SCORE & SUBSCRIBE!", 54, WHITE, 6)
        else:
            title = block_sprite("HOW MANY DID YOU GET?", 110, 900, 2, GOLDY, 9)
            sub = block_sprite("COMMENT YOUR SCORE!", 66, 900, 2, WHITE, 6)
            big = text_sprite(f"?/{n}", 240, WHITE, 12)
        bell = emo("bell", 150)
        for fi in range(int(dur * FPS)):
            t = fi / FPS
            fr = self.base(lv, self.now)
            sunburst(fr, self.W / 2, self.H * 0.45, t * 0.35, 34)
            if self.long:
                self.sp.put(fr, "ot", title, self.W / 2, 120, ease_back(t / 0.45))
                for k, r in enumerate(rows):
                    self.sp.put(fr, ("or", k), r, self.W / 2, 290 + k * 140, ease_back((t - 0.3 - k * 0.15) / 0.4))
                self.sp.put(fr, "os", sub, self.W / 2, 900, ease_out((t - 1.0) / 0.4))
                self.sp.put(fr, "ob", bell, self.W / 2 + 610, 900 + math.sin(t * 6) * 8, ease_back((t - 1.2) / 0.4))
            else:
                self.sp.put(fr, "ot", title, self.W / 2, 560, ease_back(t / 0.45))
                self.sp.put(fr, "obig", big, self.W / 2, 860, ease_back((t - 0.2) / 0.45))
                self.sp.put(fr, "os", sub, self.W / 2, 1120, ease_out((t - 0.5) / 0.4))
                self.sp.put(fr, "ob", bell, self.W / 2, 1320 + math.sin(t * 6) * 8, ease_back((t - 0.7) / 0.4))
            self.wipe(fr, t, dur + 1, lv)
            self.emit(enc, fr)

    # ---------- üretim
    def render(self, path, log=print):
        silent = path + ".v.mp4"
        enc = subprocess.Popen(
            [FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{self.W}x{self.H}",
             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt",
             "yuv420p", silent], stdin=subprocess.PIPE)
        t_start = time.time()
        self.chapters.append((0, "Intro"))
        self.seg_intro(enc)
        last = None
        for i, q in enumerate(self.qs):
            if self.long and q["diff"] != last:
                self.seg_level(enc, q["diff"], sum(1 for x in self.qs if x["diff"] == q["diff"]))
            last = q["diff"]
            self.seg_question(enc, i, q)
            if (i + 1) % 10 == 0:
                log(f"  {i + 1}/{self.n} soru  ({time.time() - t_start:.0f} sn)")
        self.seg_outro(enc)
        enc.stdin.close()
        enc.wait()
        if enc.returncode != 0:
            sys.exit("FFmpeg hata verdi.")
        total = self.now
        wav = path + ".wav"
        self.mix_audio(total, wav)
        r = subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", silent, "-i", wav, "-c:v", "copy", "-c:a", "aac",
                            "-b:a", "192k", "-shortest", "-movflags", "+faststart", path])
        if r.returncode != 0:
            sys.exit("Ses-görüntü birleştirme başarısız.")
        os.remove(silent)
        os.remove(wav)
        return total

    def mix_audio(self, total, path):
        n = int((total + 0.5) * SR)
        sfx = np.zeros(n, np.float32)
        vox = np.zeros(n, np.float32)

        def add(buf, t, s, g):
            i = int(t * SR)
            if 0 <= i < n:
                j = min(n, i + len(s))
                buf[i:j] += s[:j - i] * g

        for t, s, g in self.ev:
            add(sfx, t, s, g)
        for t, s in self.voice_ev:
            add(vox, t, s, 1.0)
        m = music(total, self.rng)
        m = np.pad(m, (0, max(0, n - len(m))))[:n]
        # müziği konuşma sırasında kıs (ducking)
        k = int(0.25 * SR)
        c = np.concatenate([[0.0], np.cumsum(np.abs(vox), dtype=np.float64)])
        idx = np.arange(n)
        lo, hi = np.clip(idx - k // 2, 0, n), np.clip(idx + k // 2, 0, n)
        env = ((c[hi] - c[lo]) / k).astype(np.float32)
        duck = 1 - np.clip(env * 12, 0, 0.6)
        a = m * 0.32 * duck + sfx * 0.9 + vox * 1.0
        a = np.tanh(a * 1.1) * 0.92
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((a * 32767).astype(np.int16).tobytes())


# ================================================================== küçük resim
def thumbnail(path, topic, n, rng, qs):
    """Solda iddialı başlık, sağda eğik kartta videodan gerçek bir soru."""
    W, H = 1280, 720
    L = LEVELS[rng.choice(TOPICS[topic]["levels"])]
    g = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    arr = np.array(L["top"], np.float32) * (1 - g) + np.array(L["bot"], np.float32) * g
    img = Image.fromarray(np.repeat(arr, W, axis=1).astype(np.uint8))
    sunburst(img, 900, 360, rng.random(), 46)
    img = img.convert("RGBA")
    # soru kartı
    puzzles = [q for q in qs if q.get("lines") and len(q["lines"]) == 3]
    flags = [q["flag"] for q in qs if q.get("flag")]
    card = Image.new("RGBA", (600, 470), (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle((4, 4, 595, 465), radius=50, fill=L["dark"], outline=WHITE, width=10)
    if topic == "math" and puzzles:
        inner = equation_sprite(rng.choice(puzzles)["lines"], 92)
    elif topic == "math":
        hard = [q for q in qs if q.get("display")][-12:]
        inner = text_sprite(rng.choice(hard)["display"], 150, WHITE, 9, max_w=520)
    elif flags:
        inner = flag_card(rng.choice(flags[-8:]), 470, 320)
    else:
        inner = emo("globe", 340)
    k = min(1, 560 / inner.width, 430 / inner.height)
    inner = inner.resize((int(inner.width * k), int(inner.height * k)), Image.LANCZOS)
    card.alpha_composite(inner, ((600 - inner.width) // 2, (470 - inner.height) // 2))
    card = shadow_sprite(card, (0, 14), 16, 150).rotate(-5, expand=True, resample=Image.BICUBIC)
    img.alpha_composite(card, (W - card.width + 40, 20))
    # başlık
    words = rng.choice([["CAN YOU", "PASS", "THIS?"], ["HOW", "SMART", "ARE YOU?"],
                        ["TEST", "YOUR", "BRAIN!"]])
    y = 30
    for j, w in enumerate(words):
        sp = text_sprite(w, 168 if j == 1 else 130, GOLDY if j == 1 else WHITE, 11, max_w=560)
        img.alpha_composite(sp, (max(0, 315 - sp.width // 2), y))
        y += sp.height - 34
    img.alpha_composite(emo(rng.choice(["scream", "exploding", "thinking"]), 230), (W - 280, H - 250))
    pl = pill_sprite(f"{n} QUESTIONS", 62, (239, 68, 68), WHITE, outline=WHITE)
    img.alpha_composite(pl, (315 - pl.width // 2, H - pl.height - 14))
    img.convert("RGB").save(path, quality=92)


# ================================================================== ana
def ts(t):
    t = int(t)
    return f"{t // 60}:{t % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", choices=["long", "short"], default="short")
    ap.add_argument("--topic", choices=["math", "geo"])
    ap.add_argument("--seed", type=int)
    ap.add_argument("--count", type=int)
    ap.add_argument("--voice", default=os.environ.get("QUIZ_VOICE") or "af_heart")
    args = ap.parse_args()

    seed = args.seed if args.seed is not None else int(time.time()) % 1_000_000
    rng = random.Random(seed)
    hist = {"keys": [], "runs": []}
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as fh:
            hist = json.load(fh)
    recent = [r["topic"] for r in hist["runs"] if r["format"] == args.format][-1:]
    topic = args.topic or ("geo" if recent == ["math"] else "math" if recent == ["geo"] else rng.choice(["math", "geo"]))
    levels = TOPICS[topic]["levels"]
    if args.format == "long":
        n = args.count or 50
        per = [n // len(levels)] * len(levels)
        for k in range(n - sum(per)):
            per[k] += 1
        diffs = [lv for lv, c in zip(levels, per) for _ in range(c)]
    else:
        n = args.count or 5
        diffs = sorted((levels * 3)[:n]) if n <= len(levels) else sorted([levels[min(len(levels) - 1, i * len(levels) // n)] for i in range(n)])
    qs = build(rng, topic, diffs, set(hist["keys"]))
    print(f"Format: {args.format}  Konu: {topic}  Soru: {len(qs)}  Ses: {args.voice}  Seed: {seed}")

    os.makedirs(OUT, exist_ok=True)
    stem = f"v2_{args.format}_{topic}_{seed}"
    mp4 = os.path.join(OUT, stem + ".mp4")
    vid = Video(args.format, topic, qs, rng, args.voice)
    t0 = time.time()
    total = vid.render(mp4)
    print(f"Video: {mp4}  ({total:.0f} sn video, {time.time() - t0:.0f} sn sürdü)")

    nq = len(qs)
    title = rng.choice(TOPICS[topic]["titles"]).format(n=nq)
    tags = ["quiz", "trivia", "brain test", "quiz challenge", "general knowledge", "iq test", "fun quiz",
            "math quiz" if topic == "math" else "geography quiz", "mental math" if topic == "math" else "flags quiz",
            "easy medium hard", "can you pass", "faturq"]
    meta = {"file": stem + ".mp4", "lang": "en", "category": "27", "format": args.format, "topic": topic,
            "seed": seed}
    word = TOPICS[topic]["word"]
    if args.format == "long":
        chapters = "\n".join(f"{ts(t)} {name}" for t, name in vid.chapters)
        desc = (f"Can you pass this {word} quiz? {nq} questions from easy to {LEVELS[max(levels)]['name'].lower()} – "
                f"answer before the timer runs out and keep score!\n\n"
                f"Chapters:\n{chapters}\n\n"
                f"Comment your score below and subscribe to FaturQ for a new quiz every day!\n\n"
                f"Icons: Microsoft Fluent Emoji (MIT License).\n\n#quiz #{word} #trivia")
        thumb = stem + ".jpg"
        thumbnail(os.path.join(OUT, thumb), topic, nq, rng, qs)
        meta.update(title=title, description=desc, tags=tags, thumbnail=thumb)
    else:
        desc = (f"Can you get all {nq} right? Comment your score! 👇\nNew quiz every day on FaturQ.\n\n"
                f"#shorts #quiz #{word}")
        short_titles = {"math": ["Can You Solve All {n}? 🧠 Math Quiz", "Quick Math Test ⏰ {n} Questions",
                                 "Only Geniuses Get {n}/{n} 🧠"],
                        "geo": ["Geography Quiz 🌍 Can You Get {n}/{n}?", "Guess It Fast! 🌎 {n} Question Quiz",
                                "How Smart Are You? 🌍 {n}/{n} Challenge"]}
        meta.update(title=rng.choice(short_titles[topic]).format(n=nq) + " #shorts", description=desc,
                    tags=tags + ["shorts"])
    with open(os.path.join(OUT, stem + ".json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print("Başlık:", meta["title"])

    hist["keys"] = (hist["keys"] + [q["key"] for q in qs])[-400:]
    hist["runs"] = (hist["runs"] + [{"format": args.format, "topic": topic, "seed": seed,
                                     "time": time.strftime("%Y-%m-%d %H:%M", time.gmtime())}])[-60:]
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(hist, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
