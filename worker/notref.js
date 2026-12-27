/**
 * Not butonunun kayıt kodu. common.not_ref ile AYNI olmalı: md5("tur|tarih|ad") ilk 10 hane.
 * Bağlantıda görev adı taşınmaz.
 */
export const NOT_URL = "https://poke-telegram-webhook.ediz-kacmaz19.workers.dev/app/not";

export async function notRef(tur, tarih, ad) {
  const ham = [tur, tarih, ad].map((p) => String(p || "").trim().toLowerCase()).join("|");
  const ozet = await crypto.subtle.digest("MD5", new TextEncoder().encode(ham));
  return [...new Uint8Array(ozet)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 10);
}

export const notButonu = async (tur, tarih, ad) => ({
  text: "Not ekle",
  web_app: { url: `${NOT_URL}?r=${await notRef(tur, tarih, ad)}` },
});
