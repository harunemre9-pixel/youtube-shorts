#!/usr/bin/env python3
"""Shorts fabrikası: rastgele bir oyun türü + tema seçer, videoyu ve YouTube bilgilerini üretir.

Örnekler:
    python make_video.py                          # tamamen rastgele 1 video
    python make_video.py --count 3                # art arda 3 farklı video
    python make_video.py --mode grow --theme memeler
    python make_video.py --mode rings --preview   # video yerine birkaç örnek kare (PNG)

Türler:  race (top yarışı), rings (çemberden kaç), grow (büyüme savaşı), multiply (çoğalma savaşı),
         escape (tek top kaçış: top içerideyken müzik boğuk, kaçınca açılır)
Temalar: themes/ klasöründeki her .json dosyası (superlig, oyunlar, memeler, yildizlar, ulkeler, burclar)
"""
import argparse
import glob
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import HERE, FPS, PALETTES, Encoder, mux          # noqa: E402
from modes.race import Race                                 # noqa: E402
from modes.rings import Rings                               # noqa: E402
from modes.grow import Grow                                 # noqa: E402
from modes.multiply import Multiply                         # noqa: E402
from modes.escape import Escape                             # noqa: E402

MODES = {"race": Race, "rings": Rings, "grow": Grow, "multiply": Multiply, "escape": Escape}

THEME_NAMES = {"superlig": "Süper Lig", "oyunlar": "Oyunlar", "memeler": "Memeler",
               "yildizlar": "Yıldızlar", "ulkeler": "Ülkeler", "burclar": "Burçlar"}

TITLES = {
    "race": ["{name} Top Yarışı! {question} 🏆", "{name} yarışıyor! {cta} 🏁",
             "Büyük {name} Yarışı! Kim birinci olacak? 🏆", "Kazananı tahmin et! {name} Yarışı 😱",
             "Favorini seç, yarış başlıyor! {name} 🏁"],
    "rings": ["{name} çemberlerden kaçıyor! {question} 🌀", "Çemberden ilk kim kaçacak? {name} 🌀",
              "{name}: Çemberden Kaç! {question}", "SON ÇEMBERİ KİM KIRACAK? {name} 😱"],
    "grow": ["Her çarpışta büyüyor! {question} 📈", "{name}: Her çarpışta 2 katı büyüyor! 😱",
             "En büyük kim olacak? {name} 📈", "Altın 2X'i kapan 2 KATINA çıkıyor! {name} 🤯"],
    "multiply": ["{a} vs {b}! Her çarpışta 2'ye katlanıyor 💥", "{a} {a_mi} {b} {b_mi}? Çoğalma Savaşı 💥",
                 "{a} vs {b}: Kim daha çok çoğalacak? 😱", "{a} {a_mi} {b} {b_mi}? Son 10 saniyeye dikkat! ⏰"],
    "escape": ["{song} ama top dışarı çıkınca açılıyor 🎧", "Top kaçınca {song} netleşiyor 🎧",
               "{song} 🎧 Top dışarıdayken dinle", "2000 çember ve {song} 🎧 Kulaklıkla izle"],
}

RULES = {
    "race": "Toplar engellerle dolu parkurdan aşağı yarışıyor, bitiş çizgisini ilk geçen kazanır.",
    "rings": "Toplar dönen çemberlerin içinde. Bir top boşluktan çıkınca o çember kırılıyor. "
             "En dıştaki çemberden ilk kaçan kazanır.",
    "grow": "Toplar duvara her çarptığında biraz büyüyor, altın 2X'i kapan 2 katına çıkıyor. "
            "Hedef boyuta ilk ulaşan kazanır.",
    "multiply": "Her top duvara çarpınca ikiye bölünüyor, rakip toplar çarpışınca ikisi de patlıyor. "
                "Süre bitince en çok topu olan kazanır.",
    "escape": "Tek top ortadaki dairenin içinde sekiyor, dışarıda 2000 dönen çember var. Top dairenin "
              "içindeyken müzik boğuk çalıyor, dışarı çıktığı an müzik açılıyor. Kulaklıkla izle!",
}


def soru_eki(name):
    """Ünlü uyumu: Trabzonspor mu, Beşiktaş mı, Fenerbahçe mi."""
    v = [c for c in name.replace("I", "ı").replace("İ", "i").lower() if c in "aıoueiöü"]
    return {"a": "mı", "ı": "mı", "o": "mu", "u": "mu", "ö": "mü", "ü": "mü"}.get(v[-1] if v else "", "mi")


def load_themes():
    out = {}
    for p in sorted(glob.glob(os.path.join(HERE, "themes", "*.json"))):
        key = os.path.splitext(os.path.basename(p))[0]
        with open(p, encoding="utf-8") as fh:
            th = json.load(fh)
        th["key"] = key
        th.setdefault("name", THEME_NAMES.get(key, key.title()))
        out[key] = th
    return out


SERIES = ("escape", 15)     # bu türden bu kadar video çıkana kadar her seferinde o tür seçilir
SERIES_PATH = os.path.join(HERE, "state", "series.json")   # sayaç ayrı: geçmiş son 50 videoyu tutuyor


def series_done():
    if not os.path.exists(SERIES_PATH):
        return 0
    with open(SERIES_PATH, encoding="utf-8") as fh:
        return json.load(fh).get(SERIES[0], 0)


def pick(rng, themes, mode, theme, history):
    """Son videolarla aynı tür+tema tekrarlanmasın."""
    if not mode and series_done() < SERIES[1]:
        mode = SERIES[0]
    recent = {(h["mode"], h["theme"]) for h in history[-6:]}
    last_mode = history[-1]["mode"] if history else None
    for _ in range(50):
        m = mode or rng.choice(list(MODES))
        t = theme or rng.choice(list(themes))
        if (m, t) in recent and not (mode and theme):
            continue
        if m == last_mode and not mode and rng.random() < 0.7:
            continue
        return m, t
    return mode or rng.choice(list(MODES)), theme or rng.choice(list(themes))


def make_one(args, themes, history, log=print):
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1_000_000)
    rng = random.Random(seed)
    mode_key, theme_key = pick(rng, themes, args.mode, args.theme, history)
    theme = themes[theme_key]
    pal = rng.choice(PALETTES)
    log(f"Tohum {seed}  |  tür: {MODES[mode_key].label}  |  tema: {theme['name']}")
    t0 = time.time()
    m = MODES[mode_key](theme, rng, pal)
    if hasattr(m, "pick_track"):
        m.pick_track(history)
    m.simulate(log)
    log(f"Simülasyon bitti ({time.time() - t0:.0f} sn), video süresi {m.end_t:.1f} sn")
    for k, (name, sub) in enumerate(m.result()):
        log(f"  {k + 1}. {name}  ({sub})")

    os.makedirs(args.out, exist_ok=True)
    base = os.path.join(args.out, f"{mode_key}_{theme_key}_{seed}")
    if args.preview:
        pdir = base + "_onizleme"
        os.makedirs(pdir, exist_ok=True)
        want = {min(m.nframes - 1, int(x * m.nframes)) for x in (0.02, 0.15, 0.4, 0.65)}
        want |= {m.nframes - 1}
        for f in range(m.nframes):
            img = m.render(f)
            if f in want:
                img.save(os.path.join(pdir, f"kare_{f / FPS:05.1f}.png"))
        log(f"Önizleme: {pdir}")
        return None

    vtmp, wav = base + "_v.mp4", base + ".wav"
    enc = Encoder(vtmp)
    t1 = time.time()
    for f in range(m.nframes):
        enc.write(m.render(f))
        if f % 300 == 0:
            log(f"  kare {f}/{m.nframes} ({time.time() - t1:.0f} sn)")
    enc.close()
    m.sound.render(m.end_t, wav, rng, **getattr(m, "audio", {}))
    mux(vtmp, wav, base + ".mp4")
    os.remove(vtmp)
    os.remove(wav)

    names = [it["name"] for it in m.items]
    fmt = dict(name=theme["name"], question=theme["question"], cta=theme["cta"],
               a=names[0], b=names[1] if len(names) > 1 else "",
               a_mi=soru_eki(names[0]), b_mi=soru_eki(names[-1 if len(names) < 2 else 1]),
               song=getattr(m, "song", "Bu şarkı"))
    title = rng.choice(TITLES[mode_key]).format(**fmt)
    if len(title) > 90:
        title = title[:90]
    title += " #shorts"
    desc = (f"{RULES[mode_key]}\n\n{theme['cta']} Yorumlara yaz 👇\n\n"
            "Bu video bilgisayar simülasyonuyla üretilmiştir; sonuçlar tamamen rastgeledir. "
            "Adı geçen kişi, kulüp veya markalarla hiçbir bağlantısı yoktur.\n\n"
            f"{theme.get('hashtags', '')} #simülasyon #shorts")
    desc = getattr(m, "description", desc)
    meta = dict(title=title, description=desc,
                tags=getattr(m, "tags", None) or theme.get("tags", []) + ["simülasyon", "top yarışı", "satisfying", "shorts"],
                mode=mode_key, theme=theme_key, seed=seed, duration=round(m.end_t, 2),
                result=[{"rank": k + 1, "name": n, "score": s} for k, (n, s) in enumerate(m.result())],
                file=os.path.basename(base + ".mp4"))
    with open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    history.append(dict(mode=mode_key, theme=theme_key, seed=seed, track=getattr(m, "track_key", None)))
    if mode_key == SERIES[0]:
        n = series_done() + 1         # dosya "w" ile açılınca boşalır; önce oku
        os.makedirs(os.path.dirname(SERIES_PATH), exist_ok=True)
        with open(SERIES_PATH, "w", encoding="utf-8") as fh:
            json.dump({SERIES[0]: n}, fh)
    log(f"Bitti ({time.time() - t0:.0f} sn): {base}.mp4")
    log(f"Başlık: {title}")
    return base + ".mp4"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=list(MODES))
    ap.add_argument("--theme")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(HERE, "output"))
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()
    themes = load_themes()
    if args.theme and args.theme not in themes:
        sys.exit(f"Tema yok: {args.theme}. Var olanlar: {', '.join(themes)}")
    hist_path = os.path.join(HERE, "state", "history.json")
    os.makedirs(os.path.dirname(hist_path), exist_ok=True)
    history = []
    if os.path.exists(hist_path):
        with open(hist_path, encoding="utf-8") as fh:
            history = json.load(fh)
    for k in range(args.count):
        if args.count > 1:
            print(f"\n=== Video {k + 1}/{args.count} ===")
        make_one(args, themes, history)
        if args.seed is not None:
            args.seed += 1
        if not args.preview:
            with open(hist_path, "w", encoding="utf-8") as fh:
                json.dump(history[-50:], fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
