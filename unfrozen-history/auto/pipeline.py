"""Tek komutla bir video: senaryo -> ses -> gorseller -> render -> bitirme -> YouTube. Her adim kaldigi yerden devam eder.
Gunluk cron ile calisir: yarim kalan is varsa onu bitirir; yoksa haftalik hedefin (VIDEOS_PER_WEEK) altindaysa yeni video baslatir."""
import datetime as dt, glob, os, sys, time, traceback
from common import DATA, E, jload, jsave, log, telegram

JOBS = os.path.join(DATA, "jobs"); os.makedirs(JOBS, exist_ok=True)


def week_count():
    hist = jload(os.path.join(DATA, "history.json"), [])
    since = time.time() - 7 * 86400
    return sum(1 for h in hist if h.get("done_ts", 0) > since)


def open_job():
    for j in sorted(glob.glob(os.path.join(JOBS, "*"))):
        if not os.path.exists(os.path.join(j, "DONE")):
            return j
    return None


def main(force=False):
    job = open_job()
    if not job:
        if not force and week_count() >= int(E("VIDEOS_PER_WEEK") or 2):
            log("bu haftanin hedefi tamam, yeni video yok"); return 0
        job = os.path.join(JOBS, dt.datetime.now().strftime("%Y%m%d-%H%M")); os.makedirs(job)
        log("yeni video:", job)
    else:
        log("yarim kalan is devam ediyor:", job)
    import story as S, voice as V, images as I
    try:
        st = S.make(job)
        tm = V.make(job, st)
        I.make(job, st)
        import render as R, finish as F, upload as U
        R.make(job, st, tm)
        meta = F.make(job, st, tm)
        if (E("FACEBOOK") or "yes") != "no":
            try:
                import facebook as FB
                FB.make(job, st, tm, meta)
            except Exception as e:
                log("facebook surumu atlandi:", e)
        up = U.make(job, meta)
    except I.QuotaDone:
        log("gorsel kotasi bitti; yarin devam"); return 75
    except Exception as e:
        log("HATA:", e); traceback.print_exc()
        telegram(f"Unfrozen hata ({os.path.basename(job)}): {str(e)[:300]}")
        n = jload(os.path.join(job, "fails.json"), 0) + 1
        jsave(os.path.join(job, "fails.json"), n)
        if n >= 3:  # ayni is 3 kez patlarsa birak, yenisine gec
            open(os.path.join(job, "DONE"), "w").write("failed"); telegram("Unfrozen: bu video 3 kez basarisiz oldu, atlandi.")
        return 1
    hist = jload(os.path.join(DATA, "history.json"), [])
    hist.append({"topic": st["topic"], "title": st["title"], "job": os.path.basename(job), "done_ts": time.time(), "youtube": (up or {}).get("url")})
    jsave(os.path.join(DATA, "history.json"), hist)
    open(os.path.join(job, "DONE"), "w").write("ok")
    # disk: yuklendiyse buyuk dosyalari sil (meta, metin, kapak kalir)
    # final.mp4 ve facebook_reel.mp4 elle Facebook'a yuklenecegi icin kalir
    if up and (E("KEEP_FILES") or "no") != "yes":
        keep = {"final.mp4", "facebook_reel.mp4"} if (E("FACEBOOK") or "yes") != "no" else set()
        for f in [x for x in glob.glob(os.path.join(job, "*.mp4")) if os.path.basename(x) not in keep] + glob.glob(os.path.join(job, "voice*")) + glob.glob(os.path.join(job, "img", "*_d.png")):
            try:
                os.remove(f) if os.path.isfile(f) else None
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main(force="--force" in sys.argv))
