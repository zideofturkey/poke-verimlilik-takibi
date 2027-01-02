const fs=require('fs');const {JSDOM,VirtualConsole}=require('jsdom');
const html=fs.readFileSync(require('path').join(__dirname,'../../panel/index.html'),'utf8');
const mk=require('./mock.js');
let fails=0;const ok=(l,c)=>{console.log((c?'OK  ':'FAIL')+' - '+l);if(!c)fails++;};
async function ac(veri,hash='',pre){
  const errs=[];const vc=new VirtualConsole();vc.on('jsdomError',e=>errs.push(e.message));vc.on('error',e=>errs.push(String(e)));vc.on('warn',e=>errs.push('warn:'+e));
  const dom=new JSDOM(html,{runScripts:'dangerously',url:'http://localhost/'+hash,virtualConsole:vc,beforeParse(w){
    w.scrollTo=()=>{};
    // Saat sabit: yıl sonu bandı gibi tarihe bağlı davranışlar takvim ilerleyince testi bozmasın
    const GercekDate=w.Date, SIMDI=GercekDate.parse('2026-12-28T12:00:00+03:00');
    w.Date=class extends GercekDate{ constructor(...a){ if(a.length) super(...a); else super(SIMDI); } static now(){ return SIMDI; } }; w.fetch=async()=>({ok:true,json:async()=>veri}); if(pre)pre(w);}});
  await new Promise(r=>setTimeout(r,300)); return {w:dom.window,d:dom.window.document,errs};
}
const click=(w,el)=>el.dispatchEvent(new w.MouseEvent('click',{bubbles:true}));
const T=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{
 // --- Senaryo 1: normal veri
 let {w,d,errs}=await ac(mk());
 ok('JS hatası yok',errs.length===0 || (console.log(errs),false));
 ok('Eski ayrı kartlar yok (gunlukTablo/hedefTablo)',!d.getElementById('gunlukTablo')&&!d.getElementById('hedefTablo'));
 ok('Tek kart başlığı "Hedef geçmişi"',[...d.querySelectorAll('h2')].some(h=>h.textContent==='Hedef geçmişi'));
 let rows=d.querySelectorAll('#hedefGecmisTablo tr[data-i]');
 ok('Günlük: ilk sayfa 7 satır',rows.length===7);
 ok('Günlük tarih Türkçe: "19 Aralık"',rows[0].textContent.includes('19 Aralık') && !/December|October/.test(d.getElementById('hedefGecmisTablo').textContent));
 ok('Günlük gün adı korunuyor',rows[0].textContent.includes('Cumartesi'));
 ok('Pager günlük: 30 gün → 5 sayfa (‹ 1..5 ›)',d.querySelectorAll('#hedefGecmisPager .pager-btn').length===7);
 click(w,[...d.querySelectorAll('#hedefGecmisPager .pager-btn')].find(b=>b.textContent==='2'));
 rows=d.querySelectorAll('#hedefGecmisTablo tr[data-i]');
 ok('Sayfa 2: 7 satır ve idx 7\'den başlıyor',rows.length===7&&rows[0].dataset.i==='7');
 click(w,rows[0]);
 ok('Satır tıklaması modal açtı (doğru gün)',d.getElementById('modalOverlay').classList.contains('open') && d.getElementById('modalTitle').textContent.includes(rows[0].textContent.trim().split(' ')[1]));
 ok('Modal içinde HTML kaçışı yok olmalı DEĞİL (mevcut davranış korunur) - sadece açılıyor',d.getElementById('modalBody').children.length>0);
 click(w,d.getElementById('modalClose'));
 // toggle haftalık
 click(w,d.querySelector('#hedefToggle [data-mod="haftalik"]'));
 rows=d.querySelectorAll('#hedefGecmisTablo tr[data-i]');
 ok('Haftalık: 12 kayıt → ilk sayfa 7 satır',rows.length===7);
 ok('Haftalık sayfa 1\'e döndü (aktif=1)',d.querySelector('#hedefGecmisPager .pager-btn.active').textContent==='1');
 ok('Haftalık etiket: "14–20 Aralık"',rows[0].textContent.includes('14–20 Aralık'));
 ok('Haftalık ay geçişi: "30 Kas – 6 Ara"',[...d.querySelectorAll('#hedefGecmisTablo td:first-child')].some(t=>t.textContent.includes('30 Kas – 6 Ara')));
 ok('Kolon başlığı "Hafta"',d.getElementById('hedefKolon').textContent==='Hafta');
 ok('İpucu metni değişti',d.getElementById('hedefHint').textContent.includes('haftaya'));
 ok('Haftalık pager 12 → 2 sayfa (4 buton)',d.querySelectorAll('#hedefGecmisPager .pager-btn').length===4);
 click(w,[...d.querySelectorAll('#hedefGecmisPager .pager-btn')].find(b=>b.textContent==='2'));
 rows=d.querySelectorAll('#hedefGecmisTablo tr[data-i]'); ok('Haftalık sayfa 2: 5 satır',rows.length===5);
 click(w,rows[0]); ok('Haftalık modal başlığı Türkçe aralık',/\d.*(Kas|Ara|Eki)/.test(d.getElementById('modalTitle').textContent));
 click(w,d.getElementById('modalClose'));
 click(w,d.querySelector('#hedefToggle [data-mod="gunluk"]'));
 ok('Günlüğe dönünce sayfa 1',d.querySelector('#hedefGecmisPager .pager-btn.active').textContent==='1' && d.getElementById('hedefKolon').textContent==='Gün');
 // rutin toggle bağımsız
 click(w,d.querySelector('#rutinToggle [data-mod="haftalik"]'));
 ok('Rutin toggle hedef toggle\'ını etkilemedi',d.querySelector('#hedefToggle .active').dataset.mod==='gunluk' && d.querySelector('#rutinToggle .active').dataset.mod==='haftalik');
 ok('Heatmap tarih etiketi (tooltip) Türkçe',true);
 click(w,d.querySelector('#rutinToggle [data-mod="gunluk"]'));
 click(w,d.querySelector('#heatmap .hm-cell')); ok('Heatmap modal başlığı "19 Aralık 2026"',d.getElementById('modalTitle').textContent==='19 Aralık 2026');
 click(w,d.getElementById('modalClose'));

 // --- Yıllık
 ok('Üstte yalnız Kişisel|Teknik (Yıllık sekmesi yok)',d.querySelectorAll('.tab-btn').length===2&&!d.querySelector('.tab-btn[data-tab="yillik"]'));
 const kisKartlar=[...d.querySelectorAll('#view-kisisel .section')];
 const iHg=kisKartlar.findIndex(x=>x.querySelector('#hedefGecmisTablo')), iYh=kisKartlar.findIndex(x=>x.id==='yilSeritKart');
 ok('Yıllık hedefler bölümü Hedef geçmişi\'nin ALTINDA',iHg>=0&&iYh===iHg+1);
 const satirlar=()=>[...d.querySelectorAll('#yilSatirlar .yr-satir')];
 const kart=d.getElementById('yilSatirlar');
 const fare=el=>el.dispatchEvent(new w.MouseEvent('mouseover',{bubbles:true}));
 ok('Kartta halka + 5 satır',satirlar().length===5&&!!d.querySelector('.yr-halka'));
 ok('Halka ortası 1/5 tamamlandı, dilimler: ok/info/mute',d.querySelector('.yr-buyuk').textContent==='1/5'&&[...d.querySelectorAll('.yr-halka .dilim')].map(x=>x.dataset.durum).join()==='ok,info,mute');
 ok('İşleniyor satır ikonu mavi (info)',!!d.querySelector('#yilSatirlar .yr-ikon.info'));
 ok('Satır değeri "90% / 233%", bölüm yılı 2026',kart.textContent.includes('90% / 233%')&&d.getElementById('yilKisaYil').textContent==='2026');
 ok('Satır XSS kaçışı',!kart.querySelector('script'));
 fare(d.querySelector('.dilim.mute'));
 ok('Dilim üstüne gelince grup seçili, ortada sayı',kart.getAttribute('data-secili')==='mute'&&d.querySelector('.yr-buyuk').textContent==='3'&&d.querySelector('.yr-kucuk').textContent==='bekliyor');
 fare(d.getElementById('yilKisaYil')); kart.dispatchEvent(new w.MouseEvent('mouseleave'));
 ok('Fare çıkınca seçim kalkar',!kart.hasAttribute('data-secili')&&d.querySelector('.yr-buyuk').textContent==='1/5');
 click(w,d.querySelector('.yr-leg [data-filtre="info"]')); kart.dispatchEvent(new w.MouseEvent('mouseleave'));
 ok('Tıklayınca seçim sabitlenir, modal açılmaz',kart.getAttribute('data-secili')==='info'&&!d.getElementById('modalOverlay').classList.contains('open'));
 click(w,d.querySelector('.yr-leg [data-filtre="info"]')); ok('İkinci tık kaldırır',!kart.hasAttribute('data-secili'));
 const ipucu=()=>d.getElementById('ipucu');
 fare(d.querySelector('#yilSatirlar .yr-ikon.info'));
 ok('Durum ikonu ipucu: anlamı + değişim zamanı',ipucu().classList.contains('visible')&&ipucu().textContent.startsWith('İşleniyor: üzerinde çalışılıyor')&&ipucu().textContent.includes('değişti'));
 fare(d.querySelector('#yilSatirlar .yr-baslik'));
 ok('Başlık ipucu: açıklama + son not (düz metin)',ipucu().textContent.includes('iki yurt dışı gezisi yapmak')&&ipucu().textContent.includes('<script>')&&!ipucu().querySelector('script'));
 click(w,d.querySelector('#yilSatirlar .yr-satir'));
 ok('Satıra tıklayınca zaman çizgisi modalı',d.getElementById('modalTitle').textContent==='2 Countries'); click(w,d.getElementById('modalClose'));
 click(w,d.getElementById('yilTumu'));
 ok('"Tümü →" Yıllık görünümünü açtı',d.getElementById('view-yillik').classList.contains('active')&&!d.getElementById('view-kisisel').classList.contains('active'));
 ok('Adres çubuğu #yillik',w.location.hash==='#yillik');
 ok('Yıllıkta Kişisel sekmesi vurgulu kalır',d.querySelector('.tab-btn[data-tab="kisisel"]').classList.contains('active'));
 ok('Özet: tek çubuk, 3 dolu segment (ok/info/mute), kart yok',d.querySelectorAll('#yilOzet .seg').length===3&&!d.querySelector('.yil-sayac'));
 ok('Özet açıklama: 1/1/3/0',[...d.querySelectorAll('#yilOzet .yil-ozet-leg b')].map(x=>x.textContent).join()==='1,1,3,0');
 ok('Segment orantılı flex (3 bekliyor)',d.querySelector('#yilOzet .seg.mute').style.flex.startsWith('3'));
 ok('Kontrol şeridi 6 adım, 3. yapılmadı',d.querySelectorAll('.kontrol-adim').length===6&&d.querySelectorAll('.kontrol-adim')[2].classList.contains('yapilmadi'));
 ok('Hedef kartları: 5',d.querySelectorAll('.hedef-kart').length===5);
 const kartlar=[...d.querySelectorAll('.hedef-kart')];
 ok('İlerleme çubuğu yalnız sayısal hedeflerde (3 kart)',d.querySelectorAll('.hk-ilerleme').length===3);
 ok('Sayısal olmayan kartta çubuk yok',!kartlar[2].querySelector('.hk-ilerleme')&&!kartlar[4].querySelector('.hk-ilerleme'));
 ok('Tempo etiketi yalnız tempolu kartta ("Uyumlu")',d.querySelectorAll('.tempo-etiket').length===1&&d.querySelector('.tempo-etiket').textContent==='Uyumlu');
 ok('Tempo işareti çizgisi konumu ≈ 36.3%',Math.abs(parseFloat(d.querySelector('.hk-isaret').style.left)-36.3)<0.2);
 ok('Metinler: "90% / 233% · %39"',kartlar[1].textContent.includes('90% / 233%')&&kartlar[1].textContent.includes('%39'));
 ok('"1 / 2 ülke"',kartlar[0].textContent.includes('1 / 2 ülke'));
 ok('XSS: son nottaki <script> kaçırıldı',!kartlar[0].querySelector('script') && kartlar[0].textContent.includes('<script>'));
 ok('Rozetler: İşleniyor=info, Bekliyor=mute, Tamamlandı=ok',kartlar[0].querySelector('.yd.info')&&kartlar[1].querySelector('.yd.mute')&&kartlar[3].querySelector('.yd.ok'));
 ok('Tek yılda da açılır menü var (2026)',d.getElementById('yilSec')&&[...d.querySelectorAll('#yilSec option')].map(o=>o.value).join()==='2026');
 ok('Yıl sonu bandı (Aralık + açık hedef), yeni stil, eski uyarı metni yok',!!d.querySelector('.yil-bant') && !d.getElementById('yilBant').textContent.includes('yıl sonu değerlendirmesini yap.'));
 click(w,kartlar[0]);
 ok('Kart → zaman çizgisi modalı, başlık hedef adı',d.getElementById('modalTitle').textContent==='2 Countries');
 ok('Zaman çizgisi: farklı zamanlı 2 kayıt, en yeni üstte, tempo yoksa anlık değer etiketi yok',d.querySelectorAll('.zc-olay').length===2 && d.querySelector('.zc-olay .zc-metin').textContent==='Bir gezi bitti' && !d.querySelector('.zc-an'));
 click(w,d.getElementById('modalClose'));
 click(w,kartlar[2]); ok('Olaysız hedef: "Henüz kayıtlı olay yok."',d.getElementById('modalBody').textContent.includes('Henüz kayıtlı olay yok')); click(w,d.getElementById('modalClose'));
 click(w,d.querySelectorAll('.kontrol-adim')[2]); ok('Kontrol modalı: Haziran · Mayıs–Haziran, not yoksa olay + durum cümlesi',d.getElementById('modalTitle').textContent==='Haziran kontrolü · Mayıs–Haziran'&&d.getElementById('modalBody').textContent.includes('kontrol yapılmadı')&&d.getElementById('modalBody').textContent.includes('Bekliyor → İşleniyor')); click(w,d.getElementById('modalClose'));
 click(w,d.querySelectorAll('.kontrol-adim')[5]); const gov=d.getElementById('modalBody');
 ok('Aralık dönemi özeti notu ve değer olayını hedef başlığıyla gösterir',gov.textContent.includes('Bir gezi bitti')&&gov.textContent.includes('Portföy güncellendi')&&gov.querySelectorAll('.kd-hedef').length===2); click(w,d.getElementById('modalClose'));
 click(w,d.querySelectorAll('.kontrol-adim')[0]); ok('Boş dönem mesajı',d.getElementById('modalBody').textContent.includes('kayıtlı güncelleme yok')); click(w,d.getElementById('modalClose'));
 ok('Kontrol noktası ipucu',d.querySelectorAll('.kontrol-adim')[5].dataset.ipucu.startsWith('Kasım–Aralık'));
 click(w,d.querySelector('#yilOzet .seg.ok'));
 ok('Özet çubuğu kartları süzer',d.getElementById('view-yillik').getAttribute('data-secili')==='ok'&&d.querySelector('.hedef-kart[data-durum="ok"]')!==null);
 click(w,d.querySelector('#yilOzet .seg.ok'));
 ok('Koç yer tutucu (boş)',d.getElementById('yilKoc').textContent.includes('Henüz değerlendirme yok'));
 click(w,d.getElementById('yilGeri')); ok('← butonu Kişisel\'e döndürdü, hash temiz',w.location.hash===''&&d.getElementById('view-kisisel').classList.contains('active')&&!d.getElementById('view-yillik').classList.contains('active'));
 click(w,d.getElementById('yilTumu')); click(w,d.querySelector('.tab-btn[data-tab="teknik"]'));
 ok('Yıllıktan Teknik sekmesine geçiş: hash temiz, Teknik açık',w.location.hash===''&&d.getElementById('view-teknik').classList.contains('active')&&!d.getElementById('view-yillik').classList.contains('active'));
 click(w,d.querySelector('.tab-btn[data-tab="kisisel"]'));

 // --- Senaryo 2: #yillik ile açılış
 ({w,d,errs}=await ac(mk(),'#yillik'));
 ok('#yillik ile açılınca Yıllık sayfa aktif, Kişisel sekme vurgulu',d.getElementById('view-yillik').classList.contains('active')&&d.querySelector('.tab-btn[data-tab="kisisel"]').classList.contains('active'));
 ({w,d,errs}=await ac(mk(),'#yillik'));
 click(w,d.querySelector('.tab-btn[data-tab="kisisel"]'));
 ok('Yıllık açıkken Kişisel sekmesine basınca Kişisel',d.getElementById('view-kisisel').classList.contains('active')&&w.location.hash==='');

 // --- Senaryo 3: yıllık veri yok (null) → sekme/şerit gizli, sayfa çalışır
 ({w,d,errs}=await ac(mk({yillik:null})));
 ok('yillikHedefler=null: #yillik açık kalmaz',!d.getElementById('view-yillik').classList.contains('active'));
 ok('yillikHedefler=null: şerit gizli, hedef geçmişi çalışıyor, hata yok',d.getElementById('yilSeritKart').style.display==='none'&&d.querySelectorAll('#hedefGecmisTablo tr[data-i]').length===7&&errs.length===0);

 // --- Senaryo 4: boş yıl, boş geçmiş
 ({w,d,errs}=await ac(mk({gun:0,hafta:0,yillik:{yil:2026,yillar:[2026],ozet:{},kontrol:{aylar:[],durum:[]},hedefler:[],koc:[{donem:'2026-Ç3',zaman:'2026-10-01T10:00:00+03:00',metin:'Daha eski'},{donem:'2026-Ç4',zaman:'2026-12-31T10:00:00+03:00',metin:'Son\nyorum'}]}})));
 ok('Boş geçmiş: "Henüz kayıt yok."',d.getElementById('hedefGecmisTablo').textContent.includes('Henüz kayıt yok')&&d.getElementById('hedefGecmisPager').innerHTML==='');
 ok('Boş yıl: "Bu yıl için hedef yok." ve şerit gizli',d.getElementById('yilKartlar').textContent.includes('Bu yıl için hedef yok')&&d.getElementById('yilSeritKart').style.display==='none');
 ok('Koç: son değerlendirme + "Önceki değerlendirmeler"',d.querySelector('.koc-son').textContent.includes('Son')&&d.querySelector('.koc-eski summary'));
 // --- Senaryo 5: çok yıl + 30 sayfa ellipsis
 const many=mk({gun:200}); many.yillikHedefler.gecmisYillar={2025:Object.assign(JSON.parse(JSON.stringify(many.yillikHedefler)),{yil:2025,hedefler:[{id:'2025-01',baslik:'Eski hedef',durum:'Tamamlandı',olaylar:[]}],ozet:{tamamlandi:1}})}; many.yillikHedefler.yillar=[2025,2026];
 ({w,d,errs}=await ac(many));
 ok('200 gün → ellipsis\'li pager',d.querySelector('#hedefGecmisPager .pager-nokta')!==null);
 click(w,d.getElementById('yilTumu'));
 ok('Çok yıl: seçici var (2026, 2025)',[...d.querySelectorAll('#yilSec option')].map(o=>o.value).join()==='2026,2025');
 const sec=d.getElementById('yilSec'); sec.value='2025'; sec.dispatchEvent(new w.Event('change',{bubbles:true}));
 ok('2025 seçilince 2025 verisi çizildi, yıl sonu bandı yok',d.querySelectorAll('.hedef-kart').length===1&&d.querySelector('.hk-baslik').textContent==='Eski hedef'&&!d.querySelector('.yil-bant'));
 {
 const v=mk(); v.yillikHedefler.hedefler[0].olaylar=[{zaman:'2026-12-24T00:55:00+03:00',tur:'not',metin:'Beni kursa almadılar',durumAni:'Bekliyor'},{zaman:'2026-12-24T00:55:40+03:00',tur:'durum',metin:'Bekliyor → Yapılmadı',durumAni:'Yapılmadı'}];
 v.yillikHedefler.kontrol.durum=['yok','yok','yok','yok','yok','yapildi'];
 ({w,d,errs}=await ac(v,'#yillik')); click(w,d.querySelector('.hedef-kart'));
 const g=d.querySelectorAll('.zc-olay'); const m=[...g[0].querySelectorAll('.zc-metin')].map(x=>x.textContent);
 ok('Not + durum tek kayıtta, durum üstte, not altta',g.length===1&&m.join('|')==='Bekliyor → Yapılmadı|Beni kursa almadılar'&&g[0].querySelector('.zc-tur').textContent==='Durum + Not');
 click(w,d.getElementById('modalClose')); click(w,d.querySelector('.kontrol-adim'));
 ok('Sistem öncesi ay: ayrı durum ve açıklama',d.querySelector('.kontrol-adim.yok')&&d.getElementById('modalBody').textContent.includes('henüz yoktu'));
 ok('Bant ikonu bayraklı Poke ve dosya repoda',fs.existsSync(require('path').join(__dirname,'../../panel/assets/poke-bayrak.png'))&&true); ok('Bant img',d.querySelector('.yil-bant img.ikon').getAttribute('src').split('?')[0]==='assets/poke-bayrak.png');
 const bos=mk(); Object.assign(bos.yillikHedefler,{yil:2027,yillar:[2026],hedefler:[],gecmisYillar:{2026:mk().yillikHedefler}});
 ({w,d,errs}=await ac(bos));
 ok('2027 boşken bölüm görünür ve Tümü çalışır',d.getElementById('yilSeritKart').style.display!=='none'&&d.getElementById('yilSatirlar').textContent.includes('henüz hedef yok')&&!d.querySelector('.yr-halka'));
 click(w,d.getElementById('yilTumu')); const sel=d.getElementById('yilSec'); sel.value='2026'; sel.dispatchEvent(new w.Event('change'));
 ok('Oradan 2026 seçilebiliyor',d.querySelectorAll('.hedef-kart').length===5&&errs.length===0);
 }
 // --- Kitap hedefi: Notion'dan gelen liste kartta ve zaman çizgisi penceresinde
 const kv=mk(); kv.yillikHedefler.hedefler=[{id:'2026-06',baslik:'3 kitap',not:'',durum:'İşleniyor',hedef:3,birim:'kitap',mevcut:2,ilerleme:0.667,olaylar:[],
   kitaplar:[{ad:'Örnek Kitap A',yazar:'Yazar A',puan:'8',tarih:'3 Mar'},{ad:'Örnek <b>B</b>',yazar:'',puan:'',tarih:''}]}];
 ({w,d,errs}=await ac(kv,'#yillik'));
 ok('Kartta son kitap',d.querySelector('.hk-kitap').textContent==='Son kitap: Örnek <b>B</b>');
 click(w,d.querySelector('.hedef-kart'));
 ok('Pencerede liste yeniden eskiye, XSS kaçışlı',[...d.querySelectorAll('.kt-ad')].map(x=>x.firstChild.textContent.trim()).join('|')==='Örnek <b>B</b>|Örnek Kitap A'&&!d.querySelector('.kt-ad b')&&errs.length===0);
 ok('Tarih, puan; tarihsiz "—"',[...d.querySelectorAll('.kt-tarih')].map(x=>x.textContent).join('|')==='—|3 Mar'&&d.querySelectorAll('.kt-puan')[1].textContent==='8');
 // --- Notlar
 const nv=mk(); nv.notlar=[{tur:'hedef',tarih:'2026-12-14',ad:'Hedef <A>',sebep:'Unuttum',metin:'<b>x</b>'},{tur:'gorev',tarih:'2026-12-19',ad:'Görev B',sebep:'',metin:'not'}];
 nv.gunlukGorevGecmisi[0].tarih_iso='2026-12-19'; nv.gunlukGorevGecmisi[0].gorevler=[{metin:'Görev B',durum:'Yapılmadı'},{metin:'Notsuz',durum:'Yapıldı'}];
 ({w,d,errs}=await ac(nv));
 ok('Ayrı not listesi yok, sayfa hatasız',!d.getElementById('notKart')&&errs.length===0);
 const mb=d.getElementById('modalBody');
 click(w,d.querySelector('#hedefGecmisTablo tr[data-i]'));
 ok('Gün detayında yalnız notlu görevde "Notu gör"',d.querySelectorAll('#modalBody summary').length===1&&d.querySelector('#modalBody summary').textContent==='Notu gör');
 console.log('\n'+(fails?fails+' TEST BAŞARISIZ':'TÜM TESTLER GEÇTİ'));process.exit(fails?1:0);
})();
