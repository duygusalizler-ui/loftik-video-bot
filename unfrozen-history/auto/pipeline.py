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
    return sum(1 for h in hist if h.get("done_ts", 0) > since and not os.path.exists(os.path.join(JOBS, h.get("job", "-"), "hidden.json")))


def open_job():
    j = os.environ.get("UF_JOB")  # fabrika hangi isin ilerletilecegini secebilir (yayin gunu isi yedekten once)
    if j and os.path.isdir(j) and not os.path.exists(os.path.join(j, "DONE")) and not os.path.exists(os.path.join(j, "READY")) \
            and not os.path.exists(os.path.join(j, "FULLMOTION_RUNNING")):
        return j
    for j in sorted(glob.glob(os.path.join(JOBS, "*"))):
        if os.path.isdir(j) and not os.path.exists(os.path.join(j, "DONE")) and not os.path.exists(os.path.join(j, "READY")) \
                and not os.path.exists(os.path.join(j, "FULLMOTION_RUNNING")):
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
        try:
            import archival
            archival.make(job, st)
        except Exception as e:  # arsiv fotograflari zorunlu degil
            log("arsiv fotograflari atlandi:", str(e)[:200])
        import qc as Q
        if (E("QC") or "yes") != "no":
            Q.scenes(job, st)
        try:
            import motion
            motion.make(job, st, tm)  # acilis + kritik sahneler icin hareketli klipler (Wiro); hata uretimi durdurmaz
        except QuotaWait:
            raise  # Wiro bakiyesi bitti: klipsiz devam etme, bekle
        except Exception as e:
            log("hareketli klipler atlandi:", str(e)[:200])
        import render as R, finish as F, upload as U
        # kesin kapi: bitmis videonun her sahnesi kontrol edilir; hatali sahne duzeltilip video yeniden kurgulanir.
        # kontrol temiz gecmeden YouTube/Facebook planlamasi yapilmaz.
        qp = os.path.join(job, "qc.json")
        while True:
            R.make(job, st, tm)
            meta = F.make(job, st, tm)
            g2 = jload(qp, {}).get("gate2", {})
            if (E("QC") or "yes") == "no" or g2.get("clean"):
                break
            rnd, pending = int(g2.get("round", 0)), g2.get("pending")
            bad = Q.gate(job, st, tm, meta["video"], rnd, pending)
            q = jload(qp, {}); g2 = q.setdefault("gate2", {})
            if not bad or rnd >= 3:  # rnd 3 = temiz komsu gorselleri konduktan sonraki kurgu: kontrol edilmis gorseller, kabul
                g2["clean"] = True; jsave(qp, q); break
            checked = set()
            for r in g2.get("rounds", {}).values():
                checked |= {int(k) for k, v in r.get("checked", {}).items() if not v.get("problems")}
            clean = checked - set(bad)
            Q.fix(job, st, bad, min(rnd, 2), clean)
            g2["round"], g2["pending"] = rnd + 1, bad
            jsave(qp, q)
        if not Q.final(job, meta["video"], tm.get("total")):
            raise RuntimeError("teknik son kontrol: siyah/donmus goruntu var, planlama yapilmadi")
        if CH.get("facebook", True) and (E("FACEBOOK") or "yes") != "no":
            try:
                import facebook as FB
                FB.make(job, st, tm, meta)
            except Exception as e:
                log("facebook surumu atlandi:", e)
        plan = jload(os.path.join(job, "plan.json"), {}) or {}
        if plan.get("buffer") and not plan.get("released"):  # yedek video: hazir, kanalin bir sonraki gununde yayina verilecek
            open(os.path.join(job, "READY"), "w").write(time.strftime("%Y-%m-%d %H:%M"))
            log("yedek video hazir, kanalin bir sonraki gununde yayina verilecek:", st["title"])
            try:
                import review
                if not review.send(job):  # kare tablolari Telegram'a (yoksa sadece kisa mesaj)
                    telegram(f"{NAME}: yedek video hazir: {st['title']}")
            except Exception as e:
                log("inceleme tablolari gonderilemedi:", str(e)[:200]); telegram(f"{NAME}: yedek video hazir: {st['title']}")
            return 0
        when = publish_ts(job)
        up = U.make(job, meta, when)
        fb = None
        if CH.get("facebook", True) and (E("FACEBOOK") or "yes") != "no":
            try:
                import fb_upload
                fb = fb_upload.make(job, when)
            except Exception as e:  # facebook hatasi YouTube'u bozmasin; bir sonraki turda tekrar denenir
                log("facebook yukleme hatasi:", str(e)[:300]); telegram(f"{NAME}: Facebook yukleme hatasi: {str(e)[:200]}")
                perm = any(k in str(e).lower() for k in ("permission", "oauth", "access token", "impersonat", "session has expired"))
                if perm:  # anahtar/izin sorunu tekrar denemeyle duzelmez: YouTube'u ve diger isleri bekletme
                    jsave(os.path.join(job, "facebook_skipped.json"), {"error": str(e)[:300], "ts": time.time()})
                    telegram(f"{NAME}: Facebook anahtari/izni eksik, bu video Facebook'a yuklenmedi (YouTube tamam). "
                             "Anahtar duzelince Claude'a yaz, elle yuklenir.")
                elif not jload(os.path.join(job, "facebook_uploaded.json")) and E("FB_PAGE_TOKEN"):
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
    plan = jload(os.path.join(job, "plan.json"), {}) or {}
    if not (plan.get("buffer") and not plan.get("released")):  # yayin gunu uretimi: kareler yine Telegram'a (yayindan once bakilabilsin)
        try:
            import review
            review.send(job, when_text=dt.datetime.fromtimestamp(when).strftime("%d.%m %H:%M") + " (YouTube'a yüklendi, planlı)"
                        if when else "planlandı",
                        extra="Ciddi hata görürsen yayından önce Claude'a yaz: video gizlenip düzeltilir.")
        except Exception as e:
            log("inceleme tablolari gonderilemedi:", str(e)[:200])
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
