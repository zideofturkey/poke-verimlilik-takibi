"""GEÇİCİ: 31 Aralık akışı simülasyonu. Mesajlar 'TEST' önekiyle gider; loga yalnızca sayaç."""
import datetime
from common import TR_TZ, set_deger, get_deger
import yillik as y

sahte = datetime.datetime(2026, 12, 31, 10, 30, tzinfo=TR_TZ)
y._simdi = lambda: sahte
orijinal = y._send
y._send = lambda text, buttons=None: orijinal("🧪 TEST (31 Aralık simülasyonu, gerçek değil)\n\n" + text, buttons)

set_deger("yillik_yilsonu_asama", "")
y._yilsonu_kontrol(sahte)
print("asama1:", get_deger("yillik_yilsonu_asama"))
metin, yorum = y.degerlendirme_metni(2026)
print(f"degerlendirme OK uzunluk={len(metin)} slm_yorum_var={bool(yorum)}")
y._degerlendirme_gonder(2026)
set_deger("yillik_yilsonu_asama", "")
print("temizlendi:", repr(get_deger("yillik_yilsonu_asama")))
