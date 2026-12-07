#!/usr/bin/env python3
"""Gerekli ücretsiz dosyaları indirir.

  * Microsoft Fluent Emoji 3D ikonları (MIT lisansı) -> quiz/assets/emoji/  (bir kez indirilip depoya konur)
  * Kokoro TTS ses modeli (Apache-2.0) -> quiz/models/                       (depoya konmaz, her çalışmada indirilir)

Kullanım:  python quiz/fetch_assets.py [--emoji] [--model]
"""
import argparse
import os
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
EMOJI_DIR = os.path.join(HERE, "assets", "emoji")
MODEL_DIR = os.path.join(HERE, "models")

FLUENT = "https://raw.githubusercontent.com/microsoft/fluentui-emoji/main/assets/"
# anahtar -> Fluent klasör adı
EMOJI = {
    "alarm": "Alarm clock", "brain": "Brain", "globe": "Globe showing europe-africa", "trophy": "Trophy",
    "thinking": "Thinking face", "check": "Check mark button", "cross": "Cross mark", "fire": "Fire",
    "starstruck": "Star-struck", "exploding": "Exploding head", "cool": "Smiling face with sunglasses",
    "grin": "Grinning face", "scream": "Face screaming in fear", "hourglass": "Hourglass not done",
    "bulb": "Light bulb", "party": "Party popper", "abacus": "Abacus", "numbers": "Input numbers",
    "flag": "Triangular flag", "map": "World map", "city": "Cityscape", "crown": "Crown", "rocket": "Rocket",
    "bell": "Bell", "heart": "Red heart", "nerd": "Nerd face", "hundred": "Hundred points",
    "star": "Glowing star", "sparkles": "Sparkles", "skull": "Skull", "neutral": "Neutral face",
    "smile": "Slightly smiling face", "books": "Books", "puzzle": "Puzzle piece", "mountain": "Mountain",
    "ruler": "Straight ruler", "pencil": "Pencil", "chart": "Bar chart", "people": "Busts in silhouette",
    "compass": "Compass", "zany": "Zany face", "sweat": "Grinning face with sweat", "monocle": "Face with monocle",
    "muscle_free": "Flexed biceps", "medal": "1st place medal", "target": "Direct hit", "lightning": "High voltage",
    "bomb": "Bomb", "dizzy": "Dizzy", "calculator": "Abacus", "plus": "Plus", "school": "School",
}

MODEL_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
MODEL_FILES = ["kokoro-v1.0.onnx", "voices-v1.0.bin"]


def get(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": "quiz-asset-fetcher"})
    with urllib.request.urlopen(req, timeout=120) as r, open(path + ".part", "wb") as fh:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            fh.write(b)
    os.replace(path + ".part", path)


def fluent_url(folder, variant="3D"):
    fname = folder.lower().replace(" ", "_") + "_3d.png"
    return FLUENT + urllib.parse.quote(f"{folder}/{variant}/{fname}")


def fetch_emoji():
    os.makedirs(EMOJI_DIR, exist_ok=True)
    bad = []
    for key, folder in EMOJI.items():
        path = os.path.join(EMOJI_DIR, key + ".png")
        if os.path.exists(path):
            continue
        urls = [fluent_url(folder),
                FLUENT + urllib.parse.quote(f"{folder}/Default/3D/{folder.lower().replace(' ', '_')}_3d_default.png")]
        for u in urls:
            try:
                get(u, path)
                break
            except Exception:
                continue
        else:
            bad.append(key)
    print(f"Emoji: {len(EMOJI) - len(bad)} tamam" + (f", bulunamayan: {bad}" if bad else ""))


def fetch_model():
    os.makedirs(MODEL_DIR, exist_ok=True)
    for f in MODEL_FILES:
        p = os.path.join(MODEL_DIR, f)
        if not os.path.exists(p):
            print("İndiriliyor:", f)
            get(MODEL_BASE + f, p)
    print("Ses modeli hazır.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--emoji", action="store_true")
    ap.add_argument("--model", action="store_true")
    a = ap.parse_args()
    if not (a.emoji or a.model):
        a.emoji = a.model = True
    if a.emoji:
        fetch_emoji()
    if a.model:
        fetch_model()
    sys.exit(0)
