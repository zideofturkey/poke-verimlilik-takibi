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
    const aciklama = temiz(g.aciklama, 150);
    const sayi = /^\d{1,6}$/.test(String(g.sayi || "")) ? String(g.sayi) : "";
    const birim = temiz(g.birim, 20);
    const parcalar = [baslik, aciklama || "", sayi ? `${sayi}${birim ? " " + birim : ""}` : ""];
    while (parcalar.length && !parcalar[parcalar.length - 1]) parcalar.pop();
    return `/yillik_hedef_ekle ${parcalar.join("; ")}`;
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

export function miniAppSayfa() {
  return new Response(SAYFA, {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    },
  });
}

const SAYFA = `<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Poke</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
:root{--bg:var(--tg-theme-bg-color,#fff);--tx:var(--tg-theme-text-color,#111);--hint:var(--tg-theme-hint-color,#777);--sec:var(--tg-theme-secondary-bg-color,#f2f4f7);--btn:var(--tg-theme-button-color,#1f6f78);--btx:var(--tg-theme-button-text-color,#fff)}
*{box-sizing:border-box}body{margin:0;padding:14px;background:var(--bg);color:var(--tx);font:16px/1.4 system-ui,sans-serif}
.tabs{display:flex;gap:6px;margin-bottom:14px}.tabs button{flex:1;padding:9px 4px;border:0;border-radius:10px;background:var(--sec);color:var(--tx);font:inherit;font-size:14px}
.tabs button.on{background:var(--btn);color:var(--btx)}
label{display:block;margin:12px 0 4px;font-size:13px;color:var(--hint)}
input,textarea{width:100%;padding:11px;border:1px solid transparent;border-radius:10px;background:var(--sec);color:var(--tx);font:inherit}
.row{display:flex;gap:8px}.row>div{flex:1}
.go{width:100%;margin-top:18px;padding:13px;border:0;border-radius:12px;background:var(--btn);color:var(--btx);font:inherit;font-weight:600}
.go[disabled]{opacity:.5}.msg{margin-top:12px;font-size:14px;color:var(--hint);min-height:20px}.hata{color:#c0392b}
.ipucu{font-size:12px;color:var(--hint);margin-top:6px}
</style></head><body>
<div class="tabs"><button data-t="etkinlik" class="on">📅 Etkinlik</button><button data-t="gorev">✅ Görev</button><button data-t="hedef">🎯 Yıllık hedef</button></div>
<form id="f">
 <div id="blok-takvim">
  <label>Başlık</label><input id="baslik" maxlength="150" autocomplete="off" required>
  <div class="row"><div><label>Tarih</label><input id="tarih" type="date"></div><div id="saatkutu"><label>Saat (boşsa tüm gün)</label><input id="saat" type="time"></div></div>
  <label>Not (isteğe bağlı)</label><textarea id="not" rows="2" maxlength="200"></textarea>
 </div>
 <div id="blok-hedef" hidden>
  <label>Hedef</label><input id="hbaslik" maxlength="100" autocomplete="off">
  <label>Açıklama (isteğe bağlı)</label><input id="aciklama" maxlength="150">
  <div class="row"><div><label>Sayısal hedef (ops.)</label><input id="sayi" inputmode="numeric" pattern="[0-9]*" maxlength="6"></div><div><label>Birim</label><input id="birim" maxlength="20" placeholder="kitap, ülke..."></div></div>
  <div class="ipucu">Sayı girersen +1 ilerlet butonu ve ilerleme çubuğu çalışır.</div>
 </div>
 <button class="go" id="go" type="submit">Gönder</button>
 <div class="msg" id="msg"></div>
</form>
<script>
const tg=window.Telegram&&Telegram.WebApp;if(tg){tg.ready();tg.expand();}
let tur=(new URLSearchParams(location.search).get('f'))||'etkinlik';
const $=id=>document.getElementById(id);
function goster(){
 document.querySelectorAll('.tabs button').forEach(b=>b.classList.toggle('on',b.dataset.t===tur));
 $('blok-takvim').hidden=tur==='hedef';$('blok-hedef').hidden=tur!=='hedef';
 $('saatkutu').hidden=tur==='gorev';
 $('baslik').required=tur!=='hedef';$('hbaslik').required=tur==='hedef';
 $('tarih').required=tur!=='hedef';
}
document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{tur=b.dataset.t;goster();});
const d=new Date();$('tarih').value=d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
goster();
$('f').onsubmit=async e=>{
 e.preventDefault();const go=$('go'),m=$('msg');go.disabled=true;m.className='msg';m.textContent='Gönderiliyor…';
 const g=tur==='hedef'?{tur,baslik:$('hbaslik').value,aciklama:$('aciklama').value,sayi:$('sayi').value,birim:$('birim').value}
  :{tur,baslik:$('baslik').value,tarih:$('tarih').value,saat:tur==='gorev'?'':$('saat').value,not:$('not').value};
 g.initData=tg?tg.initData:'';
 try{
  const r=await fetch('/app/gonder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(g)});
  const j=await r.json();
  if(j.ok){m.textContent='Gönderildi ✓ Telegram’da onay sorusu birkaç saniye içinde gelecek.';setTimeout(()=>tg&&tg.close(),1200);}
  else{m.className='msg hata';m.textContent=j.mesaj||'Hata';go.disabled=false;}
 }catch(x){m.className='msg hata';m.textContent='Bağlantı hatası, tekrar dene.';go.disabled=false;}
};
</script></body></html>`;
