import datetime, takvim
from common import TR_TZ
gun = datetime.date.today() + datetime.timedelta(days=30)
# Görev: ekle -> listede gör -> sil
gid = takvim.gorev_ekle("POKE TEST görev (silinecek)", gun, "test notu")
bulundu = [g for g in takvim.gorevleri_getir() if g["id"] == gid]
print("görev eklendi:", bool(gid), "listede:", len(bulundu), "gün/not ok:", bool(bulundu) and bulundu[0]["gun"] == gun and bulundu[0]["notlar"] == "test notu")
o = takvim._tasks_oturum(); r = o.delete(f"{takvim._TASKS_API}/lists/@default/tasks/{gid}", timeout=30)
print("görev silindi:", r.status_code)
print("silindikten sonra listede:", len([g for g in takvim.gorevleri_getir() if g["id"] == gid]))
# Etkinlik: açıklamalı ekle -> oku -> sil
eid = takvim.etkinlik_ekle("POKE TEST etkinlik (silinecek)", gun, datetime.time(9, 30), aciklama="test notu")
s = takvim._oturum(); u = takvim._API.format(takvim.TAKVIM_ID) + "/" + eid
ev = s.get(u, timeout=30).json()
print("etkinlik açıklama ok:", ev.get("description") == "test notu", "saat:", ev["start"]["dateTime"][11:16])
print("etkinlik silindi:", s.delete(u, timeout=30).status_code)
