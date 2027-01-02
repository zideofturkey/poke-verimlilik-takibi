/* Günün sözü editörü. Konumlar hero'nun yüzdesi; boyut 1200px genişliğe göre ölçeklenir. */
(function () {
  const hero = document.querySelector('.hero');
  const KATALOG = window.SOZ_FONT || { web: [], yerel: [] };
  if (!hero) return;
  const UC = '/api/soz', ONBELLEK = 'pokeSoz';
  const RENKLER = ['#FFFFFF', '#5CCFCB', '#30537E', '#1B3A5C', '#14273B', '#000000', '#FCE3C8', '#F2B84B', '#9E4A5D'];
  const KARISIM = [['normal', 'Normal'], ['overlay', 'Kaplama'], ['soft-light', 'Yumuşak ışık'], ['screen', 'Ekran'], ['multiply', 'Çoğalt'], ['difference', 'Fark']];
  const VARSAYILAN = { metin: 'Günün sözü', x: 50, y: 42, boyut: 44, sx: 1, sy: 1, aci: 0, egim: 0, aynaX: false, aynaY: false,
    font: 'Poppins', kalinlik: 700, ek: 0, italik: false, alti: false, ustu: false, buyuk: false, aralik: 0, satir: 1.2, hizala: 'center',
    renk: '#FFFFFF', opaklik: 0.9, karisim: 'normal', konturG: 0, konturRenk: '#1B3A5C', golgeB: 0, golgeU: 0, golgeRenk: '#0A1E32' };
  const yeniId = () => Math.random().toString(36).slice(2, 10);
  const kopya = v => JSON.parse(JSON.stringify(v));
  const sinirla = (v, a, u) => Math.min(u, Math.max(a, v));
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // eski kayıt biçimi (kalin/golge/kontur) yeni alanlara çevrilir
  const normalle = k => {
    const n = Object.assign({}, VARSAYILAN, k);
    if (k.kalinlik === undefined && k.kalin !== undefined) n.kalinlik = k.kalin ? 700 : 400;
    if (k.golge === true) { n.golgeB = 22; n.golgeU = 6; }
    if (k.kontur === true) n.konturG = 2.5;
    delete n.kalin; delete n.golge; delete n.kontur;
    return n;
  };

  // ---------- fontlar ----------
  const WEB = new Map(KATALOG.web.map(f => [f[0], f])), YEREL = new Map(KATALOG.yerel.map(f => [f[0], f]));
  const yuklenen = new Set();
  function webYukle(ad) {
    const f = WEB.get(ad); if (!f || yuklenen.has(ad)) return;
    yuklenen.add(ad);
    const [, , w, it] = f, liste = w.includes('..') ? [w] : w.split(';');
    const eksen = it ? 'ital,wght@' + [0, 1].map(i => liste.map(x => `${i},${x}`).join(';')).join(';') : 'wght@' + liste.join(';');
    const l = document.createElement('link');
    l.rel = 'stylesheet';
    l.href = `https://fonts.googleapis.com/css2?family=${ad.replace(/ /g, '+')}:${eksen}&display=swap`;
    document.head.appendChild(l);
  }
  // Panele yüklenen (Access arkasında saklanan) fontlar: aile adı -> yüzler
  const panelde = new Map(), fontStil = document.createElement('style');
  document.head.appendChild(fontStil);
  const panelAdlari = ad => (YEREL.has(ad) ? YEREL.get(ad)[1] : [ad]).map(a => a.toLocaleLowerCase('en')).filter(a => panelde.has(a));
  function yuzEkle(f) {
    const anahtar = f.aile.toLocaleLowerCase('en');
    if (!panelde.has(anahtar)) panelde.set(anahtar, { aile: f.aile, idler: new Set() });
    const g = panelde.get(anahtar);
    if (g.idler.has(f.id)) return;
    g.idler.add(f.id);
    fontStil.textContent += `@font-face{font-family:'pk ${g.aile}';src:url(/api/font/${f.id});font-weight:${f.agirlik};font-style:${f.italik ? 'italic' : 'normal'};font-display:swap}`;
  }
  async function panelFontlari() {
    try {
      const r = await fetch('/api/font');
      if (!r.ok) return;
      (await r.json()).fontlar.forEach(yuzEkle);
      if (panelde.size) { ciz(); if (duzen) aracDoldur(); }
    } catch (e) { /* liste alınamadı: kurulu/benzer fontlarla devam */ }
  }
  function aile(ad) {
    const y = YEREL.get(ad), yuklu = panelAdlari(ad).map(a => `pk ${panelde.get(a).aile}`);
    if (!yuklu.length) webYukle(y ? y[2] : ad);
    const liste = y ? [...yuklu, ...y[1], y[2]] : [...yuklu, ad];
    return liste.map(a => `'${a}'`).join(',') + ', sans-serif';
  }
  // Kurulu font bu cihazda var mı? (genişlik, yedekten farklıysa var)
  const olcer = document.createElement('canvas').getContext && (() => { try { return document.createElement('canvas').getContext('2d'); } catch (e) { return null; } })();
  function kuruluMu(adlar) {
    if (!olcer) return false;
    const ornek = 'mmmwwwlliABC123';
    return adlar.some(a => ['monospace', 'serif'].some(y => {
      olcer.font = `72px ${y}`; const t = olcer.measureText(ornek).width;
      olcer.font = `72px '${a}', ${y}`; return olcer.measureText(ornek).width !== t;
    }));
  }

  // Metin ve font iki cihazda ortak (sunucu eşitler); yer, boyut, renk vb. cihaza özel
  const dar = window.matchMedia ? window.matchMedia('(max-width:640px)') : { matches: false };
  const hepsi = { masaustu: [], telefon: [] };
  let ekran = dar.matches ? 'telefon' : 'masaustu';
  let vurgulu = -1; // belirginleştirilen yazı; yeniden çizimde (telefonda sık olur) korunur
  let katmanlar = [], secili = -1, duzen = false, yedek = [], gecmis = [], sonKayit = '', onizFont = null;

  const tuval = document.createElement('div'); tuval.className = 'soz-tuval';
  hero.prepend(tuval);
  const firca = document.createElement('button');
  firca.type = 'button'; firca.className = 'soz-firca'; firca.title = 'Günün sözünü düzenle'; firca.setAttribute('aria-label', firca.title);
  firca.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.5 11.5 18.4 2.6a2.1 2.1 0 0 1 3 3L12.500 14.500"/><path d="M9.5 11.5c-2.5-.3-4.4 1.4-4.6 3.9-.1 2-1 3-2.4 3.6 1.300 1.500 3.200 2 5 2 3.400 0 5.600-2.600 5-6.500z"/></svg>';
  hero.appendChild(firca);

  // boyut, o ekranın tipik genişliğine göredir (telefonda 390px, masaüstünde 1200px)
  const olcek = () => sinirla((tuval.clientWidth || 1200) / (ekran === 'telefon' ? 390 : 1200), 0.2, 3);
  function yerel(e) {
    const r = tuval.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  // ---------- çizim ----------
  function stilVer(el, k) {
    const px = k.boyut * olcek(), em = v => (v / 100 * px).toFixed(2);
    el.textContent = k.metin || ' ';
    const golgeler = [];
    if (k.konturG > 0) {
      const r = (k.konturG + k.ek / 2) / 100 * px;
      for (let i = 0; i < 24; i++) { const a = i / 24 * 2 * Math.PI; golgeler.push(`${(Math.cos(a) * r).toFixed(2)}px ${(Math.sin(a) * r).toFixed(2)}px 0 ${k.konturRenk}`); }
    }
    if (k.golgeB > 0 || k.golgeU > 0) golgeler.push(`${em(k.golgeU)}px ${em(k.golgeU)}px ${em(k.golgeB)}px ${k.golgeRenk}`);
    Object.assign(el.style, {
      left: k.x + '%', top: k.y + '%', fontSize: px + 'px', fontFamily: aile(onizFont && el.dataset.i == secili ? onizFont : k.font), color: k.renk, opacity: k.opaklik,
      mixBlendMode: k.karisim, letterSpacing: k.aralik + 'em', lineHeight: k.satir, textAlign: k.hizala, fontWeight: k.kalinlik,
      fontStyle: k.italik ? 'italic' : 'normal', textTransform: k.buyuk ? 'uppercase' : 'none',
      textDecoration: [k.alti && 'underline', k.ustu && 'line-through'].filter(Boolean).join(' ') || 'none',
      transform: `translate(-50%,-50%) rotate(${k.aci}deg) skewX(${-k.egim}deg) scale(${k.sx * (k.aynaX ? -1 : 1)},${k.sy * (k.aynaY ? -1 : 1)})`,
      textShadow: golgeler.join(',') || 'none',
      webkitTextStroke: k.ek > 0 ? `${em(k.ek)}px ${k.renk}` : '0',
    });
  }
  function ciz() {
    tuval.textContent = '';
    katmanlar.forEach((k, i) => {
      const el = document.createElement('div');
      el.className = 'soz-katman' + (duzen && i === secili ? ' secili' : '') + (!duzen && i === vurgulu ? ' uzerinde' : '');
      el.dataset.i = i; el.lang = 'tr';
      stilVer(el, k);
      tuval.appendChild(el);
    });
    tutamaclar();
  }
  // Photoshop düzeni: 4 köşe + 4 kenar + döndürme
  const NOKTALAR = [[-1, -1], [0, -1], [1, -1], [1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0]];
  function tutamaclar() {
    tuval.querySelectorAll('.soz-tutamac').forEach(t => t.remove());
    const el = duzen && tuval.querySelector(`.soz-katman[data-i="${secili}"]`);
    if (!el) return;
    const k = katmanlar[secili], W = tuval.clientWidth, H = tuval.clientHeight;
    const cx = k.x / 100 * W, cy = k.y / 100 * H, w = el.offsetWidth * k.sx / 2 + 6, h = el.offsetHeight * k.sy / 2 + 6, r = k.aci * Math.PI / 180;
    const koy = (tur, dx, dy, hx, hy) => {
      const t = document.createElement('div');
      t.className = 'soz-tutamac ' + tur; t.dataset.tur = tur; t.dataset.hx = hx; t.dataset.hy = hy;
      t.title = tur === 'don' ? 'Döndür' : hx && hy ? 'Orantılı boyutlandır (Shift: serbest)' : hx ? 'Enine genişlet' : 'Dikine uzat';
      const aci = (Math.atan2(hy, hx) * 180 / Math.PI + k.aci + 360) % 180;
      if (tur !== 'don') t.style.cursor = ['ew', 'nwse', 'ns', 'nesw'][Math.round((aci) / 45) % 4] + '-resize';
      // tutamaç görünür alanda kalsın: yazı dışarı taşsa da yakalanabilir
      t.style.left = sinirla(cx + dx * Math.cos(r) - dy * Math.sin(r), 7, Math.max(7, W - 7)) + 'px';
      t.style.top = sinirla(cy + dx * Math.sin(r) + dy * Math.cos(r), 7, Math.max(7, H - 7)) + 'px';
      tuval.appendChild(t);
    };
    NOKTALAR.forEach(([hx, hy]) => koy(hx && hy ? 'kose' : 'kenar', hx * w, hy * h, hx, hy));
    koy('don', 0, -h - 24, 0, -1);
  }

  // ---------- veri ----------
  function onbellegeYaz(v) { try { localStorage.setItem(ONBELLEK, JSON.stringify(v)); } catch (e) {} }
  function veriAl(v) {
    const al = l => (l || []).map((k, i) => normalle(Object.assign({ id: 'i' + i }, k)));
    hepsi.masaustu = al(v.katmanlar);
    hepsi.telefon = al(v.telefon);
    katmanlar = hepsi[ekran];
  }
  const onbellekVerisi = () => ({ katmanlar: hepsi.masaustu, telefon: hepsi.telefon });
  async function yukle() {
    try { const v = JSON.parse(localStorage.getItem(ONBELLEK)); if (v && Array.isArray(v.katmanlar)) { veriAl(v); ciz(); } } catch (e) {}
    try {
      const r = await fetch(UC, { cache: 'no-store' });
      if (!r.ok) return;
      const v = await r.json();
      if (!duzen && v && Array.isArray(v.katmanlar)) { veriAl(v); onbellegeYaz(v); ciz(); }
    } catch (e) { /* çevrimdışı: önbellekteki kalır */ }
  }

  // ---------- araç çubuğu ----------
  const arac = document.createElement('div');
  arac.className = 'soz-arac'; arac.hidden = true; arac.setAttribute('role', 'dialog'); arac.setAttribute('aria-label', 'Günün sözü editörü');
  const ayar = (ad, etiket, a, u, adim) => `<div class="soz-ayar"><span>${etiket}</span><input type="range" data-alan="${ad}" min="${a}" max="${u}" step="${adim}" aria-label="${etiket}"><input type="number" data-alan="${ad}" min="${a}" max="${u}" step="${adim}" aria-label="${etiket} değeri"></div>`;
  const ac_ = (ad, icerik, baslik) => `<button type="button" class="d" data-ac="${ad}" title="${baslik}">${icerik}</button>`;
  const renkSec = (ad, etiket) => `<div class="soz-grup"><span class="soz-et">${etiket}</span>${RENKLER.map(c => `<button type="button" class="soz-renk" data-hedef="${ad}" data-renk="${c}" style="background:${c}" title="${c}"></button>`).join('')}<input type="color" data-alan="${ad}" title="Özel renk"></div>`;
  arac.innerHTML = `
    <div class="soz-ekranust"><span class="soz-ekran"></span><button type="button" class="d" data-is="aktar"></button></div>
    <div class="soz-katlar"></div>
    <textarea data-alan="metin" maxlength="400" placeholder="Günün sözünü yaz (Enter: yeni satır)"></textarea>
    <div class="soz-sekmeler" role="tablist">${[['yazi', 'Karakter'], ['renk', 'Renk'], ['efekt', 'Efekt'], ['donustur', 'Dönüştür']].map(([a, e], i) => `<button type="button" role="tab" data-sekme="${a}" class="${i ? '' : 'acik'}">${e}</button>`).join('')}</div>
    <div data-panel="yazi">
      <div class="soz-sira">
        <button type="button" class="d soz-fontbtn" data-is="fontlar"><span></span> ▾</button>
        <div class="soz-grup">${ac_('italik', '<i>İ</i>', 'İtalik')}${ac_('alti', '<u>A</u>', 'Altı çizili')}${ac_('ustu', '<s>A</s>', 'Üstü çizili')}${ac_('buyuk', 'AA', 'Büyük harf')}</div>
        <div class="soz-grup">${[['left', 'Sol'], ['center', 'Orta'], ['right', 'Sağ']].map(([v, e]) => `<button type="button" class="d" data-hizala="${v}">${e}</button>`).join('')}</div>
      </div>
      <div class="soz-fontlar" hidden><div class="soz-fontust"><input type="search" placeholder="Font ara…" aria-label="Font ara"><button type="button" class="d" data-is="yukle">+ Font yükle</button></div><input type="file" accept=".ttf,.otf" multiple hidden><div class="soz-fontliste"></div></div>
      <div class="soz-izgara">
        ${ayar('boyut', 'Boyut', 8, 400, 1)}${ayar('kalinlik', 'Ağırlık', 100, 900, 10)}
        ${ayar('ek', 'Ek kalınlık', 0, 10, 0.1)}${ayar('aralik', 'Harf aralığı', -0.15, 0.8, 0.005)}
        ${ayar('satir', 'Satır aralığı', 0.6, 2.6, 0.05)}
      </div>
      <div class="soz-not"></div>
    </div>
    <div data-panel="renk" hidden>
      <div class="soz-sira">${renkSec('renk', 'Yazı')}</div>
      <div class="soz-izgara">${ayar('opaklik', 'Opaklık', 0.02, 1, 0.01)}
        <div class="soz-ayar"><span>Karışım</span><select data-alan="karisim">${KARISIM.map(([v, e]) => `<option value="${v}">${e}</option>`).join('')}</select></div></div>
    </div>
    <div data-panel="efekt" hidden>
      <div class="soz-sira">${renkSec('konturRenk', 'Kontur')}</div>
      <div class="soz-izgara">${ayar('konturG', 'Kontur kalınlığı', 0, 10, 0.1)}</div>
      <div class="soz-sira">${renkSec('golgeRenk', 'Gölge')}</div>
      <div class="soz-izgara">${ayar('golgeB', 'Bulanıklık', 0, 60, 1)}${ayar('golgeU', 'Uzaklık', 0, 30, 0.5)}</div>
    </div>
    <div data-panel="donustur" hidden>
      <div class="soz-izgara">${ayar('sx', 'Genişlik ×', 0.1, 8, 0.01)}${ayar('sy', 'Yükseklik ×', 0.1, 8, 0.01)}${ayar('aci', 'Açı °', -180, 180, 1)}${ayar('egim', 'Eğim °', -60, 60, 1)}${ayar('x', 'Yatay %', -40, 140, 0.1)}${ayar('y', 'Dikey %', -40, 140, 0.1)}</div>
      <div class="soz-sira"><div class="soz-grup">${ac_('aynaX', '⇋ Yatay çevir', 'Yatay ayna')}${ac_('aynaY', '⇅ Dikey çevir', 'Dikey ayna')}<button type="button" class="d" data-is="ortala">Ortala</button><button type="button" class="d" data-is="sifirla">Dönüşümü sıfırla</button></div></div>
    </div>
    <div class="soz-sira"><div class="soz-grup">
      <button type="button" class="d" data-is="ekle">+ Yazı</button>
      <button type="button" class="d" data-is="cogalt">Çoğalt</button>
      <button type="button" class="d" data-is="one">Öne al</button>
      <button type="button" class="d" data-is="arkaya">Arkaya al</button>
      <button type="button" class="d" data-is="sil">Sil</button>
      <button type="button" class="d" data-is="geri" title="Ctrl+Z">Geri al</button>
    </div></div>
    <div class="soz-sira soz-alt">
      <span class="soz-durum" aria-live="polite"></span>
      <div class="soz-grup">
        <button type="button" class="d" data-is="kucult">Paneli küçült</button>
        <button type="button" class="d" data-is="vazgec">Vazgeç</button>
        <button type="button" class="d ana" data-is="kaydet">Kaydet</button>
      </div>
    </div>`;
  document.body.appendChild(arac);
  const q = s => arac.querySelector(s), tum = s => arac.querySelectorAll(s);
  const durum = q('.soz-durum'), fontKutu = q('.soz-fontlar'), fontListe = q('.soz-fontliste'), ara = fontKutu.querySelector('input'), dosya = fontKutu.querySelector('input[type=file]');

  function aracDoldur() {
    const k = katmanlar[secili];
    tum('[data-alan]').forEach(el => {
      el.disabled = !k;
      if (!k || el === document.activeElement && (el.type === 'number' || el.tagName === 'TEXTAREA')) return;
      const v = k[el.dataset.alan];
      el.value = el.type === 'color' ? v.toLowerCase() : v;
    });
    if (!k) q('textarea').value = '';
    tum('[data-ac]').forEach(b => { b.disabled = !k; b.classList.toggle('acik', !!(k && k[b.dataset.ac])); });
    tum('[data-hizala]').forEach(b => { b.disabled = !k; b.classList.toggle('acik', !!(k && k.hizala === b.dataset.hizala)); });
    tum('.soz-renk, [data-is="fontlar"], [data-is="cogalt"], [data-is="one"], [data-is="arkaya"], [data-is="ortala"], [data-is="sifirla"], [data-is="sil"]').forEach(b => { b.disabled = !k; });
    q('[data-is="geri"]').disabled = !gecmis.length;
    q('.soz-ekran').textContent = ekran === 'telefon' ? 'Telefon görünümü · metin ve font ortak' : 'Masaüstü görünümü · metin ve font ortak';
    const diger = q('[data-is="aktar"]');
    diger.textContent = ekran === 'telefon' ? 'Masaüstü görünümünü al' : 'Telefon görünümünü al';
    diger.disabled = !hepsi[ekran === 'telefon' ? 'masaustu' : 'telefon'].length;
    const btn = q('.soz-fontbtn span'); btn.textContent = k ? k.font : 'Font'; btn.style.fontFamily = k ? aile(k.font) : '';
    const y = k && YEREL.get(k.font), w = k && WEB.get(k.font);
    q('.soz-not').textContent = !k ? '' : panelAdlari(k.font).length ? 'Panele yüklü: her cihazda aynı görünür.' + (y && !y[3] ? ' Bazı Türkçe harfleri yok.' : '')
      : y
      ? (kuruluMu(y[1]) ? 'Bilgisayarındaki font.' : `Bu cihazda kurulu değil: ${y[2]} gösteriliyor.`) + (y[3] ? '' : ' Bazı Türkçe harfleri yok; onlar yedek fontla yazılır.')
      : w ? `Ağırlık aralığı: ${w[2].replace('..', '–').replace(/;/g, ', ')}. Daha kalını için "Ek kalınlık".` : '';
    q('.soz-katlar').innerHTML = katmanlar.map((x, i) => `<button type="button" data-kat="${i}" class="${i === secili ? 'acik' : ''}">${i + 1} · ${esc(x.metin.replace(/\s+/g, ' ').slice(0, 18) || 'boş')}</button>`).join('');
  }

  // ---------- font listesi ----------
  const gozlemci = window.IntersectionObserver ? new IntersectionObserver(es => es.forEach(e => {
    if (e.isIntersecting) { e.target.style.fontFamily = aile(e.target.dataset.font); gozlemci.unobserve(e.target); }
  }), { root: fontListe }) : null;
  function fontlariDoldur() {
    const ara_ = ara.value.trim().toLocaleLowerCase('tr'), uyar = ad => ad.toLocaleLowerCase('tr').includes(ara_) || ad.toLowerCase().includes(ara.value.trim().toLowerCase());
    const katalogda = new Set(KATALOG.yerel.flatMap(f => f[1].map(a => a.toLocaleLowerCase('en'))));
    const ekler = [...panelde].filter(([a]) => !katalogda.has(a)).map(([, g]) => g.aile);
    const gruplar = [['Bilgisayarındaki fontlar', [...KATALOG.yerel.map(f => f[0]), ...ekler]]];
    KATALOG.web.forEach(([ad, g]) => { let x = gruplar.find(y => y[0] === g); if (!x) gruplar.push(x = [g, []]); x[1].push(ad); });
    fontListe.innerHTML = gruplar.map(([g, l]) => { const s = l.filter(uyar); return s.length ? `<h5>${esc(g)}</h5>` + s.map(ad => `<button type="button" data-font="${esc(ad)}" class="${katmanlar[secili] && katmanlar[secili].font === ad ? 'acik' : ''}">${esc(ad)}</button>`).join('') : ''; }).join('') || '<h5>Sonuç yok</h5>';
    fontListe.querySelectorAll('[data-font]').forEach(b => gozlemci ? gozlemci.observe(b) : (b.style.fontFamily = aile(b.dataset.font)));
  }
  function fontKapat() { fontKutu.hidden = true; if (onizFont) { onizFont = null; ciz(); } }
  ara.addEventListener('input', fontlariDoldur);
  const bekle = ms => new Promise(r => setTimeout(r, ms));
  const kimlik = async buf => [...new Uint8Array(await crypto.subtle.digest('SHA-256', buf))].slice(0, 16).map(x => x.toString(16).padStart(2, '0')).join('');
  let yukleniyor = false;
  window.addEventListener('beforeunload', e => { if (yukleniyor) { e.preventDefault(); e.returnValue = ''; } });
  // Sunucuda olanı atlar, hata alanı 3 kez dener, olmayanı sebebiyle söyler: tekrar seçmek hep güvenli
  async function fontYukle(liste) {
    const atlanan = [], mevcut = new Set();
    let yeni = 0, vardi = 0;
    yukleniyor = true;
    try { (await (await fetch('/api/font', { cache: 'no-store' })).json()).fontlar.forEach(f => mevcut.add(f.id)); } catch (e) { /* liste yoksa hepsi gönderilir */ }
    for (const [i, d] of liste.entries()) {
      durum.textContent = `Yükleniyor ${i + 1}/${liste.length}… (sayfayı kapatma)`;
      let sebep = '';
      try {
        if (d.size > 8e6) sebep = '8 MB üstü';
        else {
          const buf = await d.arrayBuffer(), bilgi = window.sozFontOku(buf);
          if (!bilgi) sebep = 'font okunamadı';
          else if (mevcut.has(await kimlik(buf))) { vardi++; continue; }
          else for (let deneme = 0; deneme < 3; deneme++) {
            try {
              const r = await fetch('/api/font?' + new URLSearchParams(bilgi), { method: 'PUT', body: buf });
              if (!r.ok) throw new Error('sunucu ' + r.status);
              yuzEkle(await r.json()); yeni++; sebep = '';
              break;
            } catch (e) { sebep = e.message; await bekle(1000 * (deneme + 1)); }
          }
        }
      } catch (e) { sebep = 'dosya açılamadı'; }
      if (sebep) atlanan.push(`${d.name} (${sebep})`);
    }
    yukleniyor = false;
    durum.textContent = `${yeni} yeni yüklendi, ${vardi} zaten vardı.` + (atlanan.length ? ` Olmayan ${atlanan.length}: ${atlanan.join(', ')}` : '');
    yenile(); if (!fontKutu.hidden) fontlariDoldur();
  }
  dosya.addEventListener('change', async () => { const liste = [...dosya.files]; dosya.value = ''; if (!yukleniyor) await fontYukle(liste); });

  // Değişiklikten ÖNCE çağrılır; aynı kaydırgaç hareketi tek adım sayılır
  function hatirla(etiket) {
    const simdi = Date.now();
    if (etiket && etiket === sonKayit.split('|')[0] && simdi - Number(sonKayit.split('|')[1]) < 800) { sonKayit = etiket + '|' + simdi; return; }
    sonKayit = (etiket || '') + '|' + simdi;
    gecmis.push(kopya(katmanlar)); if (gecmis.length > 80) gecmis.shift();
  }
  function yenile() { ciz(); aracDoldur(); }
  function degistir(alan, deger) {
    const k = katmanlar[secili]; if (!k) return;
    hatirla(alan + secili);
    k[alan] = deger; yenile();
  }

  let aciliyor = false;
  async function ac() {
    if (aciliyor || duzen) return;
    aciliyor = true; // eski sekme, diğer cihazda değişen metnin üstüne yazmasın: önce güncelini al
    await Promise.race([yukle(), new Promise(r => setTimeout(r, 2000))]);
    aciliyor = false;
    duzen = true; yedek = kopya(katmanlar); gecmis = []; sonKayit = '';
    hero.classList.add('soz-duzen'); arac.hidden = false; durum.textContent = 'Köşe: orantılı · Kenar: en/boy · Üst yuvarlak: döndür';
    if (!katmanlar.length) katmanlar.push(Object.assign(kopya(VARSAYILAN), { id: yeniId() }));
    secili = katmanlar.length - 1; yenile();
    const t = q('textarea'); t.focus({ preventScroll: true }); t.select();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
  function kapat() { fontKapat(); hepsi[ekran] = katmanlar; duzen = false; secili = -1; hero.classList.remove('soz-duzen'); arac.hidden = true; ekranSec(); ciz(); }

  async function kaydet() {
    const veri = { katmanlar: katmanlar.filter(k => k.metin.trim()) };
    const b = q('[data-is="kaydet"]'); b.disabled = true; durum.textContent = 'Kaydediliyor…';
    try {
      const r = await fetch(`${UC}?ekran=${ekran}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(veri) });
      if (!r.ok) throw new Error(r.status);
      const v = await r.json();
      veriAl(v); onbellegeYaz(onbellekVerisi()); kapat();
    } catch (e) {
      durum.textContent = 'Kaydedilemedi (bağlantı ya da oturum). Yazın duruyor, tekrar dene.';
    } finally { b.disabled = false; }
  }

  const isler = {
    ekle() { if (katmanlar.length >= 20) return; hatirla(); katmanlar.push(Object.assign(kopya(VARSAYILAN), { id: yeniId(), metin: 'Yeni yazı', y: 55 })); secili = katmanlar.length - 1; },
    cogalt() { if (katmanlar.length >= 20) return; hatirla(); const k = kopya(katmanlar[secili]); k.id = yeniId(); k.x = sinirla(k.x + 3, -40, 140); k.y = sinirla(k.y + 6, -40, 140); katmanlar.push(k); secili = katmanlar.length - 1; },
    one() { if (secili >= katmanlar.length - 1) return; hatirla(); const [k] = katmanlar.splice(secili, 1); katmanlar.splice(++secili, 0, k); },
    arkaya() { if (secili <= 0) return; hatirla(); const [k] = katmanlar.splice(secili, 1); katmanlar.splice(--secili, 0, k); },
    ortala() { hatirla(); Object.assign(katmanlar[secili], { x: 50, y: 42 }); },
    sifirla() { hatirla(); Object.assign(katmanlar[secili], { sx: 1, sy: 1, aci: 0, egim: 0, aynaX: false, aynaY: false }); },
    sil() { hatirla(); katmanlar.splice(secili, 1); secili = katmanlar.length - 1; },
    geri() { if (!gecmis.length) return; katmanlar = gecmis.pop(); sonKayit = ''; secili = sinirla(secili, katmanlar.length ? 0 : -1, katmanlar.length - 1); },
    // diğer ekranın görünümünü (yer, renk, stil) başlangıç noktası olarak alır; boyut ekrana göre uyarlanır
    aktar() {
      const kaynak = hepsi[ekran === 'telefon' ? 'masaustu' : 'telefon'];
      if (!kaynak.length) return;
      hatirla();
      const carpan = ekran === 'telefon' ? 0.6 : 1 / 0.6;
      katmanlar = kopya(kaynak).map(k => Object.assign(k, { boyut: Math.round(sinirla(k.boyut * carpan, 8, 400)) }));
      secili = katmanlar.length - 1;
    },
    kucult() { fontKapat(); const b = q('[data-is="kucult"]'); b.textContent = arac.classList.toggle('kucuk') ? 'Paneli aç' : 'Paneli küçült'; },
    yukle() { dosya.click(); },
    fontlar() { if (!fontKutu.hidden) return fontKapat(); fontKutu.hidden = false; ara.value = ''; fontlariDoldur(); ara.focus({ preventScroll: true }); },
  };

  // Dokunmatikte ilk dokunuş fırçayı yalnız gösterir, ikincisi editörü açar
  firca.addEventListener('click', e => {
    if (sonDokunus && e.detail && !firca.classList.contains('gorunur')) { firca.classList.add('gorunur'); return; }
    firca.classList.remove('gorunur');
    ac();
  });
  arac.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    const d = b.dataset;
    if (d.sekme) { fontKapat(); tum('[data-sekme]').forEach(x => x.classList.toggle('acik', x === b)); tum('[data-panel]').forEach(p => { p.hidden = p.dataset.panel !== d.sekme; }); }
    else if (d.kat !== undefined) { fontKapat(); secili = Number(d.kat); yenile(); }
    else if (d.font) { onizFont = null; degistir('font', d.font); fontKutu.hidden = true; }
    else if (d.renk) degistir(d.hedef, d.renk);
    else if (d.ac) degistir(d.ac, !katmanlar[secili][d.ac]);
    else if (d.hizala) degistir('hizala', d.hizala);
    else if (d.is === 'kaydet') kaydet();
    else if (d.is === 'vazgec') { katmanlar = yedek; kapat(); }
    else if (isler[d.is]) { isler[d.is](); yenile(); }
  });
  arac.addEventListener('input', e => {
    const el = e.target, alan = el.dataset.alan; if (!alan) return;
    if (el.type === 'range') return degistir(alan, Number(el.value));
    if (el.type === 'number') {
      const v = Number(el.value); // yarım yazılmış değer uygulanmaz
      if (el.value !== '' && v >= Number(el.min) && v <= Number(el.max)) degistir(alan, v);
      return;
    }
    degistir(alan, el.value);
  });

  // ---------- sürükle / boyutla / döndür ----------
  let hareket = null;
  tuval.addEventListener('pointerdown', e => {
    if (!duzen) return;
    const tutamac = e.target.closest('.soz-tutamac'), katman = e.target.closest('.soz-katman');
    if (!tutamac && !katman) { fontKapat(); secili = -1; yenile(); return; }
    e.preventDefault(); fontKapat();
    if (document.activeElement && arac.contains(document.activeElement)) document.activeElement.blur();
    if (katman) secili = Number(katman.dataset.i);
    const k = katmanlar[secili], p = yerel(e), el = tuval.querySelector(`.soz-katman[data-i="${secili}"]`);
    const W = tuval.clientWidth, H = tuval.clientHeight, mx = k.x / 100 * W, my = k.y / 100 * H;
    hareket = { tur: tutamac ? tutamac.dataset.tur : 'tasi', hx: tutamac ? Number(tutamac.dataset.hx) : 0, hy: tutamac ? Number(tutamac.dataset.hy) : 0,
      x: p.x, y: p.y, bas: kopya(k), once: kopya(katmanlar), r: { width: W, height: H }, mx, my, w: el.offsetWidth * k.sx, h: el.offsetHeight * k.sy,
      aci: Math.atan2(p.y - my, p.x - mx), oynadi: false };
    yenile();
  });
  window.addEventListener('pointermove', e => {
    if (!hareket) return;
    const h = hareket, k = katmanlar[secili], p = yerel(e), dx = p.x - h.x, dy = p.y - h.y;
    if (!h.oynadi && Math.hypot(dx, dy) < 2) return;
    h.oynadi = true;
    if (h.tur === 'tasi') {
      k.x = sinirla(h.bas.x + dx / h.r.width * 100, -40, 140);
      k.y = sinirla(h.bas.y + dy / h.r.height * 100, -40, 140);
    } else if (h.tur === 'don') {
      let a = h.bas.aci + (Math.atan2(p.y - h.my, p.x - h.mx) - h.aci) * 180 / Math.PI;
      a = ((a + 540) % 360) - 180;
      k.aci = e.shiftKey ? Math.round(a / 15) * 15 : Math.abs(a) < 3 ? 0 : Math.round(a);
    } else {
      // fare hareketi yazının döndürülmüş eksenlerine izdüşürülür; karşı kenar sabit kalır (Alt: merkezden)
      const c = Math.cos(h.bas.aci * Math.PI / 180), s = Math.sin(h.bas.aci * Math.PI / 180), kat = e.altKey ? 2 : 1;
      const du = (dx * c + dy * s) * h.hx * kat, dv = (-dx * s + dy * c) * h.hy * kat;
      let w = h.w, y = h.h;
      if (h.tur === 'kose' && !e.shiftKey) {
        const f = sinirla((h.w + du + h.h + dv) / (h.w + h.h), 8 / h.bas.boyut, 400 / h.bas.boyut);
        k.boyut = Math.round(h.bas.boyut * f * 10) / 10; w = h.w * k.boyut / h.bas.boyut; y = h.h * k.boyut / h.bas.boyut;
      } else {
        if (h.hx) { k.sx = Math.round(sinirla(h.bas.sx * (h.w + du) / h.w, 0.1, 8) * 100) / 100; w = h.w * k.sx / h.bas.sx; }
        if (h.hy) { k.sy = Math.round(sinirla(h.bas.sy * (h.h + dv) / h.h, 0.1, 8) * 100) / 100; y = h.h * k.sy / h.bas.sy; }
      }
      const ku = e.altKey ? 0 : h.hx * (w - h.w) / 2, kv = e.altKey ? 0 : h.hy * (y - h.h) / 2;
      k.x = sinirla(h.bas.x + (ku * c - kv * s) / h.r.width * 100, -40, 140);
      k.y = sinirla(h.bas.y + (ku * s + kv * c) / h.r.height * 100, -40, 140);
    }
    k.x = Math.round(k.x * 10) / 10; k.y = Math.round(k.y * 10) / 10;
    yenile();
  });
  const birak = () => {
    if (hareket && hareket.oynadi) { gecmis.push(hareket.once); sonKayit = ''; aracDoldur(); }
    hareket = null;
  };
  window.addEventListener('pointerup', birak);
  window.addEventListener('pointercancel', birak);

  document.addEventListener('keydown', e => {
    if (!duzen) return;
    const yaziyor = /^(TEXTAREA|INPUT|SELECT)$/.test(document.activeElement && document.activeElement.tagName);
    if (e.key === 'Escape') { if (!fontKutu.hidden) return fontKapat(); katmanlar = yedek; kapat(); return; }
    if (yaziyor) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); isler.geri(); yenile(); return; }
    const k = katmanlar[secili]; if (!k) return;
    const yon = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (yon) {
      e.preventDefault(); hatirla('ok' + secili);
      const adim = e.shiftKey ? 5 : 0.5;
      k.x = sinirla(k.x + yon[0] * adim, -40, 140); k.y = sinirla(k.y + yon[1] * adim, -40, 140); yenile();
    } else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); isler.sil(); yenile(); }
  });

  // Görüntüleme modunda farenin altındaki yazı belirginleşir (kart/düğme üstündeyken değil)
  function altindaki(e) {
    const p = yerel(e), W = tuval.clientWidth, H = tuval.clientHeight;
    for (let i = katmanlar.length - 1; i >= 0; i--) {
      const k = katmanlar[i], el = tuval.querySelector(`.soz-katman[data-i="${i}"]`);
      if (!el) continue;
      const r = -k.aci * Math.PI / 180, dx = p.x - k.x / 100 * W, dy = p.y - k.y / 100 * H;
      if (Math.abs(dx * Math.cos(r) - dy * Math.sin(r)) <= el.offsetWidth * k.sx / 2 && Math.abs(dx * Math.sin(r) + dy * Math.cos(r)) <= el.offsetHeight * k.sy / 2) return el;
    }
    return null;
  }
  function vurgula(el) {
    vurgulu = el ? Number(el.dataset.i) : -1;
    tuval.querySelectorAll('.soz-katman').forEach(x => x.classList.toggle('uzerinde', x === el));
  }
  hero.addEventListener('pointermove', e => {
    if (duzen || e.pointerType !== 'mouse') return;
    vurgula(e.target.closest('.hero-stat, button, a') ? null : altindaki(e));
  });
  // dokunmada parmak kalkınca da pointerleave gelir: yalnız fare için geri al
  hero.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') vurgula(null); });

  // Dokunmatik ekranda üzerine gelme yok: aynı efektler dokunmayla açılıp kapanır
  let sonDokunus = false;
  document.addEventListener('pointerdown', e => { sonDokunus = e.pointerType !== 'mouse'; }, true);
  document.addEventListener('click', e => {
    if (!e.target.closest('.soz-firca')) firca.classList.remove('gorunur');
    if (duzen || !sonDokunus) return;
    const icerde = hero.contains(e.target), kart = icerde && e.target.closest('.hero-stat');
    hero.querySelectorAll('.hero-stat').forEach(k => k.classList.toggle('dokunuldu', k === kart && !k.classList.contains('dokunuldu')));
    const yazi = icerde && !kart && !e.target.closest('button, a') ? altindaki(e) : null;
    vurgula(yazi && Number(yazi.dataset.i) !== vurgulu ? yazi : null);
  });

  // Pencere dar/geniş sınırını geçerse o ekranın düzeni gösterilir (düzenleme sırasında değişmez)
  function ekranSec() {
    const yeni = dar.matches ? 'telefon' : 'masaustu';
    if (duzen || yeni === ekran) return;
    hepsi[ekran] = katmanlar; ekran = yeni; katmanlar = hepsi[ekran]; ciz();
  }
  window.addEventListener('resize', () => { ekranSec(); ciz(); });
  // Hero yüksekliği veri gelince değişir; font geç yüklenince tutamaçlar kayar
  if (window.ResizeObserver) new ResizeObserver(() => ciz()).observe(hero);
  if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener('loadingdone', () => tutamaclar());
  yukle();
  panelFontlari();
})();
