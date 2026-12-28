/**
 * Anlık buton yolu: görev / rutin / haftalık hedef butonlarını GitHub Actions'ı beklemeden
 * (~15 sn) doğrudan Google Sheets'e yazar. handle_update.process_callback ile AYNI davranış
 * ve AYNI mesaj metinleri - birini değiştirirsen diğerini de değiştir.
 *
 * Herhangi bir hata (ya da eksik secret) durumunda false döner; çağıran basışı eski yola
 * (repository_dispatch) devreder. Buradaki yazmaların tekrarı zararsızdır (aynı hücre /
 * aynı günün aynı kaydı üzerine yazılır). Silme butonları bilerek burada YOK.
 * Loglara içerik yazılmaz.
 */
import { notButonu } from "./notref.js";

const DESEN = /^(?:(gorev|hedef|haftarutin)_\d+(?:_[0-9a-f]{5})?_(evet|hayir)|rutin_.+_(evet|hayir|telafi))$/;

const ESKI_BUTON =
  "Bu buton eski görünüyor (aradan satırlar silindiği/kaydığı için bu kayıt " +
  "artık o yerde değil), hiçbir şeyi değiştirmedim. Güncel listeyi almak için " +
  "ör. 'süresi dolan görevlerimi sorgula' ya da 'geçmişten kalan günlük " +
  "görevlerimi hatırlatır mısın' yaz.";

// kaynak -> sekme, imza sütunları, metin sütunu, durum sütunu harfi, özet anahtarı
const KAYNAK = {
  gorev: { sekme: "GunlukGorevler", imza: [0, 2], metin: 2, durum: "D", ozet: "gunluk" },
  hedef: { sekme: "HaftalikHedefler", imza: [0, 1], metin: 1, durum: "C", ozet: "haftalik" },
  haftarutin: { sekme: "HaftalikRutinTakip", imza: [0, 2], metin: 2, durum: "D" },
};

export const hizliMi = (veri) => DESEN.test(veri || "");

let jeton = null; // { deger, son }

const b64url = (b) =>
  btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

async function erisimJetonu(env) {
  if (jeton && Date.now() < jeton.son) return jeton.deger;
  const sa = JSON.parse(env.GOOGLE_SERVICE_ACCOUNT_JSON);
  const der = Uint8Array.from(atob(sa.private_key.replace(/-----[^-]+-----|\s/g, "")), (c) => c.charCodeAt(0));
  const anahtar = await crypto.subtle.importKey("pkcs8", der, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["sign"]);
  const simdi = Math.floor(Date.now() / 1000);
  const kodla = (o) => b64url(new TextEncoder().encode(JSON.stringify(o)));
  const govde = `${kodla({ alg: "RS256", typ: "JWT" })}.${kodla({
    iss: sa.client_email, scope: "https://www.googleapis.com/auth/spreadsheets",
    aud: "https://oauth2.googleapis.com/token", iat: simdi, exp: simdi + 3600,
  })}`;
  const imza = b64url(await crypto.subtle.sign("RSASSA-PKCS1-v1_5", anahtar, new TextEncoder().encode(govde)));
  const r = await fetch("https://oauth2.googleapis.com/token", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: `grant_type=urn%3Aietf%3Aparams%3Aoauth%3Agrant-type%3Ajwt-bearer&assertion=${govde}.${imza}`,
  });
  if (!r.ok) throw new Error(`jeton ${r.status}`);
  jeton = { deger: (await r.json()).access_token, son: Date.now() + 50 * 60 * 1000 };
  return jeton.deger;
}

export async function sheets(env, yol, yontem = "GET", govde) {
  const r = await fetch(`https://sheets.googleapis.com/v4/spreadsheets/${env.SHEET_ID.trim()}/values${yol.startsWith(":") ? "" : "/"}${yol}`, {
    method: yontem,
    headers: { Authorization: `Bearer ${await erisimJetonu(env)}`, "Content-Type": "application/json" },
    body: govde ? JSON.stringify(govde) : undefined,
  });
  if (!r.ok) throw new Error(`sheets ${yontem} ${r.status}`);
  return r.json();
}

export const oku = async (env, sekme) => (await sheets(env, sekme)).values || [];
// Birden çok sekme, kotadan TEK okuma.
export const okuCok = async (env, sekmeler) =>
  (await sheets(env, `:batchGet?${sekmeler.map((s) => `ranges=${s}`).join("&")}`)).valueRanges.map((v) => v.values || []);
export const yaz = (env, aralik, satir) => sheets(env, `${aralik}?valueInputOption=RAW`, "PUT", { values: [satir] });

async function imzaHesapla(kaynak, satir) {
  const ham = KAYNAK[kaynak].imza.map((i) => String(satir[i] || "").trim().toLowerCase()).join("|");
  const ozet = await crypto.subtle.digest("MD5", new TextEncoder().encode(ham));
  return [...new Uint8Array(ozet)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 5);
}

/** common.callback_satirini_coz ile aynı: [satırNo, satır] ya da null. */
async function satirCoz(tum, kaynak, no, imza) {
  const dolu = (s) => Boolean(s && String(s[KAYNAK[kaynak].metin] || "").trim());
  const uyar = async (s) => dolu(s) && (await imzaHesapla(kaynak, s)) === imza;
  if (!imza) return no > 1 && dolu(tum[no - 1]) ? [no, tum[no - 1]] : null;
  if (no > 0 && (await uyar(tum[no - 1]))) return [no, tum[no - 1]];
  for (let i = 1; i < tum.length; i++) if (await uyar(tum[i])) return [i + 1, tum[i]];
  return null;
}

// Türkiye sabit UTC+3
export const trZaman = () => new Date(Date.now() + 3 * 3600 * 1000).toISOString();

/** common.log_to_sheet: aynı gün + aynı ad varsa üzerine yaz, yoksa ekle. */
async function takipYaz(env, ad, durum, detay = "", tarih) {
  const simdi = trZaman();
  const satir = [tarih || simdi.slice(0, 10), simdi.slice(11, 16), ad, durum, detay];
  const tum = await oku(env, "Takip");
  const i = tum.findIndex((s, n) => n > 0 && s[0] === satir[0] && s[2] === ad);
  if (i > 0) return yaz(env, `Takip!A${i + 1}:E${i + 1}`, satir);
  return sheets(env, "Takip!A1:append?valueInputOption=RAW", "POST", { values: [satir] });
}

async function rutinIsle(env, veri) {
  const p = veri.split("_");
  const sonuc = p[p.length - 1];
  const tarihli = p.length >= 3 && /^\d{4}-\d{2}-\d{2}$/.test(p[p.length - 2]);
  const tarih = tarihli ? p[p.length - 2] : null;
  const id = p.slice(1, tarihli ? -2 : -1).join("_");
  const [baslik = [], ...satirlar] = await oku(env, "Rutinler");
  const k = (ad) => baslik.indexOf(ad);
  if (k("RutinID") < 0 || k("Isim") < 0) throw new Error("Rutinler başlığı");
  const r = satirlar.find((s) => s[k("RutinID")] === id && String(s[k("Aktif")] ?? "TRUE").trim().toUpperCase() !== "FALSE");
  const isim = r ? r[k("Isim")] : id;
  if (sonuc === "evet") {
    await takipYaz(env, isim, "Yapıldı", "", tarih);
    return `✅ '${isim}' kaydedildi. Tebrikler!`;
  }
  if (sonuc === "hayir") {
    await takipYaz(env, isim, "Yapılmadı", "", tarih);
    return `Sorun değil, '${isim}' için yarın devam edelim 👍`;
  }
  const bugun = tarih || trZaman().slice(0, 10);
  const dun = new Date(Date.parse(`${bugun}T00:00:00Z`) - 86400000).toISOString().slice(0, 10);
  await takipYaz(env, isim, "Yapıldı", "", bugun);
  await takipYaz(env, isim, "Telafi", "ertesi gün telafi edildi", dun);
  return `🔁 Harika, '${isim}' bugün tamamlandı, dünkü eksik de telafi edildi olarak kaydedildi!`;
}

/** Mini App özetindeki durumu hemen güncelle (tam özeti cron zaten yeniliyor). */
async function ozetGuncelle(env, liste, metin, durum) {
  if (!env.OZET || !liste) return;
  const anahtar = `ozet:${env.CHAT_ID.trim()}`;
  const v = await env.OZET.get(anahtar, { type: "json" });
  const m = v && (v[liste] || []).find((x) => x.m === metin);
  if (!m) return;
  m.d = durum;
  v.z = trZaman().slice(11, 16);
  await env.OZET.put(anahtar, JSON.stringify(v));
}

async function satirIsle(env, veri) {
  const p = veri.split("_");
  const kaynak = p[0];
  const k = KAYNAK[kaynak];
  const sonuc = p[p.length - 1];
  const bulunan = await satirCoz(await oku(env, k.sekme), kaynak, parseInt(p[1], 10), p.length === 4 ? p[2] : null);
  if (!bulunan) return { mesaj: ESKI_BUTON };
  const [no, satir] = bulunan;
  const metin = satir[k.metin];
  const durum = sonuc === "evet" ? "Yapıldı" : "Yapılmadı";
  await yaz(env, `${k.sekme}!${k.durum}${no}`, [durum]);
  const evet = sonuc === "evet";
  let mesaj;
  if (kaynak === "gorev") {
    await takipYaz(env, metin, durum, "", satir[0]);
    mesaj = evet ? `✅ '${metin}' kaydedildi. Tebrikler!` : `Sorun değil, '${metin}' için yarın devam edelim 👍`;
  } else if (kaynak === "hedef") {
    mesaj = evet ? `✅ '${metin}' tamamlandı olarak kaydedildi. Tebrikler!` : `Not aldım, '${metin}' yapılamamış — gelecek haftaya bakarsın 💪`;
  } else {
    mesaj = evet ? `✅ '${metin}' bu hafta için tamamlandı. Tebrikler!` : `Sorun değil, '${metin}' için hafta bitmeden hâlâ vaktin var 👍`;
  }
  return { mesaj, ozet: [k.ozet, metin, durum], not: [kaynak, satir[0], metin] };
}

/** true: basış burada tamamen işlendi. false: eski yola devret. */
export async function hizliButon(env, cq) {
  if (!env.GOOGLE_SERVICE_ACCOUNT_JSON || !env.SHEET_ID || !env.CHAT_ID) return false;
  // Sahiplik kontrolü (handle_update.yetkili_mi ile aynı): yabancıya hiçbir şey yazılmaz.
  if (String(cq.from?.id) !== env.CHAT_ID.trim()) return false;
  let sonuc;
  try {
    sonuc = cq.data.startsWith("rutin_") ? { mesaj: await rutinIsle(env, cq.data) } : await satirIsle(env, cq.data);
  } catch (e) {
    console.log("Hızlı yol hatası, GitHub'a devrediliyor:", e.message);
    return false;
  }
  // Yazma bitti: bundan sonraki hatalar basışı tekrarlatmaz.
  try {
    await fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chat_id: env.CHAT_ID.trim(), text: sonuc.mesaj,
        ...(sonuc.not ? { reply_markup: { inline_keyboard: [[await notButonu(...sonuc.not)]] } } : {}),
      }),
    });
    if (sonuc.ozet) await ozetGuncelle(env, ...sonuc.ozet);
  } catch (e) {
    console.log("Hızlı yol sonrası hata:", e.message);
  }
  return true;
}
