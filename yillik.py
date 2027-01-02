"""Yıllık hedefler.

Veri: Poke's Database içinde üç sekme (otomatik oluşturulur, `temizle.py` bunlara
dokunmaz - kalıcıdır):
  YillikHedefler          güncel durum, hedef başına 1 satır
  YillikHedefOlaylar      yalnızca ekleme: not / durum / kontrol / değer olayları, her biri
                          o anın durumu + kaynak değeri + tempo etiketiyle damgalı ("anın fotoğrafı")
  YillikKocDegerlendirme  yıl sonu / çeyreklik değerlendirme metinleri

Etkileşim: Telegram'da deterministik butonlar ve komutlar (yazma için SLM YOK).
Tempo ve tüm sayılar KODDA hesaplanır; SLM yalnızca yıl sonu değerlendirmesinde
kodun verdiği olgular üzerine yorum yazar ve ürettiği sayılar çapraz doğrulanır.

GİZLİLİK: repo/Actions logları herkese açık - hedef başlığı, not, portföy değeri
loga YAZILMAZ; yalnızca sayaç/OK.
"""
import datetime
import json
import re
import secrets

import gspread
from gspread.utils import rowcol_to_a1

from common import (TR_TZ, SLM_MODEL, get_deger, set_deger, get_sheet, guvenli_append_row,
                    slm_sorgula, SLM_MODEL_KALITELI)
from common import send_message as _send

PORTFOY_SHEET_ID = "1zpFAXXxdpuxzEsTETY4ofhqZOmBPEHmCzkGbLQ9OTt0"  # kimlik bilgisi değil; erişim servis hesabı iznine bağlı
PORTFOY_SEKME = "Genel Portföy Dağılımı"

HEDEF_BASLIK = ["HedefID", "Yıl", "Sıra", "Başlık", "Not", "Durum", "Hedef Değer", "Birim",
                "Başlangıç Değeri", "Mevcut Değer", "Kaynak", "Kaynak Ayarı", "Tempo Modu",
                "Oluşturma", "Güncelleme", "Kapanış"]
OLAY_BASLIK = ["OlayID", "HedefID", "Zaman", "Tür", "Metin", "Durum Anı", "Kaynak Değeri Anı",
               "Tempo Anı", "Kanal"]
KOC_BASLIK = ["Dönem", "Zaman", "Metin"]

DURUMLAR = ["Bekliyor", "İşleniyor", "Tamamlandı", "Yapılmadı"]
KOD = {"b": "Bekliyor", "i": "İşleniyor", "t": "Tamamlandı", "y": "Yapılmadı"}
ROZET = {"Bekliyor": "⚪", "İşleniyor": "🔵", "Tamamlandı": "✅", "Yapılmadı": "❌"}
ACIK = ("Bekliyor", "İşleniyor")

KONTROL_AYLARI = [2, 4, 6, 8, 10, 12]
AY_ADLARI = {2: "Şubat", 4: "Nisan", 6: "Haziran", 8: "Ağustos", 10: "Ekim", 12: "Aralık"}
TEMPO_ESIGI = 10.0  # hedefin yüzdesi olarak ±: Uyumlu

# Takip kaynakları (formdaki "Takip" seçimi): kod -> (Kaynak, Kaynak Ayarı, sabit birim, Tempo Modu, ad)
KAYNAKLAR = {
    "elle": ("manuel", "", None, "yok", "Elle"),
    "portfoy": ("sheet", "portfoy_yil_degisim", "%", "bilesik", "Portföy yıllık değişimi"),
    "kitap": ("notion", "notion_kitap_sayisi", "kitap", "dogrusal", "Notion'da okunan kitaplar"),
}
OTOMATIK = ("sheet", "notion")  # değeri kaynaktan okunan hedefler (+1 ve elle giriş yok)

# Ediz'in 2026 hedefleri (20 Aralık 2026'da kendisi yazdı). Durumlarını sistem kurulunca kendisi işaretler.
TOHUM_2026 = [
    # başlık, not, hedef, birim, başlangıç, kaynak, kaynak ayarı, tempo
    ("2 Countries", "iki yurt dışı gezisi yapmak", 2, "ülke", 0, "manuel", "", "yok"),
    ("%233 growth on investment", "portföyde yıllık büyüme", 233, "%", 0, "sheet", "portfoy_yil_degisim", "bilesik"),
    ("Bien français", "cümle kurabilecek düzeyde Fransızca öğrenmek", None, "", None, "manuel", "", "yok"),
    ("1 instrument course", "bir enstrüman kursu", 1, "kurs", 0, "manuel", "", "yok"),
    ("A new phone earned by StockMarket", "borsa kazancıyla yeni telefon", None, "", None, "manuel", "", "yok"),
]


def send_message(text, buttons=None):
    print(f"[yillik] mesaj gönderiliyor ({len(text)} karakter)")  # içerik loga yazılmaz
    _send(text, buttons)


def _simdi():
    return datetime.datetime.now(TR_TZ)


def _zaman():
    return _simdi().strftime("%Y-%m-%d %H:%M:%S")


# ───────────────────────── Sheets katmanı ─────────────────────────

_ws_onbellek = {}


def _ws(ad, baslik):
    if ad in _ws_onbellek:
        return _ws_onbellek[ad]
    ss = get_sheet().spreadsheet
    try:
        ws = ss.worksheet(ad)
    except gspread.WorksheetNotFound:
        ws = ss.add_worksheet(title=ad, rows=500, cols=len(baslik) + 2)
        ws.update(values=[baslik], range_name="A1")
        print(f"[yillik] sekme oluşturuldu: {ad}")
    _ws_onbellek[ad] = ws
    return ws


def _hedef_ws():
    return _ws("YillikHedefler", HEDEF_BASLIK)


def _olay_ws():
    return _ws("YillikHedefOlaylar", OLAY_BASLIK)


def _koc_ws():
    return _ws("YillikKocDegerlendirme", KOC_BASLIK)


def _sayi(v):
    if v is None or v == "":
        return None
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def tohumla(yil=None):
    """Seçilen yıl için hedef yoksa ve tohum varsa yazar. Tek seferliktir (idempotent)."""
    yil = yil or _simdi().year
    ws = _hedef_ws()
    satirlar = ws.get_all_records()
    if any(int(_sayi(r.get("Yıl")) or 0) == yil for r in satirlar):
        return
    if yil != 2026:
        return
    simdi = _zaman()
    for i, (baslik, not_, hedef, birim, baslangic, kaynak, ayar, tempo) in enumerate(TOHUM_2026, start=1):
        guvenli_append_row(ws, [
            f"{yil}-{i:02d}", yil, i, baslik, not_, "Bekliyor",
            "" if hedef is None else hedef, birim, "" if baslangic is None else baslangic,
            "" if hedef is None else 0, kaynak, ayar, tempo, simdi, simdi, "",
        ])
    print(f"[yillik] {len(TOHUM_2026)} tohum hedef yazıldı")


def hedefleri_oku(yil=None, canli=True):
    """Hedef listesi (sözlükler). canli=True: otomatik kaynaklı hedeflerin güncel değerini kaynaktan okur."""
    yil = yil or _simdi().year
    ws = _hedef_ws()
    tum = ws.get_all_values()
    if not tum:
        return []
    basl = tum[0]
    sonuc = []
    for no, satir in enumerate(tum[1:], start=2):
        d = {b: (satir[i] if i < len(satir) else "") for i, b in enumerate(basl)}
        if not d.get("HedefID") or int(_sayi(d.get("Yıl")) or 0) != yil:
            continue
        d["_satir"] = no
        d["hedef"] = _sayi(d.get("Hedef Değer"))
        d["baslangic"] = _sayi(d.get("Başlangıç Değeri"))
        d["mevcut"] = _sayi(d.get("Mevcut Değer"))
        sonuc.append(d)
    sonuc.sort(key=lambda d: int(_sayi(d.get("Sıra")) or 0))
    if canli:
        for d in sonuc:
            if d.get("Kaynak") in OTOMATIK:
                v = _kaynak_degeri(d, yil)
                if v is not None:
                    d["mevcut"] = v
                    _kaynak_sakla(ws, basl, d, v)
    return sonuc


def _kaynak_sakla(ws, basl, d, v):
    """Son okunan kaynak değerini Sheet'e yazar: yıl dönünce kaynak yeni yıla geçer ve eski yılın
    hedefi yalnız bu saklanan değeri gösterebilir. Değişmediyse yazmaz; hata okumayı bozmaz."""
    eski = _sayi(d.get("Mevcut Değer"))
    if eski is not None and abs(eski - v) < 0.005:
        return
    try:
        ws.batch_update([{"range": rowcol_to_a1(d["_satir"], basl.index("Mevcut Değer") + 1),
                          "values": [[v]]}], value_input_option="USER_ENTERED")
    except Exception as e:  # noqa: BLE001
        print(f"[yillik] kaynak değeri saklanamadı: {type(e).__name__}")


def _kaynak_degeri(d, yil):
    """Kaynağın o yıla ait güncel değeri; bilinmeyen kaynak ya da hata -> None.
    Portföy: yıllık değişim (yüzde puan, D29; yalnızca E29 aynı yılı gösteriyorsa). Kitap: Notion tablosu."""
    ayar = d.get("Kaynak Ayarı")
    if ayar not in ("portfoy_yil_degisim", "notion_kitap_sayisi"):
        return None
    try:
        if ayar == "notion_kitap_sayisi":
            from notion_kitap import kitap_sayisi
            return kitap_sayisi(yil)
        from google.oauth2.service_account import Credentials
        from common import CREDENTIALS_FILE, SCOPES
        istemci = gspread.authorize(Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES))
        ws = istemci.open_by_key(PORTFOY_SHEET_ID).worksheet(PORTFOY_SEKME)
        v = ws.get("D29:E29", value_render_option="UNFORMATTED_VALUE")[0]
        if int(v[1]) != yil or not isinstance(v[0], (int, float)):
            return None
        return round(float(v[0]) * 100, 2)
    except Exception as e:  # noqa: BLE001 - kaynak okunamazsa son bilinen değerle devam
        print(f"[yillik] kaynak okunamadı: {type(e).__name__}")
        return None


# ───────────────────────── Tempo (kodda) ─────────────────────────

def tempo(d, bugun=None):
    """Sayısal hedefte tempo; yoksa None. Döner: {mod, beklenen, sapma, etiket}."""
    mod = d.get("Tempo Modu") or "yok"
    if mod == "yok" or d.get("hedef") in (None, 0) or d.get("mevcut") is None:
        return None
    bugun = bugun or _simdi().date()
    yil = int(_sayi(d.get("Yıl")))
    gun = (bugun - datetime.date(yil, 1, 1)).days + 1
    toplam = 366 if (yil % 4 == 0 and (yil % 100 != 0 or yil % 400 == 0)) else 365
    t = max(0.0, min(1.0, gun / toplam))
    hedef = d["hedef"]
    baslangic = d.get("baslangic") or 0.0
    if mod == "dogrusal":
        beklenen = baslangic + (hedef - baslangic) * t
    elif mod == "bilesik":
        g = hedef / 100.0  # hedef: büyüme yüzdesi
        beklenen = ((1 + g) ** t - 1) * 100.0
    else:
        return None
    sapma = (d["mevcut"] - beklenen) / hedef * 100.0
    etiket = "Uyumlu" if abs(sapma) <= TEMPO_ESIGI else ("Önde" if sapma > 0 else "Geride")
    return {"mod": mod, "beklenen": round(beklenen, 2), "sapma": round(sapma, 1), "etiket": etiket}


# ───────────────────────── Yazma işlemleri ─────────────────────────

def _olay_yaz(d, tur, metin, kanal, durum_ani=None):
    """Olayı o anın fotoğrafıyla yazar (durum + kaynak değeri + tempo)."""
    t = tempo(d)
    guvenli_append_row(_olay_ws(), [
        f"{d['HedefID']}-{_simdi():%Y%m%d%H%M%S}", d["HedefID"], _zaman(), tur, metin,
        durum_ani or d.get("Durum", ""), "" if d.get("mevcut") is None else d["mevcut"],
        t["etiket"] if t else "", kanal,
    ])


def _hedef_bul(hedef_id):
    try:
        yil = int(hedef_id[:4])
    except ValueError:
        yil = None
    for d in hedefleri_oku(yil, canli=True):
        if d["HedefID"] == hedef_id:
            return d
    return None


def _esit(okunan, yazilan):
    """Sheets 2.0'ı "2", 117.6'yı "117,6" gösterir: sayılar metin olarak değil değer olarak karşılaştırılır."""
    if okunan == str(yazilan):
        return True
    a, b = _sayi(okunan), _sayi(yazilan)
    return a is not None and b is not None and abs(a - b) < 1e-9


def _guncelle(d, **alanlar):
    """Tek batch isteğiyle yazar ve okuyup doğrular (Sheets update'inin sessiz başarısız olduğu görüldü)."""
    ws = _hedef_ws()
    basl = ws.row_values(1)
    degisen = {k: int(v) if isinstance(v, float) and v.is_integer() else v for k, v in alanlar.items()}
    degisen["Güncelleme"] = _zaman()
    veri = [{"range": rowcol_to_a1(d["_satir"], basl.index(ad) + 1), "values": [[v]]} for ad, v in degisen.items()]
    for deneme in range(3):
        # gspread 6 verilen sözlüklerin "range" alanını yerinde değiştirir: her denemede KOPYA ver (yoksa 400)
        ws.batch_update([dict(x) for x in veri], value_input_option="USER_ENTERED")
        satir = ws.row_values(d["_satir"])
        if all(_esit(satir[basl.index(ad)] if basl.index(ad) < len(satir) else "", v) for ad, v in degisen.items()):
            return
        print(f"[yillik] güncelleme doğrulanamadı (deneme {deneme + 1})")
    raise RuntimeError("yillik güncelleme doğrulanamadı")


def durum_ayarla(hedef_id, yeni, kanal="telegram"):
    d = _hedef_bul(hedef_id)
    if not d or yeni not in DURUMLAR:
        return None
    eski = d["Durum"]
    if eski == yeni:
        return d
    alan = {"Durum": yeni}
    if yeni in ("Tamamlandı", "Yapılmadı"):
        alan["Kapanış"] = _zaman()
        if yeni == "Tamamlandı" and d["hedef"] is not None and d.get("Kaynak") == "manuel":
            alan["Mevcut Değer"] = d["hedef"]
            d["mevcut"] = d["hedef"]
    else:
        alan["Kapanış"] = ""
    _guncelle(d, **alan)
    d["Durum"] = yeni
    _olay_yaz(d, "durum", f"{eski} → {yeni}", kanal, durum_ani=yeni)
    return d


def not_ekle(hedef_id, metin, kanal="telegram"):
    d = _hedef_bul(hedef_id)
    if not d:
        return None
    _olay_yaz(d, "not", metin.strip(), kanal)
    _guncelle(d)
    return d


def ilerlet(hedef_id, kanal="telegram", adet=1):
    """Manuel sayısal hedefi `adet` kadar ilerletir (tek okuma + tek yazma + tek olay)."""
    d = _hedef_bul(hedef_id)
    if not d or d["hedef"] is None or d.get("Kaynak") != "manuel":
        return None
    yeni = min(d["hedef"], (d["mevcut"] or 0) + max(1, int(adet)))
    _guncelle(d, **{"Mevcut Değer": yeni})
    d["mevcut"] = yeni
    _olay_yaz(d, "deger", f"Mevcut değer {yeni:g}/{d['hedef']:g}", kanal)
    return d


def hedef_ekle_oner(metin):
    """"başlık; açıklama; sayısal hedef" -> özet + onay (hangi yıl için). Yazma yalnızca onayla olur."""
    parcalar = [x.strip() for x in re.split(r"\s*[;|]\s*", metin.strip()) if x.strip()]
    if not parcalar or len(parcalar[0]) > 120:
        send_message("Başlığı anlayamadım (en fazla 120 karakter). Örnek: 12 kitap oku; ayda bir kitap; 12 kitap")
        return
    baslik, not_, hedef, birim = parcalar[0], "", None, ""
    sayi_re = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(\S.*)?$")
    kalan = parcalar[1:]
    if len(kalan) == 1 and sayi_re.match(kalan[0]) and len(kalan[0].split()) <= 2:
        m = sayi_re.match(kalan.pop(0)); hedef, birim = _sayi(m.group(1)), (m.group(2) or "").strip()
    elif kalan:
        not_ = kalan.pop(0)
        if kalan and sayi_re.match(kalan[0]):
            m = sayi_re.match(kalan[0]); hedef, birim = _sayi(m.group(1)), (m.group(2) or "").strip()
    v = {"b": baslik, "n": not_[:300], "h": hedef, "u": birim[:20], "z": _simdi().isoformat()}
    kimlik = secrets.token_hex(3)
    set_deger(f"yillik_ekle_{kimlik}", json.dumps(v))  # her onay kendi kaydında
    yil = _simdi().year
    metin_o = f"🎯 Yeni yıllık hedef:\n\n{baslik}" + (f"\n📝 {not_}" if not_ else "") \
        + (f"\n🔢 Hedef: {hedef:g} {birim}".rstrip() if hedef is not None else "")
    yillar = [yil] + ([yil + 1] if _simdi().month == 12 else [])
    butonlar = [[{"text": f"✅ {y} yılına ekle", "callback_data": f"yh_a_{y}_{kimlik}"} for y in yillar],
                [{"text": "❌ Vazgeç", "callback_data": f"yh_x_{kimlik}"}]]
    send_message(metin_o + "\n\nHangi yıla ekleyeyim?", butonlar)


def hedef_ekle_onayli(yil, kimlik):
    ham = get_deger(f"yillik_ekle_{kimlik}") if kimlik else ""
    if not ham:
        send_message("Bekleyen bir hedef görünmüyor (süre dolmuş ya da zaten eklenmiş olabilir).")
        return
    try:
        v = json.loads(ham)
        if _simdi() - datetime.datetime.fromisoformat(v["z"]) > datetime.timedelta(hours=2):
            raise ValueError
    except Exception:  # noqa: BLE001
        send_message("Bekleyen hedef süresi dolmuş, /yillik_hedef_ekle ile yeniden dene.")
        return
    set_deger(f"yillik_ekle_{kimlik}", "")  # çift tıklamada iki kez eklenmesin
    sira = max([int(_sayi(d.get("Sıra")) or 0) for d in hedefleri_oku(yil, canli=False)] + [0]) + 1
    simdi = _zaman()
    guvenli_append_row(_hedef_ws(), [
        f"{yil}-{sira:02d}", yil, sira, v["b"], v["n"], "Bekliyor",
        "" if v["h"] is None else v["h"], v["u"], "" if v["h"] is None else 0, "" if v["h"] is None else 0,
        "manuel", "", "yok", simdi, simdi, ""])
    from komutlar import _form_butonu
    send_message(f"🎯 Eklendi ({yil}): {v['b']}\n\nElle takip ediliyor. Otomatik kaynağa bağlamak için:",
                 _form_butonu("yonet", "📱 Takip kaynağını seç"))


def hedef_kur(v):
    """Mini App formundan hedef ekler. Formda "Gönder" açık bir karardır: ikinci onay istenmez."""
    simdi_dt = _simdi()
    izinli = [simdi_dt.year] + ([simdi_dt.year + 1] if simdi_dt.month == 12 else [])
    yil = int(_sayi(v.get("yil")) or simdi_dt.year)
    baslik = str(v.get("baslik") or "").strip()[:100]
    kod = v.get("kaynak") or "elle"
    hedef = _sayi(v.get("sayi"))
    if yil not in izinli or not baslik or kod not in KAYNAKLAR:
        send_message("⚠️ Hedef eklenemedi: form alanları geçersiz. Formu kapatıp tekrar açar mısın?")
        return
    kaynak, ayar, sabit_birim, tempo_modu, ad = KAYNAKLAR[kod]
    if kaynak in OTOMATIK and not hedef:
        send_message(f"⚠️ Hedef eklenemedi: “{ad}” takibi için sayısal hedef gerekli.")
        return
    mevcutlar = hedefleri_oku(yil, canli=False)
    if any(d["Başlık"].strip().lower() == baslik.lower() for d in mevcutlar):
        send_message(f"⚠️ {yil} için “{baslik}” zaten var; ikinci kez eklemedim.")
        return
    sira = max([int(_sayi(d.get("Sıra")) or 0) for d in mevcutlar] + [0]) + 1
    birim = sabit_birim or str(v.get("birim") or "").strip()[:20]
    deger = _kaynak_degeri({"Kaynak Ayarı": ayar}, yil) if kaynak in OTOMATIK else None
    zaman = _zaman()
    guvenli_append_row(_hedef_ws(), [
        f"{yil}-{sira:02d}", yil, sira, baslik, str(v.get("aciklama") or "").strip()[:300], "Bekliyor",
        "" if hedef is None else hedef, birim if hedef is not None else "",
        "" if hedef is None else 0, "" if hedef is None else (deger or 0),
        kaynak, ayar, tempo_modu, zaman, zaman, ""])
    metin = f"🎯 Eklendi ({yil}): {baslik}"
    if hedef is not None:
        metin += f"\n🔢 Hedef: {hedef:g} {birim}".rstrip()
    metin += f"\n🔗 Takip: {ad}" + _deger_notu(kaynak, deger, birim)
    send_message(metin)


def _deger_notu(kaynak, deger, birim):
    if kaynak not in OTOMATIK:
        return ""
    if deger is None:
        return " (değer şu an okunamadı; sonraki güncellemede gelecek)"
    return f" (şu an {deger:g} {birim})"


def kaynak_ayarla(hedef_id, kod, sayi=None, kanal="telegram"):
    """Mevcut hedefin takip kaynağını değiştirir. Döner: (hedef | None, açıklama satırı)."""
    d = _hedef_bul(hedef_id)
    if not d or kod not in KAYNAKLAR:
        return None, "kaynak değiştirilemedi"
    kaynak, ayar, sabit_birim, tempo_modu, ad = KAYNAKLAR[kod]
    hedef = _sayi(sayi) or d["hedef"]
    if kaynak in OTOMATIK and not hedef:
        return d, f"“{ad}” için sayısal hedef yaz"
    alan = {"Kaynak": kaynak, "Kaynak Ayarı": ayar, "Tempo Modu": tempo_modu}
    if hedef is not None:
        alan["Hedef Değer"] = hedef
    birim = sabit_birim or d.get("Birim", "")
    deger = None
    if kaynak not in OTOMATIK and d.get("Kaynak") in OTOMATIK:
        alan["Mevcut Değer"] = d["mevcut"] = 0  # otomatik değer elle takibe taşınmaz
    if kaynak in OTOMATIK:
        deger = _kaynak_degeri({"Kaynak Ayarı": ayar}, int(_sayi(d["Yıl"])))
        alan.update({"Birim": birim, "Başlangıç Değeri": 0, "Mevcut Değer": deger or 0})
    _guncelle(d, **alan)
    d.update({"Kaynak": kaynak, "Kaynak Ayarı": ayar, "Tempo Modu": tempo_modu, "Birim": birim,
              "hedef": hedef, "mevcut": deger if kaynak in OTOMATIK else d["mevcut"]})
    _olay_yaz(d, "deger", f"Takip kaynağı: {ad}", kanal)
    return d, f"takip → {ad}" + _deger_notu(kaynak, deger, birim)


def olaylari_oku(hedef_id=None):
    tum = _olay_ws().get_all_values()
    if not tum:
        return []
    basl = tum[0]
    out = []
    for satir in tum[1:]:
        o = {b: (satir[i] if i < len(satir) else "") for i, b in enumerate(basl)}
        if o.get("OlayID") and (hedef_id is None or o.get("HedefID") == hedef_id):
            out.append(o)
    return out


# ───────────────────────── Telegram arayüzü ─────────────────────────

def _kisa(baslik, n=28):
    return baslik if len(baslik) <= n else baslik[: n - 1] + "…"


def _ozet_satiri(d):
    s = f"{ROZET[d['Durum']]} {d['Başlık']}"
    if d["hedef"] is not None:
        s += f" — {d['mevcut'] or 0:g}/{d['hedef']:g} {d.get('Birim', '')}".rstrip()
        t = tempo(d)
        if t:
            s += f" · {t['etiket']}"
    return s


def liste_goster(yil=None):
    yil = yil or _simdi().year
    tohumla(yil)
    hedefler = hedefleri_oku(yil)
    if not hedefler:
        send_message(f"{yil} için yıllık hedef yok.")
        return
    metin = f"📅 {yil} yıllık hedefleri\n\n" + "\n".join(_ozet_satiri(d) for d in hedefler) + "\n\nBir hedefe dokun:"
    butonlar = [[{"text": f"{ROZET[d['Durum']]} {_kisa(d['Başlık'])}", "callback_data": f"yh_g_{d['HedefID']}"}]
                for d in hedefler]
    # Birden çok hedefi tek seferde değiştirmek için form.
    from komutlar import _form_butonu
    send_message(metin, butonlar + _form_butonu("yonet", "📱 Toplu güncelle"))


def hedef_menusu(hedef_id):
    d = _hedef_bul(hedef_id)
    if not d:
        send_message("Bu hedefi bulamadım (silinmiş olabilir).")
        return
    olaylar = [o for o in olaylari_oku(hedef_id) if o["Tür"] == "not"]
    metin = _ozet_satiri(d)
    if d["Not"]:
        metin += f"\n{d['Not']}"
    metin += f"\n\nNot sayısı: {len(olaylar)}"
    if olaylar:
        metin += f"\nSon not ({olaylar[-1]['Zaman'][:10]}): {olaylar[-1]['Metin']}"
    hid = d["HedefID"]
    butonlar = [
        [{"text": "⚪ Bekliyor", "callback_data": f"yh_s_{hid}_b"},
         {"text": "🔵 İşleniyor", "callback_data": f"yh_s_{hid}_i"}],
        [{"text": "✅ Tamamlandı", "callback_data": f"yh_c_{hid}_t"},
         {"text": "❌ Yapılmadı", "callback_data": f"yh_c_{hid}_y"}],
        [{"text": "📝 Not ekle", "callback_data": f"yh_n_{hid}"},
         {"text": "📜 Zaman çizgisi", "callback_data": f"yh_z_{hid}"}],
    ]
    if d["hedef"] is not None and d.get("Kaynak") == "manuel":
        butonlar.append([{"text": "➕ 1 ilerlet", "callback_data": f"yh_p_{hid}"}])
    butonlar.append([{"text": "‹ Liste", "callback_data": "yh_l"}])
    send_message(metin, butonlar)


def zaman_cizgisi(hedef_id):
    d = _hedef_bul(hedef_id)
    olaylar = olaylari_oku(hedef_id)[-8:]
    if not d or not olaylar:
        send_message("Bu hedefte henüz kayıt yok.")
        return
    satirlar = []
    for o in olaylar:
        ek = f" [{o['Durum Anı']}" + (f" · {_sayi(o['Kaynak Değeri Anı']):g}" if _sayi(o["Kaynak Değeri Anı"]) is not None else "") + "]"
        satirlar.append(f"{o['Zaman'][:10]} · {o['Metin']}{ek}")
    send_message(f"📜 {d['Başlık']}\n\n" + "\n".join(satirlar))


def _not_bekleyen_yaz(hedef_id):
    set_deger("yillik_not_bekleyen", json.dumps({"h": hedef_id, "z": _simdi().isoformat()}))


def _not_bekleyen_oku():
    ham = get_deger("yillik_not_bekleyen")
    if not ham:
        return None
    try:
        v = json.loads(ham)
        if _simdi() - datetime.datetime.fromisoformat(v["z"]) > datetime.timedelta(minutes=30):
            return None
        return v
    except Exception:  # noqa: BLE001
        return None


def _donustur_durum_mesaji(d, yeni):
    return f"{ROZET[yeni]} {d['Başlık']} → {yeni}"


def callback_isle(veri):
    """yh_* butonları. True: işlendi."""
    if not veri.startswith("yh_"):
        return False
    p = veri.split("_")
    islem = p[1] if len(p) > 1 else ""
    if islem == "l":
        liste_goster()
    elif islem == "g" and len(p) == 3:
        hedef_menusu(p[2])
    elif islem == "s" and len(p) == 4 and p[3] in KOD:
        d = durum_ayarla(p[2], KOD[p[3]])
        send_message(_donustur_durum_mesaji(d, KOD[p[3]]) if d else "Hedefi bulamadım.")
    elif islem == "c" and len(p) == 4 and p[3] in KOD:
        d = _hedef_bul(p[2])
        if not d:
            send_message("Hedefi bulamadım.")
        else:
            send_message(f"“{d['Başlık']}” hedefini {KOD[p[3]]} olarak kapatayım mı?", [[
                {"text": "Evet", "callback_data": f"yh_o_{p[2]}_{p[3]}"},
                {"text": "Hayır", "callback_data": "yh_x"}]])
    elif islem == "o" and len(p) == 4 and p[3] in KOD:
        d = durum_ayarla(p[2], KOD[p[3]])
        send_message(_donustur_durum_mesaji(d, KOD[p[3]]) if d else "Hedefi bulamadım.")
        _yilsonu_devam_et()
    elif islem == "a" and len(p) >= 3 and p[2].isdigit():
        hedef_ekle_onayli(int(p[2]), p[3] if len(p) > 3 else "")  # kimliksiz = eski sürüm düğmesi
    elif islem == "x":
        if len(p) > 2:
            set_deger(f"yillik_ekle_{p[2]}", "")  # vazgeçilen kayıt sonradan eklenemesin
        send_message("Tamam, dokunmadım.")
    elif islem == "n" and len(p) == 3:
        d = _hedef_bul(p[2])
        if d:
            _not_bekleyen_yaz(p[2])
            send_message(f"📝 “{d['Başlık']}” için notunu yaz (tek mesaj). Vazgeçmek için: vazgeç")
    elif islem == "z" and len(p) == 3:
        zaman_cizgisi(p[2])
    elif islem == "p" and len(p) == 3:
        d = ilerlet(p[2])
        send_message(f"➕ {d['Başlık']}: {d['mevcut']:g}/{d['hedef']:g} {d.get('Birim', '')}" if d else "İlerletemedim.")
    elif islem == "y" and len(p) == 4 and p[3] in ("t", "y"):  # yıl sonu hızlı kapatma
        d = durum_ayarla(p[2], KOD[p[3]])
        send_message(_donustur_durum_mesaji(d, KOD[p[3]]) if d else "Hedefi bulamadım.")
        _yilsonu_devam_et()
    elif islem == "t" and len(p) == 3 and p[2].isdigit():
        n = tasi(int(p[2]))
        send_message(f"📤 {n} hedef {int(p[2]) + 1} yılına “Bekliyor” olarak taşındı. Hedef değerlerini düzenlemek istersen bana yaz."
                     if n else "Taşınacak hedef yok ya da daha önce taşındı.")
    elif islem == "k":
        _kontrol_tamam()
    else:
        send_message("Bu buton eski görünüyor, bir şeyi değiştirmedim. “yıllık hedeflerim” yazarak güncel listeyi açabilirsin.")
    return True


# ───────────────────────── Mesaj / doğal dil ─────────────────────────

_DURUM_KELIMELERI = {"tamamlandı": "Tamamlandı", "tamamlandi": "Tamamlandı", "yapılmadı": "Yapılmadı",
                     "yapilmadi": "Yapılmadı", "işleniyor": "İşleniyor", "isleniyor": "İşleniyor",
                     "bekliyor": "Bekliyor"}
_DURDURMA = {"hedef", "hedefi", "hedefini", "hedefine", "hedefler", "hedeflerim", "yıllık", "yillik", "yapmak",
             "olarak", "düzeyde", "için", "olsun", "yap", "işaretle", "notu", "ekle", "not", "bir", "ile"}


def _kok(w):
    return w[:5]


def _kelimeler(s):
    s = s.replace("İ", "i").replace("I", "ı").lower()
    return re.findall(r"[a-zçğıöşüâîû0-9%]+", s)


def _hedef_esle(metin, hedefler):
    """Metindeki ayırt edici kelimelerle TEK bir hedefi bulur (dinamik; sabit kelime listesi yok)."""
    jetonlar = []
    for d in hedefler:
        kumeler = {_kok(w) for w in _kelimeler(d["Başlık"] + " " + d["Not"]) if len(w) >= 4 and w not in _DURDURMA}
        jetonlar.append(kumeler)
    sayac = {}
    for k in jetonlar:
        for j in k:
            sayac[j] = sayac.get(j, 0) + 1
    mesaj_kokleri = {_kok(w) for w in _kelimeler(metin) if len(w) >= 4}
    puanlar = [len({j for j in k if sayac[j] == 1 and j in mesaj_kokleri}) for k in jetonlar]
    if not puanlar or max(puanlar) == 0 or puanlar.count(max(puanlar)) > 1:
        return None
    return hedefler[puanlar.index(max(puanlar))]


def mesaj_isle(text):
    """True: mesaj yıllık hedef akışında işlendi (diğer işleyiciler çalıştırılmamalı)."""
    k = text.replace("İ", "i").replace("I", "ı").lower().strip()

    bekleyen = _not_bekleyen_oku()
    if bekleyen:
        set_deger("yillik_not_bekleyen", "")
        if k in ("vazgeç", "vazgec", "iptal"):
            send_message("Tamam, not eklemedim.")
            return True
        d = not_ekle(bekleyen["h"], text)
        send_message(f"📝 Not eklendi: {d['Başlık']}" if d else "Hedefi bulamadım, not eklenemedi.")
        return True

    if re.match(r"^/?hedefler\b", k) or re.search(r"\b(yıllık|yillik)\s+hedef", k):
        if not any(s in k for s in _DURUM_KELIMELERI) and not re.search(r"\bnot\b", k):
            liste_goster()
            return True

    if "hedef" not in k:
        return False

    durum = next((v for s, v in _DURUM_KELIMELERI.items() if re.search(rf"\b{s}\b", k)), None)
    not_m = re.search(r"\bnot\w*\s*(?:ekle)?\s*[:：-]\s*(.+)$", text, re.I | re.S) \
        or re.search(r"^(.+?)\s+notu(?:nu)?\s+ekle\b", text, re.I | re.S)
    if not durum and not not_m:
        return False

    hedefler = hedefleri_oku(canli=False)
    if not_m:
        ana = text[: not_m.start()] if not_m.re.pattern.startswith(r"\bnot") else text
        d = _hedef_esle(ana, hedefler)
        if not d:
            if "yıllık" in k or "yillik" in k:
                send_message("Hangi hedef için not? “yıllık hedeflerim” yazıp seçebilirsin.")
                return True
            return False  # haftalık/günlük hedef notu olabilir: diğer işleyicilere bırak
        notmetni = not_m.group(1).strip()
        not_ekle(d["HedefID"], notmetni)
        send_message(f"📝 Not eklendi: {d['Başlık']}")
        return True
    d = _hedef_esle(k, hedefler)
    if not d:
        return False  # emin değil: başka işleyicilere bırak
    if durum in ("Tamamlandı", "Yapılmadı"):
        kod = "t" if durum == "Tamamlandı" else "y"
        callback_isle(f"yh_c_{d['HedefID']}_{kod}")
    else:
        durum_ayarla(d["HedefID"], durum)
        send_message(_donustur_durum_mesaji(d, durum))
    return True


# ───────────────────────── Proaktif: kontrol ayları + yıl sonu ─────────────────────────

def _kontrol_tamam():
    guvenli_append_row(_olay_ws(), [f"GENEL-{_simdi():%Y%m%d%H%M%S}", "GENEL", _zaman(), "kontrol",
                                    "Kontrol yapıldı", "", "", "", "telegram"])
    send_message("✅ Kontrol kaydedildi. Bir sonraki kontrol ay başında.")


def _kontrol_kontrol(simdi):
    """Şubat/Nisan/Haziran/Ağustos/Ekim/Aralık başında (ayın ilk 7 günü, 10:00'dan sonra) bir kez."""
    if simdi.month not in KONTROL_AYLARI or simdi.day > 7 or simdi.hour < 10:
        return
    anahtar = f"{simdi:%Y-%m}"
    if get_deger("yillik_kontrol_gonderilen") == anahtar:
        return
    tohumla(simdi.year)
    hedefler = hedefleri_oku(simdi.year)
    if not hedefler:
        return
    metin = (f"🗓 {AY_ADLARI[simdi.month]} kontrolü: yıllık hedeflerin\n\n"
             + "\n".join(_ozet_satiri(d) for d in hedefler) + "\n\nGüncellemek istediğin var mı?")
    send_message(metin, [[{"text": "Hedefleri aç", "callback_data": "yh_l"},
                          {"text": "✅ Güncel, devam", "callback_data": "yh_k"}]])
    set_deger("yillik_kontrol_gonderilen", anahtar)


def _acik_hedefler(yil):
    return [d for d in hedefleri_oku(yil, canli=False) if d["Durum"] in ACIK]


def _yilsonu_sor(simdi, tekrar=False):
    yil = simdi.year
    acik = _acik_hedefler(yil)
    if not acik:
        return False
    giris = "Yılın son günü 🎆" if not tekrar else "Hatırlatma: yıl bitmeden"
    metin = (f"{giris} — {yil} hedeflerinden {len(acik)} tanesi hâlâ açık:\n\n"
             + "\n".join(_ozet_satiri(d) for d in acik)
             + "\n\nHer biri için sonucu seç, sonra yılın değerlendirmesini hazırlayayım.")
    butonlar = []
    for d in acik:
        hid = d["HedefID"]
        butonlar.append([{"text": f"✅ {_kisa(d['Başlık'], 20)}", "callback_data": f"yh_y_{hid}_t"},
                         {"text": f"❌ {_kisa(d['Başlık'], 20)}", "callback_data": f"yh_y_{hid}_y"}])
    send_message(metin, butonlar)
    return True


def _yilsonu_kontrol(simdi):
    if not (simdi.month == 12 and simdi.day == 31):
        return
    yil = simdi.year
    asama = get_deger("yillik_yilsonu_asama")  # "<yıl>:<0|1|2|3>"
    kayit = int(asama.split(":")[1]) if asama.startswith(f"{yil}:") else 0
    tohumla(yil)
    if simdi.hour >= 10 and kayit < 1:
        if _yilsonu_sor(simdi):
            set_deger("yillik_yilsonu_asama", f"{yil}:1")
        else:
            _degerlendirme_gonder(yil)
            set_deger("yillik_yilsonu_asama", f"{yil}:3")
        return
    if simdi.hour >= 20 and kayit < 2:
        if _yilsonu_sor(simdi, tekrar=True):
            pass
        set_deger("yillik_yilsonu_asama", f"{yil}:2")
        return
    if simdi.hour >= 23 and simdi.minute >= 15 and kayit < 3:
        _degerlendirme_gonder(yil, zorunlu=True)
        set_deger("yillik_yilsonu_asama", f"{yil}:3")


def _yilsonu_devam_et():
    """Kapatma sonrası: yıl sonu penceresindeysek ve açık kalmadıysa değerlendirmeyi gönder."""
    simdi = _simdi()
    if not (simdi.month == 12 and simdi.day == 31):
        return
    yil = simdi.year
    if _acik_hedefler(yil):
        return
    asama = get_deger("yillik_yilsonu_asama")
    if asama == f"{yil}:3":
        return
    _degerlendirme_gonder(yil)
    set_deger("yillik_yilsonu_asama", f"{yil}:3")


# ───────────────────────── Yıl sonu değerlendirmesi ─────────────────────────

def olgular(yil):
    """Değerlendirmenin dayanağı: yalnızca kayıtlı gerçekler (kodla hesaplanmış), SLM'e verilir."""
    hedefler = hedefleri_oku(yil)
    olaylar = olaylari_oku()
    satirlar, sayac = [], {d: 0 for d in DURUMLAR}
    sonuc_sozu = {"Tamamlandı": "TAMAMLANDI", "Yapılmadı": "YAPILAMADI",
                  "İşleniyor": "KARAR VERİLMEDİ (üzerinde çalışılıyordu)", "Bekliyor": "KARAR VERİLMEDİ (hiç başlanmamış görünüyor)"}
    for d in hedefler:
        sayac[d["Durum"]] += 1
        notlar = [o for o in olaylar if o["HedefID"] == d["HedefID"] and o["Tür"] == "not"]
        s = f"- Hedef: {d['Başlık']} ({d['Not']}). SONUÇ: {sonuc_sozu[d['Durum']]}."
        if d["hedef"] is not None:
            oran = round((d["mevcut"] or 0) / d["hedef"] * 100) if d["hedef"] else 0
            s += f" Sayısal durum: hedefin %{oran}'ine ulaşıldı ({d['mevcut'] or 0:g}/{d['hedef']:g} {d.get('Birim', '')})."
            t = tempo(d, datetime.date(yil, 12, 31))
            if t:
                s += f" Yıl boyu tempo etiketi: {t['etiket']}."
        s += f" Kayıtlı not sayısı: {len(notlar)}."
        if notlar:
            s += " Son notlar: " + " | ".join(n["Metin"] for n in notlar[-3:])
        satirlar.append(s)
    return hedefler, sayac, "\n".join(satirlar)


_SAYI_RE = re.compile(r"\d+(?:[.,]\d+)?")


def _sayilar_tutarli(yorum, olgu_metni):
    """SLM'in yazdığı her sayı olgularda geçmeli (uydurma sayıya karşı)."""
    izinli = set(_SAYI_RE.findall(olgu_metni))
    return all(s in izinli for s in _SAYI_RE.findall(yorum))


def _hedef_degerlendirme_satiri(d, notlar, yil):
    """Kodla üretilen, olgulara birebir bağlı hedef değerlendirmesi (SLM yok)."""
    sayisal = ""
    t = None
    if d["hedef"] is not None:
        oran = round((d["mevcut"] or 0) / d["hedef"] * 100) if d["hedef"] else 0
        sayisal = f" (hedefin %{oran}'i: {d['mevcut'] or 0:g}/{d['hedef']:g} {d.get('Birim', '')})".replace(" )", ")")
        t = tempo(d, datetime.date(yil, 12, 31))
    son_not = f' Son not: “{notlar[-1]["Metin"]}”' if notlar else " Hiç not düşülmemiş."
    if d["Durum"] == "Tamamlandı":
        return f"✅ {d['Başlık']}: tamamlandı{sayisal}." + (f" {len(notlar)} not kayıtlı." if notlar else "")
    if d["Durum"] == "Yapılmadı":
        tempo_notu = f" Yıl boyu tempo: {t['etiket']}." if t else ""
        return f"❌ {d['Başlık']}: yapılamadı{sayisal}.{tempo_notu}{son_not}"
    durum = "üzerinde çalışılıyordu" if d["Durum"] == "İşleniyor" else "hiç başlanmamış görünüyor"
    return f"⏳ {d['Başlık']}: karar verilmedi ({durum}){sayisal}. Tamamlandı mı, yapılamadı mı?"


_YASAK_OVGU = re.compile(r"harika|mükemmel|muhteşem|tebrik|çok iyi|oldukça iyi|iyi bir ilerleme|başarı", re.I)


def degerlendirme_metni(yil):
    hedefler, sayac, olgu = olgular(yil)
    olaylar = olaylari_oku()
    toplam = len(hedefler)
    acik = sayac["Bekliyor"] + sayac["İşleniyor"]
    ozet = (f"🎆 {yil} yıl sonu değerlendirmesi\n\n"
            f"Tamamlanan: {sayac['Tamamlandı']}/{toplam} · Yapılamayan: {sayac['Yapılmadı']}"
            + (f" · Karar verilmeyen: {acik}" if acik else ""))
    satirlar = []
    for d in hedefler:
        notlar = [o for o in olaylar if o["HedefID"] == d["HedefID"] and o["Tür"] == "not"]
        satirlar.append(_hedef_degerlendirme_satiri(d, notlar, yil))
    ayrintilar = "\n".join(satirlar)
    yorum = ""
    try:
        prompt = (
            "Kullanıcıya (Ediz) 'sen' diye hitap eden dürüst bir yıl sonu koçusun. Aşağıdaki OLGULARA dayanarak "
            "Türkçe, EN FAZLA 3 cümlelik genel bir gözlem yaz: örüntü ne (ör. hangi tür hedefler tamamlandı, "
            "hangileri yapılamadı) ve gelecek yıl için tek bir somut soru.\n"
            "KURALLAR: Yalnızca olgularda yazanı kullan; olmayan sayı/olay/neden uydurma. 'Geride' tempo varsa "
            "bunu yumuşatma. Övgü sözcükleri (harika, mükemmel, tebrik, başarı), klişe motivasyon, emoji ve tavsiye listesi yok. "
            "Hedef adlarını kendi cümlende çevirmeden aynen yaz.\n\n"
            f"OLGULAR ({yil}):\n{olgu}\n\nGÖZLEM:"
        )
        izinli = f"{olgu} {ozet} {ayrintilar} {yil} {yil + 1}"
        # Filtre aynı; reddedilirse bir kez de büyük modelle denenir. Loga yalnız NEDEN yazılır.
        for model in (SLM_MODEL, SLM_MODEL_KALITELI):
            aday = slm_sorgula(prompt, sicaklik=0.2, zaman_asimi=300, model=model).strip()
            neden = ("boş" if not aday else "övgü sözcüğü" if _YASAK_OVGU.search(aday)
                     else "olgularda olmayan sayı" if not _sayilar_tutarli(aday, izinli) else "")
            if not neden:
                yorum = aday
                break
            print(f"[yillik] SLM gözlemi reddedildi ({model}): {neden}")
    except Exception as e:  # noqa: BLE001
        print(f"[yillik] SLM yorumu üretilemedi: {type(e).__name__}")
    metin = ozet + "\n\n" + ayrintilar
    if yorum:
        metin += "\n\n💬 Genel gözlem:\n" + yorum
    if sayac["Yapılmadı"] or acik:
        metin += f"\n\nTamamlanamayanları {yil + 1} yılına taşımak ister misin? (Karar verilmeyenleri önce işaretle.)"
    else:
        metin += f"\n\n{yil + 1} için hedef eklemek istersen bana yaz, birlikte kuralım."
    return metin, yorum


def tasi(yil):
    """Yapılmadı hedefleri yil+1'e Bekliyor olarak kopyalar (bir kez)."""
    if get_deger(f"yillik_tasindi_{yil}") == "1":
        return 0
    ws = _hedef_ws()
    simdi = _zaman()
    kaynak = [d for d in hedefleri_oku(yil, canli=False) if d["Durum"] == "Yapılmadı"]
    sira = len(hedefleri_oku(yil + 1, canli=False))
    for d in kaynak:
        sira += 1
        guvenli_append_row(ws, [
            f"{yil + 1}-{sira:02d}", yil + 1, sira, d["Başlık"], d["Not"], "Bekliyor",
            "" if d["hedef"] is None else d["hedef"], d.get("Birim", ""),
            "" if d["baslangic"] is None else d["baslangic"], "" if d["hedef"] is None else 0,
            d["Kaynak"], d.get("Kaynak Ayarı", ""), d["Tempo Modu"], simdi, simdi, ""])
    set_deger(f"yillik_tasindi_{yil}", "1")
    return len(kaynak)


def _degerlendirme_gonder(yil, zorunlu=False):
    metin, yorum = degerlendirme_metni(yil)
    butonlar = [[{"text": f"📤 Yapılamayanları {yil + 1} yılına taşı", "callback_data": f"yh_t_{yil}"}]] \
        if any(d["Durum"] == "Yapılmadı" for d in hedefleri_oku(yil, canli=False)) else None
    send_message(metin, butonlar)
    try:
        guvenli_append_row(_koc_ws(), [f"{yil}-YS", _zaman(), metin])
    except Exception as e:  # noqa: BLE001
        print(f"[yillik] değerlendirme kaydedilemedi: {type(e).__name__}")


def yillik_kontrol():
    """15 dakikalık akıştan çağrılır (takvim_kontrol içinden)."""
    simdi = _simdi()
    for fn in (_kontrol_kontrol, _yilsonu_kontrol):
        try:
            fn(simdi)
        except Exception as e:  # noqa: BLE001 - yıllık hedef hatası diğer bildirimleri bozmasın
            print(f"[yillik] {fn.__name__} başarısız: {type(e).__name__}")
            _hata_bildir(fn.__name__, simdi)


def _hata_bildir(ad, simdi):
    """Sessiz kalmasın: günde bir kez Telegram'a uyarı (akış 15 dk sonra yeniden dener)."""
    anahtar, bugun = f"yillik_hata_{ad}", f"{simdi:%Y-%m-%d}"
    try:
        if get_deger(anahtar) == bugun:
            return
    except Exception:  # noqa: BLE001 - Sheets okunamıyorsa yine de uyar
        pass
    try:
        send_message("⚠️ Yıllık hedef kontrolü hata verdi, 15 dakika sonra yeniden denenecek. "
                     "Mesaj gelmezse Claude'a haber ver.")
        set_deger(anahtar, bugun)
    except Exception as e:  # noqa: BLE001
        print(f"[yillik] hata uyarısı tamamlanamadı: {type(e).__name__}")


# ───────────────────────── Panel verisi ─────────────────────────

def panel_verisi(yil=None, tohum=True):
    """tohum=False: salt-okunur okuma (geçmiş yıllar için; o yıla hedef YAZMAZ)."""
    yil = yil or _simdi().year
    if tohum:
        tohumla(yil)
    hedefler = hedefleri_oku(yil)
    olaylar = olaylari_oku()
    bugun = _simdi().date()
    ozet = {"tamamlandi": 0, "isleniyor": 0, "bekliyor": 0, "yapilmadi": 0}
    anahtar = {"Tamamlandı": "tamamlandi", "İşleniyor": "isleniyor", "Bekliyor": "bekliyor", "Yapılmadı": "yapilmadi"}
    cikti = []
    for d in hedefler:
        ozet[anahtar[d["Durum"]]] += 1
        o = [x for x in olaylar if x["HedefID"] == d["HedefID"]]
        h = {"id": d["HedefID"], "baslik": d["Başlık"], "not": d["Not"], "durum": d["Durum"]}
        if d.get("Kaynak Ayarı") == "notion_kitap_sayisi":
            try:
                from notion_kitap import kitaplar
                liste = kitaplar(yil)
                if liste is not None:
                    h["kitaplar"] = liste
            except Exception as e:  # noqa: BLE001 - kitap listesi yoksa kart yine çizilir
                print(f"[yillik] kitap listesi okunamadı: {type(e).__name__}")
        if d["hedef"] is not None:
            h.update({"hedef": d["hedef"], "birim": d.get("Birim", ""), "mevcut": d["mevcut"] or 0,
                      "ilerleme": round(min(1.0, (d["mevcut"] or 0) / d["hedef"]), 3) if d["hedef"] else 0})
            t = tempo(d, bugun)
            if t:
                h["tempo"] = t
        notlar = [x for x in o if x["Tür"] == "not"]
        if notlar:
            h["sonNot"] = {"zaman": notlar[-1]["Zaman"], "metin": notlar[-1]["Metin"]}
        h["olaylar"] = [{
            "zaman": x["Zaman"], "tur": x["Tür"], "metin": x["Metin"], "durumAni": x["Durum Anı"],
            **({"kaynakDegeriAni": _sayi(x["Kaynak Değeri Anı"])} if _sayi(x["Kaynak Değeri Anı"]) is not None else {}),
            **({"tempoAni": x["Tempo Anı"]} if x["Tempo Anı"] else {}),
        } for x in o][-200:]
        cikti.append(h)

    # kontrol şeridi: ayın penceresinde GENEL "kontrol" olayı var mı?
    genel = [x["Zaman"][:10] for x in olaylar if x["HedefID"] == "GENEL" and x["Tür"] == "kontrol"]
    durumlar = []
    # Takip sisteminin başladığı gün: daha önce kapanmış kontrol pencereleri "kaçırılmış" sayılmaz.
    olusturma = [str(r.get("Oluşturma", ""))[:10] for r in _hedef_ws().get_all_records()]
    baslangic = min([z for z in olusturma if z], default="")
    for i, ay in enumerate(KONTROL_AYLARI):
        bas = datetime.date(yil, ay, 1)
        son = datetime.date(yil, KONTROL_AYLARI[i + 1], 1) if i + 1 < len(KONTROL_AYLARI) else datetime.date(yil + 1, 1, 1)
        if any(bas.isoformat() <= z < son.isoformat() for z in genel):
            durumlar.append("yapildi")
        elif baslangic > datetime.date(yil, ay, 7).isoformat():
            durumlar.append("yok")  # soru ayın 1-7'sinde sorulur; o sırada sistem yoktu
        elif bugun >= son:
            durumlar.append("yapilmadi")
        else:
            durumlar.append("bekliyor")
    koc = []
    try:
        for r in _koc_ws().get_all_records()[-8:]:
            koc.append({"donem": r.get("Dönem", ""), "zaman": r.get("Zaman", ""), "metin": r.get("Metin", "")})
    except Exception:  # noqa: BLE001
        pass
    tum_yillar = sorted({int(_sayi(r.get("Yıl")) or 0) for r in _hedef_ws().get_all_records()} - {0}) or [yil]
    return {"yil": yil, "yillar": tum_yillar, "ozet": ozet,
            "kontrol": {"aylar": [AY_ADLARI[a] for a in KONTROL_AYLARI], "durum": durumlar},
            "hedefler": cikti, "koc": koc}
