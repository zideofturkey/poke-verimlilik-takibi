import datetime, hashlib, hmac, json, os, time, urllib.parse, requests
from common import get_sheet, not_butonu, not_ref, TR_TZ
import komutlar, panel_veri_uret
W = "https://poke-telegram-webhook.ediz-kacmaz19.workers.dev/app/not"
BOT, CHAT = os.environ["BOT_TOKEN"].strip(), os.environ["CHAT_ID"].strip()
AD = "ZZTEST not"
dun = (datetime.datetime.now(TR_TZ).date() - datetime.timedelta(days=1)).isoformat()
kitap = get_sheet().spreadsheet
gorevler, notlar = kitap.worksheet("GunlukGorevler"), kitap.worksheet("Notlar")

def init():
    p = {"auth_date": str(int(time.time())), "user": json.dumps({"id": int(CHAT)})}
    k = hmac.new(b"WebAppData", BOT.encode(), hashlib.sha256).digest()
    p["hash"] = hmac.new(k, "\n".join(f"{a}={p[a]}" for a in sorted(p)).encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(p)

def iste(yol, **ek):
    t = time.time()
    r = requests.post(f"{W}/{yol}", json={"initData": init(), **ek}, timeout=60)
    return r.status_code, r.json(), round(time.time() - t, 1)

def testte(): return [r[3:5] for r in notlar.get_all_values()[1:] if len(r) > 2 and r[2] == AD]

try:
    gorevler.append_row([dun, "", AD, "Yapılmadı"], value_input_option="RAW")
    ref = not_ref("gorev", dun, AD)
    kod, c, sn = iste("liste", r=ref)
    turler = {}
    for k in c.get("liste", []): turler[k["tur"]] = turler.get(k["tur"], 0) + 1
    print("SONUC liste", kod, sn, "sn; test kaydı bulundu:", any(k["r"] == ref for k in c.get("liste", [])), turler)
    print("SONUC kaydet", iste("kaydet", r=ref, sebep="Unuttum", **{"not": "zz"})[:3], testte())
    print("SONUC panel verisi:", sum(n["ad"] == AD for n in panel_veri_uret.not_listesi()))
    print("SONUC düzenle", iste("kaydet", r=ref, sebep="", **{"not": "zz2"})[0], testte())
    print("SONUC sil", iste("kaydet", r=ref)[0], testte())
    y = requests.post(f"https://api.telegram.org/bot{BOT}/sendMessage", json={"chat_id": CHAT, "text": "test",
        "disable_notification": True, "reply_markup": {"inline_keyboard": [[not_butonu("gorev", dun, AD)]]}}, timeout=30).json()
    print("SONUC buton Telegram'ca kabul:", y.get("ok"), y.get("description", ""))
    if y.get("ok"):
        requests.post(f"https://api.telegram.org/bot{BOT}/deleteMessage", json={"chat_id": CHAT, "message_id": y["result"]["message_id"]}, timeout=30)
    komutlar.mesaj_isle("/notlar")
    print("SONUC /notlar gönderildi")
finally:
    for i, r in reversed(list(enumerate(gorevler.get_all_values(), start=1))):
        if len(r) > 2 and r[2] == AD: gorevler.delete_rows(i)
    print("SONUC kalan test satırı:", sum(AD in r for r in gorevler.get_all_values()), "not:", len(testte()))
