"""ÇEMBERDEN KAÇ: toplar iç içe dönen çemberlerin içinde. Bir top bir çemberin boşluğundan
çıkınca o çember kırılır. En dıştaki çemberden ilk çıkan kazanır."""
import colorsys
import math
import random

from PIL import Image, ImageDraw

from core import (W, H, FPS, COUNTDOWN, GOLD, Sound, ball_img, glow_img, header, draw_countdown, leaderboard,
                  winner_banner, podium_overlay, Confetti, Particles, background, hex2rgb, trail, history,
                  Impact, Toasts)

CX, CY = 540, 1060
BR = 20
G = 900.0
SUB = 4
DT = 1.0 / (FPS * SUB)
RMIN, RMAX = 135, 470
TH = 6
VMAX = 1500.0
MIN_SPD = 520.0
BANNER, PODIUM, MAX_RACE = 2.4, 3.8, 70.0
TARGET_MIN, TARGET_MAX = 20.0, 42.0
PENTA = [0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24]


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def item_color(item):
    return hex2rgb(item.get("colors", [item.get("c1")])[0])


class Rings:
    key = "rings"
    label = "Çemberden Kaç"

    def __init__(self, theme, rng, pal):
        self.theme, self.rng, self.pal = theme, rng, pal
        items = list(theme["items"])
        rng.shuffle(items)
        self.items = items[:rng.randint(8, 11)]

    # ------------------------------------------------------------ fizik
    def _build(self, rng, k, gap_px):
        rings = []
        h0 = rng.random()
        for i in range(k):
            R = RMIN + (RMAX - RMIN) * i / (k - 1)
            gp = gap_px * rng.uniform(0.9, 1.15)
            om = rng.uniform(0.6, 1.4) * (1 if i % 2 == 0 else -1)
            col = tuple(int(c * 255) for c in colorsys.hsv_to_rgb((h0 + i / k * 0.8) % 1, 0.65, 1.0))
            rings.append(dict(R=R, gw=gp / R / 2, om=om, a0=rng.uniform(0, 2 * math.pi), col=col))
        return rings

    def _sim(self, rings, rng):
        n = len(self.items)
        px, py, vx, vy = [], [], [], []
        tries = 0
        while len(px) < n:
            tries += 1
            if tries > 3000:          # sıkıştıysa baştan diz (sonsuz döngü olmasın)
                px, py, vx, vy, tries = [], [], [], [], 0
            a, d = rng.uniform(0, 2 * math.pi), rng.uniform(0, RMIN - BR - 14)
            x, y = CX + d * math.cos(a), CY + d * math.sin(a)
            if all((x - a2) ** 2 + (y - b2) ** 2 > (2 * BR + 2) ** 2 for a2, b2 in zip(px, py)):
                px.append(x)
                py.append(y)
                vx.append(0.0)
                vy.append(0.0)
        alive = [True] * len(rings)
        broke = [None] * len(rings)
        esc_t, order, events = [None] * n, [], []
        last_snd = [-1.0] * n
        frames = []
        first_t = third_t = podium_t = end_t = None
        f = 0
        while True:
            t0 = f / FPS
            if t0 >= COUNTDOWN:
                if f == int(COUNTDOWN * FPS):
                    for i in range(n):
                        a = rng.uniform(0, 2 * math.pi)
                        s = rng.uniform(350, 550)
                        vx[i], vy[i] = math.cos(a) * s, math.sin(a) * s
                for s in range(SUB):
                    t = t0 + s * DT
                    gcs = [r["a0"] + r["om"] * t for r in rings]
                    for i in range(n):
                        x, y, ux, uy = px[i], py[i], vx[i], vy[i]
                        uy += G * DT
                        sp = ux * ux + uy * uy
                        if sp > VMAX * VMAX:
                            k = VMAX / math.sqrt(sp)
                            ux, uy = ux * k, uy * k
                        x += ux * DT
                        y += uy * DT
                        dx, dy = x - CX, y - CY
                        d = math.hypot(dx, dy) or 1e-6
                        if esc_t[i] is None and d > RMAX + 40:
                            esc_t[i] = t
                            order.append(i)
                            events.append((t, "ding", 0.3, 1.0))
                        if esc_t[i] is None:
                            for k, rg in enumerate(rings):
                                if not alive[k]:
                                    continue
                                Rk = rg["R"]
                                if abs(d - Rk) > BR + TH + 1:
                                    continue
                                gc, gw = gcs[k], rg["gw"]
                                nx, ny = dx / d, dy / d
                                phi = wrap(math.atan2(dy, dx) - gc)
                                hit = None
                                if abs(phi) > gw:
                                    if d < Rk:
                                        pen = d + BR - (Rk - TH)
                                        if pen > 0:
                                            hit = (-nx, -ny, pen)
                                    else:
                                        pen = (Rk + TH) - (d - BR)
                                        if pen > 0:
                                            hit = (nx, ny, pen)
                                else:
                                    for ang in (gc - gw, gc + gw):
                                        ex, ey = CX + Rk * math.cos(ang), CY + Rk * math.sin(ang)
                                        ddx, ddy = x - ex, y - ey
                                        dd = math.hypot(ddx, ddy)
                                        if 1e-6 < dd < BR + TH:
                                            hit = (ddx / dd, ddy / dd, BR + TH - dd)
                                            break
                                if hit:
                                    hx, hy, pen = hit
                                    x += hx * pen
                                    y += hy * pen
                                    om = rg["om"]
                                    svx, svy = -om * Rk * ny, om * Rk * nx
                                    rx, ry = ux - svx, uy - svy
                                    vn = rx * hx + ry * hy
                                    if vn < 0:
                                        rx -= 1.9 * vn * hx
                                        ry -= 1.9 * vn * hy
                                        ux, uy = rx + svx, ry + svy
                                        spd = math.hypot(ux, uy)
                                        if spd < MIN_SPD:
                                            ux, uy = ux / (spd or 1) * MIN_SPD, uy / (spd or 1) * MIN_SPD
                                        if t - last_snd[i] > 0.07 and -vn > 150:
                                            last_snd[i] = t
                                            p = 2 ** (PENTA[(len(rings) - 1 - k) % len(PENTA)] / 12)
                                            events.append((t, "tick", 0.09 + min(0.1, -vn / 9000), p))
                                    dx, dy = x - CX, y - CY
                                    d = math.hypot(dx, dy) or 1e-6
                            for k, rg in enumerate(rings):
                                if alive[k] and d - BR > rg["R"] + TH:
                                    alive[k] = False
                                    broke[k] = (t, i)
                                    events.append((t, "shatter", 0.4, 1.0))
                        px[i], py[i], vx[i], vy[i] = x, y, ux, uy
                    for i in range(n):
                        if esc_t[i] is not None:
                            continue
                        for j in range(i + 1, n):
                            if esc_t[j] is not None:
                                continue
                            dx, dy = px[j] - px[i], py[j] - py[i]
                            d2 = dx * dx + dy * dy
                            if d2 >= 4 * BR * BR or d2 < 1e-6:
                                continue
                            d = math.sqrt(d2)
                            nx, ny = dx / d, dy / d
                            p = (2 * BR - d) / 2
                            px[i] -= nx * p
                            py[i] -= ny * p
                            px[j] += nx * p
                            py[j] += ny * p
                            vn = (vx[j] - vx[i]) * nx + (vy[j] - vy[i]) * ny
                            if vn < 0:
                                jm = -0.95 * vn
                                vx[i] -= jm * nx
                                vy[i] -= jm * ny
                                vx[j] += jm * nx
                                vy[j] += jm * ny
            frames.append((tuple(px), tuple(py), tuple(alive)))
            t_end = (f + 1) / FPS
            if first_t is None and order:
                first_t = esc_t[order[0]]
            if third_t is None and len(order) >= 3:
                third_t = esc_t[order[2]]
            if third_t is None and t_end - COUNTDOWN > MAX_RACE:
                rest = sorted((i for i in range(n) if esc_t[i] is None),
                              key=lambda i: -math.hypot(px[i] - CX, py[i] - CY))
                while len(order) < 3:
                    k = rest.pop(0)
                    esc_t[k] = t_end
                    order.append(k)
                first_t = first_t or esc_t[order[0]]
                third_t = t_end
            if third_t is not None and podium_t is None:
                podium_t = max(first_t + BANNER, third_t + 0.6)
                end_t = podium_t + PODIUM
            if end_t is not None and t_end >= end_t:
                break
            f += 1
        return dict(frames=frames, esc_t=esc_t, order=order, events=events, broke=broke,
                    first_t=first_t, podium_t=podium_t, end_t=end_t)

    def simulate(self, log):
        seed = self.rng.randrange(1 << 30)
        k, gap, best = 7, 80.0, None
        for attempt in range(8):
            rings = self._build(random.Random(seed + attempt), k, gap)
            sim = self._sim(rings, random.Random(seed * 3 + attempt))
            race = sim["first_t"] - COUNTDOWN
            log(f"  deneme {attempt + 1}: {k} çember, boşluk {gap:.0f}px, kazanan {race:.1f} sn")
            score = abs(race - (TARGET_MIN + TARGET_MAX) / 2)
            if best is None or score < best[0]:
                best = (score, rings, sim)
            if race < TARGET_MIN:
                gap = max(54.0, gap - 8)
            elif race > TARGET_MAX:
                k, gap = max(5, k - 1), gap + 10
            else:
                break
        self.rings, self.sim = best[1], best[2]
        self.nframes = len(self.sim["frames"])
        self.end_t = self.sim["end_t"]
        self.sound = Sound()
        for t, name, g, p in self.sim["events"]:
            self.sound.add(t, name, g, p)
        for k in range(3):
            self.sound.add(k * COUNTDOWN / 3, "beep", 0.35)
        self.sound.add(COUNTDOWN, "go", 0.4)
        self.sound.add(self.sim["first_t"], "crowd", 0.6)
        self.sound.add(self.sim["podium_t"], "fanfare", 0.25)
        self._prep()

    def result(self):
        o, et = self.sim["order"], self.sim["esc_t"]
        return [(self.items[i]["name"], f"{et[i] - COUNTDOWN:.2f} sn") for i in o[:3]]

    def title_hint(self):
        return "Çemberden Kaç"

    # ------------------------------------------------------------ çizim
    def _prep(self):
        self.bg = background(self.pal)
        t = self.theme
        self.head = header(f"{t['label']}: ÇEMBERDEN KAÇ!", t["question"])
        o, et = self.sim["order"], self.sim["esc_t"]
        self.pod = podium_overlay([(self.items[i], f"{et[i] - COUNTDOWN:.2f} sn") for i in o[:3]], t["cta"])
        self.conf = Confetti([item_color(self.items[o[0]]), (255, 255, 255), GOLD], random.Random(o[0] + 5))
        self.parts = Particles()
        prng = random.Random(7)
        for k, b in enumerate(self.sim["broke"]):
            if b is None:
                continue
            bt = b[0]
            rg = self.rings[k]
            for j in range(26):
                a = j / 26 * 2 * math.pi
                self.parts.burst(bt, CX + rg["R"] * math.cos(a), CY + rg["R"] * math.sin(a), rg["col"], prng,
                                 n=3, speed=380, life=0.9)

        # canlı anlatım + kırılma efektleri
        self.fx, self.toasts = Impact(), Toasts(gap=1.2)
        left = len(self.rings)
        for bt, i, k in sorted((b[0], b[1], k) for k, b in enumerate(self.sim["broke"]) if b):
            left -= 1
            self.fx.add(bt, CX, CY, self.rings[k]["col"], shake=14, flash=0.25, size=self.rings[k]["R"] + 130)
            if left == 1:
                self.toasts.add(bt, "SON ÇEMBER!", None, (255, 120, 90), force=True)
                self.sound.add(bt, "whoosh", 0.5)
            elif left:
                self.toasts.add(bt, f"{self.items[i]['name']} KIRDI!", self.items[i])
        self.fx.add(self.sim["first_t"], shake=26, flash=0.6)

    def render(self, f):
        px, py, alive = self.sim["frames"][f]
        t = f / FPS
        ts = max(t, COUNTDOWN)
        frame = self.bg.copy()
        S, half = 2, 500
        layer = Image.new("RGBA", (2 * half * S, 2 * half * S), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        gd = ImageDraw.Draw(frame, "RGBA")
        for k, rg in enumerate(self.rings):
            if not alive[k]:
                continue
            gc = rg["a0"] + rg["om"] * ts
            R = rg["R"] * S
            c = half * S
            st = math.degrees(gc + rg["gw"])
            en = math.degrees(gc - rg["gw"]) + 360
            ld.arc((c - R, c - R, c + R, c + R), st, en, fill=rg["col"] + (255,), width=2 * TH * S)
            for g, al in ((9, 34), (4, 60)):      # neon hale
                q = rg["R"] + g
                gd.arc((CX - q, CY - q, CX + q, CY + q), st, en, fill=rg["col"] + (al,), width=2 * (TH + g) - 2 * TH + 12)
        layer = layer.reduce(S)
        frame.paste(layer, (CX - half, CY - half), layer)
        d = ImageDraw.Draw(frame)
        self.parts.draw(d, t)
        n = len(self.items)
        esc_t = self.sim["esc_t"]
        out = sorted((i for i in range(n) if esc_t[i] is not None and esc_t[i] <= t), key=lambda i: esc_t[i])
        rest = sorted((i for i in range(n) if i not in out), key=lambda i: -math.hypot(px[i] - CX, py[i] - CY))
        rank = out + rest
        if t >= COUNTDOWN:
            g = glow_img(BR)
            frame.paste(g, (int(px[rank[0]] - g.width / 2), int(py[rank[0]] - g.height / 2)), g)
            hist = history(self.sim["frames"], f)
            for i in range(n):
                if -40 < py[i] < H + 40:
                    trail(frame, [(h[0][i], h[1][i]) for h in hist], BR, item_color(self.items[i]))
        for i in range(n):
            if -40 < py[i] < H + 40:
                b = ball_img(self.items[i], BR)
                frame.paste(b, (int(px[i] - b.width / 2), int(py[i] - b.height / 2)), b)
        self.fx.rings(frame, t)
        frame = self.fx.shake(frame, t)
        d = ImageDraw.Draw(frame)
        frame.paste(self.head, (0, 0), self.head)
        first_t, podium_t = self.sim["first_t"], self.sim["podium_t"]
        if COUNTDOWN <= t < first_t:
            leaderboard(frame, [(self.items[i], None, i in out) for i in rank[:3]], "EN DIŞTAKİLER",
                        f"Çember {sum(alive)}")
            self.toasts.draw(frame, t, 1640)
        draw_countdown(d, t, y=CY)
        win = self.sim["order"][0]
        if first_t <= t < podium_t:
            winner_banner(frame, self.items[win], f"{esc_t[win] - COUNTDOWN:.2f} sn", age=t - first_t)
        if t >= first_t:
            self.conf.draw(d, t - first_t)
        if t >= podium_t:
            self.pod.draw(frame, t - podium_t)
        return frame
