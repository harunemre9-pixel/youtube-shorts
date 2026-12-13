"""TOP YARIŞI: toplar uzun bir parkurdan aşağı yarışır, ilk bitiren kazanır."""
import math
import random

from PIL import Image, ImageDraw

from core import (W, H, FPS, COUNTDOWN, GOLD, GREY, Sound, ball_img, glow_img, bar_sprite, hub_sprite,
                  header, draw_countdown, leaderboard, winner_banner, podium_overlay, Confetti, background,
                  hex2rgb, txt, collide_capsule, trail, history, Impact, Toasts)

SUB = 4
DT = 1.0 / (FPS * SUB)
R = 31
GRAV = 2200.0
LEFT, RIGHT = 40, 1040
VMAX = 1700.0
BANNER, PODIUM, MAX_RACE = 2.4, 3.8, 80.0
TARGET_MIN, TARGET_MAX = 24.0, 40.0
GATE_Y = 980
BK = 100


class Course:
    def __init__(self):
        self.pegs, self.segs, self.spins, self.sections = [], [], [], []
        self.finish_y = self.floor_y = self.height = 0


def sec_pegs(c, y0, rng):
    rows, dy, dx = rng.randint(7, 9), 115, 124
    for i in range(rows):
        y = y0 + 60 + i * dy
        x = LEFT + 30 + (i % 2) * 62
        while x <= RIGHT - 30:
            c.pegs.append((x + rng.uniform(-6, 6), y + rng.uniform(-6, 6), 9, 0.45, 0))
            x += dx
    return y0 + 60 + rows * dy + 40


def sec_zigzag(c, y0, rng):
    n, gap, step = rng.randint(3, 5), 175, 270
    drop = rng.randint(110, 150)
    left_first = rng.random() < 0.5
    for i in range(n):
        y = y0 + 80 + i * step
        if (i % 2 == 0) == left_first:
            c.segs.append((LEFT, y, RIGHT - gap, y + drop, 7, 0.25, 0.0025))
        else:
            c.segs.append((RIGHT, y, LEFT + gap, y + drop, 7, 0.25, 0.0025))
    return y0 + 80 + n * step + 60


def sec_spinners(c, y0, rng):
    rows, L = rng.randint(2, 3), 220
    y = y0 + 170
    for i in range(rows):
        xs = [300, 780] if i % 2 == 0 else [160, 540, 920]
        for k, x in enumerate(xs):
            om = rng.uniform(2.0, 3.4) * (1 if (k + i) % 2 == 0 else -1)
            c.spins.append((x, y, L, om, rng.uniform(0, math.pi)))
        if len(xs) == 2:
            c.pegs.append((540, y, 40, 1.0, 1))
            c.pegs.append((LEFT + 40, y + 60, 12, 0.5, 0))
            c.pegs.append((RIGHT - 40, y + 60, 12, 0.5, 0))
        y += 330
    return y - 330 + 210


def sec_bumpers(c, y0, rng):
    h, pts, tries = 950, [], 0
    while len(pts) < 7 and tries < 800:
        tries += 1
        x = rng.uniform(LEFT + 90, RIGHT - 90)
        y = rng.uniform(y0 + 120, y0 + h - 120)
        if all((x - a) ** 2 + (y - b) ** 2 > 230 ** 2 for a, b in pts):
            pts.append((x, y))
    for x, y in pts:
        c.pegs.append((x, y, 40, 1.0, 1))
    for _ in range(14):
        x = rng.uniform(LEFT + 40, RIGHT - 40)
        y = rng.uniform(y0 + 80, y0 + h - 80)
        if all((x - a) ** 2 + (y - b) ** 2 > 120 ** 2 for a, b in pts):
            c.pegs.append((x, y, 9, 0.45, 0))
    return y0 + h


def sec_funnel(c, y0, rng):
    gap, h = rng.randint(150, 190), 420
    cx = rng.uniform(380, 700)
    c.segs.append((LEFT, y0 + 40, cx - gap / 2, y0 + h, 7, 0.3, 0.002))
    c.segs.append((RIGHT, y0 + 40, cx + gap / 2, y0 + h, 7, 0.3, 0.002))
    c.pegs.append((cx + rng.uniform(-20, 20), y0 + h + 130, 14, 0.6, 0))
    return y0 + h + 230


def sec_mill(c, y0, rng):
    cy = y0 + 380
    c.spins.append((540, cy, 500, rng.choice([-1, 1]) * rng.uniform(1.2, 1.7), rng.uniform(0, math.pi)))
    for i in range(6):
        y = y0 + 100 + i * 110
        c.pegs.append((LEFT + 60 + (i % 2) * 70, y, 10, 0.45, 0))
        c.pegs.append((RIGHT - 60 - (i % 2) * 70, y, 10, 0.45, 0))
    return y0 + 800


SECTIONS = {"pegs": sec_pegs, "zigzag": sec_zigzag, "spinners": sec_spinners,
            "bumpers": sec_bumpers, "funnel": sec_funnel, "mill": sec_mill}


def build_course(rng, n_sections):
    c = Course()
    y, last = GATE_Y + 80, None
    for i in range(n_sections):
        choices = [s for s in SECTIONS if s != last and not (i == n_sections - 1 and s == "funnel")]
        s = rng.choice(choices)
        c.sections.append(s)
        y = SECTIONS[s](c, y, rng)
        last = s
    y = sec_funnel(c, y, rng)
    c.finish_y = y + 140
    c.floor_y = c.finish_y + 330
    c.segs.append((LEFT, c.floor_y, RIGHT, c.floor_y, 8, 0.2, 0.02))
    c.height = c.floor_y + 80
    return c


def simulate(c, n, rng):
    buckets = {}

    def reg(ob, ymin, ymax):
        for b in range(int((ymin - R - 12) // BK), int((ymax + R + 12) // BK) + 1):
            buckets.setdefault(b, []).append(ob)

    for x, y, r, e, k in c.pegs:
        reg((0, x, y, r, e, k), y - r, y + r)
    for x1, y1, x2, y2, rad, e, fr in c.segs:
        sx, sy = x2 - x1, y2 - y1
        reg((1, x1, y1, sx, sy, sx * sx + sy * sy, rad, e, fr), min(y1, y2) - rad, max(y1, y2) + rad)
    for i, (cx, cy, L, om, a0) in enumerate(c.spins):
        reg((2, i), cy - L / 2 - 8, cy + L / 2 + 8)

    slots = list(range(n))
    rng.shuffle(slots)
    px, py, vx, vy = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
    for slot, i in enumerate(slots):
        row, col = divmod(slot, 6)
        px[i] = 150 + col * 156 + (40 if row % 2 else 0)
        py[i] = 745 + row * 75

    finish_t, order, events = [None] * n, [], []
    last_snd = [-1.0] * n
    best_y, best_t = list(py), [COUNTDOWN] * n
    frames = []
    first_t = third_t = podium_t = end_t = None
    f = 0
    spin_now = [None] * len(c.spins)

    def impact(i, t, kind, vn):
        if -vn > 260 and t - last_snd[i] > 0.08:
            last_snd[i] = t
            events.append((t, kind, min(1.0, -vn / 1300.0)))

    while True:
        t0 = f / FPS
        if t0 >= COUNTDOWN:
            if f == int(COUNTDOWN * FPS):
                for i in range(n):
                    vx[i] = rng.uniform(-70, 70)
            for s in range(SUB):
                t = t0 + s * DT
                for k, (cx, cy, L, om, a0) in enumerate(c.spins):
                    a = a0 + om * t
                    hx, hy = math.cos(a) * L / 2, math.sin(a) * L / 2
                    spin_now[k] = (cx - hx, cy - hy, 2 * hx, 2 * hy, L * L, cx, cy, om)
                for i in range(n):
                    x, y, ux, uy = px[i], py[i], vx[i], vy[i]
                    uy += GRAV * DT
                    sp = ux * ux + uy * uy
                    if sp > VMAX * VMAX:
                        k = VMAX / math.sqrt(sp)
                        ux *= k
                        uy *= k
                    x += ux * DT
                    y += uy * DT
                    if x < LEFT + R:
                        x, ux = LEFT + R, abs(ux) * 0.5
                    elif x > RIGHT - R:
                        x, ux = RIGHT - R, -abs(ux) * 0.5
                    for ob in buckets.get(int(y // BK), ()):
                        typ = ob[0]
                        if typ == 0:
                            _, ox, oy, orad, e, kind = ob
                            dx, dy = x - ox, y - oy
                            rr = R + orad
                            d2 = dx * dx + dy * dy
                            if d2 >= rr * rr or d2 < 1e-6:
                                continue
                            d = math.sqrt(d2)
                            nx, ny = dx / d, dy / d
                            x += nx * (rr - d)
                            y += ny * (rr - d)
                            vn = ux * nx + uy * ny
                            if vn < 0:
                                ux -= (1 + e) * vn * nx
                                uy -= (1 + e) * vn * ny
                                if kind == 1:
                                    out = ux * nx + uy * ny
                                    if out < 650:
                                        ux += (650 - out) * nx
                                        uy += (650 - out) * ny
                                    impact(i, t, "boing", min(vn, -400))
                                else:
                                    impact(i, t, "tick", vn)
                            continue
                        if typ == 1:
                            _, x1, y1, sx, sy, l2, rad, e, fr = ob
                            res = collide_capsule(x, y, ux, uy, R, x1, y1, sx, sy, l2, rad, e, fr)
                        else:
                            x1, y1, sx, sy, l2, cx, cy, om = spin_now[ob[1]]
                            res = collide_capsule(x, y, ux, uy, R, x1, y1, sx, sy, l2, 7, 0.4, 0.004)
                            if res:
                                qx, qy = res[5], res[6]
                                res = collide_capsule(x, y, ux, uy, R, x1, y1, sx, sy, l2, 7, 0.4, 0.004,
                                                      -om * (qy - cy), om * (qx - cx))
                        if res:
                            x, y, ux, uy, vn = res[:5]
                            if vn < 0:
                                impact(i, t, "thud", vn)
                    px[i], py[i], vx[i], vy[i] = x, y, ux, uy
                    if finish_t[i] is None and y > c.finish_y:
                        finish_t[i] = t
                        order.append(i)
                for i in range(n):
                    for j in range(i + 1, n):
                        dy = py[j] - py[i]
                        if dy > 2 * R or dy < -2 * R:
                            continue
                        dx = px[j] - px[i]
                        d2 = dx * dx + dy * dy
                        if d2 >= 4 * R * R or d2 < 1e-6:
                            continue
                        d = math.sqrt(d2)
                        nx, ny = dx / d, dy / d
                        p = (2 * R - d) / 2
                        px[i] -= nx * p
                        py[i] -= ny * p
                        px[j] += nx * p
                        py[j] += ny * p
                        vn = (vx[j] - vx[i]) * nx + (vy[j] - vy[i]) * ny
                        if vn < 0:
                            jm = -1.6 * vn / 2
                            vx[i] -= jm * nx
                            vy[i] -= jm * ny
                            vx[j] += jm * nx
                            vy[j] += jm * ny
            for i in range(n):
                if finish_t[i] is not None:
                    continue
                if py[i] > best_y[i] + 20:
                    best_y[i], best_t[i] = py[i], t0
                elif t0 - best_t[i] > 2.0:
                    vx[i] += rng.uniform(-500, 500)
                    vy[i] -= 400
                    best_t[i] = t0

        frames.append((tuple(px), tuple(py)))
        t_end = (f + 1) / FPS
        if first_t is None and order:
            first_t = finish_t[order[0]]
        if third_t is None and len(order) >= 3:
            third_t = finish_t[order[2]]
        if third_t is None and t_end - COUNTDOWN > MAX_RACE:
            rest = sorted((i for i in range(n) if finish_t[i] is None), key=lambda i: -py[i])
            while len(order) < 3:
                k = rest.pop(0)
                finish_t[k] = t_end
                order.append(k)
            first_t = first_t or finish_t[order[0]]
            third_t = t_end
        if third_t is not None and podium_t is None:
            podium_t = max(first_t + BANNER, third_t + 0.6)
            end_t = podium_t + PODIUM
        if end_t is not None and t_end >= end_t:
            break
        f += 1
    return dict(frames=frames, finish_t=finish_t, order=order, events=events,
                first_t=first_t, podium_t=podium_t, end_t=end_t)


class Race:
    key = "race"
    label = "Top Yarışı"

    def __init__(self, theme, rng, pal):
        self.theme, self.rng, self.pal = theme, rng, pal
        items = list(theme["items"])
        rng.shuffle(items)
        self.items = items[:18]

    def simulate(self, log):
        n = len(self.items)
        seed = self.rng.randrange(1 << 30)
        n_sec, best = 9, None
        for attempt in range(8):
            course = build_course(random.Random(seed + attempt), n_sec)
            sim = simulate(course, n, random.Random(seed * 7 + attempt))
            race = sim["first_t"] - COUNTDOWN
            log(f"  deneme {attempt + 1}: {n_sec} bölüm, kazanan {race:.1f} sn")
            score = abs(race - (TARGET_MIN + TARGET_MAX) / 2)
            if best is None or score < best[0]:
                best = (score, course, sim)
            if race < TARGET_MIN:
                n_sec += 1
            elif race > TARGET_MAX:
                n_sec = max(3, n_sec - 1)
            else:
                break
        self.course, self.sim = best[1], best[2]
        self.nframes = len(self.sim["frames"])
        self.end_t = self.sim["end_t"]
        self.sound = Sound()
        for t, kind, s in self.sim["events"]:
            if kind == "tick":
                self.sound.add(t, "tick", 0.10 * s + 0.03, self.rng.choice([0.8, 0.9, 1.0, 1.12, 1.27, 1.42]))
            elif kind == "boing":
                self.sound.add(t, "boing", 0.22)
            else:
                self.sound.add(t, "thud", 0.14 * s + 0.04)
        for k in range(3):
            self.sound.add(k * COUNTDOWN / 3, "beep", 0.35)
        self.sound.add(COUNTDOWN, "go", 0.4)
        ft = self.sim["first_t"]
        self.sound.add(ft, "whistle", 0.22)
        self.sound.add(ft, "crowd", 0.6)
        for i in self.sim["order"][1:3]:
            self.sound.add(self.sim["finish_t"][i], "ding", 0.25)
        self.sound.add(self.sim["podium_t"], "fanfare", 0.25)
        self._prep()

    def result(self):
        o, ft = self.sim["order"], self.sim["finish_t"]
        return [(self.items[i]["name"], f"{ft[i] - COUNTDOWN:.2f} sn") for i in o[:3]]

    def title_hint(self):
        return f"{self.theme['label'].title()} Top Yarışı"

    # ------------------------------------------------------------ çizim
    def _prep(self):
        c, pal = self.course, self.pal
        S = 2
        img = background(pal, c.height).resize((W * S, c.height * S), Image.BILINEAR)
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, LEFT * S, c.height * S), fill=pal["wall"])
        d.rectangle((RIGHT * S, 0, W * S, c.height * S), fill=pal["wall"])
        d.line(((LEFT * S, 0), (LEFT * S, c.height * S)), fill=pal["neon"], width=6 * S)
        d.line(((RIGHT * S, 0), (RIGHT * S, c.height * S)), fill=pal["neon"], width=6 * S)
        # engel gölgeleri (derinlik)
        sh = 9 * S
        dark = pal["wall"]
        for x1, y1, x2, y2, rad, e, fr in c.segs:
            d.line(((x1 * S, y1 * S + sh), (x2 * S, y2 * S + sh)), fill=dark, width=int(2 * rad * S))
        for x, y, r, e, k in c.pegs:
            d.ellipse(((x - r) * S, (y - r) * S + sh, (x + r) * S, (y + r) * S + sh), fill=dark)
        segc = pal["neon"]
        for x1, y1, x2, y2, rad, e, fr in c.segs:
            d.line(((x1 * S, y1 * S), (x2 * S, y2 * S)), fill=segc, width=int(2 * rad * S))
            for x, y in ((x1, y1), (x2, y2)):
                d.ellipse(((x - rad) * S, (y - rad) * S, (x + rad) * S, (y + rad) * S), fill=segc)
            d.line(((x1 * S, (y1 - 2) * S), (x2 * S, (y2 - 2) * S)), fill=(255, 255, 255), width=3 * S)
        for x, y, r, e, k in c.pegs:
            if k == 1:
                for rr, col in ((r, (255, 159, 28)), (r - 9, (255, 209, 102)), (r - 22, (255, 159, 28))):
                    d.ellipse(((x - rr) * S, (y - rr) * S, (x + rr) * S, (y + rr) * S), fill=col)
            else:
                d.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=(232, 238, 247))
        sq = 30
        for row in range(2):
            for k, x in enumerate(range(LEFT, RIGHT, sq)):
                col = (255, 255, 255) if (k + row) % 2 == 0 else (20, 20, 20)
                y = c.finish_y - sq + row * sq
                d.rectangle((x * S, y * S, min(RIGHT, x + sq) * S, (y + sq) * S), fill=col)
        txt(d, (W / 2 * S, (c.finish_y - 90) * S), "BİTİŞ", 64 * S, fill=GOLD, stroke=5 * S)
        self.cimg = img.resize((W, c.height), Image.LANCZOS)
        self.bars = {}
        self.hub = hub_sprite(pal["accent"])
        t = self.theme
        self.head = header(f"{t['label']} TOP YARIŞI", t["question"])
        o, ft = self.sim["order"], self.sim["finish_t"]
        self.pod = podium_overlay([(self.items[i], f"{ft[i] - COUNTDOWN:.2f} sn") for i in o[:3]], t["cta"])
        win = self.items[o[0]]
        cols = [hex2rgb(x) for x in win.get("colors", [win.get("c1", "#FFFFFF"), win.get("c2", "#FFD166")])]
        self.conf = Confetti(cols + [(255, 255, 255), GOLD], random.Random(o[0] * 31 + self.nframes))
        self.cam = 0.0
        self._story()

    def _story(self):
        """Lider değişimi, son düzlük ve bitiş anlarını canlı anlatıma çevirir."""
        sim, n = self.sim, len(self.items)
        self.fx, self.toasts = Impact(), Toasts()
        ft = sim["first_t"]
        lead, cand, since, final = None, None, 0.0, False
        for f, (px, py) in enumerate(sim["frames"]):
            t = f / FPS
            if t >= ft - 0.5:
                break
            if t < COUNTDOWN + 2.5:
                continue
            i = max(range(n), key=lambda j: py[j])
            if not final and py[i] > self.course.finish_y - 1500:
                final = self.toasts.add(t, "SON DÜZLÜK!", None, (255, 120, 90), force=True)
                self.sound.add(t, "whoosh", 0.5)
                continue
            if i != cand:
                cand, since = i, t
            elif i != lead and t - since > 0.35:
                if self.toasts.add(t, f"{self.items[i]['name']} ÖNDE!", self.items[i]):
                    lead = i
                    self.sound.add(t, "whoosh", 0.35)
        win = sim["order"][0]
        fr = sim["frames"][min(len(sim["frames"]) - 1, int(ft * FPS))]
        self.fx.add(ft, fr[0][win], fr[1][win], shake=26, flash=0.7, size=700)

    def render(self, f):
        c, sim, n = self.course, self.sim, len(self.items)
        px, py = sim["frames"][f]
        finish_t = sim["finish_t"]
        t = f / FPS
        fin = sorted((i for i in range(n) if finish_t[i] is not None and finish_t[i] <= t), key=lambda i: finish_t[i])
        rest = sorted((i for i in range(n) if i not in fin), key=lambda i: -py[i])
        rank = fin + rest
        if t >= COUNTDOWN:
            tb = next((i for i in rank[:3] if i in rest), None)
            target = (py[tb] - 0.42 * H) if tb is not None else (c.floor_y - 0.62 * H)
            self.cam += (target - self.cam) * (1 - 0.88 ** (30 / FPS))
            if tb is not None:
                self.cam = max(self.cam, py[tb] - 0.78 * H)
            self.cam = min(max(self.cam, 0.0), c.height - H)
        ci = int(self.cam)
        frame = self.cimg.crop((0, ci, W, ci + H))
        d = ImageDraw.Draw(frame)
        if t < COUNTDOWN:
            d.line(((LEFT, GATE_Y - ci), (RIGHT, GATE_Y - ci)), fill=GOLD, width=10)
        ts = max(t, COUNTDOWN)
        for cx, cy, L, om, a0 in c.spins:
            if cy + L / 2 < ci - 20 or cy - L / 2 > ci + H + 20:
                continue
            if L not in self.bars:
                self.bars[L] = bar_sprite(L, color=self.pal["accent"])
            rot = self.bars[L].rotate(-math.degrees(a0 + om * ts), resample=Image.BICUBIC, expand=True)
            frame.paste(rot, (int(cx - rot.width / 2), int(cy - ci - rot.height / 2)), rot)
            frame.paste(self.hub, (int(cx - self.hub.width / 2), int(cy - ci - self.hub.height / 2)), self.hub)
        if t >= COUNTDOWN:
            g = glow_img(R)
            frame.paste(g, (int(px[rank[0]] - g.width / 2), int(py[rank[0]] - ci - g.height / 2)), g)
        hist = history(sim["frames"], f) if t >= COUNTDOWN else []
        for i in range(n):
            if hist and -60 < py[i] - ci < H + 60:
                trail(frame, [(h[0][i], h[1][i] - ci) for h in hist], R, hex2rgb(
                    self.items[i].get("colors", [self.items[i].get("c1")])[0]))
        for i in range(n):
            y = py[i] - ci
            if -60 < y < H + 60:
                b = ball_img(self.items[i], R)
                frame.paste(b, (int(px[i] - b.width / 2), int(y - b.height / 2)), b)
        self.fx.rings(frame, t, ci)
        frame = self.fx.shake(frame, t)
        d = ImageDraw.Draw(frame)
        frame.paste(self.head, (0, 0), self.head)
        first_t, podium_t = sim["first_t"], sim["podium_t"]
        win = sim["order"][0]
        if COUNTDOWN <= t < first_t:
            # yarış ilerleme çubuğu: lider top çubuğun üstünde gider
            x0, x1, yb = 60, 1020, 276
            k = min(1.0, max(0.0, (py[rank[0]] - GATE_Y) / (c.finish_y - GATE_Y)))
            d.rounded_rectangle((x0, yb - 9, x1, yb + 9), radius=9, fill=(10, 12, 26), outline=(255, 255, 255), width=2)
            d.rounded_rectangle((x0, yb - 9, x0 + max(18, (x1 - x0) * k), yb + 9), radius=9, fill=GOLD)
            b = ball_img(self.items[rank[0]], 24)
            frame.paste(b, (int(x0 + (x1 - x0) * k - b.width / 2), yb - b.height // 2), b)
            self.toasts.draw(frame, t, 800)
        if COUNTDOWN <= t < first_t:
            rt = (finish_t[win] if t >= first_t else t) - COUNTDOWN
            leaderboard(frame, [(self.items[i], None, i in fin) for i in rank[:5]], "CANLI SIRALAMA",
                        f"{max(0.0, rt):.1f} sn", y0=316)
        draw_countdown(d, t)
        if first_t <= t < podium_t:
            winner_banner(frame, self.items[win], f"{finish_t[win] - COUNTDOWN:.2f} sn", age=t - first_t)
        if t >= first_t:
            self.conf.draw(d, t - first_t)
        if t >= podium_t:
            self.pod.draw(frame, t - podium_t)
        return frame
