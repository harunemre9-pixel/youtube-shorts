"""ÇOĞALMA SAVAŞI: iki rakip (ör. Roblox vs Minecraft). Her top duvara çarpınca 2'ye bölünür.
Rakip toplar çarpışınca ikisi de patlar. Süre bitince en çok topu olan kazanır."""
import math
import random

from PIL import Image, ImageDraw

from core import (W, H, FPS, COUNTDOWN, GOLD, GREY, Sound, ball_img, bar_sprite, hub_sprite, header,
                  draw_countdown, winner_banner, podium_overlay, Confetti, Particles, background, arena,
                  hex2rgb, txt, fit, panel, collide_capsule, Impact, Toasts, ease_back)

CX, CY, A = 540, 1110, 420
BR = 17
SPD = 560.0
SUB = 2
DT = 1.0 / (FPS * SUB)
CAP = 130          # arenadaki toplam top sınırı
CELL = 36
ARM = 120
BANNER, PODIUM = 2.4, 3.8
SAFE = 4.0          # ilk saniyelerde rakipler birbirini patlatmaz


def item_color(item):
    return hex2rgb(item.get("colors", [item.get("c1")])[0])


class Multiply:
    key = "multiply"
    label = "Çoğalma Savaşı"

    def __init__(self, theme, rng, pal):
        self.theme, self.rng, self.pal = theme, rng, pal
        by_name = {it["name"]: it for it in theme["items"]}
        pairs = [p for p in theme.get("rivals", []) if p[0] in by_name and p[1] in by_name]
        if pairs and rng.random() < 0.8:
            a, b = rng.choice(pairs)
            self.items = [by_name[a], by_name[b]]
        else:
            self.items = rng.sample(theme["items"], 2)
        rng.shuffle(self.items)
        self.dur = rng.uniform(26, 32)
        self.om = rng.choice([-1, 1]) * rng.uniform(1.0, 1.6)
        self.a0 = rng.uniform(0, math.pi)

    def simulate(self, log):
        rng = random.Random(self.rng.randrange(1 << 30))
        balls = []   # [x, y, vx, vy, team, cooldown_until]
        for team, x in ((0, CX - 160), (1, CX + 160)):
            a = rng.uniform(0, 2 * math.pi)
            balls.append([x, CY, 0.0, 0.0, team, 0.0])
        frames, events, bursts = [], [], []
        counts_hist = []
        last_split = last_pop = -1.0
        revive = []
        win = win_t = None
        f = 0
        while True:
            t0 = f / FPS
            if t0 >= COUNTDOWN:
                if f == int(COUNTDOWN * FPS):
                    for b in balls:
                        a = rng.uniform(0, 2 * math.pi)
                        b[2], b[3] = math.cos(a) * SPD, math.sin(a) * SPD
                if win is None:
                    for s in range(SUB):
                        t = t0 + s * DT
                        a = self.a0 + self.om * t
                        hx, hy = math.cos(a) * ARM, math.sin(a) * ARM
                        bar = (CX - hx, CY - hy, 2 * hx, 2 * hy, 4 * ARM * ARM)
                        counts = [0, 0]
                        for b in balls:
                            counts[b[4]] += 1
                        new = []
                        for b in balls:
                            x, y = b[0] + b[2] * DT, b[1] + b[3] * DT
                            ux, uy = b[2], b[3]
                            dx, dy = x - CX, y - CY
                            d = math.hypot(dx, dy) or 1e-6
                            if d + BR > A:
                                nx, ny = dx / d, dy / d
                                x -= nx * (d + BR - A)
                                y -= ny * (d + BR - A)
                                vn = ux * nx + uy * ny
                                if vn > 0:
                                    ux -= 2 * vn * nx
                                    uy -= 2 * vn * ny
                                    if vn < 0.45 * SPD:      # duvara yığılmasın: içeri doğru it
                                        ux -= (0.45 * SPD - vn) * nx
                                        uy -= (0.45 * SPD - vn) * ny
                                    tot = len(balls) + len(new)
                                    behind = counts[b[4]] < counts[1 - b[4]]
                                    if t >= b[5] and (tot < CAP or (behind and tot < CAP + 30)):
                                        ang = math.radians(rng.uniform(18, 32))
                                        ca, sa = math.cos(ang), math.sin(ang)
                                        nvx, nvy = ux * ca - uy * sa, ux * sa + uy * ca
                                        ux, uy = ux * ca + uy * sa, -ux * sa + uy * ca
                                        new.append([x - nx * 4, y - ny * 4, nvx, nvy, b[4], t + 0.7])
                                        b[5] = t + 0.7
                                        if t - last_split > 0.045:
                                            last_split = t
                                            events.append((t, "split", 0.13, 1.0 + 0.25 * b[4]))
                            res = collide_capsule(x, y, ux, uy, BR, *bar, 8, 1.0, 0.0)
                            if res:
                                qx, qy = res[5], res[6]
                                res = collide_capsule(x, y, ux, uy, BR, *bar, 8, 1.0, 0.0,
                                                      -self.om * (qy - CY), self.om * (qx - CX))
                                x, y, ux, uy = res[:4]
                            sp = math.hypot(ux, uy) or 1
                            b[0], b[1], b[2], b[3] = x, y, ux / sp * SPD, uy / sp * SPD
                        balls.extend(new)
                        # çarpışmalar (ızgara)
                        grid = {}
                        for idx, b in enumerate(balls):
                            grid.setdefault((int(b[0] // CELL), int(b[1] // CELL)), []).append(idx)
                        dead = set()
                        for idx, b in enumerate(balls):
                            if idx in dead:
                                continue
                            gx, gy = int(b[0] // CELL), int(b[1] // CELL)
                            for ox in (-1, 0, 1):
                                for oy in (-1, 0, 1):
                                    for j in grid.get((gx + ox, gy + oy), ()):
                                        if j <= idx or j in dead or idx in dead:
                                            continue
                                        c = balls[j]
                                        dx, dy = c[0] - b[0], c[1] - b[1]
                                        d2 = dx * dx + dy * dy
                                        if d2 >= 4 * BR * BR or d2 < 1e-6:
                                            continue
                                        if b[4] != c[4] and t - COUNTDOWN > SAFE:
                                            dead.add(idx)
                                            dead.add(j)
                                            mx, my = (b[0] + c[0]) / 2, (b[1] + c[1]) / 2
                                            bursts.append((t, mx, my))
                                            if t - last_pop > 0.04:
                                                last_pop = t
                                                events.append((t, "pop", 0.22, rng.uniform(0.85, 1.2)))
                                            continue
                                        d = math.sqrt(d2)
                                        nx, ny = dx / d, dy / d
                                        p = (2 * BR - d) / 2
                                        b[0] -= nx * p
                                        b[1] -= ny * p
                                        c[0] += nx * p
                                        c[1] += ny * p
                                        vn = (c[2] - b[2]) * nx + (c[3] - b[3]) * ny
                                        if vn < 0:
                                            b[2] += vn * nx
                                            b[3] += vn * ny
                                            c[2] -= vn * nx
                                            c[3] -= vn * ny
                        if dead:
                            balls = [b for k, b in enumerate(balls) if k not in dead]
                    cnt = [sum(1 for b in balls if b[4] == 0), sum(1 for b in balls if b[4] == 1)]
                    rt = t0 - COUNTDOWN
                    # son şans: bir takım sıfırlanırsa merkezden 1 top doğar
                    for team in (0, 1):
                        if cnt[team] == 0 and rt < self.dur - 2:
                            a = rng.uniform(0, 2 * math.pi)
                            balls.append([CX + math.cos(a) * 30, CY + math.sin(a) * 30,
                                          math.cos(a) * SPD, math.sin(a) * SPD, team, 0.0])
                            events.append((t0, "ding", 0.3, 0.8))
                            revive.append((t0, team))
                            cnt[team] = 1
                    if rt >= self.dur and cnt[0] != cnt[1]:
                        win, win_t = (0 if cnt[0] > cnt[1] else 1), (f + 1) / FPS
                    elif rt >= self.dur + 12:
                        win = 0 if cnt[0] > cnt[1] else 1 if cnt[1] > cnt[0] else rng.randint(0, 1)
                        win_t = (f + 1) / FPS
                    if win is not None:
                        events.append((win_t, "whistle", 0.2, 1.0))
                        events.append((win_t, "crowd", 0.6, 1.0))
            frames.append(tuple((b[0], b[1], b[4]) for b in balls))
            counts_hist.append((sum(1 for b in balls if b[4] == 0), sum(1 for b in balls if b[4] == 1)))
            f += 1
            if win_t is not None and f / FPS >= win_t + BANNER + PODIUM:
                break
        self.sim = dict(frames=frames, counts=counts_hist, win=win, win_t=win_t, podium_t=win_t + BANNER,
                        end_t=win_t + BANNER + PODIUM, bursts=bursts, revive=revive)
        self.final = counts_hist[-1]
        log(f"  sonuç: {self.items[0]['name']} {self.final[0]} - {self.final[1]} {self.items[1]['name']}")
        self.nframes = len(frames)
        self.end_t = self.sim["end_t"]
        self.sound = Sound()
        for t, name, g, p in events:
            self.sound.add(t, name, g, p)
        for k in range(3):
            self.sound.add(k * COUNTDOWN / 3, "beep", 0.35)
        self.sound.add(COUNTDOWN, "go", 0.4)
        self.sound.add(self.sim["podium_t"], "fanfare", 0.25)
        self._prep()

    def result(self):
        w = self.sim["win"]
        return [(self.items[i]["name"], f"{self.final[i]} top") for i in (w, 1 - w)]

    def title_hint(self):
        return f"{self.items[0]['name']} vs {self.items[1]['name']}"

    # ------------------------------------------------------------ çizim
    def _prep(self):
        pal = self.pal
        self.bg = arena(background(pal), CX, CY, A, pal)
        self.bar = bar_sprite(2 * ARM, t=16, color=pal["accent"])
        self.hub = hub_sprite(pal["accent"], r=16)
        a, b = self.items
        self.head = header(f"{a['name']} vs {b['name']}", "Her duvara çarpışta 2'ye katlanır!")
        w = self.sim["win"]
        self.pod = podium_overlay([(self.items[i], f"{self.final[i]} top") for i in (w, 1 - w)],
                                  "Sen hangisini tutuyorsun?", title="SONUÇ")
        self.conf = Confetti([item_color(self.items[w]), (255, 255, 255), GOLD], random.Random(w + 11))
        self.parts = Particles()
        prng = random.Random(1)
        for t, x, y in self.sim["bursts"]:
            self.parts.burst(t, x, y, (255, 240, 200), prng, n=6, speed=260, life=0.4)
        self._story()

    def _story(self):
        sim = self.sim
        self.fx, self.toasts = Impact(), Toasts()
        lead, last10 = None, False
        for f, (c0, c1) in enumerate(sim["counts"]):
            t = f / FPS
            if t >= sim["win_t"] - 0.4:
                break
            if not last10 and t - COUNTDOWN >= self.dur - 10:
                last10 = self.toasts.add(t, "SON 10 SANİYE!", None, (255, 120, 90), force=True)
                self.sound.add(t, "whoosh", 0.5)
            k = 0 if c0 > c1 * 1.15 else 1 if c1 > c0 * 1.15 else None
            if t > COUNTDOWN + SAFE and k is not None and k != lead:
                if self.toasts.add(t, f"{self.items[k]['name']} ÖNE GEÇTİ!", self.items[k]):
                    lead = k
                    self.sound.add(t, "whoosh", 0.35)
        for rt, team in sim["revive"]:
            self.fx.add(rt, CX, CY, item_color(self.items[team]), shake=16, flash=0.2, size=380)
        for s in range(5):
            self.sound.add(COUNTDOWN + self.dur - 5 + s, "beep", 0.3)
        self.fx.add(sim["win_t"], shake=26, flash=0.7)

    def render(self, f):
        t = f / FPS
        ts = max(t, COUNTDOWN)
        frame = self.bg.copy()
        d = ImageDraw.Draw(frame)
        win_t = self.sim["win_t"]
        a = self.a0 + self.om * min(ts, win_t)
        rot = self.bar.rotate(-math.degrees(a), resample=Image.BICUBIC, expand=True)
        frame.paste(rot, (int(CX - rot.width / 2), int(CY - rot.height / 2)), rot)
        frame.paste(self.hub, (int(CX - self.hub.width / 2), int(CY - self.hub.height / 2)), self.hub)
        sprites = [ball_img(self.items[0], BR), ball_img(self.items[1], BR)]
        dd = ImageDraw.Draw(frame, "RGBA")
        cols = [item_color(it) + (95,) for it in self.items]
        for x, y, team in self.sim["frames"][f]:      # renkli hale: takımlar uzaktan ayırt edilsin
            dd.ellipse((x - BR - 7, y - BR - 7, x + BR + 7, y + BR + 7), fill=cols[team])
        for x, y, team in self.sim["frames"][f]:
            s = sprites[team]
            frame.paste(s, (int(x - s.width / 2), int(y - s.height / 2)), s)
        self.parts.draw(d, t)
        self.fx.rings(frame, t)
        frame = self.fx.shake(frame, t)
        d = ImageDraw.Draw(frame)
        frame.paste(self.head, (0, 0), self.head)

        # skor tabelası
        c0, c1 = self.sim["counts"][f]
        p = panel(W - 48, 300)
        frame.paste(p, (24, 300), p)
        for k, (x, cnt) in enumerate(((180, c0), (900, c1))):
            it = self.items[k]
            bi = ball_img(it, 52)
            frame.paste(bi, (int(x - bi.width / 2), 330), bi)
            txt(d, (x, 470), it["name"], fit(it["name"], 300, 34), stroke=3)
            txt(d, (x, 535), str(cnt), 92 if cnt == max(c0, c1) else 70, fill=GOLD, stroke=6)
        tot = max(1, c0 + c1)
        x0, x1, yb = 330, 750, 420
        d.rounded_rectangle((x0, yb - 16, x1, yb + 16), radius=16, fill=item_color(self.items[1]))
        d.rounded_rectangle((x0, yb - 16, x0 + max(32, (x1 - x0) * c0 / tot), yb + 16), radius=16,
                            fill=item_color(self.items[0]))
        d.rounded_rectangle((x0, yb - 16, x1, yb + 16), radius=16, outline=(255, 255, 255), width=3)
        txt(d, (540, 360), "VS", 54, fill=(255, 255, 255), stroke=5)
        if t >= COUNTDOWN and t < win_t:
            left = max(0.0, self.dur - (t - COUNTDOWN))
            txt(d, (540, 500), f"Kalan: {left:.0f} sn" if left > 0 else "UZATMA!", 36,
                fill=GREY if left > 0 else (255, 120, 90), stroke=3)
            if 0 < left <= 5:
                fr = math.ceil(left) - left
                txt(d, (CX, CY), str(math.ceil(left)), 300 * ease_back(0.5 + fr * 2.5), fill=(255, 120, 90), stroke=11)
            self.toasts.draw(frame, t, 1610)
        for rt0, team in self.sim["revive"]:
            if 0 <= t - rt0 < 1.2:
                txt(d, (CX, CY - 120), f"SON ŞANS: {self.items[team]['name']}!", 48, fill=(255, 120, 90), stroke=5)
        draw_countdown(d, t, y=CY)
        w = self.sim["win"]
        podium_t = self.sim["podium_t"]
        if win_t <= t < podium_t:
            winner_banner(frame, self.items[w], f"{self.final[w]} - {self.final[1 - w]}", age=t - win_t)
        if t >= win_t:
            self.conf.draw(d, t - win_t)
        if t >= podium_t:
            self.pod.draw(frame, t - podium_t)
        return frame
