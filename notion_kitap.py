"""Notion "Booked" sayfasından yıllık okunan kitap sayısı (salt-okuma).

Sayfada her yılın tablosu, içinde o yıl geçen bir açıklama satırının/başlığın ardından gelir.
Kitap = o tablodaki "Title" hücresi dolu satır (başlık satırı hariç). Kitap adları loglanmaz.
Tarih hücreleri elle, serbest biçimde yazılıyor ve klavye düzeltmesine uğrayabiliyor
("23 Kayısı" = Mayıs, "11 Temyiz" = Temmuz): gün/ay çıkarılabilirse düzeltilir, yoksa yazılan metin aynen kalır.
"""
import os
import re

import requests

SAYFA_ID = "3ef51a8b-44b0-4f8c-b139-174dae4f72f5"  # kimlik bilgisi değil; erişim token iznine bağlı
_API = "https://api.notion.com/v1"
_bellek = {}

AY_KISA = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
# Harfleri sadeleştirilmiş ilk üç harf -> ay. "kay": kayısı (Mayıs), "ek": Ekim kısaltması.
_AY_ON = {"oca": 1, "sub": 2, "mar": 3, "nis": 4, "may": 5, "kay": 5, "haz": 6, "tem": 7,
          "agu": 8, "eyl": 9, "eki": 10, "ek": 10, "kas": 11, "ara": 12}
_SADE = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiuCGIOSUAIU")


def tarih_coz(metin):
    """Serbest tarih metni -> (gün | None, ay | None)."""
    sade = metin.translate(_SADE).lower()
    ay = next((_AY_ON[k] for k in (s if s == "ek" else s[:3] for s in re.findall(r"[a-z]+", sade))
               if k in _AY_ON), None)
    gun = next((int(g) for g in re.findall(r"(?<!\d)\d{1,2}(?!\d)", sade) if 1 <= int(g) <= 31), None)
    return gun, ay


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


def kitaplar(yil):
    """O yılın tablosundaki kitaplar (tablodaki sırayla); tablo yoksa None. Erişim hatasında istisna."""
    if yil in _bellek:
        return _bellek[yil]
    yil_re = re.compile(rf"\b{yil}\b")
    yil_goruldu, sonuc = False, None
    for b in _cocuklar(SAYFA_ID):
        tur = b["type"]
        if tur == "table":
            if yil_goruldu:
                sonuc = _tablo_oku([[_metin(h) for h in s["table_row"]["cells"]]
                                    for s in _cocuklar(b["id"]) if s["type"] == "table_row"])
                break
        else:
            metin = _metin(b.get(tur, {}).get("rich_text"))
            if metin:
                yil_goruldu = bool(yil_re.search(metin))
    _bellek[yil] = sonuc
    return sonuc


def _tablo_oku(satirlar):
    basl = satirlar[0] if satirlar and "Title" in satirlar[0] else []
    sira = {ad: (basl.index(ad) if ad in basl else i) for i, ad in enumerate(("Read Date", "Title", "Author", "Mark"))}
    sonuc = []
    for s in satirlar:
        h = {ad: (s[i] if i < len(s) else "") for ad, i in sira.items()}
        if not h["Title"] or h["Title"] == "Title":
            continue
        gun, ay = tarih_coz(h["Read Date"])
        tarih = f"{gun} {AY_KISA[ay - 1]}" if gun and ay else h["Read Date"]
        sonuc.append({"ad": h["Title"], "yazar": h["Author"], "puan": h["Mark"], "tarih": tarih})
    return sonuc


def kitap_sayisi(yil):
    liste = kitaplar(yil)
    return None if liste is None else len(liste)
