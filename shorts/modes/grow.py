"""BÜYÜME SAVAŞI: birkaç top yuvarlak arenada sabit hızla seker. Duvara her çarpışta biraz büyür;
arada beliren altın "2X"i kapan top 2 katına (alan) çıkar. Ortadaki çark topları savurur.
Hedef boyuta ilk ulaşan kazanır."""
import math
import random

from PIL import Image, ImageDraw

from core import (W, H, FPS, COUNTDOWN, GOLD, GREY, Sound, ball_img, glow_img, bar_sprite, hub_sprite, header,
                  draw_countdown, winner_banner, podium_overlay, Confetti, Particles, background, arena,
                  hex2rgb, txt, fit, panel, collide_capsule, trail, history, Impact, Toasts, ease_back)

CX, CY, A = 540, 1100, 420
R0, WIN_R = 24.0, 185.0
SPD = 760.0
SUB = 3
DT = 1.0 / (FPS * SUB)
ARM = 150
STAR_R = 28
BANNER, PODIUM, MAX_RACE = 2.4, 3.8, 60.0
TARGET_MIN, TARGET_MAX = 18.0, 40.0


def item_color(item):
    return hex2rgb(item.get("colors", [item.get("c1")])[0])


class Grow:
    key = "grow"
    label = "Büyüme Savaşı"

    def __init__(self, theme, rng, pal):
        self.theme, self.rng, self.pal = theme, rng, pal
        items = list(theme["items"])
        rng.shuffle(items)
        self.items = items[:rng.choice([3, 4, 4, 5])]
        self.bars_n = rng.choice([1, 2])
        self.om = rng.choice([-1, 1]) * rng.uniform(1.2, 1.9)
        self.a0 = rng.uniform(0, math.pi)

    def _sim(self, wall_pct, rng):
        n = len(self.items)
        wall_g = 1 + wall_pct / 100
        px, py, vx, vy, r = [], [], [], [], [R0] * n
        a_off = rng.uniform(0, 2 * math.pi)
        for i in range(n):
            a = a_off + i / n * 2 * math.pi
            px.append(CX + math.cos(a) * 280)
            py.append(CY + math.sin(a) * 280)
            vx.append(0.0)
            vy.append(0.0)
        last_wall, last_wheel = [-1.0] * n, [-1.0] * n
        events, pops = [], []
        frames = []
        win = win_t = end_t = None
        star, star_next = None, COUNTDOWN + rng.uniform(2.0, 3.0)
        f = 0
        while True:
            t0 = f / FPS
            if t0 >= COUNTDOWN and win is None and star is None and t0 >= star_next:
                for _ in range(60):
                    a, dd = rng.uniform(0, 2 * math.pi), rng.uniform(ARM + 70, A - 70)
                    sx, sy = CX + math.cos(a) * dd, CY + math.sin(a) * dd
                    if all(math.hypot(sx - px[i], sy - py[i]) > r[i] + 90 for i in range(n)):
                        star = (sx, sy)
                        events.append((t0, "ding", 0.15, 1.5))
                        break
            if t0 >= COUNTDOWN:
                if f == int(COUNTDOWN * FPS):
                    for i in range(n):
                        a = rng.uniform(0, 2 * math.pi)
                        vx[i], vy[i] = math.cos(a) * SPD, math.sin(a) * SPD
                for s in range(SUB):
                    t = t0 + s * DT
                    bars = []
                    for b in range(self.bars_n):
                        a = self.a0 + self.om * t + b * math.pi / self.bars_n
                        hx, hy = math.cos(a) * ARM, math.sin(a) * ARM
                        bars.append((CX - hx, CY - hy, 2 * hx, 2 * hy, 4 * ARM * ARM))
                    for i in range(n):
                        x, y, ux, uy, ri = px[i] + vx[i] * DT, py[i] + vy[i] * DT, vx[i], vy[i], r[i]
                        dx, dy = x - CX, y - CY
                        d = math.hypot(dx, dy) or 1e-6
                        if d + ri > A:
                            nx, ny = dx / d, dy / d
                            x -= nx * (d + ri - A)
                            y -= ny * (d + ri - A)
                            vn = ux * nx + uy * ny
                            if vn > 0:
                                ux -= 2 * vn * nx
                                uy -= 2 * vn * ny
                                if win is None and t - last_wall[i] > 0.2:
                                    last_wall[i] = t
                                    r[i] = ri = min(WIN_R, ri * wall_g)
                                    events.append((t, "grow", 0.22, max(0.6, 1.7 - ri / WIN_R)))
                                    pops.append((t, CX + nx * A, CY + ny * A, f"+%{wall_pct:g}", i))
                        for b in bars:
                            res = collide_capsule(x, y, ux, uy, ri, b[0], b[1], b[2], b[3], b[4], 9, 1.0, 0.0)
                            if res:
                                qx, qy = res[5], res[6]
                                res = collide_capsule(x, y, ux, uy, ri, b[0], b[1], b[2], b[3], b[4], 9, 1.0, 0.0,
                                                      -self.om * (qy - CY), self.om * (qx - CX))
                                x, y, ux, uy, vn = res[:5]
                                if vn < 0 and t - last_wheel[i] > 0.15:
                                    last_wheel[i] = t
                                    events.append((t, "thud", 0.2, 1.3))
                        if star is not None and win is None and math.hypot(x - star[0], y - star[1]) < ri + STAR_R:
                            r[i] = ri = min(WIN_R, ri * math.sqrt(2))
                            events.append((t, "boing", 0.3, 1.0))
                            events.append((t, "split", 0.3, 1.0))
                            pops.append((t, star[0], star[1], "2 KAT!", i))
                            star = None
                            star_next = t + rng.uniform(2.5, 4.5)
                        sp = math.hypot(ux, uy) or 1
                        px[i], py[i], vx[i], vy[i] = x, y, ux / sp * SPD, uy / sp * SPD
                        if win is None and r[i] >= WIN_R - 1e-6:
                            win, win_t = i, t
                    for i in range(n):
                        for j in range(i + 1, n):
                            dx, dy = px[j] - px[i], py[j] - py[i]
                            rr = r[i] + r[j]
                            d2 = dx * dx + dy * dy
                            if d2 >= rr * rr or d2 < 1e-6:
                                continue
                            d = math.sqrt(d2)
                            nx, ny = dx / d, dy / d
                            mi, mj = r[i] ** 2, r[j] ** 2
                            pen = rr - d
                            px[i] -= nx * pen * mj / (mi + mj)
                            py[i] -= ny * pen * mj / (mi + mj)
                            px[j] += nx * pen * mi / (mi + mj)
                            py[j] += ny * pen * mi / (mi + mj)
                            vn = (vx[j] - vx[i]) * nx + (vy[j] - vy[i]) * ny
                            if vn < 0:
                                jm = -2 * vn / (1 / mi + 1 / mj)
                                vx[i] -= jm / mi * nx
                                vy[i] -= jm / mi * ny
                                vx[j] += jm / mj * nx
                                vy[j] += jm / mj * ny
                                for k in (i, j):
                                    sp = math.hypot(vx[k], vy[k]) or 1
                                    vx[k], vy[k] = vx[k] / sp * SPD, vy[k] / sp * SPD
                                events.append((t, "thud", 0.18, 1.0))
            frames.append((tuple(px), tuple(py), tuple(r), star))
            t_end = (f + 1) / FPS
            if win is None and t_end - COUNTDOWN > MAX_RACE:
                win = max(range(n), key=lambda i: r[i])
                win_t = t_end
            if win is not None and end_t is None:
                end_t = win_t + BANNER + PODIUM
            if end_t is not None and t_end >= end_t:
                break
            f += 1
        return dict(frames=frames, events=events, pops=pops, win=win, win_t=win_t,
                    podium_t=win_t + BANNER, end_t=end_t, final_r=list(r))

    def simulate(self, log):
        seed = self.rng.randrange(1 << 30)
        pct, best = 3.0, None
        for attempt in range(8):
            sim = self._sim(pct, random.Random(seed + attempt))
            race = sim["win_t"] - COUNTDOWN
            log(f"  deneme {attempt + 1}: duvar +%{pct:g}, kazanan {race:.1f} sn")
            score = abs(race - (TARGET_MIN + TARGET_MAX) / 2)
            if best is None or score < best[0]:
                best = (score, pct, sim)
            if race < TARGET_MIN:
                pct = max(1.0, pct - 1)
            elif race > TARGET_MAX:
                pct += 1
            else:
                break
        _, self.pct, self.sim = best
        self.nframes = len(self.sim["frames"])
        self.end_t = self.sim["end_t"]
        self.sound = Sound()
        last = -1.0
        for t, name, g, p in self.sim["events"]:
            if name == "thud":
                if t - last < 0.1:
                    continue
                last = t
            self.sound.add(t, name, g, p)
        for k in range(3):
            self.sound.add(k * COUNTDOWN / 3, "beep", 0.35)
        self.sound.add(COUNTDOWN, "go", 0.4)
        self.sound.add(self.sim["win_t"], "whistle", 0.2)
        self.sound.add(self.sim["win_t"], "crowd", 0.6)
        self.sound.add(self.sim["podium_t"], "fanfare", 0.25)
        self._prep()

    def _ranking(self):
        fr = self.sim["final_r"]
        w = self.sim["win"]
        return [w] + sorted((i for i in range(len(self.items)) if i != w), key=lambda i: -fr[i])

    def result(self):
        fr = self.sim["final_r"]
        return [(self.items[i]["name"], f"%{fr[i] / WIN_R * 100:.0f}") for i in self._ranking()[:3]]

    def title_hint(self):
        return "Her Çarpışta Büyüyor"

    # ------------------------------------------------------------ çizim
    def _prep(self):
        pal = self.pal
        self.bg = arena(background(pal), CX, CY, A, pal)
        self.bar = bar_sprite(2 * ARM, t=18, color=pal["accent"])
        self.hub = hub_sprite(pal["accent"], r=22)
        t = self.theme
        self.head = header("HER ÇARPIŞTA BÜYÜYOR!", f"Duvar: +%{self.pct:g}   ·   Altın 2X: 2 KAT!")
        s = 4
        st = Image.new("RGBA", ((2 * STAR_R + 8) * s, (2 * STAR_R + 8) * s), (0, 0, 0, 0))
        sd = ImageDraw.Draw(st)
        c = (STAR_R + 4) * s
        sd.ellipse((c - STAR_R * s, c - STAR_R * s, c + STAR_R * s, c + STAR_R * s), fill=GOLD,
                   outline=(255, 255, 255), width=3 * s)
        txt(sd, (c, c + s), "2X", STAR_R * s, fill=(40, 30, 0), stroke=0)
        self.star_img = st.resize((2 * STAR_R + 8, 2 * STAR_R + 8), Image.LANCZOS)
        rk = self._ranking()
        fr = self.sim["final_r"]
        self.pod = podium_overlay([(self.items[i], f"Boyut: %{fr[i] / WIN_R * 100:.0f}") for i in rk[:3]],
                                  t["cta"])
        self.conf = Confetti([item_color(self.items[rk[0]]), (255, 255, 255), GOLD], random.Random(rk[0] + 9))
        self.parts = Particles()
        prng = random.Random(3)
        for tt, x, y, label, i in self.sim["pops"]:
            if label != "2 KAT!":
                self.parts.burst(tt, x, y, item_color(self.items[i]), prng, n=7, speed=300, life=0.45)
                continue
            self.parts.burst(tt, x, y, item_color(self.items[i]), prng, n=26, speed=620, life=0.8)
        self._story()

    def _story(self):
        sim, n = self.sim, len(self.items)
        self.fx, self.toasts = Impact(), Toasts()
        lead, near = None, False
        doubles = [p for p in sim["pops"] if p[3] == "2 KAT!"]
        for p in doubles:
            self.fx.add(p[0], p[1], p[2], shake=15, flash=0.2, size=300)
        for f, (px, py, r, star) in enumerate(sim["frames"]):
            t = f / FPS
            if t >= sim["win_t"] - 0.4:
                break
            while doubles and doubles[0][0] <= t:
                i = doubles.pop(0)[4]
                self.toasts.add(t, f"{self.items[i]['name']} 2'YE KATLADI!", self.items[i], force=True)
            i = max(range(n), key=lambda j: r[j])
            if not near and r[i] > 0.86 * WIN_R:
                near = self.toasts.add(t, f"{self.items[i]['name']} BİTİRMEK ÜZERE!", self.items[i], (255, 120, 90))
            elif i != lead and t > COUNTDOWN + 2.5 and r[i] > 1.03 * sorted(r)[-2]:
                if self.toasts.add(t, f"{self.items[i]['name']} ÖNDE!", self.items[i]):
                    lead = i
                    self.sound.add(t, "whoosh", 0.35)
        x, y = sim["frames"][min(len(sim["frames"]) - 1, int(sim["win_t"] * FPS))][:2]
        self.fx.add(sim["win_t"], x[sim["win"]], y[sim["win"]], shake=26, flash=0.7, size=700)

    def render(self, f):
        px, py, r, star = self.sim["frames"][f]
        t = f / FPS
        ts = max(t, COUNTDOWN)
        frame = self.bg.copy()
        d = ImageDraw.Draw(frame)
        for b in range(self.bars_n):
            a = self.a0 + self.om * ts + b * math.pi / self.bars_n
            rot = self.bar.rotate(-math.degrees(a), resample=Image.BICUBIC, expand=True)
            frame.paste(rot, (int(CX - rot.width / 2), int(CY - rot.height / 2)), rot)
        frame.paste(self.hub, (int(CX - self.hub.width / 2), int(CY - self.hub.height / 2)), self.hub)
        if star is not None:
            k = 1 + 0.12 * math.sin(t * 9)
            si = self.star_img.resize((int(self.star_img.width * k),) * 2, Image.BILINEAR)
            g = glow_img(STAR_R)
            frame.paste(g, (int(star[0] - g.width / 2), int(star[1] - g.height / 2)), g)
            frame.paste(si, (int(star[0] - si.width / 2), int(star[1] - si.height / 2)), si)
        n = len(self.items)
        lead = max(range(n), key=lambda i: r[i])
        if t >= COUNTDOWN:
            g = glow_img(int(r[lead]))
            frame.paste(g, (int(px[lead] - g.width / 2), int(py[lead] - g.height / 2)), g)
            hist = history(self.sim["frames"], f)
            for i in sorted(range(n), key=lambda i: -r[i]):
                trail(frame, [(h[0][i], h[1][i]) for h in hist], r[i], item_color(self.items[i]))
        for i in sorted(range(n), key=lambda i: -r[i]):
            b = ball_img(self.items[i], r[i])
            frame.paste(b, (int(px[i] - b.width / 2), int(py[i] - b.height / 2)), b)
        self.parts.draw(d, t)
        for tt, x, y, label, i in self.sim["pops"]:
            dt = t - tt
            if 0 <= dt < 0.6:
                big = label == "2 KAT!"
                txt(d, (x, y - 70 * dt), label, (92 if big else 40) * ease_back(0.4 + dt * 4),
                    fill=GOLD if big else (255, 255, 255), stroke=6 if big else 4)
        self.fx.rings(frame, t)
        frame = self.fx.shake(frame, t)
        d = ImageDraw.Draw(frame)
        frame.paste(self.head, (0, 0), self.head)

        # boyut çubukları
        win_t, podium_t = self.sim["win_t"], self.sim["podium_t"]
        if t < win_t:
            rows = sorted(range(n), key=lambda i: -r[i])
            p = panel(W - 48, len(rows) * 58 + 24)
            frame.paste(p, (24, 300), p)
            for k, i in enumerate(rows):
                yy = 300 + 12 + 29 + k * 58
                sb = ball_img(self.items[i], 19)
                frame.paste(sb, (48, yy - sb.height // 2), sb)
                nm = self.items[i]["name"]
                txt(d, (100, yy), nm, fit(nm, 300, 30), anchor="lm", stroke=3)
                x0, x1 = 420, 900
                d.rounded_rectangle((x0, yy - 13, x1, yy + 13), radius=13, fill=(40, 48, 70))
                pct = min(1.0, r[i] / WIN_R)
                d.rounded_rectangle((x0, yy - 13, x0 + max(26, (x1 - x0) * pct), yy + 13), radius=13,
                                    fill=item_color(self.items[i]), outline=(255, 255, 255), width=2)
                txt(d, (1030, yy), f"%{pct * 100:.0f}", 30, fill=GOLD if k == 0 else GREY, anchor="rm", stroke=3)
            if t >= COUNTDOWN:
                self.toasts.draw(frame, t, 1600)
        draw_countdown(d, t, y=CY)
        win = self.sim["win"]
        if win_t <= t < podium_t:
            winner_banner(frame, self.items[win], "Hedef boyuta ilk ulaştı!", age=t - win_t)
        if t >= win_t:
            self.conf.draw(d, t - win_t)
        if t >= podium_t:
            self.pod.draw(frame, t - podium_t)
        return frame
