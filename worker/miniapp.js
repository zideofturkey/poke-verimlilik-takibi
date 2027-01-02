/**
 * Telegram Mini App (formlar): /app (sayfa) ve /app/gonder (gönderim).
 *
 * Güvenlik: sayfa herkese açık olabilir ama GÖNDERİM Telegram'ın imzaladığı
 * initData ile doğrulanır (HMAC-SHA256, anahtar = HMAC("WebAppData", BOT_TOKEN)).
 * Doğrulanmış kullanıcı kimliği, sentetik bir "message" olarak repository_dispatch
 * ile mevcut hatta verilir; Python tarafı (handle_update.yetkili_mi) gönderenin
 * CHAT_ID olup olmadığına bakar - başka biri forma girse bile hiçbir şey yazılmaz.
 * Form sadece mevcut slash komutlarının METNİNİ üretir; yazma mantığı ve onay
 * adımı (özet + Evet/Hayır) aynen Python'da kalır.
 */
const AYLAR = ["Ocak","Şubat","Mart","Nisan","Mayıs","Haziran","Temmuz","Ağustos","Eylül","Ekim","Kasım","Aralık"];

const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");

async function hmac(anahtar, veri) {
  const k = await crypto.subtle.importKey("raw", anahtar, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return crypto.subtle.sign("HMAC", k, veri);
}

export async function initDataDogrula(initData, botToken) {
  if (!initData || initData.length > 4000) return null;
  const p = new URLSearchParams(initData);
  const hash = p.get("hash");
  if (!hash) return null;
  p.delete("hash");
  const satirlar = [...p.entries()].map(([k, v]) => `${k}=${v}`).sort();
  const enc = new TextEncoder();
  const gizli = await hmac(enc.encode("WebAppData"), enc.encode(botToken));
  const imza = hex(await hmac(gizli, enc.encode(satirlar.join("\n"))));
  if (imza.length !== hash.length) return null;
  let fark = 0;
  for (let i = 0; i < imza.length; i++) fark |= imza.charCodeAt(i) ^ hash.charCodeAt(i);
  if (fark !== 0) return null;
  const t = parseInt(p.get("auth_date") || "0", 10);
  if (!t || Date.now() / 1000 - t > 86400) return null;
  try {
    const u = JSON.parse(p.get("user") || "null");
    return u && u.id ? u : null;
  } catch (e) {
    return null;
  }
}

function tarihYaz(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || "");
  if (!m) return null;
  return `${parseInt(m[3], 10)} ${AYLAR[parseInt(m[2], 10) - 1]} ${m[1]}`;
}

const KAYNAKLAR = ["elle", "portfoy", "kitap"]; // yillik.KAYNAKLAR ile aynı kodlar

const temiz = (s, n) => String(s || "").replace(/[\r\n]+/g, " ").replace(/[;]/g, ",").trim().slice(0, n);

/** Form alanlarından mevcut slash komutunun metnini üretir; geçersizse null. */
export function komutMetni(g) {
  if (g.tur === "etkinlik" || g.tur === "gorev") {
    const baslik = temiz(g.baslik, 150);
    const tarih = tarihYaz(g.tarih);
    if (!baslik || !tarih) return null;
    const saat = /^\d{2}:\d{2}$/.test(g.saat || "") ? g.saat : "";
    const not = temiz(g.not, 200);
    if (g.tur === "gorev") {
      return `/etkinlik_ekle ${tarih} görev: ${baslik}${not ? ", not olarak " + not : ""}`;
    }
    return `/etkinlik_ekle ${tarih} ${saat} ${baslik}${not ? ", not olarak " + not : ""}`.replace(/\s+/g, " ");
  }
  if (g.tur === "hedef") {
    const baslik = temiz(g.baslik, 100);
    if (!baslik) return null;
    const aciklama = temiz(g.aciklama, 300);
    const sayi = /^\d{1,6}$/.test(String(g.sayi || "")) ? String(g.sayi) : "";
    const birim = temiz(g.birim, 20);
    const kaynak = KAYNAKLAR.includes(g.kaynak) ? g.kaynak : "elle";
    if (kaynak !== "elle" && !(+sayi > 0)) return null;
    const yil = /^\d{4}$/.test(String(g.yil || "")) ? +g.yil : 0;
    return `/hedef_form ${JSON.stringify({ yil, baslik, aciklama, sayi, birim, kaynak })}`;
  }
  if (g.tur === "gunluk" || g.tur === "haftalik") {
    const satirlar = String(g.satirlar || "").split(/\n/).map((x) => temiz(x, 150)).filter(Boolean).slice(0, 10);
    if (!satirlar.length) return null;
    return `/${g.tur === "gunluk" ? "gunluk_gorev_ekle" : "haftalik_hedef_ekle"} ${satirlar.join("\n")}`;
  }
  if (g.tur === "yonet") {
    const DURUMLAR = ["Bekliyor", "İşleniyor", "Tamamlandı", "Yapılmadı"];
    const satirlar = [];
    for (const o of (Array.isArray(g.islemler) ? g.islemler : []).slice(0, 12)) {
      if (!/^\d{4}-\d{2}$/.test(String(o.id || ""))) continue;
      if (KAYNAKLAR.includes(o.kaynak)) {
        const h = /^\d{1,6}$/.test(String(o.hedef || "")) ? `:${o.hedef}` : "";
        satirlar.push(`${o.id}|kaynak|${o.kaynak}${h}`);
      }
      if (DURUMLAR.includes(o.durum)) satirlar.push(`${o.id}|durum|${o.durum}`);
      const n = parseInt(o.ilerlet, 10);
      if (n > 0 && n <= 12) satirlar.push(`${o.id}|ilerlet|${n}`);
      const not = temiz(o.not, 200).replace(/\|/g, "/");
      if (not) satirlar.push(`${o.id}|not|${not}`);
    }
    return satirlar.length ? `/hedef_islem ${satirlar.join("\n")}` : null;
  }
  return null;
}

export async function miniAppGonder(request, env, ctx) {
  const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json" } });
  if (request.method !== "POST") return json({ ok: false, mesaj: "Sadece POST" }, 405);
  let g;
  try {
    g = await request.json();
  } catch (e) {
    return json({ ok: false, mesaj: "Geçersiz istek" }, 400);
  }
  const kullanici = await initDataDogrula(g.initData, env.BOT_TOKEN);
  if (!kullanici) return json({ ok: false, mesaj: "Telegram doğrulaması başarısız" }, 401);
  const metin = komutMetni(g);
  if (!metin) return json({ ok: false, mesaj: "Eksik ya da geçersiz alan" }, 400);

  const r = await fetch("https://api.github.com/repos/zideofturkey/poke-verimlilik-takibi/dispatches", {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
      "Accept": "application/vnd.github+json",
      "User-Agent": "poke-miniapp",
    },
    body: JSON.stringify({
      event_type: "telegram_update",
      client_payload: { update: { message: { text: metin, from: { id: kullanici.id }, chat: { id: kullanici.id } } } },
    }),
  });
  if (!r.ok) return json({ ok: false, mesaj: "GitHub tetiklenemedi" }, 502);
  return json({ ok: true });
}

/** Kullanıcının KENDİ özetini döner: anahtar, imzası doğrulanmış kimlikten türer. */
export async function miniAppOzet(request, env) {
  const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
  if (request.method !== "POST") return json({ ok: false, mesaj: "Sadece POST" }, 405);
  let g;
  try {
    g = await request.json();
  } catch (e) {
    return json({ ok: false, mesaj: "Geçersiz istek" }, 400);
  }
  const kullanici = await initDataDogrula(g.initData, env.BOT_TOKEN);
  if (!kullanici) return json({ ok: false, mesaj: "Telegram doğrulaması başarısız" }, 401);
  const veri = env.OZET ? await env.OZET.get(`ozet:${kullanici.id}`, { type: "json" }) : null;
  return json({ ok: true, veri });
}

export function miniAppSayfa() {
  return new Response(SAYFA, {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

const GOOGLE_G = '<svg class="gi" viewBox="0 0 24 24" width="16" height="16"><path fill="#4285F4" d="M23.52 12.27c0-.85-.08-1.67-.22-2.45H12v4.64h6.46a5.52 5.52 0 0 1-2.4 3.62v3h3.87c2.27-2.09 3.59-5.17 3.59-8.81z"/><path fill="#34A853" d="M12 24c3.24 0 5.96-1.07 7.95-2.91l-3.87-3c-1.07.72-2.45 1.15-4.08 1.15-3.13 0-5.78-2.11-6.73-4.96H1.27v3.1A12 12 0 0 0 12 24z"/><path fill="#FBBC05" d="M5.27 14.28A7.2 7.2 0 0 1 4.9 12c0-.79.14-1.56.37-2.28v-3.1H1.27A12 12 0 0 0 0 12c0 1.94.46 3.77 1.27 5.38l4-3.1z"/><path fill="#EA4335" d="M12 4.77c1.76 0 3.35.61 4.6 1.8l3.43-3.43C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.27 6.62l4 3.1C6.22 6.88 8.87 4.77 12 4.77z"/></svg>';

const SAYFA = `<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Poke</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
:root{--bg:var(--tg-theme-bg-color,#fff);--tx:var(--tg-theme-text-color,#111);--hint:var(--tg-theme-hint-color,#777);--sec:var(--tg-theme-secondary-bg-color,#f2f4f7);--btn:var(--tg-theme-button-color,#1f6f78);--btx:var(--tg-theme-button-text-color,#fff)}
*{box-sizing:border-box}body{margin:0;padding:14px;background:var(--bg);color:var(--tx);font:16px/1.4 system-ui,sans-serif}
.tabs{display:flex;gap:6px;margin-bottom:14px;flex-wrap:wrap}.tabs button{flex:1;min-width:90px;padding:9px 6px;border:0;border-radius:10px;background:var(--sec);color:var(--tx);font:inherit;font-size:14px;display:flex;align-items:center;justify-content:center;gap:6px}
.tabs button.on{background:var(--btn);color:var(--btx)}.gi{flex:none;background:#fff;border-radius:50%;padding:1px}
h2{font-size:17px;margin:0 0 4px}label{display:block;margin:12px 0 4px;font-size:13px;color:var(--hint)}
input,textarea,select{width:100%;padding:11px;border:1px solid transparent;border-radius:10px;background:var(--sec);color:var(--tx);font:inherit}
.row{display:flex;gap:8px}.row>div{flex:1}.row>div.gen{flex:2.4}
.go{width:100%;margin-top:18px;padding:13px;border:0;border-radius:12px;background:var(--btn);color:var(--btx);font:inherit;font-weight:600}
.go[disabled]{opacity:.5}.msg{margin-top:12px;font-size:14px;color:var(--hint);min-height:20px}.hata{color:#c0392b}
.ipucu{font-size:12px;color:var(--hint);margin-top:6px}
.kart{background:var(--sec);border-radius:12px;padding:12px;margin-bottom:10px}.kart b{display:block}.kart .alt{font-size:13px;color:var(--hint);margin:2px 0 8px}
.kart .sat{display:flex;gap:8px;align-items:center}.kart select{flex:1}.art{flex:none;width:auto;padding:10px 14px;border:0;border-radius:10px;background:var(--btn);color:var(--btx);font:inherit}
.kart input.n{margin-top:8px}
.sayac{font-size:12px;color:var(--hint);text-align:right;margin-top:3px}
</style></head><body>
<div class="tabs" id="tabs"></div>
<form id="f">
 <div id="b-takvim" hidden>
  <label>Başlık</label><input id="baslik" maxlength="150" autocomplete="off">
  <div class="row"><div><label>Tarih</label><input id="tarih" type="date"></div><div id="saatkutu"><label>Saat (boşsa tüm gün)</label><input id="saat" type="time"></div></div>
  <label>Not (isteğe bağlı)</label><textarea id="not" rows="2" maxlength="200"></textarea>
  <div class="ipucu" id="gip">Google Takvim / Google Görevler'e yazılır.</div>
 </div>
 <div id="b-hedef" hidden>
  <label>Hedef</label><input id="hbaslik" maxlength="100" autocomplete="off">
  <div class="row"><div class="gen"><label>Takip</label><select id="kaynak"></select></div><div><label>Yıl</label><select id="yil"></select></div></div>
  <label>Açıklama (isteğe bağlı)</label><textarea id="aciklama" rows="3" maxlength="300"></textarea>
  <div class="row"><div><label for="sayi">Sayısal hedef (ops.)</label><input id="sayi" inputmode="numeric" pattern="[0-9]*" maxlength="6"></div><div><label>Birim</label><input id="birim" maxlength="20" placeholder="kitap, ülke..."></div></div>
  <div class="ipucu" id="kip"></div>
 </div>
 <div id="b-liste" hidden>
  <div class="kart" id="ozet" hidden></div>
  <label id="liste-et"></label><textarea id="satirlar" rows="5" maxlength="1500"></textarea>
  <div class="ipucu">Her satır ayrı bir madde olur (en fazla 10).</div>
 </div>
 <div id="b-yonet" hidden><div id="kartlar"></div><div class="ipucu">Sadece değiştirdiklerin kaydedilir.</div></div>
 <button class="go" id="go" type="submit">Gönder</button>
 <div class="msg" id="msg"></div>
</form>
<script>
const GOOGLE_G=__GOOGLE_G__;
// Sınıra yaklaşınca sayaç: maxlength tek başına yazmayı sessizce keser.
document.addEventListener('input',e=>{const t=e.target,max=t.maxLength;if(!(max>=20))return;
 let s=t.nextElementSibling;if(!s||!s.classList.contains('sayac')){s=document.createElement('div');s.className='sayac';t.after(s);}
 const n=t.value.length;s.hidden=n<max*0.8;s.textContent=n>=max?'Karakter sınırına ulaştın ('+max+')':n+' / '+max;});
const tg=window.Telegram&&Telegram.WebApp;if(tg){tg.ready();tg.expand();}
const Q=new URLSearchParams(location.search);
const TABS={etkinlik:{ad:'Etkinlik',g:1},gorev:{ad:'Görev',g:1},hedef:{ad:'Yıllık hedef'},yonet:{ad:'Hedefleri güncelle'},gunluk:{ad:'Günlük görev'},haftalik:{ad:'Haftalık hedef'}};
const GRUP={etkinlik:['etkinlik','gorev'],gorev:['etkinlik','gorev'],hedef:['hedef'],yonet:['yonet'],gunluk:['gunluk'],haftalik:['haftalik'],hepsi:Object.keys(TABS)};
let f=Q.get('f')||'hepsi';if(!GRUP[f])f='hepsi';
const liste=GRUP[f];let tur=(f==='hepsi')?'etkinlik':(f==='gorev'?'gorev':liste[0]);
const $=id=>document.getElementById(id);
function coktu(x){const m=$('msg');m.className='msg hata';m.textContent='Form hatası, kaydedilmedi: '+x;m.scrollIntoView({block:'nearest'});$('go').disabled=false;}
window.onerror=x=>coktu(x);window.onunhandledrejection=e=>coktu(e.reason);
let veri=[],ozet=null,durum='yukleniyor';
const bekleyen={};
function esc(x){return String(x==null?'':x).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}
function kartlar(){
 if(!veri.length){$('kartlar').innerHTML='<div class="ipucu">'+(durum==='yukleniyor'?'Güncel liste okunuyor…':durum==='hata'?'Liste okunamadı. Formu kapatıp tekrar aç.':'Hedef bulunamadı.')+'</div>';return;}
 $('kartlar').innerHTML=veri.map(h=>'<div class="kart" data-id="'+esc(h.i)+'"><b>'+esc(h.b)+'</b><div class="alt">'+esc(h.d)+(h.h!=null?' · '+esc(h.m||0)+' / '+esc(h.h)+' '+esc(h.u||''):'')+'</div>'
 +'<div class="sat"><select class="dr">'+['Bekliyor','İşleniyor','Tamamlandı','Yapılmadı'].map(x=>'<option'+(x===h.d?' selected':'')+'>'+x+'</option>').join('')+'</select>'
 +(h.h!=null&&h.k==='manuel'?'<button type="button" class="art">+1 <span class="c"></span></button>':'')+'</div>'
 +'<label>Takip</label><select class="ky">'+secenek(KOD[h.k]||'elle')+'</select><input class="kh" inputmode="numeric" maxlength="6" placeholder="Sayısal hedef (boşsa değişmez)" hidden>'
 +'<input class="n" maxlength="200" placeholder="Not ekle (isteğe bağlı)"></div>').join('');
 document.querySelectorAll('#kartlar .ky').forEach(x=>x.onchange=()=>{x.nextElementSibling.hidden=x.value==='elle';});
 document.querySelectorAll('#kartlar .art').forEach(b=>b.onclick=()=>{const id=b.closest('.kart').dataset.id;bekleyen[id]=(bekleyen[id]||0)+1;b.querySelector('.c').textContent='×'+bekleyen[id];});
}
// Takip kaynağı: kod -> [ad, sabit birim, açıklama]
const KAYNAK={elle:['Elle','','Sayı girersen +1 ilerlet ve ilerleme çubuğu çalışır.'],
 portfoy:['Portföy değişimi','%','Portföy sayfandan otomatik okunur. Sayısal hedef = yıllık büyüme yüzdesi.'],
 kitap:['Kitap sayısı (Notion)','kitap','Notion “Booked” sayfasındaki o yılın tablosundan otomatik sayılır.']};
const KOD={manuel:'elle',sheet:'portfoy',notion:'kitap'};
const secenek=s=>Object.keys(KAYNAK).map(k=>'<option value="'+k+'"'+(k===s?' selected':'')+'>'+KAYNAK[k][0]+'</option>').join('');
function kaynakSecildi(){const [,birim,aciklama]=KAYNAK[$('kaynak').value];$('birim').value=birim||($('birim').readOnly?'':$('birim').value);$('birim').readOnly=!!birim;
 $('kip').textContent=aciklama;document.querySelector('label[for=sayi]').textContent=birim?'Sayısal hedef (gerekli)':'Sayısal hedef (ops.)';}
const ROZET={'Yapıldı':'✅','Yapılmadı':'❌','Bekliyor':'⬜','Süresi Doldu':'⌛'};
function ozetKutu(){
 const k=$('ozet');const l=ozet&&(tur==='gunluk'?ozet.gunluk:tur==='haftalik'?ozet.haftalik:null);
 if(tur!=='gunluk'&&tur!=='haftalik'){k.hidden=true;return;}
 k.hidden=false;
 if(!l){k.innerHTML='<div class="alt">'+(durum==='yukleniyor'?'Mevcut liste okunuyor…':'Mevcut liste okunamadı.')+'</div>';return;}
 k.innerHTML='<b>'+(tur==='gunluk'?'Bugün listede':'Bu hafta listede')+' ('+l.length+')</b><div class="alt">'+(l.length?l.map(x=>(ROZET[x.d]||'•')+' '+esc(x.m)).join('<br>'):'Henüz bir şey yok.')+'<br><small>Son güncelleme '+esc(ozet.z)+'</small></div>';
}
async function ozetOku(){
 try{
  const r=await fetch('/app/ozet',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({initData:tg?tg.initData:''})});
  const j=await r.json();
  if(!j.ok||!j.veri)throw 0;
  ozet=j.veri;veri=ozet.hedefler||[];durum='hazir';
 }catch(x){durum='hata';}
 ozetKutu();if(tur==='yonet')kartlar();
}
function goster(){
 $('tabs').hidden=liste.length<2;
 $('tabs').innerHTML=liste.map(k=>'<button type="button" data-t="'+k+'" class="'+(k===tur?'on':'')+'">'+(TABS[k].g?GOOGLE_G:'')+TABS[k].ad+'</button>').join('');
 $('tabs').querySelectorAll('button').forEach(b=>b.onclick=()=>{tur=b.dataset.t;goster();});
 $('b-takvim').hidden=!(tur==='etkinlik'||tur==='gorev');$('b-hedef').hidden=tur!=='hedef';
 $('b-liste').hidden=!(tur==='gunluk'||tur==='haftalik');$('b-yonet').hidden=tur!=='yonet';
 $('saatkutu').hidden=tur==='gorev';
 $('liste-et').textContent=tur==='gunluk'?'Bugünün görevleri':'Bu haftanın hedefleri';
 $('go').hidden=false;$('go').textContent=tur==='yonet'?'Kaydet':'Gönder';
 ozetKutu();if(tur==='yonet')kartlar();
}
const d=new Date();$('tarih').value=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
$('kaynak').innerHTML=secenek('elle');$('kaynak').onchange=kaynakSecildi;kaynakSecildi();
$('yil').innerHTML=[d.getFullYear()].concat(d.getMonth()===11?[d.getFullYear()+1]:[]).map(y=>'<option>'+y+'</option>').join('');
goster();ozetOku();
$('f').onsubmit=async e=>{
 e.preventDefault();const go=$('go'),m=$('msg');m.className='msg';
 let g={tur};
 if(tur==='hedef')g={tur,baslik:$('hbaslik').value,aciklama:$('aciklama').value,sayi:$('sayi').value,birim:$('birim').value,kaynak:$('kaynak').value,yil:$('yil').value};
 else if(tur==='gunluk'||tur==='haftalik')g={tur,satirlar:$('satirlar').value};
 else if(tur==='yonet'){g={tur,islemler:[...document.querySelectorAll('#kartlar .kart')].map(k=>{const id=k.dataset.id,h=veri.find(x=>String(x.i)===id)||{};const dr=k.querySelector('.dr').value,ky=k.querySelector('.ky').value,degisti=ky!==(KOD[h.k]||'elle');return{id,kaynak:degisti?ky:'',hedef:degisti?k.querySelector('.kh').value:'',durum:dr!==h.d?dr:'',ilerlet:bekleyen[id]||0,not:k.querySelector('.n').value};}).filter(o=>o.kaynak||o.durum||o.ilerlet||o.not.trim())};}
 else{if(!$('baslik').value.trim()||!$('tarih').value){m.className='msg hata';m.textContent='Başlık ve tarih gerekli.';return;}
  g={tur,baslik:$('baslik').value,tarih:$('tarih').value,saat:tur==='gorev'?'':$('saat').value,not:$('not').value};}
 if(tur==='hedef'&&!$('hbaslik').value.trim()){m.className='msg hata';m.textContent='Hedef adı gerekli.';return;}
 if(tur==='hedef'&&g.kaynak!=='elle'&&!(+g.sayi>0)){m.className='msg hata';m.textContent='Bu takip için sayısal hedef gerekli.';return;}
 if(tur==='yonet'&&!g.islemler.length){m.className='msg hata';m.textContent='Değişiklik yok.';return;}
 go.disabled=true;m.textContent='Gönderiliyor…';m.scrollIntoView({block:'nearest'});
 g.initData=tg?tg.initData:'';
 try{
  const r=await fetch('/app/gonder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(g)});
  const j=await r.json();
  if(j.ok){m.textContent='Gönderildi ✓ Telegram’da sonuç birkaç saniye içinde gelecek.';setTimeout(()=>tg&&tg.close(),1200);}
  else{m.className='msg hata';m.textContent=j.mesaj||'Hata';go.disabled=false;}
 }catch(x){m.className='msg hata';m.textContent='Bağlantı hatası, tekrar dene.';go.disabled=false;}
};
</script></body></html>`.replace("__GOOGLE_G__", JSON.stringify(GOOGLE_G));
