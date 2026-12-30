"""Bitmis bir videoyu duzeltilmis olarak yeniden kur: eski isin senaryosu, gorselleri, klipleri ve arsiv fotolari kopyalanir;
verilen saniyelerde ekranda olan gorseller silinip yeniden cizilir. Yeni is YEDEK olarak uretilir (yuklenmez, READY);
kanalin bir sonraki gununde yayina girer. Eski video hide.py ile ayrica yayindan cekilmelidir.
Kullanim: CHANNEL=unfrozen python redo.py <eski_is_klasoru> <saniye> [<saniye> ...]"""
import datetime as dt, glob, json, os, shutil, sys
from zoneinfo import ZoneInfo
from common import CH, DATA, jload, jsave
import variety

KEEP = ("research.json", "story.json", "recipe.json", "visual_bible.json", "archival.json", "motion.json", "facts.json")


def main():
    old, secs = sys.argv[1].rstrip("/"), [float(x) for x in sys.argv[2:]]
    story, timing = jload(os.path.join(old, "story.json")), jload(os.path.join(old, "timing.json"))
    if not story or not timing:
        sys.exit("eski iste story.json / timing.json yok")
    now = dt.datetime.now(ZoneInfo(CH.get("tz") or "Europe/Istanbul"))
    final = os.path.join(DATA, "jobs", now.strftime("%Y%m%d-%H%M"))
    new = os.path.join(DATA, "redo_tmp")  # fabrika yarim isi gormesin: hazir olunca jobs/ altina tasinir
    shutil.rmtree(new, ignore_errors=True)
    os.makedirs(os.path.join(new, "img"), exist_ok=True)
    for f in KEEP:
        if os.path.exists(os.path.join(old, f)):
            shutil.copy(os.path.join(old, f), new)
    for f in glob.glob(os.path.join(old, "img", "*")):
        if os.path.isfile(f) and not f.endswith("_d.png"):
            shutil.copy(f, os.path.join(new, "img"))
    # eski isin dosyalari silinmisse (disk temizligi) ya da eski sistemle klipsiz yapildiysa: klip ve arsiv adimlari bastan calissin
    have = set(os.listdir(os.path.join(new, "img")))
    m = jload(os.path.join(new, "motion.json"), {}) or {}
    if not m.get("clips") or any(v.get("ok") and k[:-4] + ".mp4" not in have for k, v in m.get("clips", {}).items()):
        if os.path.exists(os.path.join(new, "motion.json")):
            os.remove(os.path.join(new, "motion.json")); print("klipler yeniden uretilecek")
    a = jload(os.path.join(new, "archival.json"), {}) or {}
    if a and not any(f.endswith("_a.jpg") for f in have):
        os.remove(os.path.join(new, "archival.json")); print("arsiv fotolari yeniden aranacak")
    # verilen anlarda ekrandaki gorseller (eski zamanlamaya gore)
    d_old = os.path.join(old, "img")
    durs = variety.beat_durations(timing, len(story["beats"]))
    bad = set()
    for s in secs:
        for i, (t0, _) in enumerate(timing["beats"][:len(durs)]):
            if t0 <= s < t0 + durs[i]:
                fr = variety.beat_frames(d_old, i)
                for f, (a, b) in zip(fr, variety.frame_spans(old, i, t0, durs[i], len(fr))):
                    if a <= s < b:
                        bad.add(os.path.basename(f))
    q = jload(os.path.join(old, "qc.json"), {}) or {}
    q.pop("gate2", None); q.pop("final", None)
    for name in sorted(bad):
        for ext in (".jpg", ".mp4", ".mp4.task"):
            p = os.path.join(new, "img", name[:-4] + ext)
            if os.path.exists(p):
                os.remove(p)
        q.get("scenes2", {}).pop(name[:-4], None)
        if name.endswith("_a.jpg"):  # arsiv fotosu: geri gelmesin
            a = jload(os.path.join(new, "archival.json"), {}) or {}
            a.pop(str(int(name[1:4])), None); jsave(os.path.join(new, "archival.json"), a)
    jsave(os.path.join(new, "qc.json"), q)
    json.dump({"channel": CH.get("id"), "publish_at": None, "created": now.isoformat(), "buffer": True, "redo_of": os.path.basename(old)},
              open(os.path.join(new, "plan.json"), "w"))
    os.replace(new, final); new = final
    print("yeni is:", new)
    print("yeniden cizilecek gorseller:", ", ".join(sorted(bad)) or "(yok)")
    print("fabrika 30 dakika icinde uretime baslar (ses yeniden okunur, kurgu ve kalite kontrol bastan); bitince YEDEK HAZIR olur")


if __name__ == "__main__":
    main()
