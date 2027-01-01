/* Günün sözü editörü. Konumlar hero'nun yüzdesi, boyut 1200px genişliğe göre ölçeklenir. */
(function () {
  const hero = document.querySelector('.hero');
  if (!hero) return;
  const UC = '/api/soz', ONBELLEK = 'pokeSoz';
  const FONTLAR = ['Poppins', 'Inter', 'Playfair Display', 'Lora', 'Cormorant Garamond', 'Bebas Neue', 'Oswald', 'Caveat', 'Dancing Script', 'Pacifico', 'Space Mono'];
  const RENKLER = ['#FFFFFF', '#5CCFCB', '#30537E', '#1B3A5C', '#14273B', '#FCE3C8', '#F2B84B', '#9E4A5D'];
  const yeni = () => ({ metin: 'Günün sözü', x: 50, y: 42, boyut: 44, aci: 0, opaklik: 0.9, aralik: 0, satir: 1.2, renk: '#FFFFFF', font: 'Poppins', hizala: 'center', kalin: true, italik: false, golge: false, kontur: false });
  const kopya = v => JSON.parse(JSON.stringify(v));
  const sinirla = (v, a, u) => Math.min(u, Math.max(a, v));

  let katmanlar = [], secili = -1, duzen = false, yedek = [], gecmis = [], sonKayit = '';

  const tuval = document.createElement('div'); tuval.className = 'soz-tuval';
  hero.prepend(tuval);
  const firca = document.createElement('button');
  firca.type = 'button'; firca.className = 'soz-firca'; firca.title = 'Günün sözünü düzenle'; firca.setAttribute('aria-label', firca.title);
  firca.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9.5 11.5 18.4 2.6a2.1 2.1 0 0 1 3 3L12.500 14.500"/><path d="M9.5 11.5c-2.5-.3-4.4 1.4-4.6 3.9-.1 2-1 3-2.4 3.6 1.300 1.500 3.200 2 5 2 3.400 0 5.600-2.600 5-6.500z"/></svg>';
  hero.appendChild(firca);

  const olcek = () => sinirla((hero.clientWidth || 1200) / 1200, 0.45, 1.6);

  // ---------- çizim ----------
  function stilVer(el, k) {
    const o = olcek(), px = k.boyut * o;
    el.textContent = k.metin || ' ';
    Object.assign(el.style, {
      left: k.x + '%', top: k.y + '%', fontSize: px + 'px', fontFamily: `'${k.font}', sans-serif`, color: k.renk, opacity: k.opaklik,
      letterSpacing: k.aralik + 'em', lineHeight: k.satir, textAlign: k.hizala, fontWeight: k.kalin ? 700 : 400, fontStyle: k.italik ? 'italic' : 'normal',
      transform: `translate(-50%,-50%) rotate(${k.aci}deg)`,
      textShadow: k.golge ? `0 ${px * 0.06}px ${px * 0.22}px rgba(10,30,50,.55)` : 'none',
      webkitTextStroke: k.kontur ? `${Math.max(1, px * 0.025)}px #1B3A5C` : '0',
    });
  }
  function ciz() {
    tuval.textContent = '';
    katmanlar.forEach((k, i) => {
      const el = document.createElement('div');
      el.className = 'soz-katman' + (duzen && i === secili ? ' secili' : '');
      el.dataset.i = i;
      stilVer(el, k);
      tuval.appendChild(el);
    });
    tutamaclar();
  }
  // Seçili katmanın döndürülmüş köşesine/üstüne tutamaç koyar
  function tutamaclar() {
    tuval.querySelectorAll('.soz-tutamac').forEach(t => t.remove());
    const el = duzen && tuval.querySelector(`.soz-katman[data-i="${secili}"]`);
    if (!el) return;
    const k = katmanlar[secili], W = tuval.clientWidth, H = tuval.clientHeight;
    const cx = k.x / 100 * W, cy = k.y / 100 * H, w = el.offsetWidth / 2 + 6, h = el.offsetHeight / 2 + 6, r = k.aci * Math.PI / 180;
    [['boyutla', w, h], ['don', 0, -h - 20]].forEach(([tur, dx, dy]) => {
      const t = document.createElement('div');
      t.className = 'soz-tutamac ' + tur; t.dataset.tur = tur; t.title = tur === 'don' ? 'Döndür' : 'Boyutlandır';
      // tutamaç ekranda kalsın: yazı dışarı taşsa da yakalanabilir
      t.style.left = sinirla(cx + dx * Math.cos(r) - dy * Math.sin(r), 10, Math.max(10, W - 10)) + 'px';
      t.style.top = sinirla(cy + dx * Math.sin(r) + dy * Math.cos(r), 10, Math.max(10, H - 10)) + 'px';
      tuval.appendChild(t);
    });
  }

  // ---------- veri ----------
  function onbellegeYaz(v) { try { localStorage.setItem(ONBELLEK, JSON.stringify(v)); } catch (e) {} }
  async function yukle() {
    try { const v = JSON.parse(localStorage.getItem(ONBELLEK)); if (v && Array.isArray(v.katmanlar)) { katmanlar = v.katmanlar; ciz(); } } catch (e) {}
    try {
      const r = await fetch(UC, { cache: 'no-store' });
      if (!r.ok) return;
      const v = await r.json();
      if (!duzen && v && Array.isArray(v.katmanlar)) { katmanlar = v.katmanlar; onbellegeYaz(v); ciz(); }
    } catch (e) { /* çevrimdışı: önbellekteki kalır */ }
  }

  // ---------- araç çubuğu ----------
  const arac = document.createElement('div');
  arac.className = 'soz-arac'; arac.hidden = true; arac.setAttribute('role', 'dialog'); arac.setAttribute('aria-label', 'Günün sözü editörü');
  const kaydirgac = (ad, etiket, a, u, adim) => `<label>${etiket}<input type="range" data-alan="${ad}" min="${a}" max="${u}" step="${adim}"></label>`;
  arac.innerHTML = `
    <textarea data-alan="metin" maxlength="400" placeholder="Günün sözünü yaz (Enter: yeni satır)"></textarea>
    <div class="soz-sira">
      <label>Font<select data-alan="font">${FONTLAR.map(f => `<option>${f}</option>`).join('')}</select></label>
      <div class="soz-grup">
        <button type="button" class="d" data-ac="kalin" title="Kalın"><b>K</b></button>
        <button type="button" class="d" data-ac="italik" title="İtalik"><i>İ</i></button>
        <button type="button" class="d" data-ac="golge">Gölge</button>
        <button type="button" class="d" data-ac="kontur">Kontur</button>
      </div>
      <label>Hiza<select data-alan="hizala"><option value="left">Sol</option><option value="center">Orta</option><option value="right">Sağ</option></select></label>
    </div>
    <div class="soz-sira">
      <div class="soz-grup">${RENKLER.map(c => `<button type="button" class="soz-renk" data-renk="${c}" style="background:${c}" title="${c}"></button>`).join('')}<input type="color" data-alan="renk" title="Özel renk"></div>
      ${kaydirgac('opaklik', 'Opaklık', 0.02, 1, 0.01)}
      ${kaydirgac('boyut', 'Boyut', 8, 400, 1)}
    </div>
    <div class="soz-sira">
      ${kaydirgac('aci', 'Açı', -180, 180, 1)}
      ${kaydirgac('aralik', 'Harf aralığı', -0.1, 0.6, 0.01)}
      ${kaydirgac('satir', 'Satır aralığı', 0.7, 2.4, 0.05)}
    </div>
    <div class="soz-sira">
      <div class="soz-grup">
        <button type="button" class="d" data-is="ekle">+ Yazı</button>
        <button type="button" class="d" data-is="cogalt">Çoğalt</button>
        <button type="button" class="d" data-is="one">Öne al</button>
        <button type="button" class="d" data-is="arkaya">Arkaya al</button>
        <button type="button" class="d" data-is="ortala">Ortala</button>
        <button type="button" class="d" data-is="sil">Sil</button>
        <button type="button" class="d" data-is="geri" title="Ctrl+Z">Geri al</button>
      </div>
    </div>
    <div class="soz-sira soz-alt">
      <span class="soz-durum" aria-live="polite"></span>
      <div class="soz-grup">
        <button type="button" class="d" data-is="vazgec">Vazgeç</button>
        <button type="button" class="d ana" data-is="kaydet">Kaydet</button>
      </div>
    </div>`;
  document.body.appendChild(arac);
  const durum = arac.querySelector('.soz-durum');

  function aracDoldur() {
    const k = katmanlar[secili];
    arac.querySelectorAll('[data-alan]').forEach(el => { el.disabled = !k; el.value = k ? (el.dataset.alan === 'renk' ? k.renk.toLowerCase() : k[el.dataset.alan]) : el.value; });
    if (!k) arac.querySelector('textarea').value = '';
    arac.querySelectorAll('[data-ac]').forEach(b => { b.disabled = !k; b.classList.toggle('acik', !!(k && k[b.dataset.ac])); });
    arac.querySelectorAll('[data-renk], [data-is="cogalt"], [data-is="one"], [data-is="arkaya"], [data-is="ortala"], [data-is="sil"]').forEach(b => { b.disabled = !k; });
    arac.querySelector('[data-is="geri"]').disabled = !gecmis.length;
  }

  // Değişiklikten ÖNCE çağrılır; aynı kaydırgaç hareketi tek adım sayılır
  function hatirla(etiket) {
    const simdi = Date.now();
    if (etiket && etiket === sonKayit.split('|')[0] && simdi - Number(sonKayit.split('|')[1]) < 800) { sonKayit = etiket + '|' + simdi; return; }
    sonKayit = (etiket || '') + '|' + simdi;
    gecmis.push(kopya(katmanlar)); if (gecmis.length > 60) gecmis.shift();
  }
  function yenile() { ciz(); aracDoldur(); }

  function degistir(alan, deger) {
    const k = katmanlar[secili]; if (!k) return;
    hatirla(alan + secili);
    k[alan] = deger; yenile();
  }

  function ac() {
    duzen = true; yedek = kopya(katmanlar); gecmis = []; sonKayit = '';
    hero.classList.add('soz-duzen'); arac.hidden = false; durum.textContent = 'Yazıyı sürükle; köşeden büyüt, üstten döndür.';
    if (!katmanlar.length) katmanlar.push(yeni());
    secili = katmanlar.length - 1; yenile();
    const t = arac.querySelector('textarea'); t.focus({ preventScroll: true }); t.select();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
  function kapat() { duzen = false; secili = -1; hero.classList.remove('soz-duzen'); arac.hidden = true; ciz(); }

  async function kaydet() {
    const veri = { katmanlar: katmanlar.filter(k => k.metin.trim()) };
    const b = arac.querySelector('[data-is="kaydet"]'); b.disabled = true; durum.textContent = 'Kaydediliyor…';
    try {
      const r = await fetch(UC, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(veri) });
      if (!r.ok) throw new Error(r.status);
      const v = await r.json();
      katmanlar = v.katmanlar; onbellegeYaz(v); kapat();
    } catch (e) {
      durum.textContent = 'Kaydedilemedi (bağlantı ya da oturum). Yazın duruyor, tekrar dene.';
    } finally { b.disabled = false; }
  }

  const isler = {
    ekle() { if (katmanlar.length >= 20) return; hatirla(); const k = yeni(); k.metin = 'Yeni yazı'; k.y = 55; katmanlar.push(k); secili = katmanlar.length - 1; },
    cogalt() { if (katmanlar.length >= 20) return; hatirla(); const k = kopya(katmanlar[secili]); k.x = sinirla(k.x + 3, -40, 140); k.y = sinirla(k.y + 6, -40, 140); katmanlar.push(k); secili = katmanlar.length - 1; },
    one() { if (secili >= katmanlar.length - 1) return; hatirla(); const [k] = katmanlar.splice(secili, 1); katmanlar.splice(++secili, 0, k); },
    arkaya() { if (secili <= 0) return; hatirla(); const [k] = katmanlar.splice(secili, 1); katmanlar.splice(--secili, 0, k); },
    ortala() { hatirla(); Object.assign(katmanlar[secili], { x: 50, y: 42, aci: 0 }); },
    sil() { hatirla(); katmanlar.splice(secili, 1); secili = katmanlar.length - 1; },
    geri() { if (!gecmis.length) return; katmanlar = gecmis.pop(); sonKayit = ''; secili = sinirla(secili, katmanlar.length ? 0 : -1, katmanlar.length - 1); },
  };

  firca.addEventListener('click', ac);
  arac.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    if (b.dataset.renk) degistir('renk', b.dataset.renk);
    else if (b.dataset.ac) degistir(b.dataset.ac, !katmanlar[secili][b.dataset.ac]);
    else if (b.dataset.is === 'kaydet') kaydet();
    else if (b.dataset.is === 'vazgec') { katmanlar = yedek; kapat(); }
    else if (isler[b.dataset.is]) { isler[b.dataset.is](); yenile(); }
  });
  arac.addEventListener('input', e => {
    const alan = e.target.dataset.alan; if (!alan) return;
    degistir(alan, e.target.type === 'range' ? Number(e.target.value) : e.target.value);
  });

  // ---------- sürükle / boyutla / döndür ----------
  let hareket = null;
  tuval.addEventListener('pointerdown', e => {
    if (!duzen) return;
    const tutamac = e.target.closest('.soz-tutamac'), katman = e.target.closest('.soz-katman');
    if (!tutamac && !katman) { secili = -1; yenile(); return; }
    e.preventDefault();
    if (document.activeElement && arac.contains(document.activeElement)) document.activeElement.blur();
    if (katman) secili = Number(katman.dataset.i);
    const k = katmanlar[secili], r = tuval.getBoundingClientRect();
    const mx = r.left + k.x / 100 * r.width, my = r.top + k.y / 100 * r.height;
    hareket = { tur: tutamac ? tutamac.dataset.tur : 'tasi', x: e.clientX, y: e.clientY, bas: kopya(k), once: kopya(katmanlar), r, mx, my,
      uzak: Math.hypot(e.clientX - mx, e.clientY - my) || 1, aci: Math.atan2(e.clientY - my, e.clientX - mx), oynadi: false };
    yenile();
  });
  window.addEventListener('pointermove', e => {
    if (!hareket) return;
    const h = hareket, k = katmanlar[secili];
    if (!h.oynadi && Math.hypot(e.clientX - h.x, e.clientY - h.y) < 2) return;
    h.oynadi = true;
    if (h.tur === 'tasi') {
      k.x = sinirla(h.bas.x + (e.clientX - h.x) / h.r.width * 100, -40, 140);
      k.y = sinirla(h.bas.y + (e.clientY - h.y) / h.r.height * 100, -40, 140);
    } else if (h.tur === 'boyutla') {
      k.boyut = Math.round(sinirla(h.bas.boyut * Math.hypot(e.clientX - h.mx, e.clientY - h.my) / h.uzak, 8, 400));
    } else {
      let a = h.bas.aci + (Math.atan2(e.clientY - h.my, e.clientX - h.mx) - h.aci) * 180 / Math.PI;
      a = ((a + 540) % 360) - 180;
      k.aci = Math.abs(a) < 3 ? 0 : Math.round(a);
    }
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
    if (e.key === 'Escape') { katmanlar = yedek; kapat(); return; }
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

  window.addEventListener('resize', ciz);
  // Hero yüksekliği veri gelince değişir; font geç yüklenince tutamaçlar kayar
  if (window.ResizeObserver) new ResizeObserver(() => ciz()).observe(hero);
  if (document.fonts && document.fonts.addEventListener) document.fonts.addEventListener('loadingdone', () => tutamaclar());
  yukle();
})();
