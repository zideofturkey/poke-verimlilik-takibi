import json, time, common, panel_veri_uret as p
def calistir():
    once = common.SHEETS_SAYAC["cagri"]
    p.main()
    with open("panel/data.json", encoding="utf-8") as f:
        return json.load(f), common.SHEETS_SAYAC["cagri"] - once
a, na = calistir()
time.sleep(70)
istek = common.gspread.http_client.HTTPClient.request
gercek = {"n": 0}
def say(self, *x, **y):
    gercek["n"] += 1
    return istek(self, *x, **y)
common.gspread.http_client.HTTPClient.request = say
common.okuma_onbellegi_ac()
common.get_sheet()
onceki = gercek["n"]
b, _ = calistir()
oynak = {"guncellenme", "sonGuncelleme", "uretim_zamani", "workflowGecmisi", "workflowTurOzet", "takvim"}
print("SONUC onbelleksiz istek:", na, "| onbellekli Sheets istegi:", gercek["n"] - onceki)
print("SONUC anahtar sayisi:", len(a), len(b), "| farkli anahtarlar:", sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k) and k not in oynak))
