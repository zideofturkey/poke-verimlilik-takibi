"""Notion "Booked" sayfasından yıllık okunan kitap sayısı (salt-okuma).

Sayfada her yılın tablosu, içinde o yıl geçen bir açıklama satırının/başlığın ardından gelir.
Sayı = o tablodaki "Title" hücresi dolu satırlar (başlık satırı hariç). Kitap adları loglanmaz.
"""
import os
import re

import requests

SAYFA_ID = "3ef51a8b-44b0-4f8c-b139-174dae4f72f5"  # kimlik bilgisi değil; erişim token iznine bağlı
_API = "https://api.notion.com/v1"
_bellek = {}


def _cocuklar(blok_id):
    sonuc, imlec = [], None
    while True:
        r = requests.get(
            f"{_API}/blocks/{blok_id}/children",
            headers={"Authorization": f"Bearer {os.environ['NOTION_TOKEN']}", "Notion-Version": "2022-06-28"},
            params={"page_size": 100, **({"start_cursor": imlec} if imlec else {})},
            timeout=20,
        )
        r.raise_for_status()
        j = r.json()
        sonuc += j["results"]
        if not j.get("has_more"):
            return sonuc
        imlec = j["next_cursor"]


def _metin(parcalar):
    return "".join(p.get("plain_text", "") for p in parcalar or []).strip()


def kitap_sayisi(yil):
    """O yılın tablosundaki kitap sayısı; tablo yoksa None. Erişim hatasında istisna yükseltir."""
    if yil in _bellek:
        return _bellek[yil]
    yil_re = re.compile(rf"\b{yil}\b")
    yil_goruldu, sonuc = False, None
    for b in _cocuklar(SAYFA_ID):
        tur = b["type"]
        if tur == "table":
            if yil_goruldu:
                satirlar = [[_metin(h) for h in s["table_row"]["cells"]] for s in _cocuklar(b["id"])
                            if s["type"] == "table_row"]
                sutun = satirlar[0].index("Title") if satirlar and "Title" in satirlar[0] else 1
                sonuc = sum(1 for s in satirlar if len(s) > sutun and s[sutun] and s[sutun] != "Title")
                break
        else:
            metin = _metin(b.get(tur, {}).get("rich_text"))
            if metin:
                yil_goruldu = bool(yil_re.search(metin))
    _bellek[yil] = sonuc
    return sonuc
