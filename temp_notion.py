import notion_kitap
try:
    for y in (2025, 2026, 2027):
        print("SONUC", y, notion_kitap.kitap_sayisi(y))
except Exception as e:
    print("SONUC hata", type(e).__name__, getattr(getattr(e, "response", None), "status_code", ""))
