"""Tam hareketli video: bir isin TUM AI gorsellerini kendi Runpod GPU makinelerimizde (Wan 2.2, 480p) 5 sn'lik klibe cevirir,
sonra videoyu yeniden kurgulatir. Klip basi ~$0.016 (L40). Arsiv fotograflari (_a) sabit kalir.
Kullanim (arka planda):
  CHANNEL=unfrozen python fullmotion.py <is_klasoru> [--gpus 2] [--all] [--release-today] [--dry]
    varsayilan: ilk 60 sn'deki tum gorseller + sonrasinda insan/hareket olan sahnelerin ana gorseli
    --all : tum gorseller   |   --dry : sadece kac klip olacagini ve tahmini ucreti yazar (makine acmaz)
    --release-today : yedek video BUGUNUN yayin saatine verilir (fabrika bugun yeni video baslatmaz, bu videoyu bitirip yukler)
Kaldigi yerden devam eder: klibi olan gorsel atlanir. Makineler en fazla 6 saat acik kalir, is bitince hepsi kapatilir."""
import datetime as dt, glob, json, os, queue, sys, threading, time
from zoneinfo import ZoneInfo
from common import CH, jload, jsave, log, telegram
import rp_pod as RP
import variety

HOURS = 6


def frames(job, story):
    d = os.path.join(job, "img")
    out = []
    for i in range(len(story["beats"])):
        for f in variety.beat_frames(d, i):
            if not f.endswith("_a.jpg") and os.path.exists(f):
                out.append((i, f))
    return out


import re
LIFE = re.compile(r"\b(man|men|woman|women|child|children|kid|kids|boy|girl|people|crowd|crew|family|teacher|pupils?|students?|figure|figures|"
                  r"rider|driver|musher|doctor|nurse|sailor|soldier|explorer|farmer|mother|father|he|she|they|dogs?|horses?|husk(y|ies)|"
                  r"cattle|pigs?|team|walk\w*|run\w*|pull\w*|climb\w*|carr(y|ies|ying)|rush\w*|fight\w*|struggl\w*|"
                  r"wav(e|es|ing)|storm|blizzard|ship|sled|sledge|wagon|train|fire|flames?|engineers?|players?|typ(es|ing))\b", re.I)


def pick(job, story, all_frames, head=60.0):
    """Hangi gorseller hareketlenecek: ilk 60 sn'deki HER gorsel; sonrasinda her sahnenin sadece ana gorseli ve sadece
    sahnede insan/hayvan/hareket varsa. Manzara, yakin detay ve nesne cekimleri kamera hareketiyle kalir."""
    tm = jload(os.path.join(job, "timing.json"), {}) or {}
    starts = [b[0] for b in tm.get("beats", [])]
    out = []
    for i, f in all_frames:
        t0 = starts[i] if i < len(starts) else 9999
        main = os.path.basename(f) == f"b{i:03d}.jpg"
        if t0 < head or (main and LIFE.search(story["beats"][i].get("scene", ""))):
            out.append((i, f))
    return out


def prompt_for(job, story, i):
    import motion
    from common import look
    b = story["beats"][i]
    body = motion.MOTION
    if look(job) == "puppet":
        body = body.replace("Every person keeps a blank smooth faceless mannequin head: no eyes, no mouth, no face ever appears. ",
                            "Every person stays a hand-carved painted wooden puppet with the same carved wooden face; never real human skin. ")
        neg = "real human skin, realistic human face, morphing, distortion, extra limbs, text, letters, watermark, fast motion"
        body = "Stop-motion puppet animation: slow, slightly stepped handmade movement. " + body
    else:
        neg = "face, eyes, mouth, human face, morphing, distortion, extra limbs, text, letters, watermark, fast motion"
    return (body + b["scene"][:700])[:1800], neg


def open_pods(n):
    pods = []
    for _ in range(n):
        for cloud in ("COMMUNITY", "SECURE"):
            ok = False
            for g in RP.FALLBACK:
                try:
                    pid = RP.start_pod(g, cloud, hours=HOURS, name="fabrika-fullmotion")
                except RuntimeError as e:
                    if " 402" in str(e):
                        raise
                    continue
                pods.append({"id": pid, "gpu": g, "cloud": cloud, "t0": time.time()})
                log(f"makine acildi: {pid} {g} {cloud}")
                ok = True
                break
            if ok:
                break
    return pods


def wait_ready(pods, limit=75 * 60):
    t0 = time.time()
    ready, dead = [], []
    while pods and time.time() - t0 < limit:
        for p in list(pods):
            try:
                st = RP.pod_get(p["id"]).get("status")
            except Exception:
                st = None
            if st in ("EXITED", "ERROR", "TERMINATED"):
                pods.remove(p); dead.append(p); continue
            m = RP.models_ready(p["id"])
            if m is not None and not any(m.values()):
                try:
                    p["rate"] = float(RP.pod_get(p["id"]).get("cost") or 0.5)
                except Exception:
                    p["rate"] = 0.5
                pods.remove(p); ready.append(p)
                log(f"makine hazir: {p['id']} ({int((time.time() - p['t0']) / 60)} dk)")
        if pods:
            time.sleep(45)
    return ready, dead + pods


def kill(pods):
    for p in pods:
        try:
            RP.api("DELETE", f"/pods/{p['id']}")
        except Exception as e:
            log("makine kapatilamadi:", p["id"], str(e)[:120])


def rerender(job, release_today):
    for f in ("video.mp4", "final.mp4", "facebook_vertical.mp4", "READY", "DONE"):
        p = os.path.join(job, f)
        if os.path.exists(p):
            os.remove(p)
    q = jload(os.path.join(job, "qc.json"), {}) or {}
    q.pop("gate2", None); q.pop("final", None)
    jsave(os.path.join(job, "qc.json"), q)
    if release_today:
        tz = ZoneInfo(CH.get("tz") or "Europe/Istanbul")
        now = dt.datetime.now(tz)
        ph, pm = map(int, CH.get("publish", "22:00").split(":"))
        pl = jload(os.path.join(job, "plan.json"), {}) or {}
        pl.update(publish_at=now.replace(hour=ph, minute=pm, second=0, microsecond=0).isoformat(), released=True,
                  slot_day=now.strftime("%Y%m%d"))
        jsave(os.path.join(job, "plan.json"), pl)


def main():
    job = sys.argv[1].rstrip("/")
    n = int(sys.argv[sys.argv.index("--gpus") + 1]) if "--gpus" in sys.argv else 2
    release_today = "--release-today" in sys.argv
    story = jload(os.path.join(job, "story.json"))
    if not story:
        sys.exit("story.json yok")
    if os.path.exists(os.path.join(job, "uploaded.json")):
        sys.exit("bu video zaten yuklenmis")
    if release_today and "--dry" not in sys.argv:  # fabrika bu sirada bugune yeni video baslatmasin: is simdiden bugunun yayinina verilir (READY de kalkar)
        rerender(job, True)
        open(os.path.join(job, "FULLMOTION_RUNNING"), "w").write(str(time.time()))
    fr = frames(job, story) if "--all" in sys.argv else pick(job, story, frames(job, story))
    todo = [(i, f) for i, f in fr if not os.path.exists(f[:-4] + ".mp4")]
    log(f"tam hareket: {len(todo)} klip uretilecek (toplam {len(frames(job, story))} gorselden), {n} makine")
    if "--dry" in sys.argv:
        print(f"{len(todo)} klip, tahmini ~${len(todo) * 0.013 + n * 0.25:.2f} (klip ~$0.013 + makine acilisi ~$0.25/makine)")
        return
    telegram(f"🎬 Tam hareketli video basladi: {len(todo)} klip, {n} GPU makinesi. Bitince Telegram'a haber gelir.")
    pods = open_pods(n)
    if not pods:
        telegram("Tam hareket: hicbir GPU makinesi acilamadi, video eski haliyle kalacak.")
        return finish(job, release_today, 0, 0.0, [])
    ready, bad = wait_ready(list(pods))
    kill(bad)
    if not ready:
        telegram("Tam hareket: makineler hazir olmadi, video eski haliyle kalacak.")
        return finish(job, release_today, 0, 0.0, pods)
    q = queue.Queue()
    for t in todo:
        q.put(t)
    done, fail, lock = [0], [], threading.Lock()
    t_start = time.time()

    def worker(p):
        while True:
            try:
                i, f = q.get_nowait()
            except queue.Empty:
                return
            pr, neg = prompt_for(job, story, i)
            tmp = f[:-4] + ".fm.mp4"
            try:
                RP.clip(p["id"], f, pr, tmp, 832, 480, 65, neg)  # 65 kare = ~4 sn (cekimler 2-4 sn): 5 sn klibe gore ~%20 daha ucuz
                os.replace(tmp, f[:-4] + ".mp4")
                with lock:
                    done[0] += 1
                    if done[0] % 50 == 0:
                        el = (time.time() - t_start) / 60
                        log(f"tam hareket: {done[0]}/{len(todo)} klip ({el:.0f} dk)")
                        telegram(f"Tam hareket: {done[0]}/{len(todo)} klip hazir ({el:.0f} dk)")
            except Exception as e:
                log(f"klip hatasi {os.path.basename(f)}: {str(e)[:150]}")
                with lock:
                    fail.append(f)
                if "Connection" in str(e) or "proxy" in str(e).lower():
                    time.sleep(30)

    th = [threading.Thread(target=worker, args=(p,), daemon=True) for p in ready]
    for t in th:
        t.start()
    for t in th:
        t.join()
    kill(ready)
    cost = sum((time.time() - p["t0"]) / 3600 * p.get("rate", 0.5) for p in ready) + 0.15 * len(bad)
    finish(job, release_today, done[0], cost, fail)


def finish(job, release_today, n, cost, fail):
    if os.path.exists(os.path.join(job, "FULLMOTION_RUNNING")):
        os.remove(os.path.join(job, "FULLMOTION_RUNNING"))
    if not release_today:
        rerender(job, False)
    m = jload(os.path.join(job, "motion.json"), {}) or {}
    m["done"] = True; m["fullmotion"] = {"clips": n, "failed": len(fail), "cost_est": round(cost, 2)}
    jsave(os.path.join(job, "motion.json"), m)
    msg = (f"🎬 Tam hareket bitti: {n} klip uretildi, {len(fail)} hata (o sahneler eski haliyle kalir). Tahmini maliyet ~${cost:.2f}. "
           "Fabrika videoyu simdi yeniden kurguluyor; bitince kareler Telegram'a gelir.")
    log(msg); telegram(msg)


if __name__ == "__main__":
    main()
