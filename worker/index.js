/**
 * Telegram webhook -> GitHub Actions köprüsü.
 *
 * Telegram'dan buton basımı (callback_query) geldiği anda,
 * GitHub'a "repository_dispatch" isteği gönderir. Bu, dinle.yml
 * workflow'unu ANINDA (saniyeler içinde) tetikler - 5 dk/1 saatlik
 * cron beklemesi ortadan kalkar.
 *
 * ONEMLI: Telegram'a 200 OK cevabi ANINDA doner, GitHub'a haber verme
 * islemi arka planda (ctx.waitUntil ile) devam eder. Onceden bu islem
 * Telegram'in cevabini BEKLETIYORDU - eger GitHub'in API'si yavas
 * yanit verirse, Telegram zaman asimina ugrayip AYNI butonu tekrar
 * gonderiyordu (tek tiklamanin cift sayilmasi sorununun kok nedeni buydu).
 *
 * IKINCI BIR "cift tiklama" KAYNAGI (23 Temmuz'da bulundu): yukarıdaki
 * düzeltme SUNUCU tarafı bir sorunu çözüyordu (Telegram'ın webhook'u
 * tekrar göndermesi). Ama answerCallbackQuery (butonun telefonda
 * gösterdiği "yükleniyor" animasyonunu durduran çağrı) SADECE Python
 * tarafında, GitHub Actions runner'ı tamamen ayağa kalktıktan SONRA
 * (soğuk başlangıç dahil 15-40sn) çağrılıyordu - bu süre boyunca
 * kullanıcı hiçbir görsel geri bildirim almıyor, "tıklamam algılanmadı"
 * diye DÜŞÜNÜP GERÇEKTEN İKİNCİ KEZ BASIYORDU. Bu, teknik bir tekrar
 * değil, kullanıcının kendi ikinci tıklaması - iki AYRI callback_query.id
 * ve update_id ile doğrulandı. Çözüm: answerCallbackQuery'yi burada,
 * GitHub'a haber vermeden ÖNCE ve ONUNLA PARALEL, milisaniyeler içinde
 * çağırıyoruz - buton artık GitHub Actions'ı hiç beklemeden anında
 * "tıklandı" gösteriyor.
 *
 * Secrets (wrangler ile ayarlanir, kodda yazili DEGIL):
 *   - GITHUB_TOKEN: repository_dispatch tetikleme yetkisi olan GitHub token
 *   - BOT_TOKEN: Telegram bot token'ı (answerCallbackQuery için)
 *
 * ============================================================
 * scheduled() - GitHub'ın KENDİ cron'una YEDEK tetikleyici
 * ============================================================
 * Ağustos 2026'da gerçek bir olay: GitHub Actions'ın scheduled workflow
 * tetiklemesi (gonder.yml) ciddi şekilde kaymaya/gecikmeye başladı -
 * bazı günler sabah (09:00 TR) ve öğle (13:00 TR) çalıştırmaları SAATLER
 * SONRA (bazen +12 saat) tetiklendi, ÜSTELİK gecikmiş çalıştırma GitHub
 * tarafından hangi cron satırına ait olduğu YANLIŞ raporlandı (21:00
 * hedefli slot 'sabah' görevini çalıştırdı). Bu GitHub'ın kendi status
 * sayfasında da o günlerde art arda "Incident with Actions" kayıtlarıyla
 * doğrulandı - koddan düzeltilemeyen bir platform sorunu. Kullanıcının
 * BAŞKA bir sisteminde de AYNI kayma gözlemlendi - GitHub'a özgü, genel
 * bir zamanlayıcı sorunu.
 *
 * Çözüm: GitHub'ın schedule tetiklemesini TAMAMEN kaldırmak yerine
 * (tek noktadan bağımlılığı artırmamak için), Cloudflare Workers'ın
 * KENDİ Cron Triggers'ı (wrangler.toml'daki [triggers] crons - ayrı bir
 * altyapı, GitHub'ın zamanlayıcısından bağımsız) burada YEDEK bir
 * tetikleyici olarak ekleniyor.
 *
 * KRİTİK KISIT (ilk deploy denemesinde keşfedildi): Cloudflare Workers
 * Free Plan, worker başına EN FAZLA 3 Cron Trigger'a izin veriyor. İlk
 * tasarımda buraya gonder.yml'deki 6 cron satırının BİREBİR aynısı
 * (6 ayrı trigger) konmuştu - `wrangler deploy` bu yüzden Cloudflare
 * API'sinden 400 Bad Request aldı ("Some triggers failed to deploy"),
 * limit aşıldığı için istek TAMAMEN reddedildi (kısmi kabul yok). Çözüm:
 * TEK bir saatlik tetikleyici (`0 * * * *`, wrangler.toml'da) tanımlı,
 * hangi görevin (sabah/hatirlat/aksam/hafta_ortasi/pazar) çalışacağına
 * worker'ın KENDİSİ o anki UTC saat/gün/dakikaya bakarak karar veriyor -
 * GitHub'ın schedule string eşleştirme hatasına (yanlış görev seçme
 * riskine) hiç güvenmeden, VE Cloudflare'in 3-trigger limitinin çok
 * altında (1/3) kalarak.
 *
 * Bilinçli tasarım: GitHub'ın kendi cron'u (gonder.yml'deki `schedule:`)
 * KALDIRILMADI, sadece bu YEDEK eklendi - ikisi birden çalışırsa (GitHub
 * kendi cron'unu da tetiklerse) `sabah()`/`hatirlat()`/`aksam()`
 * içindeki mevcut "zaten cevaplanmış mı" kontrolleri fazladan mesaj
 * gitmesini zaten engelliyor (idempotent), bu yüzden çakışma riski yok.
 */
import { miniAppGonder, miniAppOzet, miniAppSayfa } from "./miniapp.js";
import { hizliButon, hizliMi } from "./hizli.js";
import { notListe, notKaydet, notSayfa } from "./not.js";

const PANEL_ORIGIN = "https://poke-observability.ediz-kacmaz19.workers.dev";

function panelCors(request) {
  const origin = request.headers.get("Origin");
  return {
    "Access-Control-Allow-Origin": origin === PANEL_ORIGIN ? PANEL_ORIGIN : "null",
    "Access-Control-Allow-Methods": "POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "600",
    "Vary": "Origin",
  };
}

/**
 * Panelin "Verileri çek" butonu için: panel_guncelle.yml'i anında tetikler.
 * Tarayıcıya GitHub token koyamayacağımız için bu uç worker'da duruyor
 * (GITHUB_TOKEN zaten bu worker'ın secret'ı).
 *
 * Kötüye kullanım sınırı: sadece panelin kendi origin'inden gelen istekler
 * kabul edilir; ayrıca zaten SIRADA bekleyen (henüz başlamamış) bir panel
 * çalıştırması varsa yenisi açılmaz - o sıradaki zaten en güncel veriyi
 * okuyacaktır. Çalışmakta olan (in_progress) bir çalıştırma engellemez:
 * o, butona basılmadan ÖNCEKİ veriyle başlamış olabilir.
 */
async function panelYenile(request, env) {
  const cors = panelCors(request);
  const json = (obj, status = 200) =>
    new Response(JSON.stringify(obj), {
      status,
      headers: { ...cors, "Content-Type": "application/json" },
    });

  if (request.method === "OPTIONS") {
    return new Response(null, { status: 204, headers: cors });
  }
  if (request.method !== "POST") {
    return json({ durum: "hata", mesaj: "Sadece POST" }, 405);
  }
  if (request.headers.get("Origin") !== PANEL_ORIGIN) {
    return json({ durum: "hata", mesaj: "Yetkisiz origin" }, 403);
  }

  const gh = {
    "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
    "Accept": "application/vnd.github+json",
    "User-Agent": "poke-panel-yenile",
  };
  const base = "https://api.github.com/repos/zideofturkey/poke-verimlilik-takibi/actions/workflows/panel_guncelle.yml";

  try {
    const q = await fetch(`${base}/runs?status=queued&per_page=1`, { headers: gh });
    if (q.ok) {
      const d = await q.json();
      if (d.total_count > 0) {
        return json({ durum: "zaten_sirada" });
      }
    }
    const r = await fetch(`${base}/dispatches`, {
      method: "POST",
      headers: { ...gh, "Content-Type": "application/json" },
      body: JSON.stringify({ ref: "main" }),
    });
    if (!r.ok) {
      console.log("Panel yenile dispatch hatasi:", r.status, await r.text());
      return json({ durum: "hata", mesaj: "GitHub tetiklenemedi" }, 502);
    }
    return json({ durum: "baslatildi" });
  } catch (err) {
    console.log("Panel yenile hatasi:", err.message);
    return json({ durum: "hata", mesaj: "Beklenmeyen hata" }, 500);
  }
}

/**
 * Telegram'ın setWebhook(secret_token) ile gönderdiği başlığı doğrular. Değer BOT_TOKEN'dan
 * türetilir (bkz. webhook_kur.py) - ayrı secret yok. Bu, gönderenin Telegram olduğunu kanıtlar;
 * HANGİ kullanıcı olduğuna karışmaz (kullanıcı kontrolü handle_update.yetkili_mi'de).
 */
async function telegramdanMi(request, env) {
  const gelen = request.headers.get("X-Telegram-Bot-Api-Secret-Token") || "";
  const ozet = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(`poke-webhook:${env.BOT_TOKEN}`));
  const beklenen = [...new Uint8Array(ozet)].map((b) => b.toString(16).padStart(2, "0")).join("");
  if (gelen.length !== beklenen.length) return false;
  let fark = 0;
  for (let i = 0; i < beklenen.length; i++) fark |= beklenen.charCodeAt(i) ^ gelen.charCodeAt(i);
  return fark === 0;
}

export default {
  async fetch(request, env, ctx) {
    const yol = new URL(request.url).pathname;
    if (yol === "/panel-yenile") {
      return panelYenile(request, env);
    }
    if (yol === "/app") return miniAppSayfa();
    if (yol === "/app/not") return notSayfa();
    if (yol === "/app/not/liste") return notListe(request, env);
    if (yol === "/app/not/kaydet") return notKaydet(request, env, ctx);
    if (yol === "/app/ozet") return miniAppOzet(request, env);
    if (yol === "/app/gonder") return miniAppGonder(request, env, ctx);

    if (request.method !== "POST") {
      return new Response("OK", { status: 200 });
    }

    if (!(await telegramdanMi(request, env))) {
      return new Response("Unauthorized", { status: 401 });
    }

    let update;
    try {
      update = await request.json();
    } catch (e) {
      return new Response("Bad request", { status: 400 });
    }

    if (update.callback_query) {
      ctx.waitUntil(
        fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/answerCallbackQuery`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ callback_query_id: update.callback_query.id }),
        }).catch((err) => console.log("answerCallbackQuery hatasi:", err.message))
      );
    }

    if (update.callback_query || update.message) {
      // GitHub'a iletilemezse mesaj kaybolur (Telegram'a 200 döndüğümüz için tekrar
      // göndermez) - sessiz kalmayıp sahibine haber veriyoruz.
      const iletilemedi = () => fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/sendMessage`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          chat_id: (update.message || update.callback_query.message).chat.id,
          text: "⚠️ Son işlemin iletilemedi, kaydedilmedi. Tekrar dener misin?",
        }),
      }).catch((err) => console.log("Uyarı gönderilemedi:", err.message));

      const devret = () => fetch(
        "https://api.github.com/repos/zideofturkey/poke-verimlilik-takibi/dispatches",
        {
          method: "POST",
          headers: {
            "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
            "Accept": "application/vnd.github+json",
            "User-Agent": "poke-webhook-worker",
          },
          body: JSON.stringify({
            event_type: "telegram_update",
            client_payload: { update },
          }),
        }
      ).then(async (githubResp) => {
        if (!githubResp.ok) {
          console.log("GitHub dispatch hatasi:", await githubResp.text());
          await iletilemedi();
        }
      }).catch((err) => {
        console.log("GitHub dispatch fetch hatasi:", err.message);
        return iletilemedi();
      });

      // Görev/rutin/hedef butonları doğrudan burada işlenir; olmazsa GitHub'a devredilir.
      if (update.callback_query && hizliMi(update.callback_query.data)) {
        ctx.waitUntil(hizliButon(env, update.callback_query).then(async (bitti) => {
          if (!bitti) return devret();
          // Panel, webhook.yml'deki gibi hemen tazelensin.
          const r = await fetch("https://api.github.com/repos/zideofturkey/poke-verimlilik-takibi/actions/workflows/panel_guncelle.yml/dispatches", {
            method: "POST",
            headers: { "Authorization": `Bearer ${env.GITHUB_TOKEN}`, "Accept": "application/vnd.github+json", "User-Agent": "poke-webhook-worker" },
            body: JSON.stringify({ ref: "main" }),
          });
          if (!r.ok) console.log("Panel tetikleme hatasi:", r.status);
        }));
      } else {
        ctx.waitUntil(devret());
      }
    }

    return new Response("OK", { status: 200 });
  },

  async scheduled(event, env, ctx) {
    // Cloudflare Free plan worker basina EN FAZLA 3 Cron Trigger'a izin
    // veriyor (bkz. wrangler.toml'daki not) - bu yuzden 6 ayri saat yerine
    // TEK bir saatlik tetikleyici (`0 * * * *`) kullaniliyor, hangi
    // gorevin calisacagina worker'in kendisi o anki UTC saat/gun/dakikaya
    // bakarak karar veriyor. `event.scheduledTime`, Cloudflare'in bu
    // tetiklemeyi HANGI dakika icin planladigini soyluyor (Date.now()
    // degil - calisirken gecen gecikme yuzunden yanlis saate duşulmesin
    // diye scheduledTime kullaniliyor, tipki GitHub'in kendi schedule
    // string'i yerine bunun tercih edilmesi gibi).
    const zaman = new Date(event.scheduledTime);
    const saat = zaman.getUTCHours();
    const dakika = zaman.getUTCMinutes();
    const gun = zaman.getUTCDay(); // 0=Pazar, 3=Çarşamba

    // Her 15 dakikada bir: takvim bildirimleri + rastgele saatli aforizma
    // (aforizma.yml). GitHub'ın kendi cron'u kayabildiği için tek tetikleyici
    // artık Cloudflare; aforizma.yml'de `schedule:` yok ve concurrency ile
    // seri çalışıyor (aynı bildirimin çift gönderilmesini engeller).
    ctx.waitUntil(
      fetch(
        "https://api.github.com/repos/zideofturkey/poke-verimlilik-takibi/actions/workflows/aforizma.yml/dispatches",
        {
          method: "POST",
          headers: {
            "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
            "Accept": "application/vnd.github+json",
            "User-Agent": "poke-cron-backup-worker",
          },
          body: JSON.stringify({ ref: "main" }),
        }
      ).then(async (resp) => {
        if (!resp.ok) console.log("Takvim/aforizma tetikleme hatasi:", await resp.text());
      }).catch((err) => console.log("Takvim/aforizma tetikleme fetch hatasi:", err.message))
    );

    // Sadece saat başında (dakika 0'a yakın) hareket et - saatlik tetikleyici
    // teorik olarak her zaman :00'da ateşlenir ama gecikme payı için
    // birkaç dakikalık tolerans bırakılıyor.
    if (dakika > 5) return;

    let gorev = null;
    if (gun === 3 && saat === 17) {
      gorev = "hafta_ortasi"; // Çarşamba 20:00 TR
    } else if (gun === 0 && saat === 7) {
      gorev = "pazar"; // Pazar 10:00 TR
    } else if (saat === 6) {
      gorev = "sabah"; // 09:00 TR
    } else if (saat === 10 || saat === 14) {
      gorev = "hatirlat"; // 13:00 / 17:00 TR
    } else if (saat === 18) {
      gorev = "aksam"; // 21:00 TR
    }

    if (!gorev) {
      return; // Bu saat bizim hedef saatlerimizden biri değil, sessizce çık.
    }

    ctx.waitUntil(
      fetch(
        "https://api.github.com/repos/zideofturkey/poke-verimlilik-takibi/actions/workflows/gonder.yml/dispatches",
        {
          method: "POST",
          headers: {
            "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
            "Accept": "application/vnd.github+json",
            "User-Agent": "poke-cron-backup-worker",
          },
          body: JSON.stringify({ ref: "main", inputs: { gorev } }),
        }
      ).then(async (resp) => {
        if (!resp.ok) {
          console.log(`Cloudflare yedek tetikleme hatasi (${gorev}):`, await resp.text());
        } else {
          console.log(`Cloudflare yedek tetikleme basarili: ${gorev}`);
        }
      }).catch((err) => console.log("Cloudflare yedek tetikleme fetch hatasi:", err.message))
    );
  },
};
