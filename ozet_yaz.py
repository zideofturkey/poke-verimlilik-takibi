"""Mini App için "şu an ne var" özetini Cloudflare KV'ye yazar (`ozet:<CHAT_ID>`).

Worker bu anahtarı yalnızca Telegram imzası doğrulanmış kullanıcının KENDİ kimliğiyle okur.
Portföy/finans değeri yazılmaz (yıllık hedefler canli=False; Kaynak=sheet hedeflerde değer atlanır).
Loglara içerik yazılmaz.

Kullanım: python ozet_yaz.py        -> özeti yaz
          python ozet_yaz.py kur    -> KV namespace'i oluştur (yoksa), kimliğini yazdır
"""
import json
import os
import re
import sys

import requests

API = "https://api.cloudflare.com/client/v4"
ADI = "poke-ozet"


def _cf(yontem, yol, **kw):
    r = requests.request(yontem, API + yol, timeout=20,
                         headers={"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN'].strip()}"}, **kw)
    if not r.ok:
        raise RuntimeError(f"Cloudflare {yontem} HTTP {r.status_code}")
    return r.json()


def _hesap():
    return _cf("GET", "/accounts")["result"][0]["id"]


def kur():
    h = _hesap()
    mevcut = [n for n in _cf("GET", f"/accounts/{h}/storage/kv/namespaces")["result"] if n["title"] == ADI]
    ns = mevcut[0] if mevcut else _cf("POST", f"/accounts/{h}/storage/kv/namespaces", json={"title": ADI})["result"]
    print("KV_ID=" + ns["id"])


def _namespace_id():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker", "wrangler.toml"), encoding="utf-8") as f:
        m = re.search(r'binding\s*=\s*"OZET"\s*\n\s*id\s*=\s*"([0-9a-f]+)"', f.read())
    return m.group(1)


def ozet_topla():
    import common
    import yillik
    bugun = common.datetime.datetime.now(common.TR_TZ)
    bugun_s, hafta_s = bugun.strftime("%Y-%m-%d"), common.hafta_baslangic_str()
    gunluk = [{"m": s[2], "d": s[3]} for s in common.get_gorevler_sheet().get_all_values()[1:]
              if len(s) > 3 and s[0] == bugun_s and s[2].strip()]
    haftalik = [{"m": s[1], "d": s[2]} for s in common.get_haftalik_sheet().get_all_values()[1:]
                if len(s) > 2 and s[0] == hafta_s and s[1].strip()]
    hedefler = []
    for d in yillik.hedefleri_oku(bugun.year, canli=False):
        sheet = d.get("Kaynak") == "sheet"
        hedefler.append({"i": d["HedefID"], "b": d["Başlık"], "d": d["Durum"],
                         "h": None if sheet else d["hedef"], "m": None if sheet else d["mevcut"],
                         "u": d.get("Birim", ""), "k": d.get("Kaynak", "")})  # k: takip kaynağı (formdaki seçim)
    return {"z": bugun.strftime("%H:%M"), "gunluk": gunluk, "haftalik": haftalik, "hedefler": hedefler}


def yaz():
    veri = json.dumps(ozet_topla(), ensure_ascii=False).encode("utf-8")
    h, ns = _hesap(), _namespace_id()
    _cf("PUT", f"/accounts/{h}/storage/kv/namespaces/{ns}/values/ozet:{os.environ['CHAT_ID'].strip()}", data=veri)
    print(f"[ozet] yazıldı ({len(veri)} bayt)")


if __name__ == "__main__":
    try:
        kur() if sys.argv[1:] == ["kur"] else yaz()
    except Exception as e:  # noqa: BLE001 - mesaj içeriği/anahtar loglanmasın
        sys.exit(f"[ozet] başarısız: {type(e).__name__} {e if isinstance(e, RuntimeError) else ''}")
