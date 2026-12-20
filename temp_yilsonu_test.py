"""GEÇİCİ: değerlendirme kalitesi testi (sentetik durumlar; Telegram'a gönderilmez; sonuç özel Sheet'e yazılır)."""
import datetime, copy
import yillik as y

gercek = y.hedefleri_oku
def sahte(yil=None, canli=True):
    h = copy.deepcopy(gercek(yil, canli))
    if len(h) == 5:
        h[0]["Durum"], h[0]["mevcut"] = "Tamamlandı", 2.0      # 2 Countries
        h[2]["Durum"] = "Yapılmadı"                             # Fransızca
        h[3]["Durum"], h[3]["mevcut"] = "Tamamlandı", 1.0      # enstrüman
        h[1]["Durum"] = "İşleniyor"                             # portföy: karar verilmedi
    return h
y.hedefleri_oku = sahte
y._send = lambda t, b=None: print(f"[test] gönderim atlandı ({len(t)} karakter)")
metin, yorum = y.degerlendirme_metni(2026)
print(f"degerlendirme OK slm_yorum_var={bool(yorum)} uzunluk={len(metin)}")
y.guvenli_append_row(y._koc_ws(), ["TEST-KALITE", y._zaman(), metin])
