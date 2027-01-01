/**
 * Panel worker'ı: statik dosyaları sunar + "günün sözü" yazı katmanlarını saklar (/api/soz).
 *
 * GÜVENLİK: bu worker'ın adresi Cloudflare Access arkasında - okuma/yazma yalnız oturum
 * açmış kişiye açık. Ek olarak Access başlığı olmayan istek reddedilir. Bu uç ASLA
 * Access'siz olan poke-telegram-webhook worker'ına taşınmamalı.
 */
const ANAHTAR = "panel_soz";
export const FONTLAR = ["Poppins", "Inter", "Playfair Display", "Lora", "Cormorant Garamond",
  "Bebas Neue", "Oswald", "Caveat", "Dancing Script", "Pacifico", "Space Mono"];

const json = (obj, status = 200) => new Response(JSON.stringify(obj), {
  status, headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
});
const sayi = (v, alt, ust, vars) => (Number.isFinite(v) ? Math.min(ust, Math.max(alt, v)) : vars);

/** Yalnız bilinen alanları, sınırları içinde tutar. */
export function temizle(veri) {
  if (!veri || !Array.isArray(veri.katmanlar)) return null;
  return {
    katmanlar: veri.katmanlar.slice(0, 20).map((k) => ({
      metin: String(k?.metin ?? "").slice(0, 400),
      x: sayi(k?.x, -40, 140, 50),
      y: sayi(k?.y, -40, 140, 50),
      boyut: sayi(k?.boyut, 8, 400, 44),
      aci: sayi(k?.aci, -180, 180, 0),
      opaklik: sayi(k?.opaklik, 0.02, 1, 1),
      aralik: sayi(k?.aralik, -0.1, 0.6, 0),
      satir: sayi(k?.satir, 0.7, 2.4, 1.2),
      renk: /^#[0-9a-fA-F]{6}$/.test(k?.renk) ? k.renk : "#ffffff",
      font: FONTLAR.includes(k?.font) ? k.font : "Poppins",
      hizala: ["left", "center", "right"].includes(k?.hizala) ? k.hizala : "center",
      kalin: !!k?.kalin, italik: !!k?.italik, golge: !!k?.golge, kontur: !!k?.kontur,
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
