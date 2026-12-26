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
