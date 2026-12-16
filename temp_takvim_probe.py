import datetime as dt
import takvim as t
cikti = []
t.send_message = lambda x, buttons=None: print("MSG>>", x.replace("\n", " ⏎ "))
t.get_deger = lambda k, v="": v
t.set_deger = lambda k, v: None
simdi = dt.datetime.now(t.TR_TZ)
evler = t.etkinlikleri_getir(simdi.replace(hour=0, minute=0, second=0, microsecond=0), simdi + dt.timedelta(days=36))
print("EVLER", len(evler))
for e in evler[:40]:
    print("EV", e["baslangic"].isoformat(), "gun" if e["tum_gun"] else "saat", e["hatirlatmalar"], e["baslik"][:60])
print("PLAN-ŞİMDİ:", [e["baslik"][:40] for e in evler if t.bildirim_planla(e, simdi, False)])
t.takvim_sorgu_cevapla("bu hafta takvimimde ne var")
t.takvim_sorgu_cevapla("yarın ajandam")
t.aksam_ozeti_kontrol(simdi.replace(hour=23, minute=5))
# yazma testi: tüm gün test etkinliği oluştur, doğrula, sil
yarin = simdi.date() + dt.timedelta(days=2)
eid = t.etkinlik_ekle("POKE TEST (otomatik silinecek)", yarin)
print("OLUSTU", eid)
s = t._oturum()
r = s.get(t._API.format(t.TAKVIM_ID) + "/" + eid); print("OKUNDU", r.status_code, r.json().get("summary"))
r = s.delete(t._API.format(t.TAKVIM_ID) + "/" + eid); print("SILINDI", r.status_code)
