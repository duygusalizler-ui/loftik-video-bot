"""Hazir (ya da bitmis) bir isin videosunu guncel kodla yeniden kurgulat: gorseller, ses ve klipler aynen kalir;
kurgu, bitirme ve son kalite kontrol (yeni yuz/kiyafet kontrolu dahil) bastan yapilir. Yedek is ise yine YEDEK HAZIR olur.
Kullanim: CHANNEL=<kanal> python rerender.py <is_klasoru>"""
import os, sys
from common import jload, jsave

j = sys.argv[1].rstrip("/")
if os.path.exists(os.path.join(j, "uploaded.json")):
    sys.exit("bu video zaten YouTube'a yuklenmis: once hide.py, sonra redo.py kullan")
for f in ("video.mp4", "final.mp4", "facebook_vertical.mp4", "READY", "DONE"):
    p = os.path.join(j, f)
    if os.path.exists(p):
        os.remove(p)
q = jload(os.path.join(j, "qc.json"), {}) or {}
q.pop("gate2", None); q.pop("final", None)
jsave(os.path.join(j, "qc.json"), q)
print("yeniden kurgulanacak:", j, "- fabrika 30 dakika icinde baslar")
