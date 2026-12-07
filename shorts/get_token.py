#!/usr/bin/env python3
"""YouTube yükleme izni için bir kereye mahsus çalıştırılır.

1) Google Cloud'dan indirdiğin OAuth dosyasını bu klasöre "client_secret.json" adıyla koy.
2) Bu dosyayı çalıştır. Tarayıcı açılır, kanalının bağlı olduğu Google hesabıyla giriş yapıp izin ver.
3) Ekrana yazılan 3 değeri GitHub'a "Secret" olarak ekle. Bu değerleri kimseyle paylaşma.
"""
import os
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

HERE = os.path.dirname(os.path.abspath(__file__))
path = os.path.join(HERE, "client_secret.json")
if not os.path.exists(path):
    sys.exit(f"client_secret.json bulunamadı. Google Cloud'dan indirip şuraya koy: {path}")

flow = InstalledAppFlow.from_client_secrets_file(path, scopes=["https://www.googleapis.com/auth/youtube.upload"])
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
if not creds.refresh_token:
    sys.exit("Yenileme anahtarı alınamadı. Tekrar dene.")

print("\nAşağıdaki 3 değeri GitHub > Settings > Secrets and variables > Actions > New repository secret ile ekle:\n")
print(f"YT_CLIENT_ID      = {creds.client_id}")
print(f"YT_CLIENT_SECRET  = {creds.client_secret}")
print(f"YT_REFRESH_TOKEN  = {creds.refresh_token}")
print("\nBu değerler kanalına video yükleme yetkisi verir, kimseyle paylaşma.")
