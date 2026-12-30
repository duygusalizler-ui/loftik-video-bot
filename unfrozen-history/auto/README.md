# Unfrozen History - otomatik belgesel sistemi (Hetzner)

Her gün 03:17'de (TR) çalışır. Yarım iş varsa bitirir, yoksa haftalık hedefin altındaysa yeni video başlatır:
senaryo (Gemini + tarih denetçisi) → ses (Wiro ElevenLabs / edge-tts) → sahneler (Cloudflare FLUX.2, "Buz ve kor" tarzı, yüzsüz)
→ 2.5D hareketli kurgu (konuşmaya göre 2-4 sn kesme, buz geçişleri, bölüm kartları) → müzik + rüzgâr → kapak, altyazı
→ YouTube (gizli yüklenir, sıradaki yayın saatine planlanır).

Kurulum (sunucuda root): `curl -fsSL https://raw.githubusercontent.com/duygusalizler-ui/loftik-video-bot/claude/unfrozen-history-pipeline-o8j1pc/unfrozen-history/auto/install.sh | bash`
Ayarlar: `/home/unfrozen/app/unfrozen-history/auto/.env` · Loglar: `/home/unfrozen/unfrozen-data/logs/` · Videolar: `/home/unfrozen/unfrozen-data/jobs/`
Hemen bir video: `sudo -u unfrozen /home/unfrozen/app/unfrozen-history/auto/run.sh --force`
Güncelleme: kurulum komutunu tekrar çalıştır (ayarlar korunur).

## Facebook sürümü
Her video bitince iş klasöründe ek olarak şunlar çıkar (kapatmak için `.env` içine `FACEBOOK=no`):
- `facebook.txt`: uzun video ve Reels için başlık, açıklama, hashtag ve ilk yorum
- `facebook_reel.mp4`: videonun ilk ~55 saniyesinden dikey (9:16) Reels fragmanı
Uzun video olarak `final.mp4`, kapak olarak `thumbnail.jpg` yüklenir. YouTube otomatik yükleme açılsa bile bu iki video silinmez.

## Kanal fabrikası (otomatik, onaysız)
Cron her 30 dakikada `factory.py` çalıştırır. Kurallar:
- Her kanal `channels/<kanal>.json`: günler (`days`), üretim başlangıcı (`start`, 07:00), yayın (`publish`, 22:00), haftada en fazla `max_per_week` (2).
- Aynı anda tek video üretilir. Günde tek kanal.
- Video adımları: **araştırma ajanı** → senaryo (doğrulanmış bilgi listesiyle) → ses → görseller → **sahne kontrolü** → kurgu → **kesin son kontrol** (bitmiş videonun her sahnesi; hatalı sahne yeniden üretilir, video yeniden kurgulanır) → teknik kontrol → YouTube + Facebook planlama.
- Kontrol temiz geçmeden planlama yapılmaz. Yetişmezse yayın ertesi gün aynı saate kayar.
- Bedava kota biterse hata sayılmaz, kota yenilenince devam eder. Diğer hatalar 1 saat arayla 8 kez denenir.
- Kanal hafızası: `learnings.json` (en fazla 12 öğrenim, tekrar yok), `suggested_topics.json` (rakip izlenmelerinden yeni konu fikirleri).

Komutlar (sunucuda, `cd /home/unfrozen/app/unfrozen-history/auto` içinde):
- Durum: `sudo -u unfrozen ./venv/bin/python factory.py status`
- Sırayı beklemeden video başlat: `sudo -u unfrozen ./venv/bin/python factory.py now unfrozen`
- YouTube izni (kanal başına bir kez): `sudo -u unfrozen ./venv/bin/python get_token.py unfrozen`

## Yeni kanal ekleme
1. `channels/unfrozen.json` dosyasını kopyala → `channels/<kod>.json`. Değiştir: id, name, days (diğer kanallarla çakışmasın), data_dir, topics, brand, youtube_channel_id, audience, niche, competitor_queries.
   İstersen: `style_rules` (senaryo tarzı), `image_style` (çizim tarzı), `period_hint`, `end_tagline`, `cta_text`.
2. Konu listesi: `topics-<kod>.json` (her konuya `facts` = doğrulanmış bilgi listesi; yoksa Wikipedia'dan çıkarılır).
3. `.env`: `<KOD>_YT_REFRESH_TOKEN` (get_token.py <kod>), `<KOD>_FB_PAGE_ID`, `<KOD>_FB_PAGE_TOKEN`.

## PawPrint Reels (reels.py)
Magaza urunleri icin 12-15 sn dikey Reels: 2 AI sahne (problem + tepki, urun yok, Wiro Kling) + urunun gercek fotograflari + kanca yazisi
+ "Comment PAW for the link" + hafif muzik. Video Telegram'a gelir: `ok <kod>` -> siradaki slotta (12:30 / 16:30 / 20:30 ABD Dogu) Instagram ve
Facebook'a paylasilir, `iptal <kod>` -> paylasilmaz. Gunde en fazla 3 paylasim, kuyrukta 6 hazir video, gunluk Wiro limiti $2.5.
Ayarlar: `reels/pawprint.json` (urunler, fotograflar, karakterler, slotlar). Anahtarlar `.env`: PAWPRINT_FB_PAGE_ID, PAWPRINT_FB_PAGE_TOKEN,
PAWPRINT_IG_USER_ID. Cron her 10 dk `reels.py tick` calistirir; YouTube uretimi suruyorsa reel uretimi bekler.
Komutlar: `reels.py status | make | approve <kod> | reject <kod> | post <kod> | whoami | probe`
