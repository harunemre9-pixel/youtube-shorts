#!/usr/bin/env python3
"""İngilizce bilgi yarışması videoları.

  --format long   16:9, ~10 dakika, 50 soru (Kolay -> Orta -> Zor). Reklam arası alabilen uzun video.
  --format short  9:16, ~45 saniye, 6 soru (YouTube Shorts).

Her video rastgele seçilen tema + sorularla üretilir; son kullanılan sorular tekrar edilmemeye çalışılır.
Çıktı: quiz/output/<format>_<tema>_<seed>.mp4 + .json (başlık, açıklama, etiketler) [+ .jpg küçük resim]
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

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "shorts"))
from core import F, fit, FFMPEG, mux, _tone, _sweep, _noise, _mix, SR  # noqa: E402
from data import CAPITALS, CONTINENTS, COUNTRY_STATS  # noqa: E402
from flags import FLAGS, FLAG_DIFF, LOOKALIKE, flag_card  # noqa: E402

FPS = 30
OUT = os.path.join(HERE, "output")
STATE = os.path.join(HERE, "state", "history.json")

PALS = [
    dict(bg1=(22, 34, 78), bg2=(6, 10, 28), acc=(255, 196, 0), box=(38, 54, 110)),
    dict(bg1=(54, 22, 86), bg2=(12, 6, 28), acc=(0, 222, 200), box=(70, 40, 112)),
    dict(bg1=(8, 62, 72), bg2=(3, 16, 24), acc=(255, 140, 70), box=(20, 86, 98)),
    dict(bg1=(74, 24, 36), bg2=(18, 6, 12), acc=(255, 214, 90), box=(102, 38, 54)),
]
LEVEL_COL = {1: (46, 204, 113), 2: (255, 165, 0), 3: (235, 64, 52)}
LEVEL_NAME = {1: "EASY", 2: "MEDIUM", 3: "HARD"}
OK_COL = (34, 177, 92)
WHITE = (255, 255, 255)

# ------------------------------------------------------------------ soru üreticileri
CAP = {c[0]: c for c in CAPITALS}


def shuffle_opts(rng, right, wrong):
    opts = [right] + wrong[:3]
    rng.shuffle(opts)
    return opts, opts.index(right)


def fill_wrong(rng, wrong, pool, right, n=3):
    pool = [p for p in pool if p != right and p not in wrong]
    rng.shuffle(pool)
    while len(wrong) < n and pool:
        wrong.append(pool.pop())
    return wrong


def q_capital(rng, diff, used):
    pool = [c for c in CAPITALS if c[3] == diff and "c:" + c[0] not in used]
    if not pool:
        return None
    country, cap, cont, d, trap = rng.choice(pool)
    wrong = [trap] if trap else []
    wrong = fill_wrong(rng, wrong, [x[1] for x in CAPITALS if x[2] == cont and x[2]], cap)
    wrong = fill_wrong(rng, wrong, [x[1] for x in CAPITALS], cap)
    opts, ans = shuffle_opts(rng, cap, wrong)
    fact = f"Tricky one: many people say {trap}!" if trap else None
    return dict(type="capital", cat="CAPITAL CITIES", q=f"What is the capital of {country}?", options=opts,
                answer=ans, diff=d, key="c:" + country, fact=fact)


def q_capital_rev(rng, diff, used):
    pool = [c for c in CAPITALS if c[3] == diff and "c:" + c[0] not in used]
    if not pool:
        return None
    country, cap, cont, d, trap = rng.choice(pool)
    wrong = fill_wrong(rng, [], [x[0] for x in CAPITALS if x[2] == cont and x[2]], country)
    wrong = fill_wrong(rng, wrong, [x[0] for x in CAPITALS], country)
    opts, ans = shuffle_opts(rng, country, wrong)
    return dict(type="capital_rev", cat="CAPITAL CITIES", q=f"{cap} is the capital of which country?",
                options=opts, answer=ans, diff=d, key="c:" + country, fact=None)


def q_continent(rng, diff, used):
    m = {1: (1, 2), 2: (3,), 3: ()}[diff]
    pool = [c for c in CAPITALS if c[2] and c[3] in m and "c:" + c[0] not in used]
    if not pool:
        return None
    country, cap, cont, d, trap = rng.choice(pool)
    wrong = fill_wrong(rng, [], list(CONTINENTS), cont)
    opts, ans = shuffle_opts(rng, cont, wrong)
    return dict(type="continent", cat="CONTINENTS", q=f"Which continent is {country} in?", options=opts,
                answer=ans, diff=diff, key="c:" + country, fact=f"Its capital is {cap}.")


def fmt_pop(m):
    if m >= 1000:
        return f"{m / 1000:.2f} billion"
    if m >= 10:
        return f"{m:.0f} million"
    if m >= 1:
        return f"{m:.1f} million"
    return f"{int(round(m * 1000))},000"


def fmt_area(k):
    if k >= 1000:
        return f"{k / 1000:.1f}M km²"
    return f"{int(round(k))},000 km²"


def _stat_q(rng, diff, used, idx, most):
    names = list(COUNTRY_STATS)
    for _ in range(300):
        pick = rng.sample(names, 4)
        order = sorted(pick, key=lambda n: COUNTRY_STATS[n][idx], reverse=most)
        a, b = COUNTRY_STATS[order[0]][idx], COUNTRY_STATS[order[1]][idx]
        ratio = a / b if most else b / a
        if ratio < 1.6:
            continue
        d = 1 if ratio >= 5 else (2 if ratio >= 2.4 else 3)
        if d != diff:
            continue
        key = f"s{idx}{int(most)}:{order[0]}"
        if key in used:
            continue
        fmt = fmt_pop if idx == 0 else fmt_area
        if idx == 0:
            q = "Which country has the MOST people?" if most else "Which country has the FEWEST people?"
            cat = "POPULATION"
        else:
            q = "Which country is the BIGGEST by area?" if most else "Which country is the SMALLEST by area?"
            cat = "COUNTRY SIZE"
        rng.shuffle(pick)
        return dict(type="pop" if idx == 0 else "area", cat=cat, q=q, options=pick, answer=pick.index(order[0]),
                    diff=d, key=key, fact=None, values=[fmt(COUNTRY_STATS[n][idx]) for n in pick])
    return None


def q_pop(rng, diff, used):
    return _stat_q(rng, diff, used, 0, rng.random() < 0.65)


def q_area(rng, diff, used):
    return _stat_q(rng, diff, used, 1, rng.random() < 0.65)


def q_flag(rng, diff, used):
    pool = [n for n in FLAG_DIFF[diff] if "c:" + n not in used]
    if not pool:
        return None
    name = rng.choice(pool)
    bad = set().union(*[g for g in LOOKALIKE if name in g]) if any(name in g for g in LOOKALIKE) else set()
    cand = [n for n in FLAGS if n != name and n not in bad]
    rng.shuffle(cand)
    wrong = []
    for c in cand:
        if len(wrong) == 3:
            break
        if any(c in g and (set(wrong) & g) for g in LOOKALIKE):
            continue
        wrong.append(c)
    opts, ans = shuffle_opts(rng, name, wrong)
    return dict(type="flag", cat="GUESS THE FLAG", q="Which country does this flag belong to?", options=opts,
                answer=ans, diff=diff, key="c:" + name, fact=None, flag=name)


GENS = {"capital": q_capital, "capital_rev": q_capital_rev, "continent": q_continent, "pop": q_pop,
        "area": q_area, "flag": q_flag}

LONG_THEMES = {
    "mixed": dict(w={"capital": 3, "capital_rev": 2, "continent": 1.2, "pop": 2, "area": 2, "flag": 3},
                  screen=["GEOGRAPHY", "QUIZ"],
                  titles=["Geography Quiz: {n} Questions from Easy to Hard 🌍 How Many Can You Get?",
                          "Ultimate World Geography Quiz 🌎 Can You Score {n}/{n}?",
                          "{n} Geography Questions – Easy, Medium, Hard 🌍 Test Your Knowledge!",
                          "How Good Is Your Geography? {n} Question Quiz 🌍 (Easy to Hard)"]),
    "capitals": dict(w={"capital": 6, "capital_rev": 4},
                     screen=["CAPITAL CITIES", "QUIZ"],
                     titles=["Capital Cities Quiz: {n} Questions 🏙️ Easy to Hard",
                             "Guess the Capital City! {n} Question Quiz 🌍 Can You Get Them All?",
                             "World Capitals Quiz 🌎 {n} Questions – How Many Do You Know?"]),
    "countries": dict(w={"flag": 4, "pop": 3, "area": 3, "continent": 2},
                      screen=["COUNTRY QUIZ", "FLAGS · SIZE · PEOPLE"],
                      titles=["Country Quiz: Flags, Size & Population 🌍 {n} Questions",
                              "Guess the Country! Flags, Biggest & Most Populated 🌎 {n} Question Quiz",
                              "Flags & Countries Quiz 🚩 {n} Questions from Easy to Hard"]),
}

SHORT_THEMES = {
    "flags": dict(w={"flag": 1}, hook="GUESS THE FLAG!",
                  titles=["Guess the Flag! 🚩 Can You Get {n}/{n}?", "Only Flag Experts Get {n}/{n} 🚩",
                          "Guess These {n} Flags 🌍 Easy to Hard"]),
    "capitals": dict(w={"capital": 3, "capital_rev": 2}, hook="GUESS THE CAPITAL!",
                     titles=["Guess the Capital City! 🏙️ Can You Get {n}/{n}?",
                             "Capital Cities Quiz 🌍 {n} Questions, Easy to Hard",
                             "Do You Know These Capitals? 🌎 {n}/{n} Challenge"]),
    "bigger": dict(w={"pop": 1, "area": 1}, hook="BIGGEST OR SMALLEST?",
                   titles=["Which Country Is Bigger? 🌍 {n} Question Challenge",
                           "Most People or Biggest Country? 🌎 Can You Get {n}/{n}?"]),
    "mixed": dict(w={"capital": 2, "capital_rev": 1, "continent": 1, "pop": 1.5, "area": 1.5, "flag": 2.5},
                  hook="GEOGRAPHY QUIZ",
                  titles=["Geography Quiz 🌍 Can You Get {n}/{n}?", "Quick Geography Test 🌎 {n} Questions",
                          "Are You Smarter Than Most? 🌍 {n} Question Geography Quiz"]),
}


def build_questions(rng, weights, diffs, avoid):
    out, used = [], set()
    types, wts = list(weights), list(weights.values())
    for d in diffs:
        q = None
        for attempt in range(80):
            typ = rng.choices(types, wts)[0]
            if attempt < 40 and len(out) >= 2 and out[-1]["type"] == typ and out[-2]["type"] == typ:
                continue
            q = GENS[typ](rng, d, used | (avoid if attempt < 50 else set()))
            if q:
                break
        if q is None:
            for g in GENS.values():
                q = g(rng, d, used)
                if q:
                    break
        if q:
            used.add(q["key"])
            out.append(q)
    return out


# ------------------------------------------------------------------ çizim yardımcıları
def T(d, xy, s, size, fill=WHITE, anchor="mm", stroke=4, sfill=(0, 0, 0)):
    d.text(xy, s, font=F(size), fill=fill, anchor=anchor, stroke_width=int(stroke), stroke_fill=sfill)


def wrap(text, max_w, size, max_lines):
    while True:
        f = F(size)
        lines, cur = [], ""
        for w_ in text.split():
            t = (cur + " " + w_).strip()
            if not cur or f.getlength(t) <= max_w:
                cur = t
            else:
                lines.append(cur)
                cur = w_
        if cur:
            lines.append(cur)
        if (len(lines) <= max_lines and all(f.getlength(l) <= max_w for l in lines)) or size <= 22:
            return lines, size
        size -= 4


def text_block(d, cx, cy, text, max_w, size, max_lines, fill=WHITE, stroke=5):
    lines, size = wrap(text, max_w, size, max_lines)
    lh = size * 1.18
    y0 = cy - lh * (len(lines) - 1) / 2
    for i, l in enumerate(lines):
        T(d, (cx, y0 + i * lh), l, size, fill, stroke=stroke)


def make_bg(w, h, pal, rng):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    k = np.clip(np.hypot((xx - w / 2) / w, (yy - h * 0.35) / h) / 0.75, 0, 1)[..., None]
    arr = np.array(pal["bg1"], np.float32) * (1 - k) + np.array(pal["bg2"], np.float32) * k
    img = Image.fromarray(arr.astype(np.uint8)).convert("RGBA")
    lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for _ in range(16):
        d.text((rng.uniform(0, w), rng.uniform(0, h)), "?", font=F(rng.randint(90, 240)), fill=(255, 255, 255, 13),
               anchor="mm")
    img.alpha_composite(lay)
    return img.convert("RGB")


def pill(d, x, cy, text, col, size, align="c"):
    w = F(size).getlength(text) + size * 1.6
    h = size * 1.6
    x0 = {"c": x - w / 2, "r": x - w, "l": x}[align]
    d.rounded_rectangle((x0, cy - h / 2, x0 + w, cy + h / 2), radius=h / 2, fill=col)
    T(d, (x0 + w / 2, cy), text, size, WHITE, stroke=2, sfill=(0, 0, 0))
    return w


def lerp(a, b, k):
    return tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))


# ------------------------------------------------------------------ ses
def snd_whoosh():
    n = _noise(0.32, 1, lo=3, hi=30, seed=7)
    t = np.arange(len(n)) / SR
    env = np.sin(np.pi * t / 0.32) ** 2
    return (n * env * 0.9 + _sweep(260, 760, 0.32, 5) * 0.15 * env).astype(np.float32)


def snd_correct():
    out = np.zeros(int(0.9 * SR), np.float32)
    for k, f in enumerate((784, 988, 1175, 1568)):
        s = _tone(f, 0.6, 7, ((2, 0.2),))
        i = int(k * 0.07 * SR)
        out[i:i + len(s)] += s * (0.8 if k < 3 else 1.0)
    return out


def snd_level():
    out = np.zeros(int(1.6 * SR), np.float32)
    for k, f in enumerate((523, 659, 784, 1047)):
        s = _tone(f, 0.5 if k < 3 else 1.1, 4.5, ((2, 0.3), (3, 0.1)))
        i = int(k * 0.11 * SR)
        out[i:i + len(s)] += s
    return out


SFX = {"whoosh": snd_whoosh(), "tick": _tone(1250, 0.05, 90, ((2, 0.3),)), "tock": _tone(820, 0.06, 80),
       "correct": snd_correct(), "level": snd_level()}


def make_music(total, rng):
    """Kendi ürettiğimiz sakin arka plan müziği (telifsiz): akor + arpej + hafif davul, döngü."""
    bpm = rng.choice([92, 96, 100, 104])
    beat = 60 / bpm
    root = 220 * 2 ** (rng.randint(-5, 2) / 12)
    prog = rng.choice([[(0, "M"), (7, "M"), (9, "m"), (5, "M")], [(0, "m"), (8, "M"), (3, "M"), (10, "M")],
                       [(0, "M"), (5, "M"), (9, "m"), (7, "M")], [(9, "m"), (5, "M"), (0, "M"), (7, "M")]])
    bar = beat * 4
    loop = np.zeros(int(bar * 4 * SR), np.float32)

    def put(sig, t, g):
        i = int(t * SR)
        j = min(len(loop), i + len(sig))
        loop[i:j] += sig[:j - i] * g

    kick = _sweep(110, 45, 0.25, 16)
    hat = _noise(0.05, 80, hi=5, seed=3)
    for bi, (semi, typ) in enumerate(prog):
        notes = [0, 4 if typ == "M" else 3, 7]
        t0 = bi * bar
        tt = np.arange(int(bar * SR)) / SR
        env = np.minimum(1, tt / 0.25) * np.minimum(1, (bar - tt) / 0.3)
        pad = sum(np.sin(2 * np.pi * root * 2 ** ((semi + n) / 12) * tt) for n in notes) / 3
        put((pad * env).astype(np.float32), t0, 0.35)
        bass = _tone(root / 2 * 2 ** (semi / 12), bar * 0.95, 1.2, ((2, 0.4),))
        put(bass, t0, 0.35)
        for e in range(8):
            n = notes[(e * 2 + bi) % 3] + (12 if e % 4 >= 2 else 0)
            put(_tone(root * 2 * 2 ** ((semi + n) / 12), beat * 0.6, 9, ((2, 0.15),)), t0 + e * beat / 2, 0.16)
        for b in range(4):
            put(kick, t0 + b * beat, 0.35 if b % 2 == 0 else 0.0)
            put(hat, t0 + b * beat + beat / 2, 0.06)
    reps = int(math.ceil(total / (len(loop) / SR))) + 1
    m = np.tile(loop, reps)[: int(total * SR)]
    fade = np.minimum(1, np.arange(len(m)) / SR / 1.0) * np.minimum(1, (len(m) / SR - np.arange(len(m)) / SR) / 2.0)
    return (m * fade).astype(np.float32)


# ------------------------------------------------------------------ kodlayıcı
class Enc:
    def __init__(self, path, w, h):
        self.p = subprocess.Popen(
            [FFMPEG, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
             "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
             "-crf", "21", "-pix_fmt", "yuv420p", path], stdin=subprocess.PIPE)
        self.n = 0

    def write(self, b):
        self.p.stdin.write(b)
        self.n += 1

    def close(self):
        self.p.stdin.close()
        self.p.wait()
        if self.p.returncode != 0:
            sys.exit("FFmpeg hata verdi.")


# ------------------------------------------------------------------ video
class Quiz:
    def __init__(self, fmt, questions, pal, rng, screen_title=None, hook=None):
        self.long = fmt == "long"
        self.W, self.H = (1920, 1080) if self.long else (1080, 1920)
        self.qs = questions
        self.n = len(questions)
        self.pal, self.rng = pal, rng
        self.screen_title, self.hook = screen_title, hook
        self.T_THINK = 8.0 if self.long else 5.0
        self.T_REV = 3.0 if self.long else 2.0
        self.bg = make_bg(self.W, self.H, pal, rng)
        self.events = []
        self.chapters = []

    # --- yerleşim
    def opt_rects(self):
        if self.long:
            return [(150, 600, 930, 750), (990, 600, 1770, 750), (150, 790, 930, 940), (990, 790, 1770, 940)]
        return [(70, 880 + i * 168, 930, 880 + i * 168 + 144) for i in range(4)]

    def header(self, d, qi, diff):
        acc = self.pal["acc"]
        if self.long:
            d.rectangle((0, 0, self.W, 12), fill=(30, 36, 60))
            d.rectangle((0, 0, int(self.W * (qi - 1) / self.n), 12), fill=acc)
            T(d, (90, 72), f"QUESTION {qi}/{self.n}", 42, anchor="lm", stroke=3)
            pill(d, self.W - 90, 72, LEVEL_NAME[diff], LEVEL_COL[diff], 32, "r")
        else:
            T(d, (540, 150), self.hook, fit(self.hook, 940, 74), self.pal["acc"], stroke=6)
            T(d, (540, 228), f"CAN YOU GET {self.n}/{self.n}?", 42, WHITE, stroke=4)
            label = f"QUESTION {qi}/{self.n}"
            w1 = F(38).getlength(label)
            w2 = F(28).getlength(LEVEL_NAME[diff]) + 28 * 1.6
            x0 = 540 - (w1 + 24 + w2) / 2
            T(d, (x0, 305), label, 38, (225, 230, 245), anchor="lm", stroke=3)
            pill(d, x0 + w1 + 24, 305, LEVEL_NAME[diff], LEVEL_COL[diff], 28, "l")

    def option(self, d, rect, letter, text, size, state, value=None, vsize=32):
        x0, y0, x1, y1 = rect
        box = self.pal["box"]
        if state == "ok":
            fill, outline = OK_COL, WHITE
        elif state == "dim":
            fill, outline = lerp(box, (0, 0, 0), 0.45), None
        else:
            fill, outline = box, lerp(box, WHITE, 0.35)
        d.rounded_rectangle(rect, radius=30, fill=fill, outline=outline, width=4)
        cy, cx, rr = (y0 + y1) / 2, x0 + 62, 38
        if state == "ok":
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=WHITE)
            d.line([(cx - 17, cy + 1), (cx - 5, cy + 15), (cx + 19, cy - 13)], fill=OK_COL, width=9, joint="curve")
        else:
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr),
                      fill=self.pal["acc"] if state == "n" else (95, 100, 115))
            T(d, (cx, cy + 1), letter, 40, (20, 20, 30), stroke=0)
        col = (140, 145, 160) if state == "dim" else WHITE
        T(d, (x0 + 122, cy), text, size, col, anchor="lm", stroke=0 if state == "dim" else 3)
        if value:
            T(d, (x1 - 28, cy), value, vsize, WHITE if state == "ok" else (170, 175, 195), anchor="rm",
              stroke=0 if state == "dim" else 2)

    def option_size(self, q):
        rects = self.opt_rects()
        w = rects[0][2] - rects[0][0] - 150
        vals = q.get("values")
        base = 50 if self.long else 52
        sizes = []
        for i, o in enumerate(q["options"]):
            avail = w - ((F(32).getlength(vals[i]) + 24) if vals else 0)
            sizes.append(fit(o, int(avail), base))
        return min(sizes)

    def question_base(self, qi, q):
        img = self.bg.copy()
        d = ImageDraw.Draw(img)
        self.header(d, qi, q["diff"])
        has_flag = bool(q.get("flag"))
        if self.long:
            T(d, (self.W / 2, 160), q["cat"], 34, self.pal["acc"], stroke=3)
            text_block(d, self.W / 2, 240 if has_flag else 350, q["q"], 1600, 66, 2)
            if has_flag:
                card = flag_card(q["flag"], 470, 250)
                img.paste(card, (int(self.W / 2 - card.width / 2), int(452 - card.height / 2)), card)
        else:
            T(d, (540, 382), q["cat"], 34, self.pal["acc"], stroke=3)
            text_block(d, 540, 482 if has_flag else 600, q["q"], 940, 62, 2 if has_flag else 3)
            if has_flag:
                card = flag_card(q["flag"], 600, 270)
                img.paste(card, (int(540 - card.width / 2), int(715 - card.height / 2)), card)
        return img

    def stages(self, qi, q):
        base = self.question_base(qi, q)
        size = self.option_size(q)
        out = [base]
        for k in range(4):
            im = out[-1].copy()
            self.option(ImageDraw.Draw(im), self.opt_rects()[k], "ABCD"[k], q["options"][k], size, "n")
            out.append(im)
        rev = base.copy()
        d = ImageDraw.Draw(rev)
        for k in range(4):
            self.option(d, self.opt_rects()[k], "ABCD"[k], q["options"][k], size,
                        "ok" if k == q["answer"] else "dim", (q.get("values") or [None] * 4)[k])
        fact = q.get("fact")
        if fact:
            if self.long:
                T(d, (self.W / 2, 1010), fact, fit(fact, 1600, 40), (235, 235, 250), stroke=3)
            else:
                text_block(d, 500, 1600, fact, 860, 40, 2, (235, 235, 250), stroke=3)
        return out, rev

    def draw_timer(self, img, t):
        d = ImageDraw.Draw(img)
        frac = max(0.0, 1 - t / self.T_THINK)
        if self.long:
            x0, x1, y, hh, cx, cy, r = 150, 1680, 992, 28, 1740, 1006, 44
        else:
            x0, x1, y, hh, cx, cy, r = 70, 800, 1586, 28, 870, 1600, 46
        col = lerp((235, 64, 52), (255, 196, 0), min(1, frac * 2)) if frac < 0.5 else \
            lerp((255, 196, 0), (46, 204, 113), (frac - 0.5) * 2)
        d.rounded_rectangle((x0, y, x1, y + hh), radius=hh // 2, fill=(30, 36, 60))
        wbar = (x1 - x0) * frac
        if wbar > hh:
            d.rounded_rectangle((x0, y, x0 + wbar, y + hh), radius=hh // 2, fill=col)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col, outline=WHITE, width=4)
        T(d, (cx, cy + 1), str(max(1, math.ceil(self.T_THINK - t - 1e-6))), 46, WHITE, stroke=3)

    # --- kartlar
    def intro_card(self):
        img = self.bg.copy()
        d = ImageDraw.Draw(img)
        a, b = self.screen_title
        T(d, (960, 250), a, fit(a, 1700, 150), self.pal["acc"], stroke=9)
        T(d, (960, 400), b, fit(b, 1600, 110), WHITE, stroke=8)
        pill(d, 960, 540, f"{self.n} QUESTIONS  ·  EASY TO HARD", (235, 64, 52), 46)
        T(d, (960, 650), "Keep score and write your result in the comments!", 44, (225, 230, 245), stroke=3)
        names = self.rng.sample(FLAG_DIFF[1], 5)
        for i, n in enumerate(names):
            card = flag_card(n, 260, 150)
            img.paste(card, (int(960 + (i - 2) * 320 - card.width / 2), int(860 - card.height / 2)), card)
        return img

    def level_card(self, lv, cnt):
        img = self.bg.copy()
        d = ImageDraw.Draw(img)
        if self.long:
            T(d, (960, 330), f"LEVEL {lv}", 170, WHITE, stroke=10)
            pill(d, 960, 530, LEVEL_NAME[lv], LEVEL_COL[lv], 80)
            T(d, (960, 680), f"{cnt} questions", 54, (225, 230, 245), stroke=4)
            T(d, (960, 900), "New quiz every day – subscribe so you don't miss one!", 40, self.pal["acc"], stroke=3)
        return img

    def outro_card(self):
        img = self.bg.copy()
        d = ImageDraw.Draw(img)
        n = self.n
        if self.long:
            T(d, (960, 150), "HOW DID YOU DO?", 120, self.pal["acc"], stroke=8)
            c1, c2, c3 = int(n * 0.4), int(n * 0.7), int(n * 0.9)
            tiers = [(f"0 – {c1 - 1}", "Tourist", (120, 130, 160)), (f"{c1} – {c2 - 1}", "Explorer", (46, 160, 220)),
                     (f"{c2} – {c3 - 1}", "Geography Pro", (255, 165, 0)), (f"{c3} – {n}", "World Genius", OK_COL)]
            for i, (rng_, name, col) in enumerate(tiers):
                y = 300 + i * 125
                d.rounded_rectangle((460, y, 1460, y + 105), radius=30, fill=self.pal["box"], outline=col, width=5)
                T(d, (520, y + 53), rng_, 50, col, anchor="lm", stroke=3)
                T(d, (1400, y + 53), name, 50, WHITE, anchor="rm", stroke=3)
            T(d, (960, 880), "Comment your score below!", 64, WHITE, stroke=5)
            T(d, (960, 975), "New quiz every day – subscribe!", 44, self.pal["acc"], stroke=3)
        else:
            T(d, (540, 520), "HOW MANY", 110, self.pal["acc"], stroke=8)
            T(d, (540, 650), "DID YOU GET?", 100, self.pal["acc"], stroke=8)
            T(d, (540, 860), f"?/{n}", 200, WHITE, stroke=10)
            T(d, (540, 1080), "Comment your score!", 64, WHITE, stroke=5)
            T(d, (540, 1180), "Long 50-question quizzes", 46, (225, 230, 245), stroke=3)
            T(d, (540, 1240), "on our channel!", 46, (225, 230, 245), stroke=3)
        return img

    # --- üretim
    def static(self, enc, img, dur):
        b = img.tobytes()
        for _ in range(round(dur * FPS)):
            enc.write(b)

    def now(self, enc):
        return enc.n / FPS

    def render(self, path, log=print):
        silent = path + ".v.mp4"
        enc = Enc(silent, self.W, self.H)
        if self.long:
            self.chapters.append((0, "Intro"))
            self.static(enc, self.intro_card(), 4.5)
        last_lv = None
        t0 = time.time()
        for i, q in enumerate(self.qs):
            if self.long and q["diff"] != last_lv:
                last_lv = q["diff"]
                self.chapters.append((self.now(enc), f"Level {last_lv} – {LEVEL_NAME[last_lv].title()}"))
                self.events.append((self.now(enc), "level", 0.8))
                self.static(enc, self.level_card(last_lv, sum(1 for x in self.qs if x["diff"] == last_lv)), 2.5)
            stages, rev = self.stages(i + 1, q)
            start = self.now(enc)
            self.events.append((start, "whoosh", 0.7))
            for s in range(1, int(self.T_THINK)):
                last3 = self.T_THINK - s <= 3
                self.events.append((start + s, "tick" if last3 else "tock", 0.55 if last3 else 0.25))
            for fi in range(round(self.T_THINK * FPS)):
                tt = fi / FPS
                im = stages[min(4, int(tt / 0.1))].copy()
                self.draw_timer(im, tt)
                enc.write(im.tobytes())
            self.events.append((self.now(enc), "correct", 0.75))
            self.static(enc, rev, self.T_REV)
            if (i + 1) % 10 == 0:
                log(f"  {i + 1}/{self.n} soru  ({time.time() - t0:.0f} sn)")
        if self.long:
            self.chapters.append((self.now(enc), "Results"))
            self.events.append((self.now(enc), "level", 0.8))
            self.static(enc, self.outro_card(), 8.0)
        else:
            self.events.append((self.now(enc), "level", 0.8))
            self.static(enc, self.outro_card(), 2.6)
        enc.close()
        total = self.now(enc)
        wav = path + ".wav"
        self.audio(total, wav)
        mux(silent, wav, path)
        os.remove(silent)
        os.remove(wav)
        return total

    def audio(self, total, path):
        n = int((total + 0.5) * SR)
        a = np.zeros(n, np.float32)
        m = make_music(total, self.rng)
        a[:len(m)] += m * 0.55
        for t, name, g in self.events:
            s = SFX[name]
            i = int(t * SR)
            j = min(n, i + len(s))
            if 0 <= i < n:
                a[i:j] += s[:j - i] * g
        a = np.tanh(a * 1.2) * 0.85
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes((a * 32767).astype(np.int16).tobytes())


# ------------------------------------------------------------------ küçük resim (uzun video)
def thumbnail(path, screen_title, n, pal, rng):
    W, H = 1280, 720
    img = make_bg(W, H, pal, rng).convert("RGBA")
    d = ImageDraw.Draw(img)
    names = rng.sample(FLAG_DIFF[1] + FLAG_DIFF[2], 4)
    pos = [(1010, 190, -8), (1130, 420, 7), (890, 450, -4), (1060, 610, 5)]
    for nme, (x, y, ang) in zip(names, pos):
        c = flag_card(nme, 300, 170).rotate(ang, expand=True, resample=Image.BICUBIC)
        img.alpha_composite(c, (int(x - c.width / 2), int(y - c.height / 2)))
    d = ImageDraw.Draw(img)
    a, b = screen_title
    T(d, (40, 180), a, fit(a, 760, 150), pal["acc"], anchor="lm", stroke=10)
    T(d, (40, 330), b, fit(b, 760, 120), WHITE, anchor="lm", stroke=9)
    d.rounded_rectangle((40, 430, 520, 530), radius=50, fill=(235, 64, 52))
    T(d, (280, 480), f"{n} QUESTIONS", 56, WHITE, stroke=3)
    T(d, (40, 610), f"CAN YOU GET {n}/{n}?", 64, WHITE, anchor="lm", stroke=7)
    img.convert("RGB").save(path, quality=92)


# ------------------------------------------------------------------ açıklama
def ts(t):
    t = int(t)
    return f"{t // 60}:{t % 60:02d}"


def load_hist():
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as fh:
            return json.load(fh)
    return {"keys": [], "runs": []}


def save_hist(h):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    h["keys"] = h["keys"][-350:]
    h["runs"] = h["runs"][-60:]
    with open(STATE, "w", encoding="utf-8") as fh:
        json.dump(h, fh, ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", choices=["long", "short"], default="short")
    ap.add_argument("--theme")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--count", type=int, help="soru sayısı (test için)")
    args = ap.parse_args()

    seed = args.seed if args.seed is not None else int(time.time()) % 1_000_000
    rng = random.Random(seed)
    hist = load_hist()
    avoid = set(hist["keys"])
    themes = LONG_THEMES if args.format == "long" else SHORT_THEMES
    recent = [r["theme"] for r in hist["runs"] if r["format"] == args.format][-2:]
    theme = args.theme or rng.choice([t for t in themes if t not in recent] or list(themes))
    th = themes[theme]

    if args.format == "long":
        n = args.count or 50
        k1, k2 = round(n * 0.36), round(n * 0.36)
        diffs = [1] * k1 + [2] * k2 + [3] * (n - k1 - k2)
    else:
        n = args.count or 6
        diffs = sorted([1, 1, 2, 2, 3, 3][:n] + [3] * max(0, n - 6))
    qs = build_questions(rng, th["w"], diffs, avoid)
    n = len(qs)
    pal = rng.choice(PALS)
    print(f"Format: {args.format}  Tema: {theme}  Soru: {n}  Seed: {seed}")

    os.makedirs(OUT, exist_ok=True)
    stem = f"{args.format}_{theme}_{seed}"
    mp4 = os.path.join(OUT, stem + ".mp4")
    quiz = Quiz(args.format, qs, pal, rng, screen_title=th.get("screen"), hook=th.get("hook"))
    t0 = time.time()
    total = quiz.render(mp4)
    print(f"Video: {mp4}  ({total:.0f} sn video, {time.time() - t0:.0f} sn sürdü)")

    title = rng.choice(th["titles"]).format(n=n)
    tags = ["quiz", "geography quiz", "trivia", "general knowledge", "world quiz", "countries", "flags quiz",
            "capital cities", "guess the country", "geography", "brain test", "trivia quiz", "quiz game"]
    meta = {"file": stem + ".mp4", "lang": "en", "category": "27", "format": args.format, "theme": theme,
            "seed": seed, "questions": [q["key"] for q in qs]}
    if args.format == "long":
        chapters = "\n".join(f"{ts(t)} {name}" for t, name in quiz.chapters)
        desc = (f"How good is your geography? Answer {n} questions from easy to hard before the timer runs out!\n"
                f"Pause the video if you need more time, keep score and tell us your result in the comments.\n\n"
                f"Chapters:\n{chapters}\n\n"
                f"A new quiz every day – subscribe so you don't miss one!\n\n"
                f"Population and area figures are rounded estimates.\n\n"
                f"#quiz #geography #trivia")
        thumb = stem + ".jpg"
        thumbnail(os.path.join(OUT, thumb), th["screen"], n, pal, rng)
        meta.update(title=title, description=desc, tags=tags, thumbnail=thumb)
    else:
        desc = (f"Can you get all {n} right? Comment your score! 👇\n"
                f"A new quiz every day – subscribe for more.\n\n#shorts #quiz #geography #trivia")
        meta.update(title=title + " #shorts", description=desc, tags=tags + ["shorts"])
    with open(os.path.join(OUT, stem + ".json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print("Başlık:", meta["title"])

    hist["keys"] += [q["key"] for q in qs]
    hist["runs"].append({"format": args.format, "theme": theme, "seed": seed,
                         "time": time.strftime("%Y-%m-%d %H:%M", time.gmtime())})
    save_hist(hist)


if __name__ == "__main__":
    main()
