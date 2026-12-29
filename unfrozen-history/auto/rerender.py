"""Hazir (ya da bitmis) bir isin videosunu guncel kodla yeniden kurgulat: gorseller, ses ve klipler aynen kalir;
kurgu, bitirme ve son kalite kontrol (yeni yuz/kiyafet kontrolu dahil) bastan yapilir. Yedek is ise yine YEDEK HAZIR olur.
Ek olarak gorsel adlari verilirse (or. b015 b099_2) o gorseller silinip yeniden cizilir.
Kullanim: CHANNEL=<kanal> python rerender.py <is_klasoru> [b015 b099_2 ...]"""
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
for name in sys.argv[2:]:
    name = os.path.basename(name).replace(".jpg", "")
    for ext in (".jpg", ".mp4", ".mp4.task", "_d.png"):
        p = os.path.join(j, "img", name + ext)
        if os.path.exists(p):
            os.remove(p)
    q.get("scenes2", {}).pop(name, None)
    print("yeniden cizilecek:", name)
jsave(os.path.join(j, "qc.json"), q)
print("yeniden kurgulanacak:", j, "- fabrika 30 dakika icinde baslar")
