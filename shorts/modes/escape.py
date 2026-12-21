"""TEK TOP KAÇIŞ: ortada siyah daire ve sayaç, dışında 2000 ince çember. Rengi sürekli değişen tek top
dairenin içinde seker. Çemberlerin boşlukları dönen, tırtıklı bir kama oluşturur. Top kamaya girince
çemberleri art arda kırar. Top dairenin içindeyken müzik boğuk çalar, dışına çıktığı an açılır ve ekran
parlar. Kırılan çemberler zamanla içeri kayar, top yine daireye döner."""
import colorsys
import json
import math
import os
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from core import W, H, FPS, HERE, Sound, F, Particles, glow_img, trail

N = 2000                 # toplam çember (sayaç buradan geri sayar)
CX, CY = 540, 905
R0 = 280                 # ortadaki siyah dairenin yarıçapı
DR = 5.0                 # çemberler arası mesafe (px)
BR = 12                  # top yarıçapı
SPEED = 800.0
SUB = 4
DUR = 36.0
OMEGA = 0.45             # boşlukların dönme hızı (rad/sn)
SLIDE = 1.5              # kırılan çemberlerin yerine dışarıdakilerin içeri kayma hızı (1/sn)
JITTER = 0.08
LAV = np.array([160, 165, 235], np.float32)
WHITE = np.array([245, 245, 255], np.float32)


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def num_font(size):
    """Sayaç için düz kalın sans (referanstaki gibi); bulunamazsa kanalın kendi fontu."""
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return F(size)


def hue_rgb(t):
    return tuple(int(c * 255) for c in colorsys.hsv_to_rgb((t * 0.07) % 1, 0.8, 1.0))


class Escape:
    key = "escape"
    label = "Tek Top Kaçış"

    def __init__(self, theme, rng, pal):
        self.theme, self.rng, self.pal = theme, rng, pal
        self.items = [rng.choice(theme["items"])]     # sadece başlık şablonları için; videoda görünmez
        self.track = None

    def pick_track(self, history):
        """music/tracks.json'dan şarkı seçer; hepsi çalınmadan aynı şarkı tekrar gelmez."""
        p = os.path.join(HERE, "music", "tracks.json")
        if not os.path.exists(p):
            return
        with open(p, encoding="utf-8") as fh:
            tracks = json.load(fh)
        used = [h["track"] for h in history if h.get("track")]
        recent = set(used[-(len(tracks) - 1):]) if len(tracks) > 1 else set()
        self.track = self.rng.choice([t for t in tracks if t["key"] not in recent] or tracks)
        t = self.track
        self.track_key, self.song = t["key"], t["song"]
        self.description = (
            "Top ortadaki dairenin içindeyken müzik boğuk çalıyor, dışarı çıktığı an açılıyor. Kulaklıkla izle! 🎧\n\n"
            f"Müzik: {t['work']}\nSeslendiren: {t['performer']}\nLisans: {t['license']} (Wikimedia Commons)\n"
            f"Kaynak: {t['source']}\n\n"
            "Bu video bilgisayar simülasyonuyla üretilmiştir.\n\n#shorts #klasikmüzik #satisfying #simülasyon")
        self.tags = ["klasik müzik", "classical music", "piano", "satisfying", "simülasyon", "shorts",
                     t["work"].split(" - ")[0]]

    # ------------------------------------------------------------ fizik
    def _gaps(self, rng):
        """Komşu çemberlerin boşlukları yakın (kama oluşur), üstüne küçük sapma (tırtıklı kenar)."""
        phi, hw = np.empty(N, np.float32), np.empty(N, np.float32)
        p, w = rng.uniform(0, 2 * math.pi), rng.uniform(0.8, 1.1)
        for k in range(N):
            p += rng.gauss(0, 0.035)
            w = min(1.4, max(0.5, w + rng.gauss(0, 0.03)))
            phi[k] = p + rng.gauss(0, 0.06)
            hw[k] = max(0.05, w + rng.gauss(0, 0.07))
        om = (OMEGA * (1 + 0.25 * np.sin(np.arange(N) / 70 + rng.uniform(0, 6.28)))).astype(np.float32)
        return phi, hw, om

    def _sim(self, rng, phi, hw, om):
        x, y = float(CX), float(CY)
        a = rng.uniform(0, 2 * math.pi)
        ux, uy = math.cos(a) * SPEED, math.sin(a) * SPEED
        kin, shift = 0, 0.0
        dt = 1.0 / (FPS * SUB)
        slide = 1 - math.exp(-SLIDE * dt)
        frames, breaks = [], []
        for f in range(int(DUR * FPS)):
            for s in range(SUB):
                t = (f * SUB + s) * dt
                x += ux * dt
                y += uy * dt
                shift += (kin - shift) * slide
                dx, dy = x - CX, y - CY
                d = math.hypot(dx, dy) or 1e-6
                while kin < N:
                    rin = R0 + (kin - shift) * DR
                    if d < rin - BR:
                        break
                    if abs(wrap(math.atan2(dy, dx) - phi[kin] - om[kin] * t)) < hw[kin] - BR / rin:
                        kin += 1                      # boşluktan geçti: çember kırıldı
                        breaks.append(t)
                        continue
                    nx, ny = dx / d, dy / d
                    vn = ux * nx + uy * ny
                    if vn > 0:
                        ux, uy = ux - 2 * vn * nx, uy - 2 * vn * ny
                        ja = rng.uniform(-JITTER, JITTER)     # dairede hep aynı yörüngede dönmesin
                        ux, uy = ux * math.cos(ja) - uy * math.sin(ja), ux * math.sin(ja) + uy * math.cos(ja)
                    x, y = CX + nx * (rin - BR), CY + ny * (rin - BR)
                    break
            frames.append((x, y, kin, shift))
        return frames, breaks

    def simulate(self, log):
        seed = self.rng.randrange(1 << 30)
        best = None
        for attempt in range(6):
            r = random.Random(seed + attempt)
            gaps = self._gaps(r)
            frames, breaks = self._sim(r, *gaps)
            out = sum(math.hypot(x - CX, y - CY) > R0 for x, y, _, _ in frames) / len(frames)
            log(f"  deneme {attempt + 1}: {len(breaks)} çember kırıldı, top %{out * 100:.0f} dışarıda")
            score = abs(out - 0.18) + (1 if len(breaks) < 300 else 0)
            if best is None or score < best[0]:
                best = (score, gaps, frames, breaks)
            if score < 0.05:
                break
        _, (self.phi, self.hw, self.om), self.frames, self.breaks = best
        self.nframes = len(self.frames)
        self.end_t = self.nframes / FPS
        # top daireden dışarıdayken 1 (müzik net + ekran parlak), içerideyken 0; hızlı açılır, yavaş kapanır
        g, cw = 0.0, []
        for x, y, _, _ in self.frames:
            tgt = 1.0 if math.hypot(x - CX, y - CY) > R0 + BR * 0.5 else 0.0
            g += (tgt - g) * (0.35 if tgt > g else 0.025)
            cw.append(g)
        self.clear = np.array(cw, np.float32)
        self.sound = Sound()
        self.audio = dict(music_from=0.0, clear=self.clear)
        if self.track:
            self.audio["music"] = os.path.join(HERE, "music", self.track["file"])
        self._prep()

    def result(self):
        return [("Kırılan çember", str(self.frames[-1][2]))]

    def title_hint(self):
        return "Tek Top Kaçış"

    # ------------------------------------------------------------ çizim
    def _prep(self):
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        self.R = np.hypot(xx - CX, yy - CY)
        # açılar 16 bit tamsayı (65536 = tam tur): uint16 çıkarma kendiliğinden sarar, mod işlemi gerekmez
        th = np.arctan2(yy - CY, xx - CX) % (2 * np.pi)
        self.TH16 = (th / (2 * np.pi) * 65536).astype(np.uint32).astype(np.uint16)
        self.hw16 = np.minimum(self.hw / (2 * np.pi) * 65536, 32767).astype(np.int16)
        self.outer = self.R > R0
        self.haze = (np.exp(-(self.R - R0) / 230) * self.outer).astype(np.float32)
        self.font = num_font(140)
        self.parts = Particles()
        prng = random.Random(3)
        last = -1.0
        for t in self.breaks:
            if t - last > 0.05:
                f = min(self.nframes - 1, int(t * FPS))
                x, y = self.frames[f][:2]
                self.parts.burst(t, x, y, (255, 255, 255), prng, n=5, speed=260, life=0.6)
                last = t

    def render(self, f):
        x, y, kin, shift = self.frames[f]
        t = f / FPS
        g = float(self.clear[f])
        u = (self.R - R0) / DR + shift
        k = np.rint(u).astype(np.int32)
        line = np.clip(1.25 - np.abs(u - k) * (DR / 1.2), 0, 1)
        kc = np.clip(k, 0, N - 1)
        gc16 = (((self.phi + self.om * t) % (2 * np.pi)) / (2 * np.pi) * 65536).astype(np.uint32).astype(np.uint16)
        diff = np.abs((self.TH16 - gc16[kc]).view(np.int16))
        shown = self.outer & (k >= kin) & (k < N) & (diff >= self.hw16[kc])
        inten8 = (line * shown * 255).astype(np.uint8)
        col = LAV * (1 - g) + WHITE * g
        lut = (np.arange(256, dtype=np.float32)[:, None] / 255 * col).astype(np.uint8)
        img = lut[inten8]
        if g > 0.02:
            img = np.minimum(img.astype(np.uint16) + (self.haze * (g * 0.55 * 255)).astype(np.uint16)[..., None],
                             255).astype(np.uint8)
        frame = Image.fromarray(img)
        d = ImageDraw.Draw(frame, "RGBA")
        rim = int(110 + 145 * g)
        d.ellipse((CX - R0, CY - R0, CX + R0, CY + R0), fill=(4, 5, 12), outline=(rim, rim, rim + 10), width=3)
        self.parts.draw(d, t)
        c = hue_rgb(t)
        pts = [self.frames[max(0, f - 2 * j)][:2] for j in range(9)]
        trail(frame, pts, BR, c)
        gl = glow_img(BR + 8, c)
        frame.paste(gl, (int(x - gl.width / 2), int(y - gl.height / 2)), gl)
        d = ImageDraw.Draw(frame)
        d.ellipse((x - BR, y - BR, x + BR, y + BR), fill=c)
        d.ellipse((x - BR * 0.45, y - BR * 0.45, x + BR * 0.45, y + BR * 0.45), fill=(255, 255, 255))
        d.text((CX, CY), str(N - kin), font=self.font, fill=(255, 255, 255), anchor="mm")
        return frame
