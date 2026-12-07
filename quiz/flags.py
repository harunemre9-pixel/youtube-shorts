"""Kodla çizilen bayraklar (sadece şeritli / basit desenli, doğru çizilebilenler).

Spesifikasyonlar resmi oranlara göre: (tür, ...). En-boy oranı 'ar' (genişlik/yükseklik).
"""
from PIL import Image, ImageDraw, ImageFilter

FLAGS = {
    # dikey şeritler
    "France": ("v", ["#002654", "#FFFFFF", "#ED2939"], None, 1.5),
    "Italy": ("v", ["#009246", "#FFFFFF", "#CE2B37"], None, 1.5),
    "Ireland": ("v", ["#169B62", "#FFFFFF", "#FF883E"], None, 2.0),
    "Belgium": ("v", ["#000000", "#FDDA24", "#EF3340"], None, 15 / 13),
    "Romania": ("v", ["#002B7F", "#FCD116", "#CE1126"], None, 1.5),
    "Nigeria": ("v", ["#008751", "#FFFFFF", "#008751"], None, 2.0),
    "Peru": ("v", ["#D91023", "#FFFFFF", "#D91023"], None, 1.5),
    "Mali": ("v", ["#14B53A", "#FCD116", "#CE1126"], None, 1.5),
    "Guinea": ("v", ["#CE1126", "#FCD116", "#009460"], None, 1.5),
    "Ivory Coast": ("v", ["#F77F00", "#FFFFFF", "#009E60"], None, 1.5),
    # yatay şeritler
    "Germany": ("h", ["#000000", "#DD0000", "#FFCE00"], None, 5 / 3),
    "Netherlands": ("h", ["#AE1C28", "#FFFFFF", "#21468B"], None, 1.5),
    "Russia": ("h", ["#FFFFFF", "#0039A6", "#D52B1E"], None, 1.5),
    "Austria": ("h", ["#ED2939", "#FFFFFF", "#ED2939"], None, 1.5),
    "Hungary": ("h", ["#CE2939", "#FFFFFF", "#477050"], None, 2.0),
    "Bulgaria": ("h", ["#FFFFFF", "#00966E", "#D62612"], None, 5 / 3),
    "Estonia": ("h", ["#0072CE", "#000000", "#FFFFFF"], None, 11 / 7),
    "Lithuania": ("h", ["#FDB913", "#006A44", "#C1272D"], None, 5 / 3),
    "Ukraine": ("h", ["#0057B7", "#FFD700"], None, 1.5),
    "Poland": ("h", ["#FFFFFF", "#DC143C"], None, 1.6),
    "Indonesia": ("h", ["#FF0000", "#FFFFFF"], None, 1.5),
    "Colombia": ("h", ["#FCD116", "#003893", "#CE1126"], [2, 1, 1], 1.5),
    "Thailand": ("h", ["#A51931", "#F4F5F8", "#2D2A4A", "#F4F5F8", "#A51931"], [1, 1, 2, 1, 1], 1.5),
    "Yemen": ("h", ["#CE1126", "#FFFFFF", "#000000"], None, 1.5),
    "Armenia": ("h", ["#D90012", "#0033A0", "#F2A800"], None, 2.0),
    "Sierra Leone": ("h", ["#1EB53A", "#FFFFFF", "#0072C6"], None, 1.5),
    "Gabon": ("h", ["#009E60", "#FCD116", "#3A75C4"], None, 4 / 3),
    # daire
    "Japan": ("disc", "#FFFFFF", "#BC002D", 0.5, 0.3, 1.5),
    "Bangladesh": ("disc", "#006A4E", "#F42A41", 0.45, 1 / 3, 5 / 3),
    # İskandinav haçı: (zemin, haç, iç haç, (G, Y, x0, x1, y0, y1), iç (x0, x1, y0, y1))
    "Sweden": ("nordic", "#006AA7", "#FECC00", None, (16, 10, 5, 7, 4, 6), None),
    "Finland": ("nordic", "#FFFFFF", "#002F6C", None, (18, 11, 5, 8, 4, 7), None),
    "Denmark": ("nordic", "#C8102E", "#FFFFFF", None, (37, 28, 12, 16, 12, 16), None),
    "Norway": ("nordic", "#BA0C2F", "#FFFFFF", "#00205B", (22, 16, 6, 10, 6, 10), (7, 9, 7, 9)),
    "Iceland": ("nordic", "#02529C", "#FFFFFF", "#DC1E35", (25, 18, 7, 11, 7, 11), (8, 10, 8, 10)),
    "Switzerland": ("swiss", "#DA291C", "#FFFFFF"),
}

FLAG_DIFF = {
    1: ["France", "Germany", "Italy", "Japan", "Switzerland", "Sweden", "Ukraine", "Russia", "Denmark"],
    2: ["Ireland", "Netherlands", "Belgium", "Poland", "Austria", "Norway", "Finland", "Colombia", "Nigeria",
        "Indonesia", "Hungary", "Romania", "Iceland", "Bangladesh"],
    3: ["Estonia", "Lithuania", "Bulgaria", "Thailand", "Yemen", "Armenia", "Sierra Leone", "Gabon", "Peru",
        "Mali", "Guinea", "Ivory Coast"],
}

# Birbirine çok benzeyen bayraklar aynı soruda şık olarak yan yana gelmez.
LOOKALIKE = [{"Ireland", "Ivory Coast"}, {"Mali", "Guinea"}, {"Indonesia", "Poland"}]


def hx(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def aspect(name):
    s = FLAGS[name]
    if s[0] in ("v", "h"):
        return s[3]
    if s[0] == "disc":
        return s[5]
    if s[0] == "nordic":
        return s[4][0] / s[4][1]
    return 1.0


def _draw(name, w, h):
    s = FLAGS[name]
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    kind = s[0]
    if kind in ("v", "h"):
        cols, weights = s[1], s[2] or [1] * len(s[1])
        tot, acc = sum(weights), 0
        L = w if kind == "v" else h
        for c, wt in zip(cols, weights):
            a, b = round(L * acc / tot), round(L * (acc + wt) / tot)
            d.rectangle((a, 0, b, h) if kind == "v" else (0, a, w, b), fill=hx(c))
            acc += wt
    elif kind == "disc":
        d.rectangle((0, 0, w, h), fill=hx(s[1]))
        cx, r = s[3] * w, s[4] * h
        d.ellipse((cx - r, h / 2 - r, cx + r, h / 2 + r), fill=hx(s[2]))
    elif kind == "nordic":
        bg, cross, inner, (G, Y, x0, x1, y0, y1), irect = s[1], s[2], s[3], s[4], s[5]
        kx, ky = w / G, h / Y
        d.rectangle((0, 0, w, h), fill=hx(bg))
        d.rectangle((x0 * kx, 0, x1 * kx, h), fill=hx(cross))
        d.rectangle((0, y0 * ky, w, y1 * ky), fill=hx(cross))
        if inner:
            a, b, c, e = irect
            d.rectangle((a * kx, 0, b * kx, h), fill=hx(inner))
            d.rectangle((0, c * ky, w, e * ky), fill=hx(inner))
    elif kind == "swiss":
        d.rectangle((0, 0, w, h), fill=hx(s[1]))
        k = w / 32
        d.rectangle((13 * k, 6 * k, 19 * k, 26 * k), fill=hx(s[2]))
        d.rectangle((6 * k, 13 * k, 26 * k, 19 * k), fill=hx(s[2]))
    return img


def flag_card(name, max_w, max_h):
    """Gölge ve ince çerçeveli bayrak (RGBA). Kenarlar yumuşak görünsün diye 2x çizilip küçültülür."""
    ar = aspect(name)
    w = int(min(max_w, max_h * ar))
    h = int(w / ar)
    big = _draw(name, w * 2, h * 2).resize((w, h), Image.LANCZOS)
    pad = 24
    card = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    sh = Image.new("RGBA", card.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((pad + 6, pad + 10, pad + w + 6, pad + h + 10), radius=14,
                                         fill=(0, 0, 0, 150))
    card.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10)))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=12, fill=255)
    card.paste(big, (pad, pad), mask)
    ImageDraw.Draw(card).rounded_rectangle((pad, pad, pad + w - 1, pad + h - 1), radius=12,
                                           outline=(255, 255, 255, 230), width=4)
    return card
