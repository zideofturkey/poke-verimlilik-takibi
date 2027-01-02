/**
 * İşaretlenen günlük görev / haftalık hedef / haftalık rutinlere not (Mini App).
 *
 * Notlar, hiç temizlenmeyen `Notlar` sekmesinde (tur, tarih, ad) anahtarıyla durur: görev
 * satırları arşivlense/silinse de not kaybolmaz. Günlük rutinlere bilerek not yok.
 * Loglara içerik yazılmaz.
 */
import { initDataDogrula } from "./miniapp.js";
import { sheets, okuCok, yaz, trZaman } from "./hizli.js";
import { notRef } from "./notref.js";

export const SEBEPLER = ["Zaman yetmedi", "Unuttum", "Enerjim yoktu", "Plan değişti"];

// tur -> sekme ve sütunlar (tarih/hafta her zaman 0. sütun)
const KAYNAK = {
  gorev: { sekme: "GunlukGorevler", ad: 2, durum: 3 },
  hedef: { sekme: "HaftalikHedefler", ad: 1, durum: 2 },
  haftarutin: { sekme: "HaftalikRutinTakip", ad: 2, durum: 3 },
};

// Kota dolduysa (429) form bunu bilip kendisi yeniden dener.
const hataYaniti = (e, mesaj) => (/ 429$/.test(e.message)
  ? json({ ok: false, mesgul: true, mesaj: "Google Sheets şu an yoğun, bir dakika sonra tekrar dene" }, 429)
  : json({ ok: false, mesaj }, 502));

const json = (o, s = 200) =>
  new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });

const gunEkle = (iso, n) => new Date(Date.parse(`${iso}T00:00:00Z`) + n * 86400000).toISOString().slice(0, 10);
const pazartesi = (iso) => gunEkle(iso, -((new Date(`${iso}T00:00:00Z`).getUTCDay() + 6) % 7));
const anahtar = (tur, tarih, ad) => JSON.stringify([tur, tarih, ad]);

/** Son 14 günün işaretlenen/cevapsız kayıtları (+ istenen ref, yaşı ne olursa olsun). */
export async function kayitlar(env, istenen) {
  return (await oku_hepsi(env, istenen)).liste;
}

async function oku_hepsi(env, istenen) {
  const bugun = trZaman().slice(0, 10);
  const sinir = gunEkle(bugun, -13);
  const [notSatirlari, ...tablolar] = await okuCok(env, ["Notlar", ...Object.values(KAYNAK).map((k) => k.sekme)]);
  const notlar = new Map(notSatirlari.slice(1).map((s) => [anahtar(s[0], s[1], s[2]), s]));
  const liste = [];
  const gorulen = new Set();
  for (const [i, [tur, k]] of Object.entries(KAYNAK).entries()) {
    const gunluk = tur === "gorev";
    for (const s of tablolar[i].slice(1)) {
      const tarih = s[0], ad = String(s[k.ad] || ""), durum = s[k.durum] || "Bekliyor";
      if (!ad.trim() || !/^\d{4}-\d{2}-\d{2}$/.test(tarih || "")) continue;
      const a = anahtar(tur, tarih, ad);
      if (gorulen.has(a)) continue;
      const r = await notRef(tur, tarih, ad);
      // Bugünün/bu haftanın henüz işaretlenmemişleri listede yok.
      const bitmemis = durum === "Bekliyor" && tarih >= (gunluk ? bugun : pazartesi(bugun));
      const pencerede = tarih >= (gunluk ? sinir : pazartesi(sinir)) && tarih <= bugun && !bitmemis;
      if (!pencerede && r !== istenen) continue;
      gorulen.add(a);
      const n = notlar.get(a);
      liste.push({ r, tur, tarih, ad, durum: durum === "Bekliyor" ? "Cevapsız" : durum, sebep: durum === "Yapıldı" ? "" : n?.[3] || "", not: n?.[4] || "" });
    }
  }
  return { liste: liste.sort((x, y) => y.tarih.localeCompare(x.tarih)), notSatirlari };
}

/** Aynı anahtar varsa üzerine yazar; sebep ve not boşsa siler. */
async function notYaz(env, tum, kayit, sebep, metin) {
  const i = tum.findIndex((s, n) => n > 0 && s[0] === kayit.tur && s[1] === kayit.tarih && s[2] === kayit.ad);
  const bos = !sebep && !metin;
  const satir = bos ? ["", "", "", "", "", ""]
    : [kayit.tur, kayit.tarih, kayit.ad, sebep, metin, trZaman().slice(0, 16).replace("T", " ")];
  if (i > 0) return yaz(env, `Notlar!A${i + 1}:F${i + 1}`, satir);
  if (!bos) return sheets(env, "Notlar!A1:append?valueInputOption=RAW", "POST", { values: [satir] });
}

async function govde(request, env) {
  if (request.method !== "POST") return null;
  let g;
  try {
    g = await request.json();
  } catch (e) {
    return null;
  }
  const u = await initDataDogrula(g.initData, env.BOT_TOKEN);
  return u && String(u.id) === String(env.CHAT_ID || "").trim() ? g : null;
}

export async function notListe(request, env) {
  const g = await govde(request, env);
  if (!g) return json({ ok: false, mesaj: "Telegram doğrulaması başarısız" }, 401);
  try {
    return json({ ok: true, liste: await kayitlar(env, g.r), sebepler: SEBEPLER });
  } catch (e) {
    console.log("Not listesi hatası:", e.message);
    return hataYaniti(e, "Liste okunamadı, biraz sonra tekrar dene");
  }
}

export async function notKaydet(request, env, ctx) {
  const g = await govde(request, env);
  if (!g) return json({ ok: false, mesaj: "Telegram doğrulaması başarısız" }, 401);
  let sebep = SEBEPLER.includes(g.sebep) ? g.sebep : "";
  const metin = String(g.not || "").trim().slice(0, 500);
  try {
    const { liste, notSatirlari } = await oku_hepsi(env, g.r);
    const kayit = liste.find((x) => x.r === g.r);
    if (!kayit) return json({ ok: false, mesaj: "Bu kayıt artık bulunamıyor" }, 404);
    if (kayit.durum === "Yapıldı") sebep = ""; // sebepler yalnız yapılmayanlar için
    await notYaz(env, notSatirlari, kayit, sebep, metin);
  } catch (e) {
    console.log("Not kaydı hatası:", e.message);
    return hataYaniti(e, "Kaydedilemedi, tekrar dene");
  }
  // Panel hemen tazelensin.
  ctx.waitUntil(fetch("https://api.github.com/repos/zideofturkey/poke-verimlilik-takibi/actions/workflows/panel_guncelle.yml/dispatches", {
    method: "POST",
    headers: { "Authorization": `Bearer ${env.GITHUB_TOKEN}`, "Accept": "application/vnd.github+json", "User-Agent": "poke-not" },
    body: JSON.stringify({ ref: "main" }),
  }).catch((e) => console.log("Panel tetikleme hatası:", e.message)));
  return json({ ok: true });
}

export function notSayfa() {
  return new Response(SAYFA, {
    headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" },
  });
}

const SAYFA = `<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Poke Notlar</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
:root{--bg:var(--tg-theme-bg-color,#fff);--tx:var(--tg-theme-text-color,#111);--hint:var(--tg-theme-hint-color,#777);--sec:var(--tg-theme-secondary-bg-color,#f2f4f7);--btn:var(--tg-theme-button-color,#1f6f78);--btx:var(--tg-theme-button-text-color,#fff)}
*{box-sizing:border-box}body{margin:0;padding:14px;background:var(--bg);color:var(--tx);font:16px/1.4 system-ui,sans-serif}
[hidden]{display:none!important}button{font:inherit;border:0;border-radius:10px;cursor:pointer;background:var(--sec);color:var(--tx);padding:9px 12px}
button.on,button.ana{background:var(--btn);color:var(--btx)}button[disabled]{opacity:.5}
.tabs{display:flex;gap:6px;margin-bottom:12px}.tabs button{flex:1;font-size:14px;padding:9px 4px}
.kart{background:var(--sec);border-radius:12px;padding:12px;margin-bottom:10px}.kart b{display:block;overflow-wrap:anywhere}
.alt{font-size:13px;color:var(--hint);margin:2px 0 8px}.nt{font-size:14px;margin:0 0 8px;white-space:pre-wrap;overflow-wrap:anywhere}
.kart button{background:var(--bg)}.kart button.on,.kart button.ana{background:var(--btn);color:var(--btx)}
.cips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px}.cips button{font-size:13px;padding:7px 10px}
textarea{width:100%;padding:10px;border:0;border-radius:10px;background:var(--bg);color:var(--tx);font:inherit}
.sat{display:flex;gap:8px;margin-top:8px}.sat .ana{flex:1}.msg{font-size:14px;color:var(--hint);min-height:20px;margin-top:6px}.hata{color:#c0392b}
.sayac{font-size:12px;color:var(--hint);text-align:right;margin-top:3px}
.tumu{width:100%}.filtre{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}.filtre button{font-size:14px;padding:7px 12px}.filtre span{font-size:13px;color:var(--hint)}
</style></head><body>
<div class="tabs" id="tabs"></div>
<div class="filtre" id="filtre" hidden><button id="fAc" data-is="filtre" aria-expanded="false">Filtrele</button><span id="sayi"></span></div>
<div class="cips" id="fCips" hidden></div>
<div id="liste"></div>
<div class="msg" id="msg">Yükleniyor…</div>
<script>
const tg=window.Telegram&&Telegram.WebApp;if(tg){tg.ready();tg.expand();}
const TURLER={gorev:'Günlük görev',hedef:'Haftalık hedef',haftarutin:'Haftalık rutin'};
let ref=new URLSearchParams(location.search).get('r'),veri=[],sebepler=[],tur='gorev',acik=null,secili='';
const $=id=>document.getElementById(id);
function mesaj(t,hata){const m=$('msg');m.textContent=t;m.className='msg'+(hata?' hata':'');}
// Sınıra yaklaşınca sayaç: maxlength tek başına yazmayı sessizce keser.
document.addEventListener('input',e=>{const t=e.target,max=t.maxLength;if(!(max>=20))return;
 let s=t.nextElementSibling;if(!s||!s.classList.contains('sayac')){s=document.createElement('div');s.className='sayac';t.after(s);}
 const n=t.value.length;s.hidden=n<max*0.8;s.textContent=n>=max?'Karakter sınırına ulaştın ('+max+')':n+' / '+max;});
window.onerror=x=>mesaj('Form hatası: '+x,true);window.onunhandledrejection=e=>mesaj('Bağlantı hatası, tekrar dene',true);
const bekle=ms=>new Promise(c=>setTimeout(c,ms));
// Kota dakikalık sıfırlanır: toplamda bir dakikayı aşacak kadar bekleyip dene.
async function iste(yol,ek){
  for(const sn of [5,10,20,30]){
    const c=await tekIstek(yol,ek);if(!c.mesgul)return c;
    mesaj('Google Sheets yoğun, kendiliğinden tekrar denenecek. Formu kapatma.');await bekle(sn*(window.HIZ||1000));
  }
  return tekIstek(yol,ek);
}
async function tekIstek(yol,ek){const r=await fetch(yol,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(Object.assign({initData:tg?tg.initData:''},ek))});return r.json();}
function esc(x){return String(x==null?'':x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
function trh(k){const p=k.tarih.split('-');return p[2]+'.'+p[1]+(k.tur==='gorev'?'':' haftası');}
// Yapılanlar/Yapılmayanlar: ikisi de seçili ya da ikisi de boşsa durum elemesi yok. Notsuz hepsine ek koşul.
const FILTRELER={yapilan:'Yapılanlar',yapilmayan:'Yapılmayanlar',notsuz:'Notsuz'};
const secilen=new Set();let filtreAcik=false;
const notlu=k=>!!(k.sebep||k.not);
function uyar(k){
  if(secilen.has('notsuz')&&notlu(k))return false;
  if(secilen.has('yapilan')===secilen.has('yapilmayan'))return true;
  return (k.durum==='Yapıldı')===secilen.has('yapilan');
}
function ciz(){
  const tek=ref&&veri.find(k=>k.r===ref);
  $('tabs').hidden=!!tek;
  $('tabs').innerHTML=Object.keys(TURLER).map(t=>'<button data-tab="'+t+'" class="'+(t===tur?'on':'')+'">'+TURLER[t]+'</button>').join('');
  const hepsi=veri.filter(k=>k.tur===tur);
  // Düzenlenmekte olan kart filtre değişse de kaybolmaz.
  const l=tek?[tek]:hepsi.filter(k=>k.r===acik||uyar(k));
  $('filtre').hidden=!!tek;$('fCips').hidden=!!tek||!filtreAcik;
  $('fAc').textContent='Filtrele'+(secilen.size?' ('+secilen.size+')':'');
  $('fAc').className=secilen.size?'on':'';$('fAc').setAttribute('aria-expanded',filtreAcik);
  $('fCips').innerHTML=Object.entries(FILTRELER).map(([a,ad])=>'<button data-filtre="'+a+'" class="'+(secilen.has(a)?'on':'')+'">'+ad+'</button>').join('');
  $('sayi').textContent=secilen.size?l.length+' / '+hepsi.length+' kayıt':hepsi.length+' kayıt';
  $('liste').innerHTML=(l.map(k=>{
    const not=[k.sebep,k.not].filter(Boolean).join(' · ');
    let h='<div class="kart" data-r="'+k.r+'"><b>'+esc(k.ad)+'</b><div class="alt">'+esc(trh(k)+' · '+k.durum)+'</div>';
    if(k.r===acik){
      // Hazır sebepler yapılmayanı açıklar; "Yapıldı" kaydında yalnız not alanı var.
      if(k.durum!=='Yapıldı')h+='<div class="cips">'+sebepler.map(s=>'<button data-sebep="'+esc(s)+'" class="'+(s===secili?'on':'')+'">'+esc(s)+'</button>').join('')+'</div>';
      h+='<textarea rows="3" maxlength="500" placeholder="Not (isteğe bağlı)">'+esc(k.not)+'</textarea>'
        +'<div class="sat"><button class="ana" data-is="kaydet">Kaydet</button>'+(not?'<button data-is="sil">Notu sil</button>':'')+'</div>';
    }else{
      h+=(not?'<div class="nt">'+esc(not)+'</div>':'')+'<button data-is="ac">'+(not?'Notu düzenle':'Not ekle')+'</button>';
    }
    return h+'</div>';
  }).join('')||'<div class="alt">'+(hepsi.length?'Filtreye uyan kayıt yok.':'Son 14 günde kayıt yok.')+'</div>')+(tek?'<button class="tumu" data-is="tumu">Tüm kayıtları göster</button>':'');
}
function ac(k){acik=k.r;secili=k.sebep;}
document.addEventListener('click',async e=>{
  const b=e.target.closest('button');if(!b)return;
  const kart=b.closest('.kart'),k=kart&&veri.find(x=>x.r===kart.dataset.r);
  if(b.dataset.tab){tur=b.dataset.tab;acik=null;mesaj('');ciz();return;}
  if(b.dataset.is==='filtre'){filtreAcik=!filtreAcik;ciz();return;}
  if(b.dataset.filtre){const f=b.dataset.filtre;secilen.has(f)?secilen.delete(f):secilen.add(f);acik=null;mesaj('');ciz();return;}
  if(b.dataset.sebep){secili=secili===b.dataset.sebep?'':b.dataset.sebep;kart.querySelectorAll('[data-sebep]').forEach(x=>x.className=x.dataset.sebep===secili?'on':'');return;}
  if(b.dataset.is==='tumu'){ref=null;acik=null;mesaj('');ciz();return;}
  if(b.dataset.is==='ac'){ac(k);mesaj('');ciz();return;}
  const sil=b.dataset.is==='sil';
  const sebep=sil?'':secili,not=sil?'':kart.querySelector('textarea').value.trim();
  if(!sil&&!sebep&&!not&&!k.sebep&&!k.not){mesaj(k.durum==='Yapıldı'?'Önce bir not yaz':'Bir sebep seç ya da not yaz',true);return;}
  b.disabled=true;mesaj('Kaydediliyor…');
  let c;try{c=await iste('/app/not/kaydet',{r:k.r,sebep,not});}catch(x){c={mesaj:'Bağlantı hatası, tekrar dene'};}
  if(!c.ok){mesaj(c.mesaj||'Kaydedilemedi',true);b.disabled=false;return;}
  k.sebep=sebep;k.not=not;acik=null;ciz();mesaj(sebep||not?'Not kaydedildi':'Not silindi');
  if(ref&&tg)setTimeout(()=>tg.close(),900);
});
(async()=>{
  const c=await iste('/app/not/liste',{r:ref});
  if(!c.ok){mesaj(c.mesaj||'Liste alınamadı',true);return;}
  veri=c.liste;sebepler=c.sebepler;
  const tek=ref&&veri.find(k=>k.r===ref);
  if(tek){tur=tek.tur;ac(tek);}else{if(ref)mesaj('Bu kayıt bulunamadı, tüm liste gösteriliyor',true);ref=null;}
  if(tek)mesaj('');else if(!$('msg').classList.contains('hata'))mesaj('');
  ciz();
})();
</script></body></html>`;
