"""
Ortak yardımcı fonksiyonlar - gonder.py ve dinle.py tarafından kullanılır.
Secrets ortam değişkeninden (environment variable) okunur, GitHub Actions'ta
bunlar workflow dosyası tarafından secrets'tan enjekte edilir.
"""

import os
import re
import time
import copy
import hashlib
import datetime
from datetime import timezone, timedelta
import requests
import gspread
from gspread.exceptions import APIError
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials


# GERÇEK OLAY (2026-11-27): gspread'in append_row'u, tablonun nerede bittiğini
# Google'ın "tablo tespiti"ne bırakıyordu. Eski bir mesajdaki buton, silinmiş
# satırlar yüzünden boş bir satırın D sütununa tek bir "Yapıldı" yazınca
# (alttaki callback düzeltmesine bakın), sonraki HER ekleme o serseri hücrenin
# yanına, her seferinde bir sütun sağa kayarak yazıldı: bot başlıklarla
# (Tarih/GorevMetni) okuduğu için sabah girilen görevleri hiç göremedi.
# Artık HER append_row, tabloyu açıkça A1'den başlayan bitişik blok olarak
# tanımlıyor - aradaki boşluğun ötesindeki serseri hücreler yeri kaydıramaz.
_orijinal_append_row = gspread.Worksheet.append_row


def _a1_tabanli_append_row(self, values, *args, **kwargs):
    kwargs.setdefault("table_range", "A1")
    return _orijinal_append_row(self, values, *args, **kwargs)


gspread.Worksheet.append_row = _a1_tabanli_append_row

# --- Sheets 429 (dakika başı okuma kotası) koruması - 19 Aralık 2026 ---
# Panel üretimi (onlarca okuma) ile webhook/aforizma çalıştırmaları AYNI
# servis hesabının "Read requests per minute per user" kotasını (varsayılan
# 60/dk) paylaşıyor; üst üste binince 429 geliyor ve işlem düşüyordu
# (21:01'de bir panel çalıştırması böyle düştü). Kota DAKİKA bazlı sıfırlandığı
# için beklemek işe yarar: 429'da (ve SADECE 429'da) kademeli bekleyip aynı
# isteği tekrar deniyoruz - merkezi tek nokta, tüm gspread çağrılarını
# (okuma/yazma) kapsıyor. 429'da istek işlenmeden reddedildiği için yazma
# çağrılarını tekrarlamak güvenli. Diğer hatalar (5xx vb.) eskisi gibi
# çağıran koda bırakılıyor. Loglara yalnızca sayaç/süre yazılır (içerik değil).
SHEETS_SAYAC = {"cagri": 0, "kota_429": 0, "bekleme_sn": 0}
_429_BEKLEMELERI = (15, 30, 60, 60, 60)
_orijinal_gs_request = gspread.http_client.HTTPClient.request


def _kotaya_dayanikli_request(self, method, endpoint, *args, **kwargs):
    for deneme in range(len(_429_BEKLEMELERI) + 1):
        SHEETS_SAYAC["cagri"] += 1
        try:
            return _orijinal_gs_request(self, method, endpoint, *args, **kwargs)
        except requests.exceptions.ConnectionError:
            # Kopan bağlantı: yalnızca OKUMA tekrarlanır (yazma işlenmiş olabilir).
            if method.lower() != "get" or deneme >= 2:
                raise
            print("Sheets bağlantısı koptu - okuma tekrar denenecek")
            time.sleep(3)
        except APIError as e:
            kod = e.response.status_code if e.response is not None else None
            if kod != 429 or deneme == len(_429_BEKLEMELERI):
                raise
            bekleme = _429_BEKLEMELERI[deneme]
            try:
                bekleme = max(bekleme, min(int(float(e.response.headers.get("Retry-After", 0))), 90))
            except (TypeError, ValueError):
                pass
            SHEETS_SAYAC["kota_429"] += 1
            SHEETS_SAYAC["bekleme_sn"] += bekleme
            print(f"Sheets kota (429) - {bekleme}sn sonra tekrar denenecek ({deneme + 1}/{len(_429_BEKLEMELERI)})")
            time.sleep(bekleme)


gspread.http_client.HTTPClient.request = _kotaya_dayanikli_request


def okuma_onbellegi_ac():
    """Bu süreçte aynı okuma isteği Sheets'e bir kez gider (28 Aralık 2026).

    Panel üretimi aynı sekmeleri ve sekme listesini tekrar tekrar okuyup dakikalık
    60'lık kotanın 55'ini yiyordu; o sırada not kaydı ve butonlar 429 alıyordu.
    Yazma olunca değer okumaları, yapı değişikliğinde (batchUpdate) her şey düşer.
    Yalnızca kısa ömürlü, tek işlik süreçlerde kullan.
    """
    onbellek = {}
    asil = gspread.http_client.HTTPClient.request

    def istek(self, method, endpoint, *args, **kwargs):
        if method.lower() == "get":
            anahtar = (endpoint, repr(args), repr(sorted(kwargs.items())))
            if anahtar not in onbellek:
                onbellek[anahtar] = asil(self, method, endpoint, *args, **kwargs)
            return onbellek[anahtar]
        try:
            return asil(self, method, endpoint, *args, **kwargs)
        finally:
            for a in list(onbellek):
                if "/values" in a[0] or ("/values" not in endpoint and endpoint.endswith(":batchUpdate")):
                    del onbellek[a]

    gspread.http_client.HTTPClient.request = istek

load_dotenv()  # Yerelde .env varsa oradan okur; Actions'ta zaten env var olarak gelir

# Test modu (28 Aralık 2026): POKE_TEST=1 iken her mesaj AYRI test botuna gider.
# Test token'ı yoksa süreç durur - asıl sohbete asla düşülmez.
TEST_MODU = os.environ.get("POKE_TEST") == "1"
if TEST_MODU:
    BOT_TOKEN = os.environ.get("TEST_BOT_TOKEN", "").strip()
    if not BOT_TOKEN or BOT_TOKEN == os.environ.get("BOT_TOKEN", "").strip():
        raise SystemExit("TEST_BOT_TOKEN eksik ya da asıl botun token'ı ile aynı")
else:
    BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
SHEET_ID = os.environ["SHEET_ID"]
CREDENTIALS_FILE = os.environ.get("CREDENTIALS_FILE", "service_account.json")
OFFSET_FILE = "last_update_id.txt"

BASE_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"

TR_TZ = timezone(timedelta(hours=3))  # Türkiye sabit UTC+3, DST yok
KULLANICI_ADI = "Ediz"  # Poke'un kullanıcıya hitap ederken kullandığı isim

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def _retry(fn, deneme=3, bekleme=3):
    """Google API'nin geçici (503 gibi) hatalarına karşı birkaç kez dener."""
    for i in range(deneme):
        try:
            return fn()
        except APIError as e:
            if i == deneme - 1:
                raise
            print(f"Google API hatası (deneme {i+1}/{deneme}), tekrar denenecek: {e}")
            time.sleep(bekleme)

_sheet_cache = None
_gorevler_cache = None
_durum_cache = None
_haftalik_cache = None
_cop_kutusu_cache = None


def get_gorevler_sheet():
    """Günlük görevlerin (sabah tanımlanan) tutulduğu sheet."""
    global _gorevler_cache
    if _gorevler_cache is not None:
        return _gorevler_cache
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("GunlukGorevler")
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="GunlukGorevler", rows=2000, cols=5)
        ws.append_row(["Tarih", "GorevID", "GorevMetni", "Durum"])
    _gorevler_cache = ws
    return ws


def get_durum_sheet():
    """Tek satırlık basit key-value durum tablosu (ör. hangi soruyu bekliyoruz)."""
    global _durum_cache
    if _durum_cache is not None:
        return _durum_cache
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("Durum")
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="Durum", rows=10, cols=2)
        ws.append_row(["anahtar", "deger"])
        ws.append_row(["bekleyen_soru", ""])
    _durum_cache = ws
    return ws


def get_haftalik_sheet():
    global _haftalik_cache
    if _haftalik_cache is not None:
        return _haftalik_cache
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("HaftalikHedefler")
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="HaftalikHedefler", rows=500, cols=3)
        ws.append_row(["HaftaBaslangic", "HedefMetni", "Durum"])
    _haftalik_cache = ws
    return ws


def get_cop_kutusu_sheet():
    """Kullanıcının GOREV_SIL ile sildiği günlük görev/haftalık hedef
    satırlarının GEÇİCİ olarak (7 gün) tutulduğu çöp kutusu sekmesi -
    yanlışlıkla silinen bir şeyin geri alınabilmesi için. `temizle.py`
    bu sekmeyi de 7 günden eski satırlar için süpürüyor (GunlukGorevler'in
    15 gün, HaftalikHedefler'in 14 gün saklama kuralıyla AYNI desen,
    sadece süre kullanıcının isteğiyle 7 gün). Sütunlar: SilinmeTarihi,
    Kaynak ('GunlukGorevler'/'HaftalikHedefler'), ve kaynağın kendi
    orijinal sütunları ardı sıra (GunlukGorevler: Tarih, [boş], GorevMetni,
    Durum; HaftalikHedefler: HaftaBaslangic, HedefMetni, Durum) - hangi
    kaynaktan geldiği Kaynak sütunundan anlaşılıyor, bu yüzden tek bir
    ortak tablo yeterli, ayrı sekmelere gerek yok."""
    global _cop_kutusu_cache
    if _cop_kutusu_cache is not None:
        return _cop_kutusu_cache
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("CopKutusu")
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="CopKutusu", rows=500, cols=6)
        ws.append_row(["SilinmeTarihi", "Kaynak", "Sutun1", "Sutun2", "Sutun3", "Sutun4"])
    _cop_kutusu_cache = ws
    return ws


def get_deger(anahtar, varsayilan=""):
    """Durum sekmesinden genel amaçlı bir anahtar-değer okur (ör. 'sabah
    en son ne zaman çalıştı' gibi bekçi/watchdog kontrolleri için).

    Gerçek bir olayda Google Sheets API'si art arda birkaç dakika boyunca
    503 ("service unavailable") döndürdü - bu fonksiyon HİÇBİR retry'a
    sahip olmadığı için, `update_zaten_islendi_mi()` üzerinden HER TEK
    buton tıklamasında çağrıldığından, kullanıcı her butona bastığında
    webhook.yml çöküp "workflow failed" maili gönderdi. set_deger/
    set_bekleyen_soru'ya daha önce eklenen "sessiz başarısızlık" koruması
    (ham API'ye düşme) burada işe yaramazdı çünkü sorun satır bulunamaması
    değil, Google'ın tarafında geçici bir kesintiydi. Google'ın kendi
    resmi dokümantasyonu (developers.google.com/workspace/sheets/api/
    troubleshoot-api-errors) 503'ün SADECE genel bir kesinti değil, AYNI
    ZAMANDA 'the complexity of the request or spreadsheet is high'
    durumunda da döndüğünü ve çözüm olarak 'exponential backoff'
    önerdiğini belirtiyor - bizim spreadsheet'imiz (çok sayıda sekme,
    aylardır biriken binlerce satır) tam bu profile uyuyor. İlk denemede
    lineer bekleme (2/4/6/8/10sn) kullanılmıştı ama gerçek olayda bu
    yetmedi (5 deneme boyunca hep 503 geldi) - artık Google'ın önerdiği
    ÜSTEL backoff (2/4/8/16/32sn) ve 6 deneme kullanılıyor, toplam bekleme
    süresi önemli ölçüde arttı. Sadece geçici (5xx/bağlantı) hatalarda
    tekrar deniyor - kalıcı bir hata (ör. yetki sorunu) varsa gereksiz
    yere beklemek yerine hemen fırlatıyor."""
    GECICI_HATA_KODLARI = (500, 502, 503, 504)
    son_hata = None
    for deneme in range(6):
        try:
            ws = get_durum_sheet()
            rows = ws.get_all_records()
            for r in rows:
                if r.get("anahtar") == anahtar:
                    return r.get("deger", varsayilan)
            return varsayilan
        except APIError as e:
            son_hata = e
            kod = e.response.status_code if e.response is not None else None
            if kod not in GECICI_HATA_KODLARI:
                raise
            bekleme = 2 ** (deneme + 1)
            print(f"get_deger: Sheets API geçici hata ({kod}), {bekleme}sn sonra tekrar denenecek ({deneme + 1}/6)...")
            time.sleep(bekleme)
        except requests.exceptions.RequestException as e:
            son_hata = e
            bekleme = 2 ** (deneme + 1)
            print(f"get_deger: bağlantı hatası ({e}), {bekleme}sn sonra tekrar denenecek ({deneme + 1}/6)...")
            time.sleep(bekleme)
    raise son_hata


def set_deger(anahtar, deger):
    """Durum sekmesine genel amaçlı bir anahtar-değer yazar. Gerçek bir
    olayda `update_cell` (mevcut satır güncelleme dalı) SESSİZCE
    başarısız oldu - hiçbir exception fırlatmadan, `sabah()` normal
    şekilde 'Gönderildi: sabah' diye tamamlandı ama Sheets'teki
    `son_sabah_tarihi` değeri GÜNCELLENMEDİ. Sonuç: birkaç saat sonra
    `_sabah_kacti_mi_kontrol_et()` bekçisi eski tarihi okuyup sabah
    mesajının hiç gitmediğini sandı ve `sabah()`'ı TEKRAR tetikledi -
    kullanıcı gece yarısından sonra art arda iki 'Günaydın' mesajı aldı.
    Bu, `guvenli_append_row`'un GunlukGorevler'de daha önce çözdüğü
    sorunla AYNI hastalık ailesi (Google Sheets API'nin ara sıra rastgele
    başarısız olması) - o zaman sadece yeni-satır-ekleme (append_row)
    korunmuştu, mevcut-satır-güncelleme (update_cell/append_row burada)
    hiç korunmamıştı. Artık her iki dal da (güncelleme VE yeni ekleme)
    önce normal gspread çağrısını dener, o başarısız olursa ham Google
    Sheets API'siyle (values.update / values.append) otomatik tekrar
    dener - guvenli_append_row ile birebir aynı desen."""
    ws = get_durum_sheet()
    values = ws.get_all_values()
    for i, row in enumerate(values[1:], start=2):
        if row and row[0] == anahtar:
            try:
                ws.update_cell(i, 2, deger)
                return
            except Exception as e:
                print(f"set_deger (güncelleme) başarısız ({e}), ham API ile tekrar deneniyor...")
                creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES)
                gc = gspread.authorize(creds)
                url = f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET_ID}/values/{ws.title}!B{i}"
                params = {"valueInputOption": "RAW"}
                body = {"values": [[deger]]}
                resp = gc.http_client.request("PUT", url, params=params, json=body)
                if resp.status_code != 200:
                    raise RuntimeError(f"Ham API de başarısız (güncelleme): {resp.status_code} {resp.text[:500]}")
                return
    guvenli_append_row(ws, [anahtar, deger])


def set_bekleyen_soru(deger):
    """Hangi serbest-metin sorusunun cevabını beklediğimizi kaydeder
    (ör. 'gunluk_gorev', 'haftalik_hedef', ya da bekleme yoksa '').
    Ne zaman set edildiğini de kaydeder - bayat (birkaç günlük) bir
    bekleme sonsuza kadar yeni soruları engellemesin diye. set_deger'de
    bulunan aynı sessiz-başarısızlık riskine karşı (bkz. set_deger'in
    docstring'i) burada da aynı ham-API yedek deseni uygulanıyor - bu
    değer yanlış kalırsa kullanıcının bir sonraki serbest metin cevabı
    yanlış soruya verilmiş sayılabilir, bu yüzden update_acell'in de
    sessizce başarısız olmasına izin verilemez."""
    ws = get_durum_sheet()
    try:
        ws.update_acell("B2", deger)
    except Exception as e:
        print(f"set_bekleyen_soru başarısız ({e}), ham API ile tekrar deneniyor...")
        creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES)
        gc = gspread.authorize(creds)
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET_ID}/values/{ws.title}!B2"
        params = {"valueInputOption": "RAW"}
        body = {"values": [[deger]]}
        resp = gc.http_client.request("PUT", url, params=params, json=body)
        if resp.status_code != 200:
            raise RuntimeError(f"Ham API de başarısız (bekleyen_soru): {resp.status_code} {resp.text[:500]}")
    if deger:
        set_deger("bekleyen_soru_tarihi", datetime.datetime.now(TR_TZ).strftime("%Y-%m-%d"))


def hafta_baslangic_str():
    now = datetime.datetime.now(TR_TZ)
    pazartesi = now - datetime.timedelta(days=now.weekday())
    return pazartesi.strftime("%Y-%m-%d")


SLM_MODEL = "qwen2.5:7b"       # günlük sınıflandırma/cevap - önceden 3b'ydi, kullanıcı isteğiyle bir kademe büyütüldü (bkz. README)
SLM_MODEL_KALITELI = "qwen2.5:14b"  # haftalık analiz + eskalasyon - önceden 7b'ydi, aynı sebeple büyütüldü
SLM_URL = "http://localhost:11434/api/generate"


def hata_logla(baglam, hata_metni):
    """Bir hata olduğunda, tahmin etmek yerine GERÇEK hatayı görebilmek
    için son_hata.txt dosyasına yazar (webhook.yml'in commit adımında
    repoya kaydedilir - detaylı teşhis için). AYRICA kalıcı bir özet
    HataLog sekmesine eklenir - panelin Teknik sekmesinde zaman içindeki
    hata sıklığını görebilmek için (son_hata.txt her seferinde üzerine
    yazıldığı için tek başına geçmişi tutmuyor)."""
    try:
        with open("son_hata.txt", "w", encoding="utf-8") as f:
            f.write(f"Zaman: {datetime.datetime.now(TR_TZ).isoformat()}\n")
            f.write(f"Bağlam: {baglam}\n\n")
            f.write(hata_metni)
    except Exception as e:
        print(f"Hata loglanamadı bile: {e}")

    try:
        spreadsheet = get_sheet().spreadsheet
        try:
            ws = spreadsheet.worksheet("HataLog")
        except gspread.WorksheetNotFound:
            ws = spreadsheet.add_worksheet(title="HataLog", rows=1000, cols=3)
            ws.update(values=[["Tarih", "Saat", "Baglam"]], range_name="A1:C1")
        now = datetime.datetime.now(TR_TZ)
        guvenli_append_row(ws, [now.strftime("%Y-%m-%d"), now.strftime("%H:%M"), baglam[:200]])
    except Exception as e:
        print(f"HataLog'a yazılamadı (kritik değil): {e}")


def _ollama_hazir_mi():
    try:
        requests.get("http://localhost:11434/api/tags", timeout=2)
        return True
    except requests.exceptions.RequestException:
        return False


def _ollama_kur_ve_baslat():
    import subprocess

    # HER ZAMAN taze kurulum çalıştır (idempotent, birkaç saniye sürer).
    # Önceden "zaten kurulu mu" diye kontrol edip atlıyorduk, ama bu
    # yüzden önbellekten gelen EKSİK bir kurulum (llama-server alt
    # programı olmadan) sürekli tekrar kullanılıp duruyordu. Artık
    # programın kendisi hiç önbelleğe alınmıyor, sadece model dosyaları.
    print("Ollama kuruluyor (taze kurulum)...")
    subprocess.run(
        "curl -fsSL https://ollama.com/install.sh | sh",
        shell=True, check=True,
    )

    # install.sh bazı ortamlarda kendi arka plan servisini (systemd)
    # OTOMATİK başlatabiliyor. Biz de üstüne kendi "ollama serve"
    # sürecimizi başlatırsak port çakışması (ve muhtemelen kaynak
    # çakışması/çökme) oluyor. Önce birkaç saniye bekleyip kurulumun
    # kendisinin zaten hazır hâle gelip gelmediğine bakıyoruz.
    for _ in range(5):
        if _ollama_hazir_mi():
            print("Ollama zaten (muhtemelen kurulum sırasında otomatik) çalışıyor, kendi sürecimizi başlatmıyoruz.")
            return
        time.sleep(1)

    print("Ollama servisi başlatılıyor...")
    log_dosyasi = open("/tmp/ollama_serve.log", "w")
    subprocess.Popen(
        ["ollama", "serve"],
        stdout=log_dosyasi, stderr=log_dosyasi,
    )
    for _ in range(15):
        if _ollama_hazir_mi():
            break
        time.sleep(1)


def _slm_sorgula_tek_deneme(prompt, sicaklik, zaman_asimi, kullanilacak_model):
    import subprocess

    if not _ollama_hazir_mi():
        _ollama_kur_ve_baslat()

    print(f"Model çekiliyor (önbellekte yoksa indirir): {kullanilacak_model}")
    pull_sonuc = subprocess.run(
        ["ollama", "pull", kullanilacak_model],
        capture_output=True, text=True, timeout=180,
    )
    if pull_sonuc.returncode != 0:
        raise RuntimeError(
            f"ollama pull başarısız (kod {pull_sonuc.returncode}): "
            f"stdout={pull_sonuc.stdout[-500:]} stderr={pull_sonuc.stderr[-500:]}"
        )

    resp = requests.post(
        SLM_URL,
        json={
            "model": kullanilacak_model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": sicaklik},
        },
        timeout=zaman_asimi,
    )
    if resp.status_code != 200:
        raise RuntimeError(
            f"Ollama /api/generate {resp.status_code} döndü. "
            f"Cevap gövdesi: {resp.text[:1000]}"
        )
    return resp.json()["response"].strip()


def slm_sorgula(prompt, sicaklik=0.3, zaman_asimi=120, model=None):
    """Yerel Ollama modeline bir prompt gönderir, metin cevabını döndürür.
    Ollama çalışmıyorsa (ör. GitHub Actions runner'ında ilk kullanım),
    kendisi kurup başlatır - böylece bu maliyet sadece SLM'e gerçekten
    ihtiyaç duyulan anda ödenir, her serbest-metin mesajında değil.

    model: belirtilmezse hızlı (küçük) model kullanılır. Kalite öncelikli
    işler (ör. haftalık analiz) için SLM_MODEL_KALITELI verilebilir.

    Ollama'nın alt süreci (llama-server) nadiren çöküyor (ör. segfault) -
    bu durumda süreci tamamen öldürüp TAZE baştan başlatarak birkaç kez
    daha dener, denemeler arası bekleme süresini kademeli artırarak
    (5sn, 10sn, 15sn, 20sn) - ardışık çökmelerin arkasındaki geçici
    kaynak baskısına nefes alacak zaman tanımak için."""
    import subprocess

    kullanilacak_model = model or SLM_MODEL
    son_hata = None

    TOPLAM_DENEME = 5
    for deneme in range(TOPLAM_DENEME):
        try:
            return _slm_sorgula_tek_deneme(prompt, sicaklik, zaman_asimi, kullanilacak_model)
        except Exception as e:
            son_hata = e
            import traceback
            ek_bilgi = ""
            try:
                with open("/tmp/ollama_serve.log", "r", encoding="utf-8", errors="replace") as f:
                    icerik = f.read()
                    ek_bilgi = f"\n\n--- ollama serve logu (son 2000 karakter) ---\n{icerik[-2000:]}"
            except Exception:
                pass
            hata_logla(f"slm_sorgula deneme {deneme+1}/{TOPLAM_DENEME} (model={kullanilacak_model})", traceback.format_exc() + ek_bilgi)

            if deneme < TOPLAM_DENEME - 1:
                bekleme = 5 * (deneme + 1)
                print(f"Deneme {deneme+1} başarısız, Ollama'yı tamamen kapatıp {bekleme}sn sonra taze başlatarak tekrar deneniyor...")
                subprocess.run(["pkill", "-9", "-f", "ollama"], capture_output=True)
                time.sleep(bekleme)

    raise son_hata


# Sheets'e taşınmadan önceki varsayılanlar - sadece ilk kurulumda
# (sekme boşsa) Rutinler sekmesini doldurmak için kullanılır.
_VARSAYILAN_RUTINLER = [
    {"id": "fransizca", "isim": "Fransızca çalışma", "soru": "Bugün Fransızca çalıştın mı?", "telafi": "TRUE"},
    {"id": "sabah_telefon", "isim": "Sabah telefon rutini", "soru": "Sabah kalkınca telefona bakmadın mı?", "telafi": "FALSE"},
    {"id": "aksam_telefon", "isim": "Akşam telefon rutini", "soru": "Gece yatmadan telefona bakmadın mı?", "telafi": "FALSE"},
    {"id": "verimli_video", "isim": "Verimli video izleme", "soru": "En az 1 verimli video izledin mi?", "telafi": "TRUE"},
]

_rutinler_cache = None


def get_rutinler_sheet():
    global _rutinler_cache
    if _rutinler_cache is not None:
        return _rutinler_cache
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("Rutinler")
        if not ws.get_all_values() or not any(ws.get_all_values()[0]):
            raise gspread.WorksheetNotFound  # var ama boş - yeniden doldur
    except gspread.WorksheetNotFound:
        try:
            ws = spreadsheet.worksheet("Rutinler")
        except gspread.WorksheetNotFound:
            ws = spreadsheet.add_worksheet(title="Rutinler", rows=50, cols=5)
        ws.update(values=[["RutinID", "Isim", "Soru", "Aktif", "TelafiEdilebilir"]], range_name="A1:E1")
        for r in _VARSAYILAN_RUTINLER:
            ws.append_row([r["id"], r["isim"], r["soru"], "TRUE", r["telafi"]])
    _rutinler_cache = ws
    return ws


def get_aktif_rutinler():
    """Rutinler sekmesinden Aktif=TRUE olan satırları döndürür.
    Kullanıcı bu sekmeyi Sheets'ten doğrudan düzenleyebilir (yeni rutin
    ekleme, soru metnini değiştirme, geçici olarak durdurma).
    TelafiEdilebilir sütunu yoksa (eski satırlar) varsayılan TRUE sayılır -
    geriye dönük uyumluluk için."""
    ws = get_rutinler_sheet()
    rows = ws.get_all_records()
    return [
        {
            "id": r["RutinID"], "isim": r["Isim"], "soru": r["Soru"],
            "telafi_edilebilir": str(r.get("TelafiEdilebilir", "TRUE")).strip().upper() != "FALSE",
        }
        for r in rows
        if str(r.get("Aktif", "TRUE")).strip().upper() != "FALSE"
    ]


def cevaplanan_rutinler(tarih=None):
    """Verilen tarih (varsayılan bugün) için hangi rutinlerin ZATEN
    cevaplandığını (Görev isim kümesi) döndürür. gonder.py'deki
    '_bugun_cevaplanan_rutinler' ile aynı mantık ama herhangi bir tarih
    için çalışacak şekilde genelleştirildi - handle_update.py'nin geçmiş
    tarihli sorgularda 'hangi rutinler hâlâ Bekliyor' diye sorabilmesi için."""
    referans = tarih or datetime.datetime.now(TR_TZ).strftime("%Y-%m-%d")
    ws = get_sheet()
    rows = ws.get_all_records()
    return {r["Görev"] for r in rows if r.get("Tarih") == referans}


def dun_kacirildi_mi(rutin_isim, tarih=None):
    """Verilen tarihten (varsayılan bugün) BİR ÖNCEKİ gün bu rutin
    'Yapılmadı' olarak mı işaretlenmiş - telafi butonu sunup
    sunmayacağımıza karar vermek için kullanılır. gonder.py'deki
    'dun_kacirildi_mi' ile aynı, tarih parametreli hali."""
    referans = tarih or datetime.datetime.now(TR_TZ).strftime("%Y-%m-%d")
    try:
        referans_tarih = datetime.datetime.strptime(referans, "%Y-%m-%d").date()
        onceki_gun = (referans_tarih - datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    except ValueError:
        return False
    ws = get_sheet()
    rows = ws.get_all_records()
    for r in rows:
        if r.get("Görev") == rutin_isim and r.get("Tarih") == onceki_gun and r.get("Durum") == "Yapılmadı":
            return True
    return False


def get_aforizma_kullanici_sheet():
    """Kullanıcının kendi eklediği aforizmaları tutar - sabit havuzdaki
    (aforizmalar.py) sözlerden ayrı, çünkü kullanıcı istediği zaman yenisini
    ekleyebilsin diye Sheets'te dinamik olması gerekiyor."""
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("AforizmaKullanici")
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="AforizmaKullanici", rows=200, cols=3)
        ws.append_row(["Soz", "Yazar", "EklenmeTarihi"])
    return ws


def get_aforizma_gecmis_sheet():
    """Gönderilen aforizmaların geçmişini tutar - yakın tarihlerde aynı
    sözün tekrar gelmemesi için (tekrar önleme penceresi)."""
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("AforizmaGecmis")
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="AforizmaGecmis", rows=500, cols=2)
        ws.append_row(["Tarih", "Soz"])
    return ws


def aforizma_sec():
    """Sabit havuz (aforizmalar.py) + kullanıcının kendi eklediği sözleri
    birleştirip, SON 30 GÜNDE gönderilmemiş bir tanesini rastgele seçer.
    Havuzun tamamı son 30 günde gönderilmişse (küçük bir havuzda mümkün),
    kısıtlamayı gevşetip en uzun süredir gönderilmemiş sözü seçer - böylece
    asla 'seçilecek söz kalmadı' diye tıkanmaz."""
    from aforizmalar import AFORIZMALAR
    import random

    havuz = list(AFORIZMALAR)
    ws_kullanici = get_aforizma_kullanici_sheet()
    for r in ws_kullanici.get_all_records():
        if r.get("Soz"):
            havuz.append({"soz": r["Soz"], "yazar": r.get("Yazar") or "Kullanıcı"})

    if not havuz:
        return None

    ws_gecmis = get_aforizma_gecmis_sheet()
    simdi = datetime.datetime.now(TR_TZ)
    otuz_gun_once = (simdi - datetime.timedelta(days=30)).strftime("%Y-%m-%d")
    gecmis_rows = ws_gecmis.get_all_records()
    son_30_gun_sozler = {
        r["Soz"] for r in gecmis_rows
        if r.get("Tarih", "") >= otuz_gun_once
    }

    uygun = [a for a in havuz if a["soz"] not in son_30_gun_sozler]

    if not uygun:
        # Havuzun tamamı son 30 günde kullanılmış - en eski kullanılanı
        # (ya da hiç kullanılmamışsa onu) tercih ederek gevşet.
        soz_son_kullanim = {}
        for r in gecmis_rows:
            soz_son_kullanim[r["Soz"]] = max(soz_son_kullanim.get(r["Soz"], ""), r.get("Tarih", ""))
        havuz_siral = sorted(havuz, key=lambda a: soz_son_kullanim.get(a["soz"], ""))
        en_eski_tarih = soz_son_kullanim.get(havuz_siral[0]["soz"], "")
        uygun = [a for a in havuz_siral if soz_son_kullanim.get(a["soz"], "") == en_eski_tarih]

    return random.choice(uygun)


def aforizma_gonderildi_isaretle(soz):
    ws = get_aforizma_gecmis_sheet()
    bugun = datetime.datetime.now(TR_TZ).strftime("%Y-%m-%d")
    guvenli_append_row(ws, [bugun, soz])


def sureyi_dakikaya_cevir(text):
    """SLM'in SURE_DAKIKA alanı boş/geçersiz gelirse devreye giren basit
    regex tabanlı bir güvenlik ağı - 'X saat', 'Y dakika', 'yarım saat',
    'bir buçuk saat' gibi yaygın kalıpları yakalar. Süre çıkaramazsa None
    döner (kesin bilmediğimiz bir sayıyı ASLA uydurmayız). handle_update.py
    (anlık cevap) VE analiz.py (haftalık trend analizi, Koç) tarafından
    paylaşılıyor - bu yüzden common.py'de, tek bir yerde tutuluyor."""
    metin = text.lower()
    toplam = 0.0
    bulundu = False

    if re.search(r"bir\s*buçuk\s*saat|1[.,]5\s*saat", metin):
        toplam += 90
        bulundu = True
    elif "yarım saat" in metin:
        toplam += 30
        bulundu = True
    else:
        saat_match = re.search(r"(\d+(?:[.,]\d+)?)\s*saat", metin)
        if saat_match:
            toplam += float(saat_match.group(1).replace(",", ".")) * 60
            bulundu = True

    dakika_match = re.search(r"(\d+)\s*dak", metin)
    if dakika_match:
        toplam += int(dakika_match.group(1))
        bulundu = True

    return int(round(toplam)) if bulundu else None


SOSYAL_MEDYA_LIMIT_VARSAYILAN = 90


def sosyal_medya_limit_dakika():
    """Kullanıcının güncel günlük boşa-vakit sınırını döndürür. Artık
    sabit bir Python sabiti DEĞİL - Durum sekmesinde tutuluyor, böylece
    Koç (analiz.py) kullanıcının onayıyla bu sınırı değiştirebilir
    (bkz. 'Boşa vakit trend analizi' Koç önerisi)."""
    deger = get_deger("sosyal_medya_limit_dakika")
    try:
        return int(deger)
    except (TypeError, ValueError):
        return SOSYAL_MEDYA_LIMIT_VARSAYILAN


def sosyal_medya_limit_ayarla(yeni_limit):
    set_deger("sosyal_medya_limit_dakika", str(int(yeni_limit)))


def rutin_serisi_hesapla(rutin_isim):
    """[MULTI-AGENT ROL: DEĞERLENDİRİCİ] Bu fonksiyon Değerlendirici
    agent'ının çekirdeği - ham veriyi (Takip) örüntüye (seri/kaçırma)
    çevirir. gonder.py (Toplayıcı) ve analiz.py (Koç) bu fonksiyonu çağırır.

    Dünden geriye doğru gidip kaç gündür kesintisiz yapıldığını
    (streak) ya da kaç gündür kesintisiz kaçırıldığını (miss_streak)
    hesaplar. 'Telafi' durumu nötr bir sıfırlama noktasıdır - ne seriyi
    uzatır (tam kaliteli tamamlama değil) ne de kaçırma sayılır (bir şey
    yapılmıştır) - o günde durma noktası olur."""
    ws = get_sheet()
    rows = ws.get_all_records()
    gunluk_durum = {}
    for r in rows:
        if r.get("Görev") != rutin_isim:
            continue
        try:
            tarih = datetime.datetime.strptime(r["Tarih"], "%Y-%m-%d").date()
        except (ValueError, KeyError):
            continue
        gunluk_durum[tarih] = r.get("Durum")

    bugun = datetime.datetime.now(TR_TZ).date()
    streak = 0
    miss_streak = 0
    gun = bugun - datetime.timedelta(days=1)
    while True:
        durum = gunluk_durum.get(gun)
        if durum is None:
            break
        if durum == "Telafi":
            break  # nötr durak noktası - ne uzat ne kaçırma say
        if durum == "Yapıldı":
            if miss_streak > 0:
                break
            streak += 1
        else:  # "Yapılmadı"
            if streak > 0:
                break
            miss_streak += 1
        gun -= datetime.timedelta(days=1)
    return streak, miss_streak


def haftalik_rutin_serisi_hesapla(rutin_isim):
    """rutin_serisi_hesapla'nın HAFTALIK rutinler (Oda tozu alma vb.) için
    eşleniği - günler yerine HAFTALAR üzerinden gider. Geçen haftadan
    geriye doğru bakıp kaç HAFTA üst üste tamamlandığını (streak) ya da
    kaçırıldığını (miss_streak) hesaplar. Bu hafta hâlâ devam ettiği için
    (henüz bitmediği için) hesaplamaya dahil edilmez - GEÇEN haftadan
    başlar."""
    ws = get_haftalik_rutin_takip_sheet()
    rows = ws.get_all_records()
    hafta_durum = {}
    for r in rows:
        if r.get("Isim") != rutin_isim:
            continue
        hafta_durum[r.get("HaftaBaslangic")] = r.get("Durum")

    bugun = datetime.datetime.now(TR_TZ).date()
    bu_hafta_pazartesi = bugun - datetime.timedelta(days=bugun.weekday())
    streak = 0
    miss_streak = 0
    hafta_baslangic = bu_hafta_pazartesi - datetime.timedelta(days=7)  # geçen hafta
    while True:
        anahtar = hafta_baslangic.strftime("%Y-%m-%d")
        durum = hafta_durum.get(anahtar)
        if durum is None:
            break
        if durum == "Telafi":
            break
        if durum == "Yapıldı":
            if miss_streak > 0:
                break
            streak += 1
        else:  # "Yapılmadı" ya da hâlâ "Bekliyor" (hafta kapandığı için kaçırılmış sayılır)
            if streak > 0:
                break
            miss_streak += 1
        hafta_baslangic -= datetime.timedelta(days=7)
    return streak, miss_streak


def turkce_disi_karakter_var_mi(metin):
    """Çince, Arapça, Kiril vb. beklenmedik alfabelerden karakter olup
    olmadığını kontrol eder - model 'dil kayması' yaşarsa yakalamak için."""
    for ch in metin:
        kod = ord(ch)
        if kod > 0x2FF and kod not in (0x2018, 0x2019, 0x201C, 0x201D, 0x2026):
            return True
    return False


def get_slm_log_sheet():
    """[MULTI-AGENT ROL: RAPOR] Sınıflandırma kararlarının ham prompt/cevap
    kaydını tutar - panelin 'SLM sınıflandırma kararları' bölümü için.
    Sadece bu fonksiyon eklendikten SONRAKİ kararlar burada olur, geçmişe
    dönük değildir."""
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("SLMLog")
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="SLMLog", rows=1000, cols=5)
        ws.update(values=[["Tarih", "Saat", "Kategori", "MesajOzet", "Detay"]], range_name="A1:E1")
    return ws


def log_slm_karari(kategori, mesaj_ozet, prompt, cevap):
    """Bir sınıflandırma kararının tam prompt+cevabını SLMLog'a ekler."""
    try:
        ws = get_slm_log_sheet()
        now = datetime.datetime.now(TR_TZ)
        detay = f"PROMPT:\n{prompt}\n\nCEVAP (ham):\n{cevap}"
        ws.append_row([
            now.strftime("%Y-%m-%d"), now.strftime("%H:%M"),
            kategori, mesaj_ozet[:80], detay[:49000],
        ])
    except Exception as e:
        print(f"SLM logu kaydedilemedi (kritik değil, devam ediliyor): {e}")


def get_anlasmazlik_log_sheet():
    """[MULTI-AGENT ROL: RAPOR] Kural katmanı ile SLM(3b)'nin çeliştiği
    (ve bu yüzden 7b'ye eskale edilen) anları kaydeder. Zamanla '3b hangi
    kalıplarda gerçekten zayıf' sorusuna gerçek veriyle cevap vermek,
    ileride prompt/kural ayarlaması yapmak için kullanılabilir."""
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("AnlasmazlikLog")
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="AnlasmazlikLog", rows=500, cols=6)
        ws.update(
            values=[["Tarih", "Saat", "Mesaj", "KuralTahmini", "SLM3bKarari", "SLM7bKarari"]],
            range_name="A1:F1",
        )
    return ws


def log_anlasmazlik(mesaj, kural_tahmini, slm_3b_karari, slm_7b_karari):
    """Kural katmanı ile 3b modelin sınıflandırma anlaşmazlığını kaydeder."""
    try:
        ws = get_anlasmazlik_log_sheet()
        now = datetime.datetime.now(TR_TZ)
        guvenli_append_row(ws, [
            now.strftime("%Y-%m-%d"), now.strftime("%H:%M"),
            mesaj[:200], kural_tahmini, slm_3b_karari, str(slm_7b_karari)[:200],
        ])
    except Exception as e:
        print(f"Anlaşmazlık logu kaydedilemedi (kritik değil, devam ediliyor): {e}")


_AY_ISIMLERI = {
    "ocak": 1, "şubat": 2, "subat": 2, "mart": 3, "nisan": 4, "mayıs": 5,
    "mayis": 5, "haziran": 6, "temmuz": 7, "ağustos": 8, "agustos": 8,
    "eylül": 9, "eylul": 9, "ekim": 10, "kasım": 11, "kasim": 11,
    "aralık": 12, "aralik": 12,
}


def metinden_tarih_cikar(text):
    """Serbest metinde 'dün' ya da '15 Temmuz' gibi Türkçe bir tarih
    referansı var mı diye bakar. Bulursa YYYY-MM-DD döndürür, yoksa None
    (None = 'bugün' anlamına gelir, çağıran taraf varsayılan kullanır)."""
    metin = text.lower()
    bugun = datetime.datetime.now(TR_TZ).date()

    if re.search(r"\bdün(kü|den|ü)?\b", metin):
        return (bugun - datetime.timedelta(days=1)).strftime("%Y-%m-%d")

    eslesme = re.search(r"\b(\d{1,2})\s+([a-zçğıöşü]+)\b", metin)
    if eslesme:
        gun = int(eslesme.group(1))
        ay_adi = eslesme.group(2)
        if ay_adi in _AY_ISIMLERI and 1 <= gun <= 31:
            ay = _AY_ISIMLERI[ay_adi]
            yil = bugun.year
            try:
                aday_tarih = datetime.date(yil, ay, gun)
                if aday_tarih > bugun:
                    aday_tarih = datetime.date(yil - 1, ay, gun)
                return aday_tarih.strftime("%Y-%m-%d")
            except ValueError:
                pass

    return None


def guvenli_append_row(ws, degerler):
    """gspread'in append_row'u bazen (özellikle bir sekme Google Sheets'in
    'Tabloya Dönüştür' özelliğiyle bir Tabloya çevrilmişse - bkz.
    GunlukGorevler'de yaşanan gerçek olay) sessizce başarısız oluyor. Bu
    fonksiyon önce normal append_row'u dener, başarısız olursa ham Google
    Sheets API'siyle (values.append) tekrar dener - bu yöntem Tablo
    yapısıyla daha uyumlu çalışıyor (gerçek olayda doğrulandı)."""
    try:
        ws.append_row(degerler)
        return
    except Exception as e:
        print(f"append_row başarısız ({e}), ham API ile tekrar deneniyor...")

    creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES)
    gc = gspread.authorize(creds)
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{SHEET_ID}/values/{ws.title}!A1:append"
    params = {"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"}
    body = {"values": [degerler]}
    resp = gc.http_client.request("POST", url, params=params, json=body)
    if resp.status_code != 200:
        raise RuntimeError(f"Ham API de başarısız: {resp.status_code} {resp.text[:500]}")
    print("Ham API ile başarıyla eklendi.")


_VARSAYILAN_HAFTALIK_RUTINLER = [
    {"id": "oda_tozu", "isim": "Oda tozu alma"},
]

_haftalik_rutinler_cache = None


def get_haftalik_rutinler_sheet():
    """Haftalık rutinlerin TANIMLARINI tutar (günlük Rutinler sekmesinin
    haftalık eşleniği). Günü önemli değil - hafta içinde herhangi bir
    zaman tamamlanabilir."""
    global _haftalik_rutinler_cache
    if _haftalik_rutinler_cache is not None:
        return _haftalik_rutinler_cache
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("HaftalikRutinler")
        if not ws.get_all_values() or not any(ws.get_all_values()[0]):
            raise gspread.WorksheetNotFound
    except gspread.WorksheetNotFound:
        try:
            ws = spreadsheet.worksheet("HaftalikRutinler")
        except gspread.WorksheetNotFound:
            ws = spreadsheet.add_worksheet(title="HaftalikRutinler", rows=50, cols=3)
        ws.update(values=[["RutinID", "Isim", "Aktif"]], range_name="A1:C1")
        for r in _VARSAYILAN_HAFTALIK_RUTINLER:
            ws.append_row([r["id"], r["isim"], "TRUE"])
    _haftalik_rutinler_cache = ws
    return ws


def get_aktif_haftalik_rutinler():
    ws = get_haftalik_rutinler_sheet()
    rows = ws.get_all_records()
    return [
        {"id": r["RutinID"], "isim": r["Isim"], "gun": rutin_gunu(r.get("Gun", ""))}
        for r in rows
        if str(r.get("Aktif", "TRUE")).strip().upper() != "FALSE"
    ]


# Belirli güne bağlı haftalık rutinler (HaftalikRutinler > Gun sütunu; boş = haftanın herhangi günü).
GUN_ADLARI = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]
HAFTALIK_KONTROL_GUNLERI = {2, 6}  # Çarşamba (hafta_ortasi) ve Pazar (pazar): ayrı mesaj gönderilmez


def rutin_gunu(metin):
    """"Cumartesi" -> 5; boş ya da tanınmayan -> None (gün şartı yok)."""
    ad = str(metin or "").strip().replace("İ", "i").replace("I", "ı").lower()
    return GUN_ADLARI.index(ad) if ad in GUN_ADLARI else None


def vakti_gelmemis_rutinler(rutinler, bugun=None):
    """Günü bu hafta henüz gelmemiş rutinlerin ID kümesi: bunlar sorulmaz."""
    gun = (bugun or datetime.datetime.now(TR_TZ).date()).weekday()
    return {r["id"] for r in rutinler if r.get("gun") is not None and r["gun"] > gun}


def bugunun_gunlu_rutinleri():
    """Günü BUGÜN olan ve hâlâ Bekliyor haftalık rutinler: [(satır no, isim)].
    Haftanın takip satırı yoksa oluşturur."""
    bugun = datetime.datetime.now(TR_TZ).date()
    gunluler = [r for r in get_aktif_haftalik_rutinler() if r["gun"] == bugun.weekday()]
    if not gunluler:
        return []
    ws = get_haftalik_rutin_takip_sheet()
    hafta = hafta_baslangic_str()
    rows = ws.get_all_values()
    mevcut = {row[1] for row in rows[1:] if len(row) >= 2 and row[0] == hafta}
    eksik = [r for r in gunluler if r["id"] not in mevcut]
    for r in eksik:
        guvenli_append_row(ws, [hafta, r["id"], r["isim"], "Bekliyor"])
    if eksik:
        rows = ws.get_all_values()
    idler = {r["id"] for r in gunluler}
    return [(no, row[2]) for no, row in enumerate(rows[1:], start=2)
            if len(row) >= 4 and row[0] == hafta and row[1] in idler and row[3] == "Bekliyor"]


def get_haftalik_rutin_takip_sheet():
    """Her haftanın TAKİP kaydını tutar (HaftalikHedefler ile aynı desen -
    HaftaBaslangic, RutinID, Isim, Durum). Yeni bir hafta başladığında
    satırlar otomatik oluşturulur - kullanıcı elle bir şey yazmaz."""
    spreadsheet = get_sheet().spreadsheet
    try:
        ws = spreadsheet.worksheet("HaftalikRutinTakip")
    except gspread.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title="HaftalikRutinTakip", rows=500, cols=4)
        ws.update(values=[["HaftaBaslangic", "RutinID", "Isim", "Durum"]], range_name="A1:D1")
    return ws


def get_bekleyen_soru():
    """Bekleyen soruyu döndürür - ama BAYATSA (bugünden değilse) otomatik
    olarak geçersiz sayar ve temizler. Bu, bir cevabın işlenmemesi/hata
    vermesi yüzünden sonsuza kadar takılı kalmasını önler."""
    ws = get_durum_sheet()
    deger = ws.acell("B2").value or ""
    if not deger:
        return ""
    tarih = get_deger("bekleyen_soru_tarihi")
    bugun = datetime.datetime.now(TR_TZ).strftime("%Y-%m-%d")
    if tarih and tarih != bugun:
        print(f"Bayat bekleyen_soru ('{deger}', {tarih} tarihli) bulundu, temizleniyor.")
        ws.update_acell("B2", "")
        return ""
    return deger


def update_zaten_islendi_mi(update_id):
    """dinle.py (saatlik yedek) ile anlık webhook işleyişinin AYNI update'i
    nadiren aynı anda işlemesini önler. Sheets üzerinden hızlı, anlık bir
    'bu update işlendi mi' kontrolü - SADECE kontrol eder, işaretlemez
    (işaretleme işlem BAŞARIYLA bittikten sonra update_islendi_isaretle
    ile ayrıca yapılır - böylece bir çökme durumunda mesaj kaybolmaz,
    dinle.py hâlâ yeniden deneyebilir)."""
    return bool(get_deger(f"islendi_{update_id}"))


def update_islendi_isaretle(update_id):
    """Bir update BAŞARIYLA işlendikten SONRA çağrılır."""
    set_deger(f"islendi_{update_id}", "1")


def get_sheet():
    global _sheet_cache
    if _sheet_cache is not None:
        return _sheet_cache
    creds = Credentials.from_service_account_file(CREDENTIALS_FILE, scopes=SCOPES)
    client = gspread.authorize(creds)
    spreadsheet = _retry(lambda: client.open_by_key(SHEET_ID))
    try:
        worksheet = spreadsheet.worksheet("Takip")
    except gspread.WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(title="Takip", rows=1000, cols=6)
        worksheet.append_row(["Tarih", "Saat", "Görev", "Durum", "Detay"])
    _sheet_cache = worksheet
    return worksheet


def log_to_sheet(gorev, durum, detay="", tarih=None):
    """Aynı gün için aynı görev/rutin adına ikinci bir kayıt gelirse
    (ör. çift tıklama, ya da önce Evet sonra Hayır basılması) YENİ satır
    açmaz - var olan satırın üzerine yazar. Son basılan her zaman kazanır,
    kopya satır asla oluşmaz.

    tarih: belirtilmezse "şu an"ın tarihi kullanılır (rutinler için doğru
    olan budur). Ad-hoc görevler için, görevin KENDİ tarihi verilmeli -
    yoksa gece yarısından sonra işaretlenen bir görev, aslında ait olduğu
    günden farklı bir tarihe loglanmış olur."""
    now = datetime.datetime.now(TR_TZ)
    bugun = tarih or now.strftime("%Y-%m-%d")
    saat = now.strftime("%H:%M")

    ws = get_sheet()
    rows = ws.get_all_values()
    for i, row in enumerate(rows[1:], start=2):
        if len(row) >= 3 and row[0] == bugun and row[2] == gorev:
            ws.update(values=[[bugun, saat, gorev, durum, detay]], range_name=f"A{i}:E{i}")
            print(f"Sheets'te güncellendi (üzerine yazıldı): {durum}")  # loglar herkese açık: içerik yok
            return

    ws.append_row([bugun, saat, gorev, durum, detay])
    print(f"Sheets'e yazıldı: {durum}")


def satir_imzasi(*parcalar):
    """Bir satırın (tarih + metin gibi) kısa, kararlı parmak izi. Butonlar
    satır NUMARASI taşıyordu; temizle.py eski satırları silince numaralar
    kayıyor ve eski bir mesajdaki buton boş ya da BAŞKA bir satıra yazıyordu
    (gerçek olay: 'None kaydedildi'). İmza sayesinde callback, satırın hâlâ
    aynı görev olup olmadığını doğrulayabilir ya da doğru satırı arayıp bulur."""
    ham = "|".join((p or "").strip().lower() for p in parcalar)
    return hashlib.md5(ham.encode("utf-8")).hexdigest()[:5]


# kaynak -> (sheet getter adı, imzayı oluşturan sütun indeksleri, metin sütunu indeksi)
_BUTON_KAYNAKLARI = {
    "gorev": ("get_gorevler_sheet", (0, 2), 2),
    "hedef": ("get_haftalik_sheet", (0, 1), 1),
    "haftarutin": ("get_haftalik_rutin_takip_sheet", (0, 2), 2),
}


def _satir_imzasi_hesapla(kaynak, satir):
    _, sutunlar, _ = _BUTON_KAYNAKLARI[kaynak]
    return satir_imzasi(*[satir[i] if i < len(satir) else "" for i in sutunlar])


def _satir_dolu_mu(kaynak, satir):
    _, _, metin_sutunu = _BUTON_KAYNAKLARI[kaynak]
    return len(satir) > metin_sutunu and bool(str(satir[metin_sutunu]).strip())


def butonlara_imza_ekle(buttons):
    """Gönderilmeden hemen ÖNCE butonlardaki satır numaralarının işaret ettiği
    satırları okuyup callback_data'ya imza ekler:
    gorev_<satır>_<sonuc> -> gorev_<satır>_<imza>_<sonuc>,
    sil_gorev_<satır> -> sil_gorev_<satır>_<imza>. Okuma başarısız olursa
    butonlar olduğu gibi (eski biçim) gider - callback yine boş satırı
    reddeder."""
    kalip_islem = re.compile(r"^(gorev|hedef|haftarutin)_(\d+)_(evet|hayir)$")
    kalip_sil = re.compile(r"^sil_(gorev|hedef)_(\d+)$")
    gerekenler = set()
    for satir in buttons:
        for b in satir:
            veri = b.get("callback_data", "")
            m = kalip_islem.match(veri) or kalip_sil.match(veri)
            if m:
                gerekenler.add(m.group(1))
    if not gerekenler:
        return buttons

    degerler = {}
    for kaynak in gerekenler:
        try:
            getter = globals()[_BUTON_KAYNAKLARI[kaynak][0]]
            degerler[kaynak] = getter().get_all_values()
        except Exception as e:
            print(f"butonlara_imza_ekle: {kaynak} okunamadı ({e}), imzasız gidiyor.")

    yeni = copy.deepcopy(buttons)
    for satir in yeni:
        for b in satir:
            veri = b.get("callback_data", "")
            m = kalip_islem.match(veri)
            if m:
                kaynak, no, sonuc = m.group(1), int(m.group(2)), m.group(3)
                tum = degerler.get(kaynak)
                if tum and 0 < no <= len(tum) and _satir_dolu_mu(kaynak, tum[no - 1]):
                    b["callback_data"] = f"{kaynak}_{no}_{_satir_imzasi_hesapla(kaynak, tum[no - 1])}_{sonuc}"
                continue
            m = kalip_sil.match(veri)
            if m:
                kaynak, no = m.group(1), int(m.group(2))
                tum = degerler.get(kaynak)
                if tum and 0 < no <= len(tum) and _satir_dolu_mu(kaynak, tum[no - 1]):
                    b["callback_data"] = f"sil_{kaynak}_{no}_{_satir_imzasi_hesapla(kaynak, tum[no - 1])}"
    return yeni


def callback_satirini_coz(kaynak, satir_no, imza):
    """Bir butonun işaret ettiği satırı GÜVENLE çözer. Döner: (ws, satır_no,
    satır_değerleri); bulunamazsa satır_no None. İmza varsa: numaradaki satır
    imzayla eşleşiyorsa o; değilse tüm sheet'te imzaya göre arar (satırlar
    kaymış olabilir). İmza yoksa (eski buton): sadece o numarada DOLU bir satır
    varsa kabul edilir - boş satıra asla yazılmaz."""
    getter = globals()[_BUTON_KAYNAKLARI[kaynak][0]]
    ws = getter()
    tum = ws.get_all_values()
    if imza:
        if 0 < satir_no <= len(tum) and _satir_dolu_mu(kaynak, tum[satir_no - 1]) \
                and _satir_imzasi_hesapla(kaynak, tum[satir_no - 1]) == imza:
            return ws, satir_no, tum[satir_no - 1]
        for i, satir in enumerate(tum[1:], start=2):
            if _satir_dolu_mu(kaynak, satir) and _satir_imzasi_hesapla(kaynak, satir) == imza:
                return ws, i, satir
        return ws, None, None
    if 1 < satir_no <= len(tum) and _satir_dolu_mu(kaynak, tum[satir_no - 1]):
        return ws, satir_no, tum[satir_no - 1]
    return ws, None, None


def send_message(text, buttons=None):
    payload = {"chat_id": CHAT_ID, "text": f"PROVA · {text}" if TEST_MODU else text}
    if buttons:
        try:
            buttons = butonlara_imza_ekle(buttons)
        except Exception as e:
            print(f"Buton imzası eklenemedi ({e}), olduğu gibi gönderiliyor.")
        payload["reply_markup"] = {"inline_keyboard": buttons}
    requests.post(f"{BASE_URL}/sendMessage", json=payload)


NOT_URL = "https://poke-telegram-webhook.ediz-kacmaz19.workers.dev/app/not"


def not_ref(tur, tarih, ad):
    """worker/notref.js notRef ile AYNI olmalı (tur: gorev|hedef|haftarutin)."""
    ham = "|".join(str(p or "").strip().lower() for p in (tur, tarih, ad))
    return hashlib.md5(ham.encode("utf-8")).hexdigest()[:10]


def not_butonu(tur, tarih, ad, etiket="Not ekle"):
    """Onay mesajının altındaki not formu butonu (bağlantıda görev adı taşınmaz)."""
    return {"text": etiket, "web_app": {"url": f"{NOT_URL}?r={not_ref(tur, tarih, ad)}"}}


def answer_callback(callback_query_id):
    requests.post(
        f"{BASE_URL}/answerCallbackQuery",
        json={"callback_query_id": callback_query_id},
    )


def load_last_update_id():
    if os.path.exists(OFFSET_FILE):
        with open(OFFSET_FILE, "r") as f:
            content = f.read().strip()
            if content:
                return int(content)
    return None


def save_last_update_id(update_id):
    with open(OFFSET_FILE, "w") as f:
        f.write(str(update_id))
