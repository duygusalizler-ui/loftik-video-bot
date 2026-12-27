"""Kanal fabrikasi - zamanlayici. Cron her 30 dakikada bir calistirir (run.sh). Kurallar:
  - Her kanal channels/<id>.json: hangi gunler (days), uretim baslangici (start, or. 07:00), yayin saati (publish, or. 22:00), saat dilimi.
  - Ayni anda tek video uretilir (sunucu ve kripto botu yorulmasin). Yarim is varsa once o bitirilir.
  - Kanalin gunu geldiyse ve saat >= start ise o gun icin yeni video baslar; yayin o gunun publish saatine planlanir
    (yetismezse pipeline ertesi gunun ayni saatine kaydirir).
  - Haftada en fazla max_per_week (varsayilan 2) video: seri uretim yok.
  - 14 gunden eski bitmis islerin buyuk video dosyalari silinir (disk dolmasin).
Kullanim: python factory.py                 (bir tur)
          python factory.py status          (kanallarin durumu)
          python factory.py now <kanal>     (sirayi beklemeden bugun icin video baslat; yayin bugun/yarin publish saatinde)"""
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
    return next((j for j in jobs(c) if not os.path.exists(os.path.join(j, "DONE"))), None)


def week_count(c):
    try:
        hist = json.load(open(os.path.join(c["_data"], "history.json"), encoding="utf-8"))
    except Exception:
        hist = []
    return sum(1 for h in hist if h.get("done_ts", 0) > time.time() - 7 * 86400)


def run(c, args=()):
    env = dict(os.environ, CHANNEL=c["id"], UF_DATA=c["_data"])
    os.makedirs(c["_data"], exist_ok=True)
    log(f"{c['name']}: uretim adimi calisiyor")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "pipeline.py"), "--force", *args], env=env, cwd=ROOT)
    log(f"{c['name']}: adim bitti (kod {r.returncode})")
    return r.returncode


def cleanup(c, days=14):
    for j in jobs(c):
        d = os.path.join(j, "DONE")
        if os.path.exists(d) and time.time() - os.path.getmtime(d) > days * 86400:
            for f in glob.glob(os.path.join(j, "*.mp4")):
                try:
                    os.remove(f)
                except Exception:
                    pass


def new_job(c, now):
    ph, pm = map(int, c.get("publish", "22:00").split(":"))
    job = os.path.join(c["_data"], "jobs", now.strftime("%Y%m%d-%H%M"))
    os.makedirs(job, exist_ok=True)
    when = now.replace(hour=ph, minute=pm, second=0, microsecond=0)
    json.dump({"channel": c["id"], "publish_at": when.isoformat(), "created": now.isoformat()}, open(os.path.join(job, "plan.json"), "w"))
    log(f"{c['name']}: yeni video basladi, yayin {when.strftime('%d.%m %H:%M')} (yetismezse ertesi gun ayni saat)")
    return job


def tick():
    chs = channels()
    for c in chs:
        cleanup(c)
    # 1) yarim kalan is varsa once onu ilerlet (tek is)
    for c in chs:
        j = open_job(c)
        if j:
            return run(c)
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
        if any(os.path.basename(j).startswith(today) for j in jobs(c)):
            continue  # bugunun videosu zaten basladi/bitti
        if week_count(c) >= int(c.get("max_per_week", 2)):
            log(f"{c['name']}: bu haftanin sinirina ulasildi"); continue
        new_job(c, now)
        return run(c)  # gunde tek kanal
    log("bekleyen is yok")
    return 0


def comments():
    """Yayina giren videolara tartisma yorumu (uretimden bagimsiz, ayri kilitle her 15 dk)."""
    for c in channels():
        for j in jobs(c):
            if os.path.exists(os.path.join(j, "uploaded.json")) and not os.path.exists(os.path.join(j, "comment.json")):
                env = dict(os.environ, CHANNEL=c["id"], UF_DATA=c["_data"])
                subprocess.run([sys.executable, os.path.join(ROOT, "community.py"), j], env=env, cwd=ROOT)


def status():
    for c in channels():
        j = open_job(c)
        print(f"== {c['name']} ({c['id']}) gunler={','.join(c.get('days', []))} baslangic={c.get('start')} yayin={c.get('publish')}"
              f" bu hafta={week_count(c)}/{c.get('max_per_week', 2)}")
        print("   yarim is:", j or "yok")
        for x in jobs(c)[-5:]:
            st = open(os.path.join(x, "DONE")).read().strip() if os.path.exists(os.path.join(x, "DONE")) else "devam ediyor"
            plan = os.path.join(x, "plan.json")
            pa = json.load(open(plan)).get("publish_at", "")[:16] if os.path.exists(plan) else ""
            print(f"   {os.path.basename(x)}  {st:12}  yayin {pa}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "status":
        status()
    elif len(sys.argv) > 1 and sys.argv[1] == "comments":
        comments()
    elif len(sys.argv) > 2 and sys.argv[1] == "now":
        c = next(x for x in channels() if x["id"] == sys.argv[2])
        if open_job(c):
            print("bu kanalin zaten yarim isi var:", open_job(c))
        else:
            new_job(c, dt.datetime.now(ZoneInfo(c.get("tz") or "Europe/Istanbul")))
            print("is olusturuldu; fabrika 30 dakika icinde uretime baslar (log'u izle)")
    else:
        sys.exit(tick())
