/**
 * Panel worker'ı: statik dosyaları sunar + "günün sözü" yazı katmanlarını saklar (/api/soz).
 *
 * GÜVENLİK: bu worker'ın adresi Cloudflare Access arkasında - okuma/yazma yalnız oturum
 * açmış kişiye açık. Ek olarak Access başlığı olmayan istek reddedilir. Bu uç ASLA
 * Access'siz olan poke-telegram-webhook worker'ına taşınmamalı.
 */
const ANAHTAR = "panel_soz";
const json = (obj, status = 200) => new Response(JSON.stringify(obj), {
  status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
});
const sayi = (v, alt, ust, vars) => (Number.isFinite(v) ? Math.min(ust, Math.max(alt, v)) : vars);

const renk = (v, vars) => (/^#[0-9a-fA-F]{6}$/.test(v) ? v : vars);
const secim = (v, liste) => (liste.includes(v) ? v : liste[0]);

/** Yalnız bilinen alanları, sınırları içinde tutar. */
export function temizle(veri) {
  if (!veri || !Array.isArray(veri.katmanlar)) return null;
  return {
    katmanlar: veri.katmanlar.slice(0, 20).map((k) => ({
      metin: String(k?.metin ?? "").slice(0, 400),
      x: sayi(k?.x, -40, 140, 50), y: sayi(k?.y, -40, 140, 50),
      boyut: sayi(k?.boyut, 8, 400, 44),
      sx: sayi(k?.sx, 0.1, 8, 1), sy: sayi(k?.sy, 0.1, 8, 1),
      aci: sayi(k?.aci, -180, 180, 0), egim: sayi(k?.egim, -60, 60, 0),
      aynaX: !!k?.aynaX, aynaY: !!k?.aynaY,
      // font adı CSS'e tırnak içinde girer: tırnak/noktalama kabul edilmez
      font: /^[\p{L}\p{N} _()-]{1,40}$/u.test(k?.font) ? k.font : "Poppins",
      kalinlik: sayi(k?.kalinlik, 100, 900, 700), ek: sayi(k?.ek, 0, 10, 0),
      italik: !!k?.italik, alti: !!k?.alti, ustu: !!k?.ustu, buyuk: !!k?.buyuk,
      aralik: sayi(k?.aralik, -0.15, 0.8, 0), satir: sayi(k?.satir, 0.6, 2.6, 1.2),
      hizala: secim(k?.hizala, ["center", "left", "right"]),
      renk: renk(k?.renk, "#ffffff"), opaklik: sayi(k?.opaklik, 0.02, 1, 1),
      karisim: secim(k?.karisim, ["normal", "overlay", "soft-light", "screen", "multiply", "difference"]),
      konturG: sayi(k?.konturG, 0, 10, 0), konturRenk: renk(k?.konturRenk, "#1B3A5C"),
      golgeB: sayi(k?.golgeB, 0, 60, 0), golgeU: sayi(k?.golgeU, 0, 30, 0), golgeRenk: renk(k?.golgeRenk, "#0A1E32"),
    })).filter((k) => k.metin.trim()),
  };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/api/soz") return env.ASSETS.fetch(request);
    if (!request.headers.get("Cf-Access-Jwt-Assertion")) return json({ hata: "Yetkisiz" }, 403);

    if (request.method === "GET") {
      return json((await env.OZET.get(ANAHTAR, "json")) || { katmanlar: [] });
    }
    if (request.method === "PUT") {
      if (request.headers.get("Origin") !== url.origin) return json({ hata: "Yetkisiz origin" }, 403);
      const ham = await request.text();
      if (ham.length > 40000) return json({ hata: "Çok büyük" }, 413);
      let veri;
      try { veri = temizle(JSON.parse(ham)); } catch (e) { veri = null; }
      if (!veri) return json({ hata: "Geçersiz veri" }, 400);
      veri.guncelleme = new Date().toISOString();
      await env.OZET.put(ANAHTAR, JSON.stringify(veri));
      return json(veri);
    }
    return json({ hata: "Desteklenmiyor" }, 405);
  },
};
