"""Telegram komut menüsünü (setMyCommands) yükler. Elle çalıştırılır: komutlari_kur.yml.
Loga yalnızca OK/hata sayısı yazılır."""
import os
import requests
from komutlar import KOMUTLAR

r = requests.post(
    f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/setMyCommands",
    json={"commands": [{"command": a, "description": d} for a, d in KOMUTLAR]}, timeout=30)
print("setMyCommands:", r.status_code, r.json().get("ok"), f"({len(KOMUTLAR)} komut)")
r.raise_for_status()
