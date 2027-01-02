"""Kanal fabrikasi - zamanlayici. Cron her 30 dakikada bir calistirir (run.sh). Kurallar:
  - Her kanal channels/<id>.json: hangi gunler (days), uretim baslangici (start, or. 07:00), yayin saati (publish, or. 22:00), saat dilimi.
  - Ayni anda tek video uretilir (sunucu ve kripto botu yorulmasin). Yarim is varsa once o bitirilir.
  - Kanalin gunu geldiyse ve saat >= start ise o gun icin yeni video baslar; yayin o gunun publish saatine planlanir
    (yetismezse pipeline ertesi gunun ayni saatine kaydirir).
  - Haftada en fazla max_per_week (varsayilan 2) video: seri uretim yok.
  - Yedek video (buffer, varsayilan 1): kanal gunu disinda bir video onceden hazirlanir (READY). Kanal gunu gelince once hazir
    yedek yayina verilir (hata/kota olsa bile yayin kacmaz), sonra yerine yenisi uretilir. Yedek isler sadece 07:00-12:00 arasi
    baslar ki ertesi sabahki uretime yetissin.
  - 3 gunden eski (disk 3 GB altina inerse hemen) bitmis islerin buyuk video dosyalari silinir (disk dolmasin).
Kullanim: python factory.py                 (bir tur)
          python factory.py status          (kanallarin durumu)
          python factory.py now <kanal>     (sirayi beklemeden bugun icin video baslat; yayin bugun/yarin publish saatinde)
          python factory.py buffer <kanal>  (simdi yedek video uret: yuklenmez, izlenebilir; kanalin bir sonraki gununde yayina girer)"""
import shutil
import datetime as dt, glob, json, os, subprocess, sys, time
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
DAYS = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}


def log(*a):
    print(time.strftime("[%Y-%m-%d %H:%M:%S]"), "[fabrika]", *a, flush=True)


def channels():
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "channels", "*.json"))):
        c = json.load(open(p, encoding="utf-8"))
        if c.get("enabled", True):
            c["_data"] = os.path.expanduser(c.get("data_dir") or f"~/factory-data/{c['id']}")
            out.append(c)
    return out


def jobs(c):
    return sorted(j for j in glob.glob(os.path.join(c["_data"], "jobs", "*")) if os.path.isdir(j))


def open_job(c):
    return next((j for j in jobs(c) if not os.path.exists(os.path.join(j, "DONE")) and not os.path.exists(os.path.join(j, "READY"))), None)


def ready_job(c):
    return next((j for j in jobs(c) if os.path.exists(os.path.join(j, "READY")) and not os.path.exists(os.path.join(j, "DONE"))
                 and not os.path.exists(os.path.join(j, "HOLD"))), None)  # HOLD: elle bekletilen video, yayina verilmez


def plan(j):
    try:
        return json.load(open(os.path.join(j, "plan.json")))
    except Exception:
        return {}


def slot_taken(c, today):
    """Bugunun yayin hakki kullanildi mi (yeni uretim ya da yedekten yayin)."""
    for j in jobs(c):
        p = plan(j)
        if p.get("slot_day") == today or (os.path.basename(j).startswith(today) and not p.get("buffer")):
            return True
    return False


def week_count(c):
    try:
        hist = json.load(open(os.path.join(c["_data"], "history.json"), encoding="utf-8"))
    except Exception:
        hist = []
    # yayindan cekilen (hide.py) videolar haftalik hakki yemez
    return sum(1 for h in hist if h.get("done_ts", 0) > time.time() - 7 * 86400
               and not os.path.exists(os.path.join(c["_data"], "jobs", h.get("job", "-"), "hidden.json")))


def open_jobs(c):
    return [j for j in jobs(c) if not os.path.exists(os.path.join(j, "DONE")) and not os.path.exists(os.path.join(j, "READY"))
            and not os.path.exists(os.path.join(j, "FULLMOTION_RUNNING")) and not os.path.exists(os.path.join(j, "HOLD"))]  # klipleri GPU'da uretiliyor: bitene kadar dokunma


def is_slot(j):
    """Yayin gunu isi (yeni uretim ya da yayina verilmis yedek): yedek uretiminden once gelir."""
    p = plan(j)
    return not p.get("buffer") or p.get("released")


def next_release(c):
    """Kanalin bir sonraki yayin gununun baslangici (siralama icin)."""
    tz = ZoneInfo(c.get("tz") or "Europe/Istanbul")
    now = dt.datetime.now(tz)
    days = [DAYS[d.upper()[:3]] for d in c.get("days", [])] or [0]
    sh, sm = map(int, c.get("start", "07:00").split(":"))
    for k in range(0, 8):
        d = (now + dt.timedelta(days=k)).replace(hour=sh, minute=sm, second=0, microsecond=0)
        if d.weekday() in days and d > now:
            return d
    return now + dt.timedelta(days=7)


def run(c, args=(), job=None):
    env = dict(os.environ, CHANNEL=c["id"], UF_DATA=c["_data"])
    if job:
        env["UF_JOB"] = job
    os.makedirs(c["_data"], exist_ok=True)
    log(f"{c['name']}: uretim adimi calisiyor")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline.py"), "--force", *args], env=env, cwd=ROOT)
    log(f"{c['name']}: adim bitti (kod {r.returncode})")
    return r.returncode


def cleanup(c, days=3):
    """Yuklenmis (DONE) islerin buyuk video dosyalarini sil. Disk 3 GB'in altina inerse beklemeden sil."""
    try:
        if shutil.disk_usage("/").free < 3 * 1024 ** 3:
            days = 0
    except Exception:
        pass
    freed = 0
    for j in jobs(c):
        d = os.path.join(j, "DONE")
        if os.path.exists(d) and time.time() - os.path.getmtime(d) > days * 86400:
            for f in glob.glob(os.path.join(j, "*.mp4")) + glob.glob(os.path.join(j, "img", "*.mp4")):
                try:
                    freed += os.path.getsize(f)
                    os.remove(f)
                except Exception:
                    pass
        elif os.path.exists(os.path.join(j, "READY")) and days == 0:
            # disk dar: hazir bekleyen videonun ara dosyalari (derinlik haritalari render'da yeniden uretilir; final.mp4 ve klipler kalir)
            for f in glob.glob(os.path.join(j, "img", "*_d.png")) + [os.path.join(j, "video.mp4")]:
                try:
                    if os.path.exists(f):
                        freed += os.path.getsize(f)
                        os.remove(f)
                except Exception:
                    pass
    if freed > 100 * 1024 ** 2:
        log(f"{c['name']}: disk temizligi, {freed / 1024 ** 3:.1f} GB bosaldi")


def new_job(c, now, buffer=False):
    ph, pm = map(int, c.get("publish", "22:00").split(":"))
    job = os.path.join(c["_data"], "jobs", now.strftime("%Y%m%d-%H%M"))
    os.makedirs(job, exist_ok=True)
    when = now.replace(hour=ph, minute=pm, second=0, microsecond=0)
    p = {"channel": c["id"], "publish_at": when.isoformat(), "created": now.isoformat(), "slot_day": now.strftime("%Y%m%d")}
    if buffer:
        p = {"channel": c["id"], "publish_at": None, "created": now.isoformat(), "buffer": True}
    json.dump(p, open(os.path.join(job, "plan.json"), "w"))
    log(f"{c['name']}: " + ("yedek video uretimi basladi (kanalin bir sonraki gununde yayina girecek)" if buffer else
                            f"yeni video basladi, yayin {when.strftime('%d.%m %H:%M')} (yetismezse ertesi gun ayni saat)"))
    return job


def release(c, j, now):
    """Hazir yedek videoyu bugunun yayin saatine planla ve yukle."""
    ph, pm = map(int, c.get("publish", "22:00").split(":"))
    p = plan(j)
    p.update(publish_at=now.replace(hour=ph, minute=pm, second=0, microsecond=0).isoformat(), released=True, slot_day=now.strftime("%Y%m%d"))
    json.dump(p, open(os.path.join(j, "plan.json"), "w"))
    os.remove(os.path.join(j, "READY"))
    log(f"{c['name']}: hazir yedek video bugun {ph:02d}:{pm:02d} yayinina veriliyor ({os.path.basename(j)})")


def tick():
    chs = channels()
    for c in chs:
        cleanup(c)
    # 1) yarim kalan yayin gunu isi varsa once onu ilerlet (tek is)
    for c in chs:
        j = next((x for x in open_jobs(c) if is_slot(x)), None)
        if j:
            return run(c, job=j)
    # 2) bugun sirasi gelen kanal var mi
    for c in chs:
        tz = ZoneInfo(c.get("tz") or "Europe/Istanbul")
        now = dt.datetime.now(tz)
        if now.weekday() not in [DAYS[d.upper()[:3]] for d in c.get("days", [])]:
            continue
        sh, sm = map(int, c.get("start", "07:00").split(":"))
        if now < now.replace(hour=sh, minute=sm, second=0, microsecond=0):
            continue
        today = now.strftime("%Y%m%d")
        if slot_taken(c, today):
            continue  # bugunun videosu zaten basladi/bitti/yedekten verildi
        if week_count(c) >= int(c.get("max_per_week", 2)):
            log(f"{c['name']}: bu haftanin sinirina ulasildi"); continue
        r = ready_job(c)
        if r:
            release(c, r, now); j = r
        else:
            j = new_job(c, now)
        return run(c, job=j)  # gunde tek kanal
    # 3) yedekler: hazir yedegi OLMAYAN kanallar, bir sonraki yayin gunu en yakin olandan baslayarak once gelir.
    #    Boylece her kanalin yayindan gunler once hazir, Telegram'dan kontrol edilmis bir videosu olur
    #    (bir kanalin birikmis yedek isleri digerinin yedegini geciktirmez).
    need = sorted((next_release(c), n, c) for n, c in enumerate(chs) if int(c.get("buffer", 1)) >= 1 and not ready_job(c))
    for _, _, c in need:
        j = next(iter(open_jobs(c)), None)
        if j:
            return run(c, job=j)
        tz = ZoneInfo(c.get("tz") or "Europe/Istanbul")
        now = dt.datetime.now(tz)
        sh, sm = map(int, c.get("start", "07:00").split(":"))
        if now.replace(hour=sh, minute=sm, second=0, microsecond=0) <= now < now.replace(hour=12, minute=0, second=0, microsecond=0):
            return run(c, job=new_job(c, now, buffer=True))
    # 4) kalan yarim isler (hazir yedegi olan kanalin sonraki yedekleri: or. yeniden yapilan videolar)
    for c in chs:
        j = next(iter(open_jobs(c)), None)
        if j:
            return run(c, job=j)
    log("bekleyen is yok")
    return 0


def comments():
    """Yayina giren videolara tartisma yorumu + haftalik topluluk gonderisi (uretimden bagimsiz, ayri kilitle her 15 dk)."""
    for c in channels():
        for j in jobs(c):
            if os.path.exists(os.path.join(j, "uploaded.json")) and not os.path.exists(os.path.join(j, "comment.json")) \
                    and not os.path.exists(os.path.join(j, "hidden.json")):
                env = dict(os.environ, CHANNEL=c["id"], UF_DATA=c["_data"])
                subprocess.run([sys.executable, os.path.join(ROOT, "community.py"), j], env=env, cwd=ROOT)
        # haftalik topluluk gonderisi (kanal basina haftada 1, post_day gunu post_time saatinden sonra)
        env = dict(os.environ, CHANNEL=c["id"], UF_DATA=c["_data"])
        subprocess.run([sys.executable, os.path.join(ROOT, "social.py")], env=env, cwd=ROOT)


def status():
    for c in channels():
        j = open_job(c)
        print(f"== {c['name']} ({c['id']}) gunler={','.join(c.get('days', []))} baslangic={c.get('start')} yayin={c.get('publish')}"
              f" bu hafta={week_count(c)}/{c.get('max_per_week', 2)}")
        print("   yarim is:", j or "yok")
        for x in jobs(c)[-5:]:
            st = "BEKLETILIYOR" if os.path.exists(os.path.join(x, "HOLD")) and not os.path.exists(os.path.join(x, "DONE")) else \
                open(os.path.join(x, "DONE")).read().strip() if os.path.exists(os.path.join(x, "DONE")) else \
                ("YEDEK HAZIR" if os.path.exists(os.path.join(x, "READY")) else ("yedek uretiliyor" if plan(x).get("buffer") else "devam ediyor"))
            pa = (plan(x).get("publish_at") or "-")[:16]
            print(f"   {os.path.basename(x)}  {st:12}  yayin {pa}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "status":
        status()
    elif len(sys.argv) > 1 and sys.argv[1] == "comments":
        comments()
    elif len(sys.argv) > 2 and sys.argv[1] == "buffer":
        c = next(x for x in channels() if x["id"] == sys.argv[2])
        if open_job(c) or ready_job(c):
            print("bu kanalin zaten yarim/hazir isi var:", open_job(c) or ready_job(c))
        else:
            j = new_job(c, dt.datetime.now(ZoneInfo(c.get("tz") or "Europe/Istanbul")), buffer=True)
            print("yedek video isi olusturuldu (yuklenmez, kanalin bir sonraki gununde yayina verilir):", j)
            print("fabrika 30 dakika icinde uretime baslar; bitince video:", os.path.join(j, "final.mp4"))
    elif len(sys.argv) > 2 and sys.argv[1] == "now":
        c = next(x for x in channels() if x["id"] == sys.argv[2])
        if open_job(c):
            print("bu kanalin zaten yarim isi var:", open_job(c))
        else:
            new_job(c, dt.datetime.now(ZoneInfo(c.get("tz") or "Europe/Istanbul")))
            print("is olusturuldu; fabrika 30 dakika icinde uretime baslar (log'u izle)")
    else:
        sys.exit(tick())
