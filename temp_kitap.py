import notion_kitap as n
for y in (2025, 2026, 2027):
    l = n.kitaplar(y)
    # yalnız sayaç: kitap adı/puanı loga yazılmaz
    print("SONUC", y, len(l), "tarih çözülen:", sum(any(k["tarih"].endswith(a) for a in n.AY_KISA) for k in l),
          "yalnız ay/serbest:", sum(bool(k["tarih"]) and not any(k["tarih"].endswith(a) for a in n.AY_KISA) for k in l),
          "puanlı:", sum(bool(k["puan"]) for k in l))
