"""Tek seferlik: yazma hatası yüzünden atlanan 'durum' olaylarını Kapanış zamanından geri yazar. İçerik loglanmaz."""
import yillik
from common import guvenli_append_row

olaylar = yillik.olaylari_oku()
eklenen = atlanan = 0
for d in yillik.hedefleri_oku(2026, canli=False):
    if d["Durum"] not in ("Tamamlandı", "Yapılmadı") or not d.get("Kapanış"):
        continue
    o = [x for x in olaylar if x["HedefID"] == d["HedefID"]]
    if any(x["Tür"] == "durum" and x["Metin"].endswith("→ " + d["Durum"]) for x in o):
        atlanan += 1
        continue
    onceki = [x for x in o if x["Zaman"] <= d["Kapanış"] and x["Durum Anı"] and x["Durum Anı"] != d["Durum"]]
    eski = onceki[-1]["Durum Anı"] if onceki else "Bekliyor"
    t = yillik.tempo(d)
    guvenli_append_row(yillik._olay_ws(), [
        f"{d['HedefID']}-onarim", d["HedefID"], d["Kapanış"], "durum", f"{eski} → {d['Durum']}", d["Durum"],
        "" if d.get("mevcut") is None else d["mevcut"], t["etiket"] if t else "", "onarim"])
    eklenen += 1
print(f"[onarim] eklenen={eklenen} zaten_var={atlanan}")
