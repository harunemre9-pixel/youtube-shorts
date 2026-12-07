#!/usr/bin/env python3
"""Üretilen videoyu YouTube'a yükler (YouTube Data API v3, resmi ve ücretsiz).

Gerekli ortam değişkenleri (GitHub'da "Secrets" olarak girilir):
    YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN

İsteğe bağlı:
    YT_PRIVACY        public | unlisted | private   (varsayılan: public)
    YT_MADE_FOR_KIDS  true | false                  (varsayılan: false)

Kullanım:
    python upload.py --latest            # output/ içindeki en yeni videoyu yükler
    python upload.py output/xxx.json     # belirli bir videoyu yükler
"""
import argparse
import glob
import json
import os
import sys
import time

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

HERE = os.path.dirname(os.path.abspath(__file__))
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def env(name, default=None):
    v = os.environ.get(name, default)
    if v is None or v == "":
        sys.exit(f"Eksik ayar: {name}. GitHub > Settings > Secrets and variables > Actions bölümüne ekleyin.")
    return v


def clean_title(t):
    t = t.replace("<", "").replace(">", "").strip()
    return t[:100]


def clean_tags(tags):
    out, total = [], 0
    for t in tags:
        t = t.replace("<", "").replace(">", "").replace(",", " ").strip()
        if not t:
            continue
        cost = len(t) + (2 if " " in t else 0) + 1
        if total + cost > 480:
            break
        out.append(t)
        total += cost
    return out


def upload(meta_path):
    with open(meta_path, encoding="utf-8") as fh:
        meta = json.load(fh)
    video = os.path.join(os.path.dirname(meta_path), meta["file"])
    if not os.path.exists(video):
        sys.exit(f"Video bulunamadı: {video}")

    creds = Credentials(None, refresh_token=env("YT_REFRESH_TOKEN"), client_id=env("YT_CLIENT_ID"),
                        client_secret=env("YT_CLIENT_SECRET"), token_uri="https://oauth2.googleapis.com/token",
                        scopes=SCOPES)
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    privacy = os.environ.get("YT_PRIVACY") or "public"
    kids = (os.environ.get("YT_MADE_FOR_KIDS") or "false").lower() == "true"
    body = {
        "snippet": {
            "title": clean_title(meta["title"]),
            "description": meta["description"][:4900],
            "tags": clean_tags(meta.get("tags", [])),
            "categoryId": meta.get("category", "24"),   # 24 Eğlence, 27 Eğitim
            "defaultLanguage": meta.get("lang", "tr"),
            "defaultAudioLanguage": meta.get("lang", "tr"),
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": kids,
            "containsSyntheticMedia": False,
        },
    }
    media = MediaFileUpload(video, mimetype="video/mp4", chunksize=-1, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    print(f"Yükleniyor: {meta['title']}")
    resp, tries = None, 0
    while resp is None:
        try:
            _, resp = req.next_chunk()
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and tries < 5:
                tries += 1
                time.sleep(2 ** tries)
                continue
            if e.resp.status == 403 and b"quota" in e.content.lower():
                sys.exit("Günlük YouTube API kotası doldu (günde en fazla ~6 yükleme). Yarın tekrar denenecek.")
            raise
    vid = resp["id"]
    kind = "watch?v=" if meta.get("format") == "long" else "shorts/"
    print(f"Yüklendi: https://youtube.com/{kind}{vid}  (gizlilik: {resp['status']['privacyStatus']})")

    if meta.get("thumbnail"):
        thumb = os.path.join(os.path.dirname(meta_path), meta["thumbnail"])
        try:
            yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(thumb, mimetype="image/jpeg")).execute()
            print("Küçük resim yüklendi.")
        except HttpError as e:
            print(f"Uyarı: küçük resim yüklenemedi (kanal telefonla doğrulanmamış olabilir): {e.resp.status}")

    log_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(meta_path))), "state", "uploaded.json")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    log = []
    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8") as fh:
            log = json.load(fh)
    log.append({"id": vid, "title": meta["title"], "mode": meta.get("mode"), "theme": meta.get("theme"),
                "seed": meta.get("seed"), "time": time.strftime("%Y-%m-%d %H:%M", time.gmtime())})
    with open(log_path, "w", encoding="utf-8") as fh:
        json.dump(log[-500:], fh, ensure_ascii=False, indent=1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("meta", nargs="?", help="videonun .json dosyası")
    ap.add_argument("--latest", action="store_true")
    ap.add_argument("--dir", default=HERE, help="output/ ve state/ klasörlerini içeren klasör (ör. quiz)")
    args = ap.parse_args()
    if args.latest:
        files = sorted(glob.glob(os.path.join(args.dir, "output", "*.json")), key=os.path.getmtime)
        if not files:
            sys.exit("output/ klasöründe video yok.")
        args.meta = files[-1]
    if not args.meta:
        ap.error("bir .json dosyası verin ya da --latest kullanın")
    upload(args.meta)


if __name__ == "__main__":
    main()
