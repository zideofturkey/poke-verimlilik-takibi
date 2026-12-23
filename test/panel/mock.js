const iso = (d) => d.toISOString().slice(0,10);
const gunler = ['Pazar','Pazartesi','Salı','Çarşamba','Perşembe','Cuma','Cumartesi'];
const EN = ['January','February','March','April','May','June','July','August','September','October','November','December'];
function gunluk(n){ const out=[]; for(let i=0;i<n;i++){ const d=new Date(Date.UTC(2026,11,19)-i*864e5);
  out.push({tarih:`${String(d.getUTCDate()).padStart(2,'0')} ${EN[d.getUTCMonth()]}`, gunAdi:gunler[d.getUTCDay()],
   gorevler:[{metin:'Görev A <b>',durum:'Yapıldı'},{metin:'Görev B',durum:i%2?'Yapılmadı':'Bekliyor'}]});} return out; }
function haftalik(n){ const out=[]; for(let i=0;i<n;i++){ const d=new Date(Date.UTC(2026,11,14)-i*7*864e5);
  out.push({hafta:iso(d),hedefler:[{hedef:'Hedef 1',durum:'Yapıldı'},{hedef:'Hedef 2',durum:'Bekliyor'}]});} return out; }
function heat(n,week){ const out=[]; for(let i=0;i<n;i++){ out.push({tarih: week?'14 - 20 Ara':'19 December 2026', tarih_iso:'2026-12-19', level:i%4, maks:4, rutinler:[{isim:'R1',durum:'Yapıldı'}]}); } return out; }
function yillik(){ return {
  yil:2026, yillar:[2026], ozet:{tamamlandi:1,isleniyor:1,bekliyor:3,yapilmadi:0},
  kontrol:{aylar:['Şubat','Nisan','Haziran','Ağustos','Ekim','Aralık'],durum:['yapildi','yapildi','yapilmadi','yapildi','yapildi','bekliyor']},
  hedefler:[
   {id:'2026-01',baslik:'2 Countries',not:'iki yurt dışı gezisi yapmak',durum:'İşleniyor',hedef:2,birim:'ülke',mevcut:1,ilerleme:0.5,
    sonNot:{zaman:'2026-12-20T02:10:00+03:00',metin:'Bir gezi bitti <script>alert(1)</script>'},
    olaylar:[{zaman:'2026-06-01T10:00:00+03:00',tur:'durum',metin:'Bekliyor → İşleniyor',durumAni:'İşleniyor',kaynakDegeriAni:0},{zaman:'2026-12-20T02:10:00+03:00',tur:'not',metin:'Bir gezi bitti',durumAni:'İşleniyor',kaynakDegeriAni:1}]},
   {id:'2026-02',baslik:'%233 growth on investment',not:'portföyde yıllık büyüme',durum:'Bekliyor',hedef:233,birim:'%',mevcut:118,ilerleme:0.506,
    tempo:{mod:'bilesik',beklenen:110.5,sapma:3.2,etiket:'Uyumlu'},olaylar:[{zaman:'2026-12-01T09:00:00+03:00',tur:'deger',metin:'Portföy güncellendi',durumAni:'Bekliyor',kaynakDegeriAni:118,tempoAni:'Uyumlu'}]},
   {id:'2026-03',baslik:'Bien français',not:'',durum:'Bekliyor',olaylar:[]},
   {id:'2026-04',baslik:'1 instrument course',not:'bir enstrüman kursu',durum:'Tamamlandı',hedef:1,birim:'kurs',mevcut:1,ilerleme:1,olaylar:[]},
   {id:'2026-05',baslik:'A new phone earned by StockMarket',not:'borsa kazancıyla yeni telefon',durum:'Bekliyor',olaylar:[]}],
  koc:[]};}
module.exports = function(opts={}){ return {
  uretim_zamani:new Date().toISOString(), heroStats:{haftaTamamlamaYuzdesi:80},
  heatmap:heat(45,false), rutinOranlari:[{isim:'R1',oran:80}], haftalikRutinHeatmap:heat(12,true), haftalikRutinOranlari:[{isim:'R1',oran:70}],
  gunlukGorevGecmisi:gunluk(opts.gun??30), haftalikHedefGecmisi:haftalik(opts.hafta??12),
  workflowGecmisi:[], workflowTurOzet:[], kocKararlari:[], slmKararlari:[], slmDagilim:[], hataGecmisi:[], takvim:null,
  yillikHedefler: opts.yillik===undefined ? yillik() : opts.yillik }; };
