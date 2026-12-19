"""GEÇİCİ: Notion + Sheet bağlayıcı denemesi. Loga yalnızca sayaç/OK yazar."""
import os, sys, requests, gspread
from google.oauth2.service_account import Credentials

PORTFOY_ID = "1zpFAXXxdpuxzEsTETY4ofhqZOmBPEHmCzkGbLQ9OTt0"
BOOKED = "3ef51a8b44b04f8cb139174dae4f72f5"

def sheet_testi():
    creds = Credentials.from_service_account_file(
        "service_account.json",
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"])
    gc = gspread.authorize(creds)
    sh = gc.open_by_key(PORTFOY_ID)
    ws = sh.worksheet("Genel Portföy Dağılımı")
    v = ws.get("B29:E29", value_render_option="UNFORMATTED_VALUE")[0]
    tipler = [type(x).__name__ for x in v]
    yil = v[3]
    e17 = ws.get("E17", value_render_option="UNFORMATTED_VALUE")[0][0]
    log = sh.worksheet("Portfoy_Log").get("A1:B3", value_render_option="UNFORMATTED_VALUE")
    print(f"SHEET OK  satir29 tipleri={tipler} yil={yil} E17_sayi={isinstance(e17,(int,float))} log_satir={len(log)}")

def notion(path, params=None):
    r = requests.get("https://api.notion.com/v1/" + path, params=params, timeout=30,
        headers={"Authorization": "Bearer " + os.environ["NOTION_TOKEN"], "Notion-Version": "2022-06-28"})
    return r

def cocuklar(blok_id):
    out, cursor = [], None
    while True:
        r = notion(f"blocks/{blok_id}/children", {"page_size": 100, **({"start_cursor": cursor} if cursor else {})})
        if r.status_code != 200:
            print(f"NOTION HATA {r.status_code} {r.json().get('code')}"); sys.exit(1)
        j = r.json(); out += j["results"]
        if not j.get("has_more"): return out
        cursor = j["next_cursor"]

def metin(rt): return "".join(x.get("plain_text", "") for x in rt)

def notion_testi():
    import re
    bloklar = cocuklar(BOOKED)
    yil, sonuc = None, {}
    for b in bloklar:
        t = b["type"]
        if t in ("paragraph", "heading_1", "heading_2", "heading_3"):
            m = re.search(r"\b(20\d\d)\b", metin(b[t]["rich_text"]))
            if m: yil = int(m.group(1))
        elif t == "table":
            satirlar = cocuklar(b["id"])
            dolu, baslik_satiri = 0, 0
            for i, s in enumerate(satirlar):
                hucre = s["table_row"]["cells"]
                t1 = metin(hucre[1]).strip() if len(hucre) > 1 else ""
                if t1.lower() == "title":  # başlık satırı (has_column_header işaretli olmasa da)
                    baslik_satiri += 1; continue
                if t1: dolu += 1
            print(f"  tablo yil={yil} satir={len(satirlar)} has_column_header={b['table'].get('has_column_header')} baslik_satiri={baslik_satiri} dolu={dolu}")
            sonuc[yil] = dolu
    print("NOTION OK  yil->kitap:", dict(sorted(sonuc.items(), key=lambda x: str(x[0]))))

if __name__ == "__main__":
    for f in (sheet_testi, notion_testi):
        try: f()
        except SystemExit: raise
        except Exception as e: print(f"{f.__name__} HATA: {type(e).__name__}")
