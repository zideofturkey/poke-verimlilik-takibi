/* TTF/OTF dosyasının içinden aile adı, ağırlık ve italik bilgisini okur (dosya adına güvenilmez). */
window.sozFontOku = function (tampon) {
  try {
    const v = new DataView(tampon), imza = v.getUint32(0);
    if (![0x00010000, 0x4F54544F, 0x74727565].includes(imza)) return null;
    const tablo = {};
    for (let i = 0; i < v.getUint16(4); i++) {
      const o = 12 + i * 16;
      tablo[String.fromCharCode(...new Uint8Array(tampon, o, 4))] = v.getUint32(o + 8);
    }
    const n = tablo.name, adlar = {};
    for (let i = 0; i < v.getUint16(n + 2); i++) {
      const o = n + 6 + i * 12, platform = v.getUint16(o), id = v.getUint16(o + 6), uz = v.getUint16(o + 8);
      if ((id !== 1 && id !== 16) || (platform !== 3 && platform !== 1)) continue;
      const bas = n + v.getUint16(n + 4) + v.getUint16(o + 10);
      const metin = new TextDecoder(platform === 3 ? 'utf-16be' : 'latin1').decode(new Uint8Array(tampon, bas, uz));
      if (platform === 3 || !adlar[id]) adlar[id] = metin;
    }
    let aile = (adlar[16] || adlar[1] || '').replace(/[^\p{L}\p{N} _()-]/gu, ' ').replace(/\s+/g, ' ').trim().slice(0, 40);
    if (!aile) return null;
    const os2 = tablo['OS/2'];
    let agirlik = String(Math.min(1000, Math.max(1, os2 ? v.getUint16(os2 + 4) : 400)));
    const italik = !!(os2 && v.getUint16(os2 + 62) & 1);
    // Aynı aile adını taşıyan dar/geniş kesimler normalin üstüne yazmasın
    const gen = os2 ? v.getUint16(os2 + 6) : 5;
    if (gen && gen < 5 && !/condensed|compressed|narrow/i.test(aile)) aile = (aile + ' Condensed').slice(0, 40);
    if (gen > 5 && !/expanded|extended|wide/i.test(aile)) aile = (aile + ' Expanded').slice(0, 40);
    const f = tablo.fvar;
    if (f) {
      for (let i = 0, o = f + v.getUint16(f + 4); i < v.getUint16(f + 8); i++, o += v.getUint16(f + 10)) {
        if (String.fromCharCode(...new Uint8Array(tampon, o, 4)) === 'wght') agirlik = `${Math.round(v.getInt32(o + 4) / 65536)} ${Math.round(v.getInt32(o + 12) / 65536)}`;
      }
    }
    return { aile, agirlik, italik };
  } catch (e) { return null; }
};
