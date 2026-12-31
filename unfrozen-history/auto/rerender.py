"""Hazir (ya da bitmis) bir isin videosunu guncel kodla yeniden kurgulat: gorseller, ses ve klipler aynen kalir;
kurgu, bitirme ve son kalite kontrol (yeni yuz/kiyafet kontrolu dahil) bastan yapilir. Yedek is ise yine YEDEK HAZIR olur.
Ek olarak gorsel adlari (or. b015 b099_2) ya da videodaki anlar (or. 2:36 16:54 ya da 156) verilirse
o anlarda ekrandaki gorseller silinip yeniden cizilir. Ses yeniden okunmaz.
Kullanim: CHANNEL=<kanal> python rerender.py <is_klasoru> [b015 b099_2 2:36 16:54 ...]"""
import os, re, sys
from common import jload, jsave
import variety

TIME = re.compile(r"^\d+(:\d+){0,2}(\.\d+)?$")


def secs(t):
    s = 0.0
    for part in t.split(":"):
        s = s * 60 + float(part)
    return s


def names_at(j, times):
    """Videodaki anlarda ekranda olan gorsellerin adlari (render ile ayni zamanlama)."""
    story, timing = jload(os.path.join(j, "story.json")), jload(os.path.join(j, "timing.json"))
    if not story or not timing:
        sys.exit("iste story.json / timing.json yok")
    d = os.path.join(j, "img")
    durs = variety.beat_durations(timing, len(story["beats"]))
    out = []
    for s in times:
        hits = []
        # kare tablosundaki an bir cekim sinirina denk gelebilir (gecis/yuvarlama): o anin hemen oncesi ve sonrasi da alinir
        for x in (s - 0.4, s, s + 0.6):
            for i, (t0, _) in enumerate(timing["beats"][:len(durs)]):
                if t0 <= x < t0 + durs[i]:
                    fr = variety.beat_frames(d, i)
                    for f, (a, b) in zip(fr, variety.frame_spans(j, i, t0, durs[i], len(fr))):
                        if a <= x < b and os.path.basename(f)[:-4] not in hits:
                            hits.append(os.path.basename(f)[:-4])
        print(f"{int(s // 60)}:{int(s % 60):02d} -> {', '.join(hits) or '(gorsel bulunamadi)'}")
        out += [h for h in hits if h not in out]
    return out


j = sys.argv[1].rstrip("/")
if os.path.exists(os.path.join(j, "uploaded.json")):
    sys.exit("bu video zaten YouTube'a yuklenmis: once hide.py, sonra redo.py kullan")
args = sys.argv[2:]
names = [a for a in args if not TIME.match(a)]
names += names_at(j, [secs(a) for a in args if TIME.match(a)])  # zaman eslemesi silmeden once (timing/img lazim)
for f in ("video.mp4", "final.mp4", "facebook_vertical.mp4", "READY", "DONE"):
    p = os.path.join(j, f)
    if os.path.exists(p):
        os.remove(p)
q = jload(os.path.join(j, "qc.json"), {}) or {}
q.pop("gate2", None); q.pop("final", None)
for name in names:
    name = os.path.basename(name).replace(".jpg", "")
    for ext in (".jpg", ".mp4", ".mp4.task", "_d.png"):
        p = os.path.join(j, "img", name + ext)
        if os.path.exists(p):
            os.remove(p)
    q.get("scenes2", {}).pop(name, None)
    if name.endswith("_a"):  # arsiv fotosu: geri gelmesin, yerine cizim yapilsin
        a = jload(os.path.join(j, "archival.json"), {}) or {}
        a.pop(str(int(name[1:4])), None); jsave(os.path.join(j, "archival.json"), a)
    print("yeniden cizilecek:", name)
jsave(os.path.join(j, "qc.json"), q)
print("yeniden kurgulanacak:", j, "- fabrika 30 dakika icinde baslar")
