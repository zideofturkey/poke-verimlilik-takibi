"""Telegram slash komutları (deterministik; SLM yok).

Komut adlarında Telegram yalnızca küçük harf/rakam/alt çizgi kabul eder (tire olmaz).
Argümansız çağrılan yazma komutları, doğru FORMATI örnekle gösterir ve bir sonraki mesajı
o komutun girdisi sayar ("bekleyen komut", 15 dk). Tüm yazma işlemleri mevcut onaylı akışlardan geçer.

GİZLİLİK: loglara mesaj içeriği yazılmaz.
"""
import base64
import datetime
import json
import re
import sys

from common import TR_TZ, get_deger, set_deger, send_message

# setMyCommands ile menüye yüklenir (komutlari_kur.py)
KOMUTLAR = [
    ("etkinlik_ekle", "Google Takvim/Görevler'e etkinlik ya da görev ekle"),
    ("takvim", "Takvimim ve Google görevlerim"),
    ("gunluk_gorev_ekle", "Bugüne günlük görev ekle"),
    ("haftalik_hedef_ekle", "Bu haftaya hedef ekle"),
    ("kalanlar", "Bugünkü kalan görev ve rutinleri işaretle"),
    ("gecmis_kalanlar", "Bugünden önce cevapsız kalanları işaretle"),
    ("haftalik_durum", "Haftalık hedeflerimin durumu"),
    ("hedefler", "Yıllık hedeflerim"),
    ("yillik_hedef_ekle", "Yeni yıllık hedef ekle"),
    ("hedef_guncelle", "Yıllık hedefi tamamla / +1 ilerlet / not ekle"),
    ("formlar", "Tüm formlar (Mini App)"),
    ("yardim", "Komutlar ve örnek formatlar"),
    ("iptal", "Bekleyen komutu iptal et"),
]

MINIAPP_URL = "https://poke-telegram-webhook.ediz-kacmaz19.workers.dev/app"


def _form_butonu(f, veri=None, etiket="📱 Formu aç"):
    """Mini App formunu açan buton (yalnızca özel sohbette çalışır). `veri` (liste/sözlük)
    forma URL'de base64 ile gider - Worker'da saklanmaz, sayfa statik kalır."""
    url = f"{MINIAPP_URL}?f={f}"
    if veri is not None:
        ham = json.dumps(veri, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        url += "&d=" + base64.urlsafe_b64encode(ham).decode().rstrip("=")
    return [[{"text": etiket, "web_app": {"url": url}}]]


def _ho():
    """handle_update modülü (betik olarak çalışıyorsa __main__ - ikinci kopya yüklenmesin)."""
    m = sys.modules.get("__main__")
    if m is not None and hasattr(m, "_gunluk_gorev_isle"):
        return m
    import handle_update
    return handle_update


def _satirlari_al(arg):
    return [x.strip() for x in arg.splitlines() if x.strip()][:10]


def _hedef_islem(arg):
    """Form çıktısı: satır başına `<HedefID>|durum|<Durum>` / `|ilerlet|<n>` / `|not|<metin>`.
    Form seçimi açık bir karardır, ek onay istenmez; sonuç tek özet mesajıdır."""
    import yillik
    islemler = {}
    for satir in arg.splitlines():
        p = satir.split("|", 2)
        if len(p) != 3 or not re.match(r"^\d{4}-\d{2}$", p[0].strip()):
            continue
        islemler.setdefault(p[0].strip(), []).append((p[1].strip(), p[2].strip()))
    if not islemler:
        send_message("İşlem satırı bulunamadı.")
        return
    cikti = []
    for hid, liste in islemler.items():
        baslik = hid
        for tur, deger in sorted(liste, key=lambda x: {"ilerlet": 0, "not": 1, "durum": 2}.get(x[0], 3)):
            try:
                if tur == "ilerlet":
                    d = yillik.ilerlet(hid, adet=min(int(deger), 12))
                    if d:
                        baslik = d["Başlık"]
                        cikti.append(f"• {baslik}: ilerleme → {d['mevcut']:g}/{d['hedef']:g}")
                    else:
                        cikti.append(f"• {hid}: ilerleme yazılamadı (sayısal/manuel değil ya da hedef yok)")
                elif tur == "not":
                    d = yillik.not_ekle(hid, deger)
                    cikti.append(f"• {d['Başlık']}: not eklendi" if d else f"• {hid}: not eklenemedi")
                elif tur == "durum":
                    d = yillik.durum_ayarla(hid, deger)
                    cikti.append(f"• {d['Başlık']}: {deger}" if d else f"• {hid}: durum değişmedi")
            except Exception as e:  # noqa: BLE001
                print(f"[komut] hedef_islem hatası: {type(e).__name__} {getattr(getattr(e, 'response', None), 'status_code', '')}")
                cikti.append(f"• {hid}: bir işlem yazılamadı")
    send_message("✅ Güncellendi\n\n" + "\n".join(cikti))


def _numarali_gonder(baslik, kayitlar):
    """kayitlar: (grup başlığı, metin, evet_callback, hayir_callback). 15'lik mesajlara böler."""
    for bas in range(0, len(kayitlar), 15):
        satirlar, butonlar, grup = [], [], None
        for n, (g, metin, evet, hayir) in enumerate(kayitlar[bas:bas + 15], start=1):
            if g != grup:
                grup = g
                satirlar.append(f"\n📅 {g}:")
            satirlar.append(f"{n}. {metin}")
            butonlar.append([{"text": f"{n}️⃣ ✅", "callback_data": evet},
                             {"text": f"{n}️⃣ ❌", "callback_data": hayir}])
        send_message((baslik if not bas else "Devamı:") + "\n" + "\n".join(satirlar), buttons=butonlar)


def _gecmis_kalanlar():
    """Bugünden ÖNCESİNDEN hâlâ cevapsız olanlar: günlük görevler, dünkü rutinler (daha eskisi
    hatırlanmadığı için sorulmaz), geçmiş haftaların hedefleri ve tekrarlayan işleri."""
    import common
    bugun = _simdi().date()
    bugun_s = bugun.strftime("%Y-%m-%d")
    dun_s = (bugun - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    hafta_s = common.hafta_baslangic_str()
    bir_sey = False

    satirlar = common.get_gorevler_sheet().get_all_values()
    gorevler, dolan = [], 0
    for no, s in enumerate(satirlar[1:], start=2):
        if len(s) < 4 or not s[2].strip():
            continue
        if s[3] == "Süresi Doldu":
            dolan += 1
        elif s[3] == "Bekliyor" and s[0] and s[0] < bugun_s:
            gorevler.append((s[0], s[2], f"gorev_{no}_evet", f"gorev_{no}_hayir"))
    if gorevler:
        gorevler.sort(key=lambda x: x[0])
        _numarali_gonder(f"📋 Geçmişten kalan {len(gorevler)} görev:", gorevler)
        bir_sey = True

    cevaplanan = common.cevaplanan_rutinler(dun_s)
    rutinler = [(f"Dün ({dun_s})", r["soru"], f"rutin_{r['id']}_{dun_s}_evet", f"rutin_{r['id']}_{dun_s}_hayir")
                for r in common.get_aktif_rutinler() if r["isim"] not in cevaplanan]
    if rutinler:
        _numarali_gonder("🔁 Dünden cevapsız rutinler:", rutinler)
        bir_sey = True

    for ws, sutun, durum_sutunu, onek, baslik in (
            (common.get_haftalik_sheet(), 1, 2, "hedef", "🎯 Geçmiş haftalardan bekleyen hedefler:"),
            (common.get_haftalik_rutin_takip_sheet(), 2, 3, "haftarutin", "♻️ Geçmiş haftalardan bekleyen tekrarlayan işler:")):
        kalan = []
        for no, s in enumerate(ws.get_all_values()[1:], start=2):
            if len(s) > durum_sutunu and s[durum_sutunu] == "Bekliyor" and s[0] and s[0] < hafta_s:
                kalan.append((f"{s[0]} haftası", s[sutun], f"{onek}_{no}_evet", f"{onek}_{no}_hayir"))
        if kalan:
            kalan.sort(key=lambda x: x[0])
            _numarali_gonder(baslik, kalan)
            bir_sey = True

    ek = [[{"text": f"⌛ Süresi dolanları göster ({dolan})", "callback_data": "gk_sd"}]] if dolan else None
    if not bir_sey:
        send_message("Geçmişten cevapsız kalan bir şey yok. 🎉", buttons=ek)
    elif ek:
        send_message("Otomatik 'Süresi Doldu' işaretlenmiş görevlerin de var:", buttons=ek)


def _hedef_guncelle_ac():
    import yillik
    yil = _simdi().year
    hedefler = yillik.hedefleri_oku(yil)
    if not hedefler:
        send_message(f"{yil} için yıllık hedef yok.")
        return
    veri = [{"i": d["HedefID"], "b": d["Başlık"], "d": d["Durum"], "h": d["hedef"],
             "m": d["mevcut"], "u": d.get("Birim", ""), "k": d.get("Kaynak", "")} for d in hedefler]
    send_message(f"🛠 {yil} hedeflerini güncelle: durum seç, +1 ilerlet ya da not ekle. Formdaki "
                 "liste bu mesajın gönderildiği andaki hâlidir (eskiyse komutu yeniden yaz).", buttons=_form_butonu("yonet", veri, "📱 Hedefleri güncelle"))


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
    elif komut in ("gunluk_gorev_ekle", "haftalik_hedef_ekle"):
        gunluk = komut == "gunluk_gorev_ekle"
        satirlar = _satirlari_al(arg)
        if satirlar:
            ho = _ho()
            tirnakli = " ".join('"' + x.replace('"', "'") + '"' for x in satirlar)
            if gunluk:
                ho._gunluk_gorev_isle("günlük görevlere ekleme yap: " + tirnakli)
            else:
                ho._haftalik_hedef_isle("haftalık görevlerime şunu ekle: " + tirnakli)
        else:
            _bekleyen_yaz("gunluk" if gunluk else "haftalik")
            send_message(("📝 Bugünün görev(ler)ini yaz; her satır ayrı görev olur.\nÖrnek:\nFaturayı öde\nRaporu bitir"
                          if gunluk else
                          "📝 Bu haftanın hedef(ler)ini yaz; her satır ayrı hedef olur.\nÖrnek:\n3 kez spor yap\n1 kitap bitir")
                         + "\n\nForm da açabilirsin. Vazgeçmek için /iptal",
                         buttons=_form_butonu("gunluk" if gunluk else "haftalik"))
    elif komut == "kalanlar":
        ho = _ho()
        ho._kalan_durumu_interaktif_gonder(ho.bugun_str(), "bugün")
    elif komut == "gecmis_kalanlar":
        _gecmis_kalanlar()
    elif komut == "haftalik_durum":
        _ho()._haftalik_hedef_durumu_cevapla()
    elif komut == "hedef_guncelle":
        _hedef_guncelle_ac()
    elif komut == "hedef_islem":
        _hedef_islem(arg)
    elif komut == "formlar":
        send_message("📱 Formlar: etkinlik/görev (Google), günlük görev, haftalık hedef, yıllık hedef ve "
                     "hedef güncelleme tek yerde.", buttons=_form_butonu("hepsi", None, "📱 Formları aç"))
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
    elif bekleyen["k"] in ("gunluk", "haftalik"):
        print("[komut] bekleyen liste girdisi işleniyor")
        _calistir("gunluk_gorev_ekle" if bekleyen["k"] == "gunluk" else "haftalik_hedef_ekle", text)
    return True
