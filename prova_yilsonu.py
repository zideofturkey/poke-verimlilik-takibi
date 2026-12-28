"""Yıl sonu akışı provası: saat 31 Aralık'a ayarlanır, mesajlar TEST botuna gider.

Gerçek hedefler yalnız OKUNUR; bütün yazmalar bellekte kalır. prova.yml ile elle çalıştırılır.
Actions logları herkese açık: burada yalnız sayılar ve GEÇTİ/KALDI yazdırılır.
"""
import datetime
import os
import sys

os.environ["POKE_TEST"] = "1"

import requests
import gspread
from gspread.utils import a1_to_rowcol

import common
import yillik

# Emniyet kilidi: Sheets'e okuma dışında hiçbir istek çıkamaz.
_istek = gspread.http_client.HTTPClient.request


def _salt_okunur(self, method, endpoint, *args, **kwargs):
    if method.lower() != "get":
        raise RuntimeError("prova sırasında yazma denendi")
    return _istek(self, method, endpoint, *args, **kwargs)


gspread.http_client.HTTPClient.request = _salt_okunur

YIL = 2026
SONUC = []


def kontrol(ad, kosul):
    SONUC.append(bool(kosul))
    print(f"SONUC {'GEÇTİ' if kosul else 'KALDI'} - {ad}")


class SahteSekme:
    def __init__(self, ad, satirlar):
        self.title, self.s = ad, [list(r) for r in satirlar]

    def get_all_values(self):
        return [list(r) for r in self.s]

    def get_all_records(self):
        return [{b: (r[i] if i < len(r) else "") for i, b in enumerate(self.s[0])} for r in self.s[1:]]

    def row_values(self, no):
        return list(self.s[no - 1]) if 0 < no <= len(self.s) else []

    def append_row(self, degerler, **_):
        self.s.append([str(v) for v in degerler])

    def batch_update(self, veri, **_):
        for v in veri:
            satir, sutun = a1_to_rowcol(v["range"])
            self.s[satir - 1] += [""] * (sutun - len(self.s[satir - 1]))
            self.s[satir - 1][sutun - 1] = str(v["values"][0][0])


ADLAR = ["YillikHedefler", "YillikHedefOlaylar", "YillikKocDegerlendirme"]
kitap = common.get_sheet().spreadsheet
GERCEK = {a: kitap.worksheet(a).get_all_values() for a in ADLAR}
durum, saat, giden, sekmeler = {}, [None], [], {}
_gonder = yillik._send
_slm = yillik.slm_sorgula


def kur(hepsi=None):
    """Temiz bellek. hepsi: tüm hedefleri bu duruma getir (senaryolar için)."""
    durum.clear()
    giden.clear()
    for a in ADLAR:
        sekmeler[a] = SahteSekme(a, GERCEK[a])
        yillik._ws_onbellek[a] = sekmeler[a]
    if hepsi:
        h = sekmeler["YillikHedefler"].s
        for satir in h[1:]:
            satir += [""] * (len(h[0]) - len(satir))
            satir[h[0].index("Durum")] = hepsi


yillik.get_deger = lambda k, v="": durum.get(k, v)
yillik.set_deger = lambda k, v: durum.__setitem__(k, v)
yillik.guvenli_append_row = lambda ws, d: ws.append_row(d)
yillik._simdi = lambda: saat[0]


def tik(gun, ss, dk, ay=12, yil=YIL):
    saat[0] = datetime.datetime(yil, ay, gun, ss, dk, tzinfo=common.TR_TZ)
    once = len(giden)
    yillik.yillik_kontrol()
    return giden[once:]


def bas(veri):
    once = len(giden)
    yillik.callback_isle(veri)
    return giden[once:]


def acik():
    return yillik._acik_hedefler(YIL)


def degerlendirme(mesajlar):
    return [m for m, _ in mesajlar if "yıl sonu değerlendirmesi" in m]


# ── 1. Bölüm: gerçek veriyle, test botuna görünür prova ──
def telegram(metin, butonlar=None):
    govde = {"chat_id": common.CHAT_ID, "text": metin}
    if butonlar:
        govde["reply_markup"] = {"inline_keyboard": butonlar}
    return requests.post(f"{common.BASE_URL}/sendMessage", json=govde, timeout=30).json()


ilk = telegram("PROVA başlıyor: 31 Aralık'ta sırayla gelecek mesajlar. Butonlar bu botta çalışmaz, "
               "hiçbir şey kaydedilmez.")
if not ilk.get("ok"):
    print("SONUC test botu mesaj gönderemiyor:", ilk.get("description"))
    sys.exit(1)

kabul = []


def gorunur(metin, butonlar=None):
    y = telegram(f"PROVA · {metin}", butonlar)
    kabul.append(bool(y.get("ok")))
    giden.append((metin, butonlar))


yillik._send = gorunur
kur()
print(f"SONUC gerçek veride açık hedef: {len(acik())}")
for etiket, ss, dk in (("10:00 sorusu", 10, 5), ("20:00 hatırlatması", 20, 5), ("23:15 değerlendirmesi", 23, 20)):
    telegram(f"PROVA · saat {ss:02d}:{dk:02d} —")
    m = tik(31, ss, dk)
    kontrol(f"{etiket}: tek mesaj", len(m) == 1)
    if ss == 23:
        print("SONUC yapay zeka gözlemi mesajda:", "var" if m and "Genel gözlem" in m[0][0] else "yok (filtre/model)")
kontrol("sonraki 15 dakikalık turda tekrar yok", not tik(31, 23, 35))
kontrol("Telegram bütün mesajları kabul etti", kabul and all(kabul))

# ── 2. Bölüm: buton senaryoları (mesaj gönderilmez, model çağrılmaz) ──
yillik._send = lambda metin, butonlar=None: giden.append((metin, butonlar))
yillik.slm_sorgula = lambda *a, **k: ""

kur("Bekliyor")
soru = tik(31, 10, 5)
dugmeler = [b["callback_data"] for satir in soru[0][1] for b in satir] if soru else []
kontrol("her açık hedefe iki buton", len(dugmeler) == 2 * len(acik()) > 0)
cevaplar = []
for veri in [v for v in dugmeler if v.endswith("_t")]:
    cevaplar += bas(veri)
kontrol("hepsi cevaplanınca değerlendirme hemen ve bir kez", len(degerlendirme(cevaplar)) == 1 and not acik())
kontrol("aynı butona tekrar basınca ikinci değerlendirme yok", not degerlendirme(bas(dugmeler[0])))
kontrol("20:00 ve 23:15'te ek mesaj yok", not tik(31, 20, 5) and not tik(31, 23, 20))

kur("Bekliyor")
tik(31, 10, 5)
ids = [d["HedefID"] for d in acik()]
for h in ids[:2]:
    bas(f"yh_y_{h}_y")
tik(31, 20, 5)
son = degerlendirme(tik(31, 23, 20))
kontrol("kısmen cevaplı: 23:15'te değerlendirme, kalanlar 'karar verilmedi'", len(son) == 1 and "karar verilmedi" in son[0])
ilk_tasima = bas(f"yh_t_{YIL}")
ikinci = bas(f"yh_t_{YIL}")
yeni = [r for r in sekmeler["YillikHedefler"].s[1:] if len(r) > 1 and r[1] == str(YIL + 1)]
onceden = sum(1 for r in GERCEK["YillikHedefler"][1:] if len(r) > 1 and r[1] == str(YIL + 1))
kontrol("2027'ye taşıma: yapılmayan 2 hedef bir kez", len(yeni) - onceden == 2 and bool(ilk_tasima))
kontrol("ikinci basışta kopya yok", bool(ikinci) and "daha önce" in ikinci[0][0])

kur("Bekliyor")
tik(31, 10, 5)
ids = [d["HedefID"] for d in acik()]
saat[0] = datetime.datetime(YIL + 1, 1, 1, 0, 10, tzinfo=common.TR_TZ)
gec = bas(f"yh_y_{ids[0]}_t")
kontrol("gece yarısından sonra buton durumu kaydeder, yeni değerlendirme yok", len(acik()) == len(ids) - 1 and not degerlendirme(gec))

kur("Tamamlandı")
kontrol("açık hedef yoksa 10:00'da doğrudan değerlendirme", len(degerlendirme(tik(31, 10, 5))) == 1)

kur("Bekliyor")
asil = yillik._yilsonu_sor


def bozuk(*a, **k):
    raise RuntimeError("prova hatası")


yillik._yilsonu_sor = bozuk
bir, iki = tik(31, 10, 5), tik(31, 10, 20)
yillik._yilsonu_sor = asil
kontrol("hata olursa tek uyarı, tekrar etmiyor", len(bir) == 1 and "hata verdi" in bir[0][0] and not iki)
kontrol("hata geçince sonraki turda soru geliyor", len(tik(31, 10, 35)) == 1)

telegram(f"PROVA bitti: {sum(SONUC)}/{len(SONUC)} kontrol geçti. Gerçek hedeflerinde hiçbir şey değişmedi.")
print(f"SONUC toplam {sum(SONUC)}/{len(SONUC)}")
sys.exit(0 if all(SONUC) else 1)
