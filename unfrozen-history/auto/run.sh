#!/usr/bin/env bash
# cron bunu calistirir. Ayni anda tek kopya (flock), dusuk oncelik (kripto botu etkilenmesin).
cd "$(dirname "$0")"
mkdir -p "$HOME/unfrozen-data/logs"
exec /usr/bin/flock -n /tmp/unfrozen.lock nice -n 19 ionice -c3 ./venv/bin/python pipeline.py "$@" >> "$HOME/unfrozen-data/logs/$(date +%Y%m).log" 2>&1
