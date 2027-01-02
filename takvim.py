"""Google Takvim entegrasyonu.

Servis hesabı (verimlilik-bot) kullanıcının takvimine "etkinliklerde
değişiklik yapma" yetkisiyle paylaşıldı; Sheets ile aynı
service_account.json kullanılıyor, ayrı token gerekmiyor.

Sağladıkları:
  - takvim_kontrol(): 15 dakikada bir çalışır (aforizma.yml). İki iş yapar:
      * bildirim_kontrol(): etkinliğin KENDİ Google hatırlatmalarına (1 hafta
        önce, 1 gün önce, 30 dk önce... ne ayarlandıysa) göre bildirim atar;
        etkinlik günü hiç bildirim gelmeyecekse o gün ayrıca bir hatırlatma.
        Aynı etkinlik için aynı gün EN FAZLA BİR bildirim.
      * aksam_ozeti_kontrol(): 23:00'ten sonra, günde bir kez, yarının takvimi.
  - takvim_sorgu_cevapla(): "bugün/yarın/cuma/bu hafta/15 aralık takvimimde ne
    var" gibi sorgular (günlük görev/haftalık hedef/rutin sorgularından AYRI).
  - takvime ekleme: "takvime ekle: yarın 14:00 toplantı" -> önce onay sorulur.
Hiçbir fonksiyon çağıranı çökertmez: takvim hatası Poke'un geri kalanını
(rutin/görev akışı) asla etkilememeli.
"""
import datetime
import json
import os
import re
import secrets

from common import CREDENTIALS_FILE, TR_TZ, get_deger, set_deger
from common import send_message as _send


def send_message(text, buttons=None):
    # NOT: repo/Actions logları herkese açık - mesaj içeriği (etkinlik başlıkları) loga YAZILMAZ
    print(f"[takvim] mesaj gönderiliyor ({len(text)} karakter)")
    _send(text, buttons)


TAKVIM_ID = os.environ.get("TAKVIM_ID") or "ediz.kacmaz19@gmail.com"
SCOPE = "https://www.googleapis.com/auth/calendar"  # Görevler ayrı: OAuth (aşağıda)
# Etkinlik "varsayılan hatırlatma kullan" diyorsa gerçek değer sahibin takvim
# ayarında (30 dk popup); paylaşılan bir hesap bunu API'den göremiyor.
VARSAYILAN_HATIRLATMA_DK = int(os.environ.get("TAKVIM_VARSAYILAN_DK", "30"))
GUNUN_HATIRLATMA_SAATI = 8      # etkinlik günü hiç bildirim yoksa en erken bu saatte
BILDIRIM_GECIKME_TOLERANSI = datetime.timedelta(hours=12)  # GitHub cron kayması için
AKSAM_OZETI_SAATI = 23
_API = "https://www.googleapis.com/calendar/v3/calendars/{}/events"
GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
AYLAR = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7,
         "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12}


# ───────────────────────── API katmanı ─────────────────────────

def _oturum():
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.service_account import Credentials

    return AuthorizedSession(Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=[SCOPE]))


def _ayristir(ev):
    """API olayını sade sözlüğe çevirir; iptal/reddedilmiş olayı None yapar."""
    if ev.get("status") == "cancelled":
        return None
    for k in ev.get("attendees", []):
        if k.get("self") and k.get("responseStatus") == "declined":
            return None
    bas, bit = ev.get("start", {}), ev.get("end", {})
    if "dateTime" in bas:
        b = datetime.datetime.fromisoformat(bas["dateTime"]).astimezone(TR_TZ)
        e = datetime.datetime.fromisoformat(bit["dateTime"]).astimezone(TR_TZ) if "dateTime" in bit else b
        tum_gun = False
    elif "date" in bas:
        b = datetime.datetime.combine(datetime.date.fromisoformat(bas["date"]), datetime.time(), TR_TZ)
        e = datetime.datetime.combine(datetime.date.fromisoformat(bit.get("date", bas["date"])), datetime.time(), TR_TZ)
        tum_gun = True
    else:
        return None
    rem = ev.get("reminders") or {}
    if rem.get("useDefault"):
        # Tüm gün olaylarının varsayılanı ayrı bir ayar ve görünmüyor -> hatırlatma yok sayılır
        hatirlatmalar = [] if tum_gun else [VARSAYILAN_HATIRLATMA_DK]
    else:
        hatirlatmalar = [int(o["minutes"]) for o in rem.get("overrides", []) if "minutes" in o]
    return {
        "id": ev.get("id", ""),
        "baslik": (ev.get("summary") or "(başlıksız)").strip(),
        "baslangic": b,
        "bitis": e,
        "tum_gun": tum_gun,
        "hatirlatmalar": hatirlatmalar,
    }


def etkinlikleri_getir(baslangic, bitis):
    """[baslangic, bitis) aralığındaki olaylar (tekrarlayanlar açılmış, sıralı)."""
    oturum = _oturum()
    sonuc, sayfa = [], None
    for _ in range(4):
        params = {
            "timeMin": baslangic.isoformat(),
            "timeMax": bitis.isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "eventTypes": "default",
            "maxResults": 250,
            "fields": "nextPageToken,items(id,status,summary,start,end,attendees(self,responseStatus),reminders)",
        }
        if sayfa:
            params["pageToken"] = sayfa
        r = oturum.get(_API.format(TAKVIM_ID), params=params, timeout=30)
        r.raise_for_status()
        veri = r.json()
        sonuc += [x for x in (_ayristir(e) for e in veri.get("items", [])) if x]
        sayfa = veri.get("nextPageToken")
        if not sayfa:
            break
    sonuc.sort(key=lambda x: (x["baslangic"], not x["tum_gun"]))
    return sonuc


def etkinlik_ekle(baslik, gun, saat=None, sure_dk=60, aciklama=""):
    """Takvime etkinlik yazar (saat None ise tüm gün; aciklama = not). Oluşan olayın id'sini döner."""
    if saat is None:
        govde = {"summary": baslik,
                 "start": {"date": gun.isoformat()},
                 "end": {"date": (gun + datetime.timedelta(days=1)).isoformat()}}
    else:
        b = datetime.datetime.combine(gun, saat, TR_TZ)
        govde = {"summary": baslik,
                 "start": {"dateTime": b.isoformat(), "timeZone": "Europe/Istanbul"},
                 "end": {"dateTime": (b + datetime.timedelta(minutes=sure_dk)).isoformat(), "timeZone": "Europe/Istanbul"}}
    govde["reminders"] = {"useDefault": True}
    if aciklama:
        govde["description"] = aciklama
    r = _oturum().post(_API.format(TAKVIM_ID), json=govde, timeout=30)
    r.raise_for_status()
    return r.json().get("id")


# ───────────────────────── Google Görevler (OAuth) ─────────────────────────
_TASKS_API = "https://tasks.googleapis.com/tasks/v1"
_tasks_anahtar = {}


def _tasks_oturum():
    """Görevler servis hesabıyla paylaşılamaz; kullanıcının OAuth yenileme jetonuyla (Durum sekmesi) erişilir."""
    import requests

    if "t" not in _tasks_anahtar:
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": os.environ["TASKS_CLIENT_ID"], "client_secret": os.environ["TASKS_CLIENT_SECRET"],
            "refresh_token": get_deger("tasks_refresh_token"), "grant_type": "refresh_token"}, timeout=30)
        r.raise_for_status()
        _tasks_anahtar["t"] = r.json()["access_token"]
    oturum = requests.Session()
    oturum.headers["Authorization"] = "Bearer " + _tasks_anahtar["t"]
    return oturum


def _gorev_ayristir(g, liste_ad):
    gun = None
    if g.get("due"):
        gun = datetime.date.fromisoformat(g["due"][:10])  # Görevler yalnızca gün tutar
    return {"id": g.get("id", ""), "baslik": (g.get("title") or "(başlıksız)").strip(), "gun": gun,
            "notlar": (g.get("notes") or "").strip(), "liste": liste_ad}


def gorevleri_getir():
    """Tüm listelerdeki TAMAMLANMAMIŞ görevler (vadesi olan ve olmayan)."""
    oturum = _tasks_oturum()
    r = oturum.get(_TASKS_API + "/users/@me/lists", params={"maxResults": 100}, timeout=30)
    r.raise_for_status()
    sonuc = []
    for liste in r.json().get("items", []):
        sayfa = None
        for _ in range(3):
            params = {"showCompleted": "false", "showHidden": "false", "maxResults": 100}
            if sayfa:
                params["pageToken"] = sayfa
            rr = oturum.get(f"{_TASKS_API}/lists/{liste['id']}/tasks", params=params, timeout=30)
            rr.raise_for_status()
            v = rr.json()
            sonuc += [_gorev_ayristir(g, liste.get("title", "")) for g in v.get("items", []) if g.get("status") != "completed"]
            sayfa = v.get("nextPageToken")
            if not sayfa:
                break
    sonuc.sort(key=lambda x: (x["gun"] is None, x["gun"] or datetime.date.max, x["baslik"]))
    return sonuc


def gorev_ekle(baslik, gun=None, notlar=""):
    """Varsayılan listeye görev yazar (Görevler saat tutmaz; yalnızca gün)."""
    govde = {"title": baslik}
    if gun:
        govde["due"] = gun.isoformat() + "T00:00:00.000Z"
    if notlar:
        govde["notes"] = notlar
    r = _tasks_oturum().post(_TASKS_API + "/lists/@default/tasks", json=govde, timeout=30)
    r.raise_for_status()
    return r.json().get("id")


def _gorev_satiri(g, bugun=None):
    ek = ""
    if g["gun"] and bugun and g["gun"] < bugun:
        ek = f" ⚠️ {g['gun']:%d.%m} (gecikmiş)"
    elif g["gun"]:
        ek = f" ({g['gun']:%d.%m})"
    return f"• ☐ {g['baslik']}{ek}"


# ───────────────────────── Biçimleme ─────────────────────────

def _satir(ev):
    if ev["tum_gun"]:
        return f"• Tüm gün — {ev['baslik']}"
    return f"• {ev['baslangic']:%H:%M}–{ev['bitis']:%H:%M} — {ev['baslik']}"


def _gun_etiketi(gun, bugun):
    ad = f"{gun:%d.%m} {GUN_ADLARI[gun.weekday()]}"
    fark = (gun - bugun).days
    return {0: f"Bugün, {ad}", 1: f"Yarın, {ad}"}.get(fark, ad)


def _gruplu_metin(evler, baslik, bugun):
    satirlar, son = [], None
    for e in evler:
        g = e["baslangic"].date()
        if g != son:
            satirlar.append(f"\n{_gun_etiketi(g, bugun)}")
            son = g
        satirlar.append(_satir(e))
    return baslik + "\n".join(satirlar)


def gun_metni(gun, etiket):
    b = datetime.datetime.combine(gun, datetime.time(), TR_TZ)
    evler = etkinlikleri_getir(b, b + datetime.timedelta(days=1))
    if not evler:
        return None
    return f"📅 {etiket} takvimin ({gun:%d.%m} {GUN_ADLARI[gun.weekday()]}):\n" + "\n".join(_satir(e) for e in evler)


# ───────────────────────── Bildirimler ─────────────────────────

def _bildirim_metni(e, simdi):
    bugun = simdi.date()
    gun = e["baslangic"].date()
    fark_gun = (gun - bugun).days
    if e["tum_gun"]:
        ne_zaman = "Bugün" if fark_gun == 0 else ("Yarın" if fark_gun == 1 else f"{fark_gun} gün sonra, {gun:%d.%m} {GUN_ADLARI[gun.weekday()]}")
        return f"🔔 {ne_zaman}: {e['baslik']} (tüm gün)"
    saat = f"{e['baslangic']:%H:%M}–{e['bitis']:%H:%M}"
    kalan_dk = (e["baslangic"] - simdi).total_seconds() / 60
    if fark_gun == 0 and kalan_dk <= 90:
        return f"⏰ {max(1, round(kalan_dk))} dk sonra: {e['baslik']} ({saat})"
    if fark_gun == 0:
        return f"🔔 Bugün {saat}: {e['baslik']}"
    if fark_gun == 1:
        return f"🔔 Yarın {saat}: {e['baslik']}"
    return f"🔔 {fark_gun} gün sonra, {gun:%d.%m} {GUN_ADLARI[gun.weekday()]} {saat}: {e['baslik']}"


def _gun_icin_hatirlatma_zamani(e):
    """Etkinlik gününde kendi hatırlatması olmayan etkinlik için ek hatırlatma zamanı."""
    gun_basi = datetime.datetime.combine(e["baslangic"].date(), datetime.time(GUNUN_HATIRLATMA_SAATI), TR_TZ)
    if e["tum_gun"]:
        return gun_basi
    z = max(e["baslangic"] - datetime.timedelta(hours=1), gun_basi)
    if z >= e["baslangic"]:
        z = e["baslangic"] - datetime.timedelta(minutes=15)
    return z


def bildirim_planla(e, simdi, bugun_gonderilmis):
    """Saf mantık (test edilebilir): bu etkinlik için ŞİMDİ bildirim gerekir mi?
    True/False döner. bugun_gonderilmis: etkinlik için bugün zaten bildirim atıldı mı."""
    if bugun_gonderilmis:
        return False  # aynı gün aynı etkinlik için ikinci bildirim yok
    bugun = simdi.date()
    if e["tum_gun"]:
        henuz_gecerli = e["baslangic"].date() >= bugun and simdi.hour < 20
    else:
        henuz_gecerli = e["baslangic"] > simdi
    if not henuz_gecerli:
        return False
    kendi = [e["baslangic"] - datetime.timedelta(minutes=m) for m in e["hatirlatmalar"]]
    # 1) Etkinliğin kendi hatırlatmalarından biri zamanı gelmiş (ve çok eskimemiş)
    if any(f <= simdi <= f + BILDIRIM_GECIKME_TOLERANSI for f in kendi):
        return True
    # 2) Etkinlik bugün ve kendi hatırlatmaları bugüne denk gelmiyorsa -> gün hatırlatması
    if e["baslangic"].date() == bugun and not any(f.date() == bugun for f in kendi):
        return _gun_icin_hatirlatma_zamani(e) <= simdi
    return False


def _kayitlari_oku():
    kayit = {}
    for parca in get_deger("takvim_bildirilen").split("|"):
        if "=" in parca:
            k, t = parca.rsplit("=", 1)
            kayit[k] = t
    return kayit


def bildirim_kontrol(simdi=None):
    simdi = simdi or datetime.datetime.now(TR_TZ)
    bugun_s = simdi.strftime("%Y%m%d")
    evler = etkinlikleri_getir(simdi.replace(hour=0, minute=0, second=0, microsecond=0),
                               simdi + datetime.timedelta(days=36))
    kayit = _kayitlari_oku()
    degisti = False
    for e in evler:
        anahtar = f"{e['id']}@{e['baslangic']:%Y%m%dT%H%M}"
        if not bildirim_planla(e, simdi, kayit.get(anahtar) == bugun_s):
            continue
        send_message(_bildirim_metni(e, simdi))
        kayit[anahtar] = bugun_s
        degisti = True
    if degisti:
        son = list(kayit.items())[-80:]
        set_deger("takvim_bildirilen", "|".join(f"{k}={t}" for k, t in son))


def aksam_ozeti_kontrol(simdi=None):
    """23:00'ten sonra günde bir kez yarının takvimi (etkinlik yoksa sessiz)."""
    simdi = simdi or datetime.datetime.now(TR_TZ)
    if simdi.hour < AKSAM_OZETI_SAATI:
        return
    bugun_s = simdi.strftime("%Y-%m-%d")
    if get_deger("takvim_ozet_tarihi") == bugun_s:
        return
    yarin = simdi.date() + datetime.timedelta(days=1)
    parcalar = []
    metin = gun_metni(yarin, "Yarınki")
    if metin:
        parcalar.append(metin)
    try:
        gorevler = [g for g in gorevleri_getir() if g["gun"] == yarin]
        if gorevler:
            parcalar.append("✅ Yarın vadesi gelen Google görevlerin:\n" + "\n".join(_gorev_satiri(g) for g in gorevler))
    except Exception as e:  # noqa: BLE001
        print(f"[takvim] görevler okunamadı: {e}")
    if parcalar:
        send_message("\n\n".join(parcalar))
    set_deger("takvim_ozet_tarihi", bugun_s)


def takvim_kontrol():
    fonksiyonlar = [bildirim_kontrol, aksam_ozeti_kontrol]
    try:
        from yillik import yillik_kontrol  # kontrol ayları + yıl sonu
        fonksiyonlar.append(yillik_kontrol)
    except Exception as e:  # noqa: BLE001 - modül hatası takvim bildirimlerini durdurmasın
        print(f"[takvim] yillik yüklenemedi: {type(e).__name__}")
    for fn in fonksiyonlar:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - takvim hatası akışı bozmasın
            print(f"[takvim] {fn.__name__} başarısız: {e}")


# ───────────────────────── Tarih/saat ayrıştırma ─────────────────────────

def _gun_adi_indeksi(k):
    for i, ad in enumerate(["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]):
        if re.search(rf"\b{ad}", k):
            return i
    return None


def tek_tarih_cikar(k, bugun):
    """Metindeki TEK tarihi (date) bulur; yoksa None."""
    if re.search(r"\b(öbür\s*gün|obur\s*gun|ertesi\s*gün|yarından\s*sonra)", k):
        return bugun + datetime.timedelta(days=2)
    if re.search(r"\byarın", k):
        return bugun + datetime.timedelta(days=1)
    if re.search(r"\bbugün", k):
        return bugun
    m = re.search(r"\b(\d{1,2})\s+(" + "|".join(AYLAR) + r")\w*(?:\s+(\d{4}))?", k)
    if m:
        try:
            yil = int(m.group(3)) if m.group(3) else bugun.year
            d = datetime.date(yil, AYLAR[m.group(2)], int(m.group(1)))
            if not m.group(3) and d < bugun - datetime.timedelta(days=30):
                d = d.replace(year=yil + 1)
            return d
        except ValueError:
            return None
    for m in re.finditer(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?\b", k):
        if not (1 <= int(m.group(2)) <= 12 and 1 <= int(m.group(1)) <= 31):
            continue  # "9.30" gibi saatler tarih değildir
        try:
            yil = bugun.year if not m.group(3) else (int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0))
            d = datetime.date(yil, int(m.group(2)), int(m.group(1)))
            if not m.group(3) and d < bugun - datetime.timedelta(days=30):
                d = d.replace(year=yil + 1)
            return d
        except ValueError:
            continue
    gi = _gun_adi_indeksi(k)
    if gi is not None:
        fark = (gi - bugun.weekday()) % 7
        if re.search(r"\b(haftaya|gelecek|önümüzdeki|sonraki)\b", k) and fark < 7:
            fark += 7 if fark == 0 or re.search(r"\bhaftaya", k) else 0
        return bugun + datetime.timedelta(days=fark)
    return None


def aralik_cikar(k, bugun):
    """Sorgu için (başlangıç_date, bitiş_date_dahil, etiket)."""
    pzt = bugun - datetime.timedelta(days=bugun.weekday())
    if re.search(r"\b(haftaya|gelecek\s+hafta|önümüzdeki\s+hafta|sonraki\s+hafta)\b", k) and _gun_adi_indeksi(k) is None:
        b = pzt + datetime.timedelta(days=7)
        return b, b + datetime.timedelta(days=6), "Gelecek haftanın"
    if re.search(r"\b(7\s*gün|yedi\s*gün|bir\s+hafta|önümüzdeki\s+günler)", k):
        return bugun, bugun + datetime.timedelta(days=6), "Önümüzdeki 7 günün"
    if re.search(r"\bbu\s+hafta|\bhafta", k) and _gun_adi_indeksi(k) is None:
        return bugun, pzt + datetime.timedelta(days=6), "Bu haftanın kalanının"
    if re.search(r"\bgelecek\s+ay|\bönümüzdeki\s+ay|\bsonraki\s+ay", k):
        s = (bugun.replace(day=1) + datetime.timedelta(days=32)).replace(day=1)
        return s, (s + datetime.timedelta(days=32)).replace(day=1) - datetime.timedelta(days=1), "Gelecek ayın"
    if re.search(r"\bbu\s+ay\b|\baylık", k):
        s2 = (bugun.replace(day=1) + datetime.timedelta(days=32)).replace(day=1)
        return bugun, s2 - datetime.timedelta(days=1), "Bu ayın kalanının"
    d = tek_tarih_cikar(k, bugun) or bugun
    etiket = {0: "Bugünkü", 1: "Yarınki"}.get((d - bugun).days, f"{d:%d.%m} {GUN_ADLARI[d.weekday()]} günündeki")
    return d, d, etiket


def saat_cikar(k):
    """Metinden saat (datetime.time) bulur; yoksa None. Tarihler (17.12.2026,
    15 aralık) saat sanılmaz; "9.30" gibi noktalı saat desteklenir."""
    k = re.sub(r"\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b", " ", k)
    k = re.sub(r"\b\d{1,2}\s+(" + "|".join(AYLAR) + r")\w*(\s+\d{4})?", " ", k)
    m = re.search(r"\bsaat\w*\s*(\d{1,2})(?:[.:]([0-5]\d))?\b", k) or re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", k)
    if not m:
        adaylar = re.findall(r"\b([01]?\d|2[0-3])\.([0-5]\d)\b", k)
        # noktalı aday aynı zamanda geçerli bir gün.ay ise (17.12) ve tek aday ise tarih say
        adaylar = [(h, mm) for h, mm in adaylar if not (1 <= int(mm) <= 12 and 1 <= int(h) <= 31) or len(adaylar) > 1]
        if not adaylar:
            return None
        m = re.match(r"(\d+)\D+(\d+)", f"{adaylar[-1][0]}.{adaylar[-1][1]}")
    h, mm = int(m.group(1)), int(m.group(2) or 0)
    if h > 23:
        return None
    return datetime.time(h, mm)


# ───────────────────────── Sorgular ─────────────────────────

_TAKVIM_KELIMESI = r"\b(takvim\w*|ajanda\w*|calend[ae]r\w*|kalend[ae]r\w*)"
_ETKINLIK_KELIMESI = r"\b(etkinlik\w*|toplantı\w*|randevu\w*)"
_EKLE_FIILI = r"\b(ekle\w*|yaz\b|yazar\w*|kaydet\w*|oluştur\w*|koy\b|koyar\w*)"
_DEGISTIR_FIILI = r"\b(sil\w*|iptal\w*|düzenle\w*|değiştir\w*|kaldır\w*)"
_AYRI_KATEGORI = r"\b(rutin\w*|hedef\w*|boşa\s+vakit)"


def _liste_mi(k):
    return len(re.findall(r"(?m)^\s*\d+[.)]", k)) >= 3


def _google_gorev_mu(k):
    """"google görevlerim / google tasks" -> yalnızca Google Görevler sorgusu."""
    return bool(re.search(r"\bgoogle\s*(görev\w*|tasks?)|\btasks\b", k))


def takvime_ekle_mi(k):
    # "günlük/bugünkü görev", "haftalık hedef/görev" diyorsa bu Poke'un kendi görev akışıdır; mesajın
    # içinde tesadüfen "takvim" geçse bile (ör. "günlük görevlere ekle: takvimi güncelle") takvime yönlenmez.
    if re.search(r"\b(günlük|bugünkü|haftalık)\s+(görev|hedef)|\b(görev|hedef)\w*\s+listem", k):
        return False
    if _liste_mi(k) or not re.search(_EKLE_FIILI, k):
        return False
    if re.search(_TAKVIM_KELIMESI, k):
        return True
    # "etkinlik ekle: yarın 14:00 toplantı" (takvim kelimesi geçmese de açık bir etkinlik ekleme komutu)
    bugun = datetime.datetime.now(TR_TZ).date()
    return bool(re.search(r"\betkinlik\w*\s*[:,]?\s*(ekle\b|ekler\w*|oluştur\b)|\b(ekle|oluştur)\s*[:,]?\s*etkinlik", k)) \
        and not re.search(_AYRI_KATEGORI, k) and "?" not in k \
        and (tek_tarih_cikar(k, bugun) is not None or saat_cikar(k) is not None)


def takvim_sorgu_mu(k):
    """Salt okunur takvim sorgusu mu? Günlük görev / haftalık hedef / rutin
    sorgularıyla karışmaması için: 'takvim/ajanda' kelimesi AÇIKÇA geçiyorsa
    takvimdir. 'etkinlik/toplantı/randevu' ise yalnızca görev/rutin/hedef
    kelimesi geçmiyorsa takvim sayılır; aksi halde eski sorgu yolları işler."""
    if _liste_mi(k) or re.search(_DEGISTIR_FIILI, k):
        return False
    if _google_gorev_mu(k):
        return not re.search(_EKLE_FIILI, k)
    if re.search(_TAKVIM_KELIMESI, k):
        return not re.search(_EKLE_FIILI, k)
    if re.search(_ETKINLIK_KELIMESI, k):
        return not re.search(_EKLE_FIILI, k) and not re.search(r"\bgörev\w*|" + _AYRI_KATEGORI, k)
    return False


def takvim_sorgu_cevapla(metin):
    k = metin.lower()
    bugun = datetime.datetime.now(TR_TZ).date()
    try:
        if _google_gorev_mu(k):
            gorevler = gorevleri_getir()
            if not gorevler:
                send_message("✅ Google Görevler'de açık görev görünmüyor.")
                return
            send_message("✅ Google Görevler (açık):\n" + "\n".join(_gorev_satiri(g, bugun) for g in gorevler[:30]))
            return
        b, s, etiket = aralik_cikar(k, bugun)
        bas = datetime.datetime.combine(b, datetime.time(), TR_TZ)
        bit = datetime.datetime.combine(s + datetime.timedelta(days=1), datetime.time(), TR_TZ)
        evler = etkinlikleri_getir(bas, bit)
        # Tüm gün ve çok günlü olaylar: sadece bu aralığa denk gelen günlerde başlayanlar listelensin
        evler = [e for e in evler if b <= e["baslangic"].date() <= s]
        gorevler = []
        try:
            # Bu aralıkta vadesi olanlar + (aralık bugünü içeriyorsa) gecikmiş olanlar
            gorevler = [g for g in gorevleri_getir() if g["gun"] and (b <= g["gun"] <= s or (b <= bugun <= s and g["gun"] < bugun))]
        except Exception as e:  # noqa: BLE001 - görev hatası takvim cevabını bozmasın
            print(f"[takvim] görevler okunamadı: {e}")
        ad = _aralik_adi(b, s, bugun)
        if not evler and not gorevler:
            send_message(f"📅 {ad} için takvimde etkinlik, Google Görevler'de vadesi gelen görev görünmüyor.")
            return
        parcalar = []
        if evler:
            if b == s:
                parcalar.append(f"📅 {ad} takvimin:\n" + "\n".join(_satir(e) for e in evler))
            else:
                parcalar.append(_gruplu_metin(evler, f"📅 {ad} takvimin:", bugun))
        else:
            parcalar.append(f"📅 {ad} için takvimde etkinlik görünmüyor.")
        if gorevler:
            parcalar.append("✅ Google görevlerin:\n" + "\n".join(_gorev_satiri(g, bugun) for g in gorevler))
        send_message("\n\n".join(parcalar))
    except Exception as e:  # noqa: BLE001
        print(f"[takvim] sorgu başarısız: {e}")
        send_message("Takvimine/görevlerine şu an ulaşamadım (erişim/izin sorunu olabilir). Biraz sonra tekrar dener misin?")


def _aralik_adi(b, s, bugun):
    if b == s:
        return {0: "Bugünkü", 1: "Yarınki"}.get((b - bugun).days, f"{b:%d.%m} {GUN_ADLARI[b.weekday()]} günkü")
    return f"{b:%d.%m}–{s:%d.%m} arasındaki"


# ───────────────────────── Takvime yazma (onaylı) ─────────────────────────

_NOT_KALIBI = re.compile(
    r"\b(?:not\s+olarak(?:\s+da)?|notu?\s*[:\-]|notlar[ıi]?\s*[:\-]|açıklama\s+olarak(?:\s+da)?|açıklama\w*\s*[:\-])\s*(.+)$",
    re.I | re.S)


def not_ayir(metin):
    """"... not olarak da şunu yaz: X" -> (ana metin, "X"). Not yoksa (metin, "")."""
    m = _NOT_KALIBI.search(metin)
    if not m:
        return metin, ""
    n = re.sub(r"^(şunu|bunu|şöyle)\s*(yaz\w*|ekle\w*|koy\w*)?\s*[:\-]?\s*", "", m.group(1).strip(), flags=re.I)
    return metin[:m.start()].strip(), n.strip().strip('"“”').strip()


def _baslik_temizle(metin, saat_var):
    m = re.search(r'["“”]([^"“”]+)["“”]', metin)
    if m:
        return m.group(1).strip()
    t = metin
    t = re.sub(_TAKVIM_KELIMESI + r"\w*['’]?\w*", " ", t, flags=re.I)
    t = re.sub(_EKLE_FIILI, " ", t, flags=re.I)
    t = re.sub(r"\b(öbür\s*gün|ertesi\s*gün|yarından\s*sonra|yarın|bugün|haftaya|gelecek|önümüzdeki|sonraki)\b", " ", t, flags=re.I)
    t = re.sub(r"\b(\d{1,2})\s+(" + "|".join(AYLAR) + r")\w*(\s+\d{4})?", " ", t, flags=re.I)
    t = re.sub(r"\b\d{1,2}[./]\d{1,2}([./]\d{2,4})?\b", " ", t)
    t = re.sub(r"\bsaat\s*\d{1,2}([.:]\d{2})?\b|\b([01]?\d|2[0-3])[:.][0-5]\d\b", " ", t, flags=re.I)
    t = re.sub(r"\b(pazartesi|salı|çarşamba|perşembe|cumartesi|cuma|pazar)\w*(\s+günü)?\b", " ", t, flags=re.I)
    t = re.sub(r"\b(lütfen|ayrıca|olarak|görev\w*|etkinlik|google|şunu|bunu|de|da|için|şu|bir|tarih\w*|saat\w*)\b", " ", t, flags=re.I)
    t = re.sub(r"[:;,\-–—]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return (t[:1].upper() + t[1:]) if t else ""


def _bekleyen_sakla(v):
    """Her onay kendi anahtarında durur (eski mesajdaki düğme yeni eklemeyi onaylamasın, ikinci
    gönderim ilkini silmesin). "takvim_bekleyen" yalnız yazılı düzeltmeler için SONUNCUYU tutar."""
    ham = json.dumps(v)
    set_deger(f"takvim_b_{v['id']}", ham)
    set_deger("takvim_bekleyen", ham)


def _onay_goster(v):
    gun = datetime.date.fromisoformat(v["g"]) if v["g"] else None
    saat = datetime.time.fromisoformat(v["s"]) if v["s"] else None
    if v.get("t") == "g":
        zaman = f"{gun:%d.%m.%Y} {GUN_ADLARI[gun.weekday()]}" if gun else "(vadesiz)"
        baslik, ikon, nereye = "Google Görevler'e şunu ekleyeyim mi?", "✅", "görev"
    else:
        zaman = f"{gun:%d.%m.%Y} {GUN_ADLARI[gun.weekday()]} " + (
            f"{saat:%H:%M}–{(datetime.datetime.combine(gun, saat) + datetime.timedelta(hours=1)):%H:%M}" if saat else "(tüm gün)")
        baslik, ikon, nereye = "Takvimine şunu ekleyeyim mi?", "📅", "etkinlik"
    metin = f"{baslik}\n\n{ikon} {v['b']}\n🕒 {zaman}"
    if v.get("n"):
        metin += f"\n📝 {v['n']}"
    metin += '\n\n(Düzeltmek için yaz: "saati 10:30 yap" ya da "yarına al")'
    send_message(metin, buttons=[[{"text": "✅ Ekle", "callback_data": f"takvimekle_evet_{v['id']}"},
                                  {"text": "❌ Vazgeç", "callback_data": f"takvimekle_hayir_{v['id']}"}]])


def takvime_ekle_oner(metin):
    """Mesajı ayrıştırır, özeti gösterip ONAY ister (takvim dışarıya görünür bir yazma).
    Saat varsa takvim etkinliği; "görev" geçip saat yoksa Google Görevler. "not olarak ..." not/açıklama olur."""
    ana, notlar = not_ayir(metin)
    k = ana.lower()
    bugun = datetime.datetime.now(TR_TZ).date()
    gun = tek_tarih_cikar(k, bugun)
    saat = saat_cikar(k)
    gorev = bool(re.search(r"\bgörev\w*|\btask\w*", k)) and saat is None
    baslik = _baslik_temizle(ana, saat is not None)
    if gun is None and not gorev:
        send_message("Hangi güne ekleyeyim? Ör: \"takvime ekle: yarın 14:00 müşteri toplantısı\" (saat yoksa tüm gün olarak eklerim).")
        return
    if not baslik:
        send_message("Adını anlayamadım. Ör: \"takvime ekle: yarın 14:00 müşteri toplantısı, not olarak da sunumu getir\"")
        return
    v = {"b": baslik, "g": gun.isoformat() if gun else "", "s": saat.strftime("%H:%M") if saat else "",
         "t": "g" if gorev else "e", "n": notlar, "z": datetime.datetime.now(TR_TZ).isoformat(), "id": secrets.token_hex(3)}
    _bekleyen_sakla(v)
    _onay_goster(v)


def takvim_bekleyen_duzelt(metin):
    """Onay beklerken gelen kısa düzeltme ("saati 09:30 olarak ekle", "yarına al")
    bekleyen eklemeyi günceller ve onayı yeniden gösterir. İşlediyse True döner.
    Yalnızca taze (60 dk) bir bekleyen varsa ve mesaj kısa/liste değilse devreye girer."""
    k = metin.lower()
    if len(k) > 100 or _liste_mi(k):
        return False
    ham = get_deger("takvim_bekleyen")
    if not ham:
        return False
    try:
        v = json.loads(ham)
        if datetime.datetime.now(TR_TZ) - datetime.datetime.fromisoformat(v["z"]) > datetime.timedelta(minutes=60):
            return False
    except Exception:  # noqa: BLE001
        return False
    bugun = datetime.datetime.now(TR_TZ).date()
    saat = saat_cikar(k)
    gun = tek_tarih_cikar(k, bugun)
    # Tarih tek başına ("bugün çok yoruldum") düzeltme sayılmaz: açık bir değiştirme fiili şart
    gun_duzeltme = gun is not None and re.search(r"\b(al\b|alsana|yap\b|yapsana|olsun|ertele\w*|kaydır\w*|değiştir\w*|taşı\w*)", k)
    if saat is None and not gun_duzeltme:
        return False
    if not gun_duzeltme:
        gun = None
    if saat is not None:
        v["s"] = saat.strftime("%H:%M")
        if v.get("t") == "g":  # Görevler saat tutmaz -> takvim etkinliğine çevir
            v["t"] = "e"
            v["g"] = v["g"] or bugun.isoformat()
    if gun is not None:
        v["g"] = gun.isoformat()
    v.setdefault("id", secrets.token_hex(3))
    _bekleyen_sakla(v)
    _onay_goster(v)
    return True


def _bekleyen_al(kimlik):
    """Onaylanan/reddedilen eklemeyi alıp siler. kimlik yoksa: yalnız kimliksiz (eski sürümden kalan) kayıt."""
    son = get_deger("takvim_bekleyen")
    try:
        son_id = json.loads(son).get("id") if son else None
    except ValueError:
        son_id = None
    if not kimlik:
        if son_id:
            return ""
        set_deger("takvim_bekleyen", "")
        return son
    ham = get_deger(f"takvim_b_{kimlik}")
    if ham:
        set_deger(f"takvim_b_{kimlik}", "")
        if son_id == kimlik:
            set_deger("takvim_bekleyen", "")
    return ham


def takvime_ekle_onayla(kabul, kimlik=""):
    ham = _bekleyen_al(kimlik)
    if not ham:
        send_message("Bekleyen bir takvim eklemesi yok (zaten işlenmiş olabilir).")
        return
    if not kabul:
        send_message("Tamam, eklemedim.")
        return
    try:
        v = json.loads(ham)
        gun = datetime.date.fromisoformat(v["g"]) if v["g"] else None
        saat = datetime.time.fromisoformat(v["s"]) if v["s"] else None
        if v.get("t") == "g":
            gorev_ekle(v["b"], gun, v.get("n", ""))
            send_message(f"✅ Google Görevler'e eklendi: {v['b']}" + (f" — {gun:%d.%m}" if gun else ""))
        else:
            etkinlik_ekle(v["b"], gun, saat, aciklama=v.get("n", ""))
            send_message(f"✅ Takvime eklendi: {v['b']} — {gun:%d.%m} " + (v["s"] if v["s"] else "(tüm gün)"))
    except Exception as e:  # noqa: BLE001
        print(f"[takvim] ekleme başarısız: {e}")
        send_message("Takvime ekleyemedim (izin veya erişim sorunu olabilir). Biraz sonra tekrar dener misin?")


# ───────────────────────── Panel için ─────────────────────────

def panel_etkinlikleri(once=14, sonra=60):
    """Panel için SADECE başlık/zaman (açıklama yok; panel herkese açık)."""
    bugun = datetime.datetime.now(TR_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    evler = etkinlikleri_getir(bugun - datetime.timedelta(days=once), bugun + datetime.timedelta(days=sonra))
    return [{"t": e["baslik"], "b": e["baslangic"].isoformat(), "e": e["bitis"].isoformat(), "g": e["tum_gun"]} for e in evler]
