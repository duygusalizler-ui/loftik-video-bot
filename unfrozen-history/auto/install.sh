#!/usr/bin/env bash
# Unfrozen History otomatik belgesel sistemi - Hetzner kurulumu (Ubuntu/Debian, root olarak calistir).
# Kripto botuna dokunmaz: ayri kullanici (unfrozen), dusuk oncelik, tek kopya.
set -euo pipefail
REPO="https://github.com/duygusalizler-ui/loftik-video-bot.git"
BRANCH="${UF_BRANCH:-claude/unfrozen-history-pipeline-o8j1pc}"
U=unfrozen; HOME_U=/home/$U; APP=$HOME_U/app; AUTO=$APP/unfrozen-history/auto

echo "== paketler"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq ffmpeg python3-venv python3-pip git curl fonts-dejavu-core fonts-liberation cron util-linux >/dev/null

echo "== swap (yoksa 3 GB)"
if ! swapon --show | grep -q .; then
  fallocate -l 3G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "== kullanici"
id $U >/dev/null 2>&1 || useradd -m -s /bin/bash $U

echo "== kod"
if [ -d "$APP/.git" ]; then
  sudo -u $U git -C "$APP" fetch -q origin "$BRANCH" && sudo -u $U git -C "$APP" checkout -q -B "$BRANCH" FETCH_HEAD
else
  sudo -u $U git clone -q --depth 1 --filter=blob:none --sparse -b "$BRANCH" "$REPO" "$APP"
  sudo -u $U git -C "$APP" sparse-checkout set unfrozen-history/auto
fi

echo "== python ortami (birkac dakika surer)"
cd "$AUTO"
[ -d venv ] || sudo -u $U python3 -m venv venv
sudo -u $U ./venv/bin/pip install -q --upgrade pip
sudo -u $U ./venv/bin/pip install -q torch --index-url https://download.pytorch.org/whl/cpu
sudo -u $U ./venv/bin/pip install -q -r requirements.txt

echo "== modeller (bir kez indirilir)"
sudo -u $U ./venv/bin/python - <<'PY'
from faster_whisper import WhisperModel; WhisperModel("base.en", device="cpu", compute_type="int8")
from transformers import pipeline; pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device=-1)
print("modeller hazir")
PY

echo "== ayar dosyasi"
if [ ! -f .env ]; then cp env.example .env; fi
chown $U:$U .env; chmod 600 .env

echo "== zamanlama (fabrika her 30 dakikada bir bakar: kanal gunu + saat 07:00 -> uretim, 22:00 -> yayin)"
CUR="$(crontab -u $U -l 2>/dev/null | grep -v 'unfrozen-history/auto/run.sh' | grep -v 'factory.py comments' | grep -v 'reels.py tick' || true)"
COM="*/15 * * * * cd $AUTO && /usr/bin/flock -n /tmp/unfrozen-comments.lock ./venv/bin/python factory.py comments >> $HOME_U/unfrozen-data/logs/comments.log 2>&1"
REE="*/10 * * * * cd $AUTO && /usr/bin/flock -n /tmp/reels-post.lock nice -n 19 ./venv/bin/python reels.py tick >> $HOME_U/unfrozen-data/logs/reels.log 2>&1"
printf '%s\n%s\n%s\n%s\n' "$CUR" "*/30 * * * * $AUTO/run.sh" "$COM" "$REE" | sed '/^$/d' | crontab -u $U -

echo
echo "KURULUM TAMAM."
echo "Simdi anahtarlari yaz:   nano $AUTO/.env"
echo "YouTube izni (kanal basina): cd $AUTO && sudo -u $U ./venv/bin/python get_token.py unfrozen"
echo "Fabrika durumu:          cd $AUTO && sudo -u $U ./venv/bin/python factory.py status"
echo "PawPrint Reels durumu:   cd $AUTO && sudo -u $U ./venv/bin/python reels.py status"
echo "Log:                     tail -40 $HOME_U/unfrozen-data/logs/\$(date +%Y%m).log"
