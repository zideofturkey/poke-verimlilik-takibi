"""Telegram slash komutları (deterministik; SLM yok).

Komut adlarında Telegram yalnızca küçük harf/rakam/alt çizgi kabul eder (tire olmaz).
Argümansız çağrılan yazma komutları, doğru FORMATI örnekle gösterir ve bir sonraki mesajı
o komutun girdisi sayar ("bekleyen komut", 15 dk). Tüm yazma işlemleri mevcut onaylı akışlardan geçer.

GİZLİLİK: loglara mesaj içeriği yazılmaz.
"""
import datetime
import json
import re

from common import TR_TZ, get_deger, set_deger, send_message

# setMyCommands ile menüye yüklenir (komutlari_kur.py)
KOMUTLAR = [
    ("etkinlik_ekle", "Google Takvim'e etkinlik ekle"),
    ("takvim", "Takvimim ve Google görevlerim"),
    ("hedefler", "Yıllık hedeflerim"),
    ("yillik_hedef_ekle", "Yeni yıllık hedef ekle"),
    ("yardim", "Komutlar ve örnek formatlar"),
    ("iptal", "Bekleyen komutu iptal et"),
]

MINIAPP_URL = "https://poke-telegram-webhook.ediz-kacmaz19.workers.dev/app"


def _form_butonu(f):
    """Mini App formunu açan buton (yalnızca özel sohbette çalışır)."""
    return [[{"text": "📱 Formu aç", "web_app": {"url": f"{MINIAPP_URL}?f={f}"}}]]


ETKINLIK_ORNEK = (
    "📅 Etkinliği tek mesajda yaz: tarih + (saat) + ad.\n\n"
    "Örnekler:\n"
    "• yarın 14:00 müşteri toplantısı\n"
    "• 25 Aralık 10:30 diş randevusu, not olarak sigorta kartını getir\n"
    "• 3 Ocak Ayşe'nin doğum günü  (saat yoksa tüm gün)\n"
    "• cuma görev: faturayı öde  (saatsiz “görev” → Google Görevler)\n\n"
    "Eklemeden önce özeti gösterip onay isterim. Formu da kullanabilirsin (aşağıdaki buton). Vazgeçmek için /iptal"
)
HEDEF_ORNEK = (
    "🎯 Yeni yıllık hedefi şu formatta yaz:\n"
    "başlık; açıklama; sayısal hedef\n\n"
    "Örnekler:\n"
    "• 12 kitap oku; ayda bir kitap; 12 kitap\n"
    "• Ehliyet al\n"
    "• Maraton koş; yarım maraton olur; 1 koşu\n"
    "(açıklama ve sayısal hedef isteğe bağlı)\n\n"
    "Vazgeçmek için /iptal"
)


def _simdi():
    return datetime.datetime.now(TR_TZ)


def _bekleyen_yaz(k):
    set_deger("slash_bekleyen", json.dumps({"k": k, "z": _simdi().isoformat()}))


def _bekleyen_oku():
    ham = get_deger("slash_bekleyen")
    if not ham:
        return None
    try:
        v = json.loads(ham)
        if _simdi() - datetime.datetime.fromisoformat(v["z"]) > datetime.timedelta(minutes=15):
            return None
        return v
    except Exception:  # noqa: BLE001
        return None


def _yardim():
    satirlar = [f"/{ad} — {aciklama}" for ad, aciklama in KOMUTLAR]
    send_message("🧭 Komutlar\n\n" + "\n".join(satirlar)
                 + "\n\nYazma komutlarını argümansız çağırırsan örnek formatı gösteririm; "
                   "istersen doğrudan yanına da yazabilirsin: /etkinlik_ekle yarın 14:00 toplantı")


def _calistir(komut, arg):
    from takvim import takvime_ekle_oner, takvim_sorgu_cevapla
    import yillik
    if komut in ("start", "yardim", "help"):
        _yardim()
    elif komut == "iptal":
        set_deger("slash_bekleyen", "")
        set_deger("yillik_not_bekleyen", "")
        set_deger("yillik_ekle_bekleyen", "")
        send_message("Tamam, bekleyen komutları temizledim.")
    elif komut == "etkinlik_ekle":
        if arg:
            print("[komut] etkinlik_ekle (argümanlı)")
            takvime_ekle_oner("takvime ekle: " + arg)
        else:
            _bekleyen_yaz("etkinlik")
            send_message(ETKINLIK_ORNEK, buttons=_form_butonu("etkinlik"))
    elif komut == "takvim":
        takvim_sorgu_cevapla((arg + " " if arg else "bugün ") + "takvimimde ne var")
    elif komut == "hedefler":
        yillik.liste_goster()
    elif komut == "yillik_hedef_ekle":
        if arg:
            yillik.hedef_ekle_oner(arg)
        else:
            _bekleyen_yaz("hedef")
            send_message(HEDEF_ORNEK, buttons=_form_butonu("hedef"))
    else:
        send_message("Bu komutu tanımıyorum.")
        _yardim()


def mesaj_isle(text):
    """True: slash komutu ya da bekleyen komutun girdisi olarak işlendi."""
    m = re.match(r"^/(\w+)(?:@\w+)?\s*(.*)$", text, re.S)
    if m:
        komut, arg = m.group(1).lower(), m.group(2).strip()
        print(f"[komut] /{komut}")
        set_deger("slash_bekleyen", "")  # yeni komut öncekini geçersiz kılar
        _calistir(komut, arg)
        return True

    bekleyen = _bekleyen_oku()
    if not bekleyen:
        return False
    set_deger("slash_bekleyen", "")
    k = text.lower().strip()
    if k in ("vazgeç", "vazgec", "iptal"):
        send_message("Tamam, vazgeçtim.")
        return True
    from takvim import takvime_ekle_oner
    import yillik
    if bekleyen["k"] == "etkinlik":
        print("[komut] bekleyen etkinlik girdisi işleniyor")
        takvime_ekle_oner("takvime ekle: " + text)
    elif bekleyen["k"] == "hedef":
        print("[komut] bekleyen hedef girdisi işleniyor")
        yillik.hedef_ekle_oner(text)
    return True
