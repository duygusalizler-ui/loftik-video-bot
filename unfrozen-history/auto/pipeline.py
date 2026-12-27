"""Bir video, bastan sona: arastirma -> senaryo -> ses -> gorseller -> sahne kontrolu -> kurgu -> bitirme -> son kontrol -> YouTube + Facebook.
Her adim kaldigi yerden devam eder. Kendini toparlama kurallari:
  - bedava gunluk kota bittiyse (QuotaWait): hata sayilmaz, kota yenilenince devam (cikis kodu 75)
  - diger hatalar: sayilir, en az 1 saat beklenip tekrar denenir; 8 basarisizliktan sonra is birakilir ve haber verilir
  - yayin saati gectiyse video ertesi gunun ayni saatine planlanir
Fabrika (factory.py) bunu kanal bazinda calistirir. Tek basina: python pipeline.py [--force]"""
import datetime as dt, glob, os, sys, time, traceback
from common import CH, DATA, E, QuotaWait, jload, jsave, log, telegram

JOBS = os.path.join(DATA, "jobs"); os.makedirs(JOBS, exist_ok=True)
NAME = CH.get("name", "Unfrozen")
MAX_FAILS = int(E("MAX_FAILS") or 8)


def week_count():
    hist = jload(os.path.join(DATA, "history.json"), [])
    since = time.time() - 7 * 86400
    return sum(1 for h in hist if h.get("done_ts", 0) > since)


def open_job():
    for j in sorted(glob.glob(os.path.join(JOBS, "*"))):
        if os.path.isdir(j) and not os.path.exists(os.path.join(j, "DONE")):
            return j
    return None


def publish_ts(job):
    """Planlanan yayin zamani (unix). plan.json yoksa eski PUBLISH_SLOTS mantigi (upload.next_slot) kullanilir."""
    plan = jload(os.path.join(job, "plan.json"))
    if not plan:
        return None
    t = dt.datetime.fromisoformat(plan["publish_at"])
    while t.timestamp() < time.time() + 30 * 60:  # yetismediyse ertesi gun ayni saat
        t += dt.timedelta(days=1)
    if t.isoformat() != plan["publish_at"]:
        log("yayin saati ertelendi:", t.strftime("%d.%m %H:%M")); plan["publish_at"] = t.isoformat(); jsave(os.path.join(job, "plan.json"), plan)
    return t.timestamp()


def main(force=False):
    job = open_job()
    if not job:
        if not force and week_count() >= int(E("VIDEOS_PER_WEEK") or 2):
            log("bu haftanin hedefi tamam, yeni video yok"); return 0
        job = os.path.join(JOBS, dt.datetime.now().strftime("%Y%m%d-%H%M")); os.makedirs(job)
        log("yeni video:", job)
    else:
        log("yarim kalan is devam ediyor:", job)
    fails = jload(os.path.join(job, "fails.json"), 0)
    last = jload(os.path.join(job, "last_fail.json"), 0)
    if fails and time.time() - last < 3600:
        log("son hatadan beri 1 saat gecmedi, bekleniyor"); return 0
    import story as S, voice as V, images as I
    try:
        if (E("RESEARCH") or "yes") != "no":
            import research as RS
            RS.make(job)
        st = S.make(job)
        tm = V.make(job, st)
        I.make(job, st)
        import qc as Q
        if (E("QC") or "yes") != "no":
            Q.scenes(job, st)
        import render as R, finish as F, upload as U
        # kesin kapi: bitmis videonun her sahnesi kontrol edilir; hatali sahne duzeltilip video yeniden kurgulanir.
        # kontrol temiz gecmeden YouTube/Facebook planlamasi yapilmaz.
        qcs = jload(os.path.join(job, "qc.json"), {})
        rnd = int(qcs.get("gate_round", 0))
        while True:
            R.make(job, st, tm)
            meta = F.make(job, st, tm)
            if (E("QC") or "yes") == "no" or qcs.get("gate_clean"):
                break
            bad = Q.gate(job, st, tm, meta["video"], rnd)
            qcs = jload(os.path.join(job, "qc.json"), {})
            if not bad:
                qcs["gate_clean"] = True; jsave(os.path.join(job, "qc.json"), qcs); break
            if rnd >= 3:
                raise RuntimeError(f"son kontrol 4 turda temizlenemedi: sahneler {bad}")
            Q.fix(job, st, bad, rnd)
            rnd += 1
            qcs = jload(os.path.join(job, "qc.json"), {}); qcs["gate_round"] = rnd; jsave(os.path.join(job, "qc.json"), qcs)
        if not Q.final(job, meta["video"], tm.get("total")):
            raise RuntimeError("teknik son kontrol: siyah/donmus goruntu var, planlama yapilmadi")
        if CH.get("facebook", True) and (E("FACEBOOK") or "yes") != "no":
            try:
                import facebook as FB
                FB.make(job, st, tm, meta)
            except Exception as e:
                log("facebook surumu atlandi:", e)
        when = publish_ts(job)
        up = U.make(job, meta, when)
        fb = None
        if CH.get("facebook", True) and (E("FACEBOOK") or "yes") != "no":
            try:
                import fb_upload
                fb = fb_upload.make(job, when)
            except Exception as e:  # facebook hatasi YouTube'u bozmasin; bir sonraki turda tekrar denenir
                log("facebook yukleme hatasi:", str(e)[:300]); telegram(f"{NAME}: Facebook yukleme hatasi: {str(e)[:200]}")
                if not jload(os.path.join(job, "facebook_uploaded.json")) and E("FB_PAGE_TOKEN"):
                    raise
    except QuotaWait as e:
        log("bedava kota bitti, kota yenilenince devam edilecek:", e); return 75
    except Exception as e:
        log("HATA:", e); traceback.print_exc()
        n = fails + 1
        jsave(os.path.join(job, "fails.json"), n); jsave(os.path.join(job, "last_fail.json"), time.time())
        telegram(f"{NAME} hata {n}/{MAX_FAILS} ({os.path.basename(job)}): {str(e)[:300]}")
        if n >= MAX_FAILS:
            open(os.path.join(job, "DONE"), "w").write("failed"); telegram(f"{NAME}: bu video {n} kez basarisiz oldu, birakildi.")
        return 1
    hist = jload(os.path.join(DATA, "history.json"), [])
    hist.append({"topic": st["topic"], "title": st["title"], "job": os.path.basename(job), "done_ts": time.time(),
                 "youtube": (up or {}).get("url"), "facebook": bool(fb)})
    jsave(os.path.join(DATA, "history.json"), hist)
    open(os.path.join(job, "DONE"), "w").write("ok")
    # disk: buyuk ara dosyalari sil (final.mp4 ve reels elle yukleme ihtimaline karsi kalir; 14 gun sonra fabrika siler)
    if (E("KEEP_FILES") or "no") != "yes":
        for f in [x for x in glob.glob(os.path.join(job, "*.mp4")) if os.path.basename(x) not in ("final.mp4", "facebook_reel.mp4")] \
                + glob.glob(os.path.join(job, "voice*")) + glob.glob(os.path.join(job, "img", "*_d.png")):
            try:
                os.remove(f) if os.path.isfile(f) else None
            except Exception:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main(force="--force" in sys.argv))
