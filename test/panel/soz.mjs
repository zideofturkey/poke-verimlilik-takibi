// /api/soz uç noktası (sahte KV) + editörün panele bağlı olması
import fs from 'fs';
import worker from '../../panel-api/index.js';
let fails = 0; const ok = (l, c) => { console.log((c ? 'OK  ' : 'FAIL') + ' - ' + l); if (!c) fails++; };
const kv = new Map();
const env = { ASSETS: { fetch: async () => new Response('asset') },
  OZET: { get: async k => (kv.has(k) ? JSON.parse(kv.get(k)) : null), put: async (k, v) => kv.set(k, v) } };
const iste = (method, { jwt = true, origin = 'https://p.test', body } = {}) => worker.fetch(new Request('https://p.test/api/soz', {
  method, body, headers: { ...(jwt ? { 'Cf-Access-Jwt-Assertion': 't' } : {}), Origin: origin } }), env);
ok('Access başlığı yoksa 403', (await iste('GET', { jwt: false })).status === 403);
ok('Boş başlangıç', (await (await iste('GET')).json()).katmanlar.length === 0);
ok('Yabancı origin yazamaz', (await iste('PUT', { origin: 'https://evil.test', body: '{"katmanlar":[]}' })).status === 403 && kv.size === 0);
ok('Bozuk veri 400', (await iste('PUT', { body: 'x' })).status === 400);
ok('Aşırı büyük veri 413', (await iste('PUT', { body: 'a'.repeat(50000) })).status === 413);
await iste('PUT', { body: JSON.stringify({ katmanlar: [{ metin: 'söz', x: 9999, renk: 'url(x)', font: "X';}" }, { metin: '  ' }] }) });
const v = await (await iste('GET')).json();
ok('Sınır dışı değerler kırpıldı, boş katman atıldı', v.katmanlar.length === 1 && v.katmanlar[0].x === 140 && v.katmanlar[0].renk === '#ffffff' && v.katmanlar[0].font === 'Poppins');
ok('Diğer yollar statik dosyaya gider', await (await worker.fetch(new Request('https://p.test/'), env)).text() === 'asset');
const html = fs.readFileSync(new URL('../../panel/index.html', import.meta.url), 'utf8');
ok('Panel editörü yüklüyor, arka plan kafaları kalktı', html.includes('soz.js') && html.includes('soz.css') && !html.includes('.hero::before'));
await iste('PUT', { body: JSON.stringify({ katmanlar: [{ metin: 'a', font: 'Semplicità', sx: 2.5, sy: 99, alti: true, kalinlik: 250, karisim: 'x' }] }) });
const k = (await (await iste('GET')).json()).katmanlar[0];
ok('Yeni alanlar saklanıyor (en/boy, altı çizili, ağırlık, Türkçe font adı)', k.sx === 2.5 && k.sy === 8 && k.alti && k.kalinlik === 250 && k.font === 'Semplicità' && k.karisim === 'normal');
const pencere = {}; new Function('window', fs.readFileSync(new URL('../../panel/soz-fontlar.js', import.meta.url), 'utf8'))(pencere);
const F = pencere.SOZ_FONT, webAd = new Set(F.web.map(f => f[0]));
ok('Font kataloğu: 90+ web, 35+ yerel; her yerelin benzeri katalogda', F.web.length >= 90 && F.yerel.length >= 35 && F.yerel.every(f => webAd.has(f[2])));
process.exit(fails ? 1 : 0);
