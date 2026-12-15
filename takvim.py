"""Google Takvim entegrasyonu (SALT OKUNUR).

Servis hesabı (verimlilik-bot) kullanıcının takvimine "tüm etkinlik
ayrıntılarını gör" yetkisiyle paylaşıldığı için ayrı bir OAuth/token
gerekmiyor; Sheets ile aynı service_account.json kullanılıyor. Takvime
ASLA yazılmaz (scope: calendar.readonly).

Sağladığı şeyler:
  - gun_ozeti_gonder(): sabah "bugünün takvimi", akşam "yarının takvimi"
  - takvim_kontrol(): etkinlikten HATIRLATMA_DAKIKA önce tek seferlik uyarı
  - takvim_sorgu_cevapla(): "bugün takvimimde ne var" tarzı sorgular
Hiçbir fonksiyon çağıranı çökertmez: takvim hatası Poke'un geri kalanını
(rutin/görev akışı) asla etkilememeli.
"""
import datetime
import os
import re

from common import CREDENTIALS_FILE, TR_TZ, get_deger, send_message, set_deger

TAKVIM_ID = os.environ.get("TAKVIM_ID") or "ediz.kacmaz19@gmail.com"
SCOPE = "https://www.googleapis.com/auth/calendar.readonly"
HATIRLATMA_DAKIKA = 30
_API = "https://www.googleapis.com/calendar/v3/calendars/{}/events"
GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def _oturum():
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.service_account import Credentials

    creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=[SCOPE])
    return AuthorizedSession(creds)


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
        # Google'da tüm gün olayının bitişi hariçtir (bir sonraki gün 00:00)
        e = datetime.datetime.combine(datetime.date.fromisoformat(bit.get("date", bas["date"])), datetime.time(), TR_TZ)
        tum_gun = True
    else:
        return None
    return {
        "id": ev.get("id", ""),
        "baslik": (ev.get("summary") or "(başlıksız)").strip(),
        "baslangic": b,
        "bitis": e,
        "tum_gun": tum_gun,
    }


def etkinlikleri_getir(baslangic, bitis):
    """[baslangic, bitis) aralığındaki olaylar (tekrarlayanlar açılmış, saate göre sıralı)."""
    r = _oturum().get(
        _API.format(TAKVIM_ID),
        params={
            "timeMin": baslangic.isoformat(),
            "timeMax": bitis.isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": 100,
            "fields": "items(id,status,summary,start,end,attendees(self,responseStatus))",
        },
        timeout=30,
    )
    r.raise_for_status()
    sonuc = [x for x in (_ayristir(e) for e in r.json().get("items", [])) if x]
    sonuc.sort(key=lambda x: (not x["tum_gun"], x["baslangic"]))
    return sonuc


def _gun_araligi(gun):
    b = datetime.datetime.combine(gun, datetime.time(), TR_TZ)
    return b, b + datetime.timedelta(days=1)


def _satir(ev, gun=None):
    if ev["tum_gun"]:
        return f"• Tüm gün — {ev['baslik']}"
    return f"• {ev['baslangic']:%H:%M}–{ev['bitis']:%H:%M} — {ev['baslik']}"


def gun_metni(gun, etiket):
    """Tek bir günün takvim metni; etkinlik yoksa None döner."""
    evler = etkinlikleri_getir(*_gun_araligi(gun))
    # Tüm gün olayları sadece o güne aitse göster (çok günlüklerin ilk günü dışında da görünür, sorun değil)
    if not evler:
        return None
    return f"📅 {etiket} takvimin ({gun:%d.%m} {GUN_ADLARI[gun.weekday()]}):\n" + "\n".join(_satir(e) for e in evler)


def gun_ozeti_gonder(yarin=False):
    """Sabah: bugünün, akşam: yarının takvimini gönderir. Etkinlik yoksa
    sessiz kalır (spam yok). Hata olursa sadece log'a yazar."""
    try:
        gun = datetime.datetime.now(TR_TZ).date() + datetime.timedelta(days=1 if yarin else 0)
        metin = gun_metni(gun, "Yarınki" if yarin else "Bugünkü")
        if metin:
            send_message(metin)
    except Exception as e:  # noqa: BLE001 - takvim hatası akışı bozmasın
        print(f"[takvim] gün özeti alınamadı: {e}")


def takvim_kontrol():
    """15 dakikada bir çalışır: önümüzdeki HATIRLATMA_DAKIKA içinde
    başlayacak (tüm gün olmayan) etkinlikler için BİR KEZ bildirim gönderir.
    Tekrar göndermeyi önlemek için gönderilen olay anahtarları Durum
    sekmesinde (son 40 adet) tutulur."""
    try:
        simdi = datetime.datetime.now(TR_TZ)
        evler = [
            e for e in etkinlikleri_getir(simdi, simdi + datetime.timedelta(minutes=HATIRLATMA_DAKIKA + 1))
            if not e["tum_gun"] and e["baslangic"] > simdi
        ]
        if not evler:
            return
        bildirilen = [x for x in get_deger("takvim_bildirilen").split("|") if x]
        yeni = False
        for e in evler:
            anahtar = f"{e['id']}@{e['baslangic']:%Y%m%dT%H%M}"
            if anahtar in bildirilen:
                continue
            dk = max(1, round((e["baslangic"] - simdi).total_seconds() / 60))
            send_message(f"⏰ {dk} dk sonra: {e['baslik']} ({e['baslangic']:%H:%M}–{e['bitis']:%H:%M})")
            bildirilen.append(anahtar)
            yeni = True
        if yeni:
            set_deger("takvim_bildirilen", "|".join(bildirilen[-40:]))
    except Exception as e:  # noqa: BLE001
        print(f"[takvim] kontrol başarısız: {e}")


def takvim_sorgu_mu(metin_kucuk):
    """'takvim/ajanda' sözcüğü + ekleme/kaydetme niyeti OLMAYAN + liste
    olmayan mesajlar (bu salt okunur bir takvim; yazma desteklenmiyor)."""
    if not re.search(r"\b(takvim\w*|ajanda\w*)", metin_kucuk):
        return False
    if re.search(r"\b(ekle\w*|kaydet\w*|sil\w*|iptal\w*|düzenle\w*)", metin_kucuk):
        return False
    return len(re.findall(r"(?m)^\s*\d+[.)]", metin_kucuk)) < 3


def takvim_sorgu_cevapla(metin):
    k = metin.lower()
    bugun = datetime.datetime.now(TR_TZ).date()
    try:
        if re.search(r"\b(hafta|7 gün|yedi gün)", k):
            b = datetime.datetime.combine(bugun, datetime.time(), TR_TZ)
            evler = etkinlikleri_getir(b, b + datetime.timedelta(days=7))
            if not evler:
                send_message("📅 Önümüzdeki 7 gün için takvimde etkinlik görünmüyor.")
                return
            satirlar, son = [], None
            for e in evler:
                g = e["baslangic"].date()
                if g != son:
                    satirlar.append(f"\n{g:%d.%m} {GUN_ADLARI[g.weekday()]}")
                    son = g
                satirlar.append(_satir(e))
            send_message("📅 Önümüzdeki 7 günün takvimi:" + "\n".join(satirlar))
            return
        yarin = bool(re.search(r"\byarın", k))
        gun = bugun + datetime.timedelta(days=1 if yarin else 0)
        metin_g = gun_metni(gun, "Yarınki" if yarin else "Bugünkü")
        send_message(metin_g or f"📅 {'Yarın' if yarin else 'Bugün'} için takvimde etkinlik görünmüyor.")
    except Exception as e:  # noqa: BLE001
        print(f"[takvim] sorgu başarısız: {e}")
        send_message("Takvimine şu an ulaşamadım (erişim/izin sorunu olabilir). Biraz sonra tekrar dener misin?")
