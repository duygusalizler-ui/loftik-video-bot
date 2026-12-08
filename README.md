# Loftik Video Bot

## YENİ: Instagram'a otomatik paylaşım

"gonderi" modunda Telegram'a giden kaydırmalı gönderi **aynı anda Instagram'a
da otomatik atılır** (resmi Instagram Graph API). Sonuç Telegram'a gelir:
`✅ Instagram'da yayında: <link>` ya da hata olursa `⚠️ ... elle paylaşman lazım`
(bu durumda Telegram'daki görseller her zamanki gibi elinde).

Görseller Instagram'a dosya olarak yüklenemiyor, Instagram onları bir linkten
indiriyor. Bu yüzden kareler kısa süreliğine bu reponun `ig-media` dalına
konur, paylaşım bitince silinir. Ek bir hesap/servis gerekmez.

**Kurulum (bir kere):**

1. Instagram hesabı **Profesyonel (İşletme veya İçerik Üreticisi)** olmalı.
2. https://developers.facebook.com → **Uygulama oluştur** → kullanım durumu
   olarak **"Instagram ile mesajları ve içerikleri yönet"** seç.
3. Uygulamada **Instagram API → API setup with Instagram login** bölümünde
   Instagram hesabını ekle, **Generate token** ile erişim anahtarını al
   (`instagram_business_content_publish` izni açık olmalı). Aynı ekranda
   hesabın **Instagram User ID**'si yazar.
4. Repo → Settings → Secrets and variables → Actions → **New repository secret**:

| Secret adı | Değer |
|---|---|
| `IG_USER_ID` | Instagram User ID (sadece rakam) |
| `IG_ACCESS_TOKEN` | Alınan erişim anahtarı (`IG...` veya `EAA...` ile başlar) |

Anahtar **60 gün** geçerli; süresi dolunca Telegram'a hata mesajı gelir, aynı
ekrandan yenisini alıp secret'ı güncellemen yeterli. Otomatik paylaşımı geçici
kapatmak için repo Variable'ı `INSTAGRAM_AUTO_POST=kapali` yap.

---

## YENİ: "gonderi" modu (varsayılan)

Video yerine trendnora tarzı **kaydırmalı Instagram gönderisi** üretir:

1. Ürünü seçer (Eylül–Mart arası %70 bot önceliği aynen devam).
2. Sitedeki gerçek fotoğrafları **referans** alarak Gemini ile aynı şık stüdyo
   sahnesinde (mermer masa, gün ışığı, yaprak gölgeleri; kışın atkı/kozalak)
   6 açıdan 4:5 görsel üretir: hepsi ÇİFT ayakkabı: kapak (3/4), yan profil, önden, diğer yandan 3/4, geniş sahne, yakın detay. Hedef 4 kare (kalan açılar yedek), en az 3: eksik kalırsa ürün ATILMAZ; geçemeyen açılar tekrar denenir, gerekirse işe yarayan açıların farklı varyantı üretilerek 3-4 kareye tamamlanır.
3. Her kareyi gerçek fotoğrafla karşılaştırır (model, renk, taban, logo/yazı,
   ayak/insan). 7/10 altı yeniden üretilir; yine geçmezse o kare atlanır.
4. Geçen kareleri Telegram'a kaydırmalı gönderi + hazır açıklama olarak yollar.
   Hiç kare geçmezse hatalı görsel göndermez, sadece uyarı mesajı atar.

Günde en fazla `MAX_POSTS_PER_DAY` (varsayılan 2). Ayarlar: `CONTENT_MODE`
(repo Variable, boşsa `gonderi`), `POST_ANGLES` (1–6, varsayılan 6), `MIN_POST_IMAGES` (varsayılan 3).
Eski video moduna dönmek için `CONTENT_MODE=reklam`.

---

## YENİ: "reklam" modu (varsayılan)

Her çalışmada şunları yapar:

1. **Ürün seçer.** Sezona göre: Eylül–Mart arası botlar otomatik dahil olur ve
   öncelik alır, yazın otomatik çıkar (`BOT_MODE=on/off` ile elle zorlanabilir).
2. **Rakip reklam analizi yapar.** Meta Reklam Kütüphanesi'nde (Türkiye) o ürünle
   ilgili şu an yayında olan rakip reklamları Apify ile tarar. En uzun süredir
   yayında olanları "kazanan" kabul eder, Gemini ile analiz eder ve videonun
   planını (kanca yazısı, sahneler, açıklama) buna göre çıkarır. Rapor
   `data/rakip_raporlari/` klasörüne kaydedilir, özeti Telegram'a gelir.
   `APIFY_TOKEN` yoksa Google aramasıyla trend analizi yapar.
3. **Sahne görselleri üretir.** Sitedeki gerçek ürün fotoğrafından (Gemini).
4. **Video klipleri üretir.** Her sahne yaklaşık 8 sn (Veo); 2 sahne yaklaşık 16 sn.
5. **Otomatik kalite kontrolü yapar.** Her görsel ve her klip, gerçek ürün
   fotoğrafıyla karşılaştırılır (şekil, renk, taban rengi, uydurma logo, fazla
   ayak). 10 üzerinden 8 altı atılır ve yeniden üretilir. Hiçbir şey geçmezse
   hatalı video yerine gerçek fotoğraflar gönderilir.
6. **Kurgular.** Türkçe kanca yazısı, ürün satırı + fiyat, LOFTIK kapanış kartı.
7. **Telegram'a gönderir.** Video + rakip analizi özeti + kalite puanları +
   önerilen açıklama.

Günde en fazla `MAX_POSTS_PER_DAY` (varsayılan 2) içerik üretilir.

### Yeni ayarlar

| Ad | Tür | Açıklama |
|---|---|---|
| `APIFY_TOKEN` | Secret | https://console.apify.com/account/integrations -- Meta Ad Library taraması için |
| `COMPETITOR_PAGES` | Variable (opsiyonel) | Takip edilecek rakip marka adları, virgülle |
| `CONTENT_MODE` | Variable (opsiyonel) | `reklam` (varsayılan), `remotion`, `post`, `video` |

Zamanlama: cron-job.org'a ek olarak workflow'da yedek `schedule:` var
(TR 10:40 ve 18:40). İkisi birden çalışsa bile günlük limit aşılmaz.

---


`loftikayakkabi.com` sitesindeki ürünleri otomatik tarar, Gemini'nin video
modeli (Veo) ile dikey (9:16) ürün videosu üretir, Instagram hikayesine
uygun bir görsel oluşturur, ürün adı + fiyat + 3-5 hashtag içeren bir
açıklama yazar ve hepsini Telegram'a gönderir. GitHub Actions ile günde
birkaç defa otomatik çalışır ve hangi ürünün paylaşıldığını kaydederek
aynı ürünü tekrar seçmez.

## Akış

1. Kategori sayfalarını tarar (**BOT kategorisi otomatik hariç**)
2. Daha önce paylaşılmamış rastgele bir ürün seçer
3. Ürünün fotoğrafını indirir
4. Gemini (Veo) ile referans fotoğraftaki ürünü kullanarak dikey ürün
   videosu üretir (taş kaide üzerinde, gün batımı ışığı — yüklediğiniz
   örnek videoya benzer stil)
5. Instagram hikayesine uygun, marka şablonlu bir görsel üretir
6. Ürün adı + fiyat + link + hashtag içeren açıklama yazar
7. Video + hikaye görselini Telegram kanalına gönderir
8. `data/posted.json` dosyasını günceller (tekrar seçilmesin diye)

## Kurulum

### 1. GitHub'a yükle

```bash
cd loftik-video-bot
git init
git add .
git commit -m "ilk kurulum"
git branch -M main
git remote add origin <YENİ_REPO_URL>
git push -u origin main
```

### 2. Secrets ekle

Repo → **Settings → Secrets and variables → Actions → New repository secret**

| Secret adı | Nereden alınır |
|---|---|
| `GEMINI_API_KEY` | https://aistudio.google.com/apikey |
| `WIRO_API_KEY` | https://wiro.ai/panel/project (Yeni Project → "API Key Only") -- ana video sağlayıcı, ~$0.08/sn (768P) |
| `CONTENT_MODE` | (opsiyonel) `remotion` = Remotion (kod, AI değil) ile gerçek fotoğraflardan video üretir (varsayılan). `post` = fotoğrafları kaydırmalı gönderi olarak yollar. `video` = eski AI video akışı (Wiro/Gemini) |

### Remotion (varsayılan video motoru)

`remotion/` klasöründeki React/Remotion projesi, sitedeki **gerçek** ürün
fotoğraflarını kod ile (yakınlaşma + geçiş + metin animasyonu) videoya
çevirir -- hiçbir görüntü "uydurulmaz", bu yüzden ürün tasarımı/logo/renk
asla değişmez. GitHub Actions workflow'u Node.js'i ve `remotion/` bağımlılıklarını
otomatik kurar, ekstra bir kurulum gerekmez.

**Lisans notu:** Remotion, bireysel/3 kişiye kadar şirketler için ticari
kullanımda ücretsizdir. Ekip büyürse (4+ kişi) ücretli bir "Company License"
gerekebilir -- güncel şartlar için https://www.remotion.dev/docs/license/faq.
| `TELEGRAM_BOT_TOKEN` | Telegram'da @BotFather → `/newbot` |
| `TELEGRAM_CHAT_ID` | Botu kanala ekle, bir mesaj at, sonra `https://api.telegram.org/bot<TOKEN>/getUpdates` adresine bak, `"chat":{"id": ...}` değerini al |

### 3. Workflow izinlerini aç

Repo → **Settings → Actions → General → Workflow permissions** →
**"Read and write permissions"** seç. (posted.json'u otomatik commit
edebilmesi için gerekli.)

### 4. Zamanlama (ÖNEMLİ -- GitHub'ın kendi cron'u yerine dış servis)

GitHub Actions'ın kendi `schedule:` tetikleyicisi bu repoda güvenilir çalışmadı
(hiç ateşlenmedi). Bunun yerine **cron-job.org** (ücretsiz) gibi dış bir
servisten, `workflow_dispatch` endpoint'ine düzenli POST isteği atarak
tetikliyoruz.

**Kurulum:**

1. https://cron-job.org adresinde ücretsiz hesap aç
2. **Create cronjob** → şu bilgileri gir:
   - **URL**: `https://api.github.com/repos/duygusalizler-ui/loftik-video-bot/actions/workflows/auto_post.yml/dispatches`
   - **Request method**: `POST`
   - **Schedule**: Custom → `10 6,8,11,13,16 * * *` (bu, TR saatiyle 09:10, 11:10, 14:10, 16:10, 19:10 demek -- günde 5 kez)
   - **Headers** (Advanced/Headers sekmesinde ekle):
     - `Authorization: Bearer <TOKEN>`
     - `Accept: application/vnd.github+json`
     - `Content-Type: application/json`
   - **Request body**: `{"ref":"main"}`
3. `<TOKEN>` için: github.com → Settings → Developer settings → Personal access
   tokens → Fine-grained tokens → yeni token:
   - Resource owner: `duygusalizler-ui`
   - Repository access: Only select repositories → `loftik-video-bot`
   - Permissions: **Contents** (Read and write), **Workflows** (Read and write)
   - **Expiration**: bu token cron-job.org'da uzun süre kalacak, en uzun
     seçeneği (genelde 1 yıl) seç ve takvime bir hatırlatma koy
4. Kaydet, cron-job.org'un "Test run" / "Execute now" butonuyla bir kere
   elle test et -- Actions sekmesinde yeni bir run görmelisin

Bu token GitHub'a değil, cron-job.org'a kayıtlı olacak -- yani onu Claude'a
tekrar yapıştırman gerekmiyor, doğrudan cron-job.org'un header alanına
kendin gireceksin.

### 5. İlk testi çalıştır

Actions sekmesi → **"Loftik Otomatik Ürün Videosu"** → **"Run workflow"**
ile elle tetikleyip loglara bakabilirsin.

## Yerel test

```bash
pip install -r requirements.txt

# Sadece scraper'ı dener, siteyi kontrol eder (API anahtarı gerekmez)
python -m src.scraper

# Tüm akışı yerelde dener
export GEMINI_API_KEY=...
export TELEGRAM_BOT_TOKEN=...
export TELEGRAM_CHAT_ID=...
python -m src.main
```

## Bilinmesi gerekenler

- **Maliyet**: Gemini video üretimi (Veo) ücretlidir. Google AI
  Studio/Cloud faturanı takip et; günde 4-5 video x aylık maliyeti
  önceden hesapla.
- **BOT kategorisi**: `src/config.py` içindeki `EXCLUDED_CATEGORY_SLUGS`
  ile hariç tutuluyor. Kış gelince tekrar dahil etmek istersen oradan
  `"bot"` değerini kaldırman yeterli.
- **Site yapısı değişirse**: Scraper, sitenin şu anki (Ağustos 2026)
  HTML yapısına göre yazıldı. Site teması değişirse `src/scraper.py`
  içindeki seçicileri güncellemek gerekebilir — `python -m src.scraper`
  ile hızlıca test edebilirsin.
- **"520 Server Error" hatası**: Site bir bot koruması (WAF/Cloudflare vb.)
  arkasında olduğu için scraper `curl_cffi` ile tarayıcı TLS parmak izini
  taklit ediyor + otomatik yeniden deniyor. Bu düzeltmeden sonra da hata
  **sürekli** tekrarlarsa, muhtemel sebep sitenin GitHub Actions'ın
  sunucu IP aralığını toptan engellemesidir — bu durumda tek çözüm bir
  proxy servisi (ör. residential proxy) kullanmak ya da GitHub Actions
  yerine kendi sunucunda (self-hosted runner) çalıştırmaktır. Ara sıra
  (her çalışmada değil) 520 alman normal, otomatik yeniden deneme onu
  zaten çözer.
- **Instagram**: Şimdilik video ve hikaye görseli Telegram'a düşüyor,
  oradan Instagram'a elle paylaşabilirsin (günde 2 defa istediğin gibi
  planlayabilirsin). Instagram Graph API ile tam otomatik paylaşım için
  Meta Business hesabı + app review süreci gerekiyor — hazır olduğunda
  bunu da ekleyebiliriz (v2).
- **Hikaye linki**: Instagram'ın "link sticker"ını API'den otomatik
  eklemek hesap tipine göre kısıtlı olabildiği için, link bilgisini
  görselin üzerine yazıyoruz; hikayeyi paylaşırken link sticker'ı elle
  ekleyebilirsin.
- **Tekrar paylaşmama mantığı**: `data/posted.json`, her çalışmadan sonra
  GitHub Actions tarafından otomatik commit'lenir. Bu dosyayı elle silme.

## Hikâyeli reklam motoru (storyads)
Animasyon karakterli, gerçekçi arka planlı, seslendirmesiz kısa hikâye videoları üretir (kanca → sorun → öneri → ürün → sonuç).
Markadan bağımsızdır; Loftik ilk marka. Ayrıntılar: [storyads/README.md](storyads/README.md).
Çalıştırmak için: **Actions → "Hikâye videosu" → Run workflow** (ürün linkini gir, sonuç Telegram'a gelir).
