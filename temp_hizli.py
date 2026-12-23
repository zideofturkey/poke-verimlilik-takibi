import hashlib, time, requests, common
from common import get_sheet, get_gorevler_sheet, get_haftalik_sheet, get_haftalik_rutin_takip_sheet, satir_imzasi, hafta_baslangic_str, BOT_TOKEN, CHAT_ID
bugun_str = lambda: common.datetime.datetime.now(common.TR_TZ).strftime("%Y-%m-%d")
W = "https://poke-telegram-webhook.ediz-kacmaz19.workers.dev/"
H = {"X-Telegram-Bot-Api-Secret-Token": hashlib.sha256(f"poke-webhook:{BOT_TOKEN}".encode()).hexdigest()}
g, h, r, t = get_gorevler_sheet(), get_haftalik_sheet(), get_haftalik_rutin_takip_sheet(), get_sheet()
def bas(data):
    return requests.post(W, headers=H, json={"callback_query": {"id": "0", "data": data, "from": {"id": int(CHAT_ID)}, "message": {"chat": {"id": int(CHAT_ID)}}}}, timeout=20).status_code
def bekle(kosul):
    s = time.time()
    while time.time() - s < 60:
        if kosul(): return f"GEÇTİ {time.time()-s:.1f} sn"
        time.sleep(1)
    return "KALDI"
def satir(ws, metin):
    return next(((i, s) for i, s in enumerate(ws.get_all_values(), 1) if metin in s), (None, None))
try:
    g.append_row([bugun_str(), "", "ZZTEST görev", "Bekliyor"]); h.append_row([hafta_baslangic_str(), "ZZTEST hedef", "Bekliyor"])
    r.append_row([hafta_baslangic_str(), "zz", "ZZTEST tekrar", "Bekliyor"])
    for ws, metin, onek, imza_bas, sutun in ((g, "ZZTEST görev", "gorev", bugun_str(), 3), (h, "ZZTEST hedef", "hedef", hafta_baslangic_str(), 2), (r, "ZZTEST tekrar", "haftarutin", hafta_baslangic_str(), 3)):
        no, _ = satir(ws, metin)
        print(onek, "http", bas(f"{onek}_{no}_{satir_imzasi(imza_bas, metin)}_evet"))
        print(onek, bekle(lambda: satir(ws, metin)[1][sutun] == "Yapıldı"))
    print("takip görev", bekle(lambda: satir(t, "ZZTEST görev")[0] is not None))
    print("rutin http", bas(f"rutin_ZZTESTR_{bugun_str()}_hayir"))
    print("rutin", bekle(lambda: satir(t, "ZZTESTR")[0] is not None))
    time.sleep(8)
finally:
    for ws in (t, g, h, r):
        for i, s in reversed(list(enumerate(ws.get_all_values(), 1))):
            if any(c.startswith("ZZTEST") for c in s): ws.delete_rows(i)
    print("kalan test satırı:", sum(any(c.startswith("ZZTEST") for c in s) for ws in (t, g, h, r) for s in ws.get_all_values()))
