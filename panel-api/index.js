/**
 * Panel worker'ı: statik dosyaları sunar + "günün sözü" yazı katmanlarını (/api/soz) ve
 * kullanıcının yüklediği fontları (/api/font) saklar. Font dosyaları repoya KONMAZ (lisans, repo açık).
 *
 * GÜVENLİK: bu worker'ın adresi Cloudflare Access arkasında - okuma/yazma yalnız oturum
 * açmış kişiye açık. Ek olarak Access başlığı olmayan istek reddedilir. Bu uç ASLA
 * Access'siz olan poke-telegram-webhook worker'ına taşınmamalı.
 */
// Masaüstü ve telefon görünümleri ayrı anahtarlarda (yalnız metin ve font ortak, bkz. esitle)
const ANAHTARLAR = { masaustu: "panel_soz", telefon: "panel_soz_telefon" };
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
    katmanlar: veri.katmanlar.slice(0, 20).map((k, i) => ({
      id: /^[a-z0-9]{1,16}$/.test(k?.id) ? k.id : "i" + i,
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

/**
 * Metin ve font iki cihazda ORTAK (yazı ekleme/silme dahil); yer, boyut, renk vb. cihaza özel.
 * Kaynaktaki her yazı hedefte varsa yalnız metin+font güncellenir; yoksa boyutu uyarlanarak eklenir.
 */
export function esitle(kaynak, hedef, hedefTelefonMu) {
  return kaynak.map((k, i) => {
    const h = hedef.find((x, j) => (x.id || "i" + j) === (k.id || "i" + i));
    if (h) return { ...h, id: k.id || "i" + i, metin: k.metin, font: k.font };
    return { ...k, id: k.id || "i" + i, boyut: sayi((k.boyut ?? 44) * (hedefTelefonMu ? 0.6 : 1 / 0.6), 8, 400, 44) };
  });
}

/** İki kaydı okur; daha yeni olanın metin/fontu diğerine uygulanır. */
async function duzenler(env) {
  const [m, t] = await Promise.all([env.OZET.get(ANAHTARLAR.masaustu, "json"), env.OZET.get(ANAHTARLAR.telefon, "json")]);
  let masaustu = m?.katmanlar || [], telefon = t?.katmanlar || [];
  if (t && (!m || t.guncelleme > m.guncelleme)) masaustu = esitle(telefon, masaustu, false);
  else if (m) telefon = esitle(masaustu, telefon, true);
  return { katmanlar: masaustu, telefon };
}

const FONT_IMZA = [0x00010000, 0x4f54544f, 0x74727565];
const FONT_EN_BUYUK = 8_000_000;

async function fontListesi(env) {
  const { keys } = await env.OZET.list({ prefix: "font:" });
  return keys.map((k) => ({ id: k.name.slice(5), ...k.metadata }));
}

async function fontUcu(request, env, url) {
  const id = url.pathname.slice("/api/font/".length);
  if (request.method === "GET" && !id) return json({ fontlar: await fontListesi(env) });
  if (request.method === "GET") {
    const dosya = /^[0-9a-f]{32}$/.test(id) && (await env.OZET.get("font:" + id, "arrayBuffer"));
    if (!dosya) return json({ hata: "Yok" }, 404);
    return new Response(dosya, { headers: { "Content-Type": "font/ttf", "Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff" } });
  }
  if (request.method !== "PUT" || id) return json({ hata: "Desteklenmiyor" }, 405);
  if (request.headers.get("Origin") !== url.origin) return json({ hata: "Yetkisiz origin" }, 403);
  const buf = await request.arrayBuffer();
  if (buf.byteLength > FONT_EN_BUYUK) return json({ hata: "Çok büyük" }, 413);
  if (buf.byteLength < 12 || !FONT_IMZA.includes(new DataView(buf).getUint32(0))) return json({ hata: "Font değil" }, 400);
  const q = url.searchParams, aile = q.get("aile") || "", agirlik = q.get("agirlik") || "400";
  if (!/^[\p{L}\p{N} _()-]{1,40}$/u.test(aile) || !/^\d{1,4}( \d{1,4})?$/.test(agirlik)) return json({ hata: "Geçersiz bilgi" }, 400);
  const ozet = await crypto.subtle.digest("SHA-256", buf);
  const yeniId = [...new Uint8Array(ozet)].slice(0, 16).map((b) => b.toString(16).padStart(2, "0")).join("");
  const meta = { aile, agirlik, italik: q.get("italik") === "true" };
  await env.OZET.put("font:" + yeniId, buf, { metadata: meta });
  return json({ id: yeniId, ...meta });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const font = url.pathname === "/api/font" || url.pathname.startsWith("/api/font/");
    if (url.pathname !== "/api/soz" && !font) return env.ASSETS.fetch(request);
    if (!request.headers.get("Cf-Access-Jwt-Assertion")) return json({ hata: "Yetkisiz" }, 403);
    if (font) return fontUcu(request, env, url);

    if (request.method === "GET") return json(await duzenler(env));
    if (request.method === "PUT") {
      if (request.headers.get("Origin") !== url.origin) return json({ hata: "Yetkisiz origin" }, 403);
      const ham = await request.text();
      if (ham.length > 40000) return json({ hata: "Çok büyük" }, 413);
      let veri;
      try { veri = temizle(JSON.parse(ham)); } catch (e) { veri = null; }
      if (!veri) return json({ hata: "Geçersiz veri" }, 400);
      const telefonMu = url.searchParams.get("ekran") === "telefon";
      const diger = await env.OZET.get(ANAHTARLAR[telefonMu ? "masaustu" : "telefon"], "json");
      const digerKatmanlar = esitle(veri.katmanlar, diger?.katmanlar || [], !telefonMu);
      const guncelleme = new Date().toISOString();
      await Promise.all([
        env.OZET.put(ANAHTARLAR[telefonMu ? "telefon" : "masaustu"], JSON.stringify({ katmanlar: veri.katmanlar, guncelleme })),
        env.OZET.put(ANAHTARLAR[telefonMu ? "masaustu" : "telefon"], JSON.stringify({ katmanlar: digerKatmanlar, guncelleme })),
      ]);
      return json(telefonMu ? { katmanlar: digerKatmanlar, telefon: veri.katmanlar } : { katmanlar: veri.katmanlar, telefon: digerKatmanlar });
    }
    return json({ hata: "Desteklenmiyor" }, 405);
  },
};
