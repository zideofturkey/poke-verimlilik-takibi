"""Telegram webhook gizli başlığı (X-Telegram-Bot-Api-Secret-Token) kurulumu ve kontrolü.

Gizli değer BOT_TOKEN'dan TÜRETİLİR (Worker da aynı hesabı yapar), ayrıca bir secret tutulmaz.
BOT_TOKEN değişirse bu workflow 'kur' modunda yeniden çalıştırılmalı.
Loglara token, gizli değer ve webhook adresi yazılmaz.
"""
import hashlib
import os
import sys

import requests

WORKER = "https://poke-telegram-webhook.ediz-kacmaz19.workers.dev"
TOKEN = os.environ["BOT_TOKEN"]
API = f"https://api.telegram.org/bot{TOKEN}"
GIZLI = hashlib.sha256(f"poke-webhook:{TOKEN}".encode()).hexdigest()


def bilgi():
    b = requests.get(f"{API}/getWebhookInfo", timeout=20).json()["result"]
    print("webhook worker'a işaret ediyor:", b.get("url", "").rstrip("/") == WORKER)
    print("bekleyen update:", b.get("pending_update_count"))
    print("son hata:", b.get("last_error_message", "-"), b.get("last_error_date", ""))
    print("allowed_updates:", b.get("allowed_updates", "(varsayılan)"))
    return b


def kur():
    b = bilgi()
    if b.get("url", "").rstrip("/") != WORKER:
        sys.exit("Webhook beklenen Worker adresinde değil; değiştirilmedi.")
    r = requests.post(f"{API}/setWebhook", json={"url": b["url"], "secret_token": GIZLI}, timeout=20).json()
    print("setWebhook:", r.get("ok"), r.get("description"))
    if not r.get("ok"):
        sys.exit(1)


def kontrol():
    """Yan etkisiz sınama: boş gövde hiçbir şey tetiklemez; yalnızca durum kodu bakılır."""
    bas = "X-Telegram-Bot-Api-Secret-Token"
    dogru = requests.post(WORKER + "/", json={}, headers={bas: GIZLI}, timeout=20).status_code
    yanlis = requests.post(WORKER + "/", json={}, headers={bas: "yanlis"}, timeout=20).status_code
    yok = requests.post(WORKER + "/", json={}, timeout=20).status_code
    print(f"doğru başlık={dogru} yanlış={yanlis} başlıksız={yok}")
    bilgi()
    if (dogru, yanlis, yok) != (200, 401, 401):
        sys.exit("Beklenen 200/401/401 değil.")


if __name__ == "__main__":
    {"kur": kur, "kontrol": kontrol}[sys.argv[1]]()
