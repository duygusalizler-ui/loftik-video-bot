#!/usr/bin/env bash
# cron bunu her 30 dakikada calistirir (fabrika: hangi kanalin sirasi, yarim is, yayin saati). Ayni anda tek kopya (flock), dusuk oncelik (kripto botu etkilenmesin).
cd "$(dirname "$0")"
mkdir -p "$HOME/unfrozen-data/logs"
exec /usr/bin/flock -n /tmp/unfrozen.lock nice -n 19 ionice -c3 ./venv/bin/python factory.py "$@" >> "$HOME/unfrozen-data/logs/$(date +%Y%m).log" 2>&1
