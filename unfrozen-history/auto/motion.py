"""Hareketli klipler: acilisin ilk saniyeleri + hikayenin en kritik birkac sahnesi icin, zaten uretilmis (kalite kontrolden gecmis)
gorsel BASLANGIC KARESI olarak Wiro uzerinden bir goruntuden-videoya modeline verilir (Kling). Tarz ayni kalir, sahne hafif gercekci hareket eder.
Her klip kontrol edilir (gercek yuz, bozuk vucut, glitch): sorunluysa silinir, o cekim normal hareketli resim olarak kalir. Hata/bakiye
bitmesi uretimi DURDURMAZ, sadece klip eklenmez.
Kanal ayari "motion": {"model": "klingai/kling-v2-5-turbo", "mode": "std", "opening_sec": 12, "key_scenes": 3, "max_clips": 8}
Cikti: <is>/img/<gorsel>.mp4 (gorselin yaninda), <is>/motion.json
Deneme: python motion.py probe   (ornek gorselden 1 klip uretir, gercek fiyati yazar -> ~/samples/)"""
import glob, hashlib, hmac, json, os, re, subprocess, sys, time
from common import CH, E, gemini, jload, jsave, log
import variety

CFG = {"model": "klingai/kling-v2-5-turbo", "mode": "std", "opening_sec": 12, "key_scenes": 3, "max_clips": 8, **(CH.get("motion") or {})}
MOTION = ("Subtle, slow, realistic cinematic motion. Gentle slow camera push-in. Natural movement only: drifting snow or dust, breath vapour, "
          "cloth and fur moving in the wind, flickering lamp light, slow waves. Every person keeps a blank smooth faceless mannequin head: "
          "no eyes, no mouth, no face ever appears. Keep the exact art style, colours and composition of the image. No text, no new objects. Scene: ")
NEG = "face, eyes, mouth, human face, text, letters, logo, watermark, morphing, distortion, extra limbs, fast motion, camera shake, cartoon"
KEY = """You pick the {k} most dramatic, visual moments of a documentary for short animated clips (not the opening).
Numbered narration lines follow. Pick moments with strong physical action or tension (ice crushing a ship, a giant wave, a rescue ship
appearing, a crowd reacting), spread across the video. Return JSON: {{"beats": [12, 40, 77]}}"""


def headers():
    k, sec = E("WIRO_API_KEY"), E("WIRO_API_SECRET")
    if not k:
        raise RuntimeError("WIRO_API_KEY bulunamadi (.env)")
    h = {"x-api-key": k}  # Wiro proje anahtari (+ varsa imza). "Authorization: Bearer" kullanici oturumu icindir, gonderilmez
    if sec:
        n = str(int(time.time() * 1000))
        h.update({"x-signature": hmac.new(k.encode(), (sec + n).encode(), hashlib.sha256).hexdigest(), "x-nonce": n})
    return h


def start(img, prompt, model=None, mode=None):
    import requests
    model = model or CFG["model"]
    data = {"prompt": prompt[:2400], "negativePrompt": NEG, "duration": "5", "mode": mode or CFG["mode"], "ratio": "16:9"}
    if "v3" in model:  # kling v3: negatif ayri alan yok, cozunurluk alani var
        data = {"prompt": (prompt + " Avoid: " + NEG)[:2400], "duration": "5", "resolution": "720p", "ratio": "16:9"}
    with open(img, "rb") as f:
        r = requests.post(f"https://api.wiro.ai/v1/Run/{model}", headers=headers(), data=data,
                          files={"inputImage": (os.path.basename(img), f, "image/jpeg")}, timeout=120)
    try:
        j = r.json()
    except Exception:
        j = {"raw": r.text[:300]}
    tid = j.get("taskid")
    if not tid:
        raise RuntimeError(f"Wiro klip baslamadi (HTTP {r.status_code}, anahtar {len(E('WIRO_API_KEY') or '')} karakter, "
                           f"imza {'var' if E('WIRO_API_SECRET') else 'yok'}): {json.dumps(j)[:300]}")
    return str(tid)


def wait(tid, out):
    """Isi bekler ve klibi indirir. Indirme 3 kez denenir; basarisizsa is numarasi durur, tekrar uretmeden indirilebilir."""
    import requests
    t0 = time.time()
    while time.time() - t0 < 900:
        d = requests.post("https://api.wiro.ai/v1/Task/Detail", headers={**headers(), "Content-Type": "application/json"},
                          json={"taskid": tid}, timeout=60).json()
        tl = (d.get("tasklist") or [{}])[0]
        st = tl.get("status", "")
        if st in ("task_postprocess_end", "task_cancel"):
            urls = [o.get("url") for o in tl.get("outputs") or [] if str(o.get("url", "")).lower().split("?")[0].endswith((".mp4", ".mov", ".webm"))]
            if not urls:
                raise RuntimeError(f"Wiro klip cikmadi ({st}): {str(tl.get('debugerror') or '')[:200]}")
            from common import download
            last = None
            for a in range(3):
                try:
                    download(urls[0], out); last = None; break
                except Exception as e:
                    last = e; time.sleep(5 * (a + 1))
            if last:
                raise RuntimeError(f"klip uretildi ama indirilemedi (is {tid}, tekrar uretmeden: motion.py fetch {tid} <dosya>): {last}")
            try:
                return float(tl.get("chargedcost") or tl.get("totalcost") or 0)
            except Exception:
                return 0.0
        time.sleep(10)
    raise RuntimeError(f"Wiro klip zaman asimi (is {tid})")


def provider():
    """'runpod' (Wan 2.2 I2V, 720p, $0.30/klip) ya da 'wiro' (Kling). Kanal ayari motion.provider; Runpod anahtari yoksa Wiro."""
    p = (CFG.get("provider") or ("runpod" if E("RUNPOD_API_KEY") else "wiro")).lower()
    return "runpod" if p == "runpod" and E("RUNPOD_API_KEY") else "wiro"


def run_runpod(img, prompt, out, neg=None):
    import base64, runpod_probe as RP
    tf = out + ".task"
    jid = open(tf).read().strip()[3:] if os.path.exists(tf) and open(tf).read().startswith("rp:") else None
    if not jid:
        data = "data:image/jpeg;base64," + base64.b64encode(open(img, "rb").read()).decode()
        try:
            jid = RP.start(data, prompt, neg or NEG)
        except RuntimeError:
            jid = RP.start(RP.public_url(img), prompt, neg or NEG)
        open(tf, "w").write("rp:" + jid)
    try:
        cost = RP.wait(jid, out)
    except RuntimeError as e:
        if any(k in str(e).lower() for k in ("link", "url", "media file", "base64", "image")) and not os.path.exists(out):
            os.remove(tf)
            jid = RP.start(RP.public_url(img), prompt, neg or NEG); open(tf, "w").write("rp:" + jid)
            cost = RP.wait(jid, out)
        else:
            if "zaman asimi" not in str(e):
                os.remove(tf)
            raise
    os.remove(tf)
    return cost


def run(img, prompt, out, model=None, mode=None, neg=None):
    """Tek klip. Is numarasi <klip>.task dosyasina yazilir: yarida kalirsa ayni is yeniden UCRETLENMEDEN indirilir."""
    if provider() == "runpod" and model is None:
        return run_runpod(img, prompt, out, neg)
    tf = out + ".task"
    tid = open(tf).read().strip() if os.path.exists(tf) else None
    if not tid:
        tid = start(img, prompt, model, mode)
        open(tf, "w").write(tid)
    cost = wait(tid, out)
    os.remove(tf)
    return cost


def check(clip, period):
    """Klipten 3 kare: gercek yuz / bozuk vucut / glitch / yazi varsa False."""
    import qc
    fdir = clip[:-4] + "_qc"; os.makedirs(fdir, exist_ok=True)
    for k, t in enumerate((0.6, 2.2, 3.8)):
        f = os.path.join(fdir, f"{k}.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", clip, "-frames:v", "1", "-q:v", "3", f])
        if not os.path.exists(f):
            return False, ["kare alinamadi"]
        res = qc.vision(f, qc.ASK.format(scene="an animated documentary scene", period=period))
        p = [x for x in qc.hard(res, f, period) if not x.startswith("mismatch")]
        if p:
            return False, p
    return True, []


def targets(job, story, timing):
    beats = story["beats"]
    d = os.path.join(job, "img")
    durs = variety.beat_durations(timing, len(beats))
    out = []
    # 1) acilis: ilk opening_sec saniyedeki her gorsel
    for i, b in enumerate(beats):
        t0 = timing["beats"][i][0]
        if t0 >= CFG["opening_sec"]:
            break
        for f in variety.beat_frames(d, i):
            if not f.endswith("_a.jpg"):
                out.append((i, f, "opening"))
    # 2) kritik sahneler (LLM secer), her birinin ilk gorseli
    try:
        lines = "\n".join(f"{i}: {b['text'][:140]}" for i, b in enumerate(beats))
        ks = gemini(KEY.format(k=CFG["key_scenes"]), lines, 0.2).get("beats", [])
    except Exception as e:
        log("kritik sahne secilemedi:", str(e)[:120]); ks = []
    for i in ks[:CFG["key_scenes"]]:
        try:
            i = int(i)
        except Exception:
            continue
        if 0 < i < len(beats) and "subscribe" not in beats[i]["text"].lower() and durs[i] >= 2.0:
            f = next((x for x in variety.beat_frames(d, i) if not x.endswith("_a.jpg")), None)
            if f and all(f != o[1] for o in out):
                out.append((i, f, "key"))
    return out[:CFG["max_clips"]]


def make(job, story, timing):
    path = os.path.join(job, "motion.json")
    rec = jload(path, {}) or {}
    if rec.get("done") or not CH.get("motion") or (E("MOTION") or "yes") == "no" or not (E("WIRO_API_KEY") or E("RUNPOD_API_KEY")):
        return rec
    import qc
    qc.use_look(job)
    per = qc.period(job, story)
    from common import look
    mprefix = ("Stop-motion puppet animation: slow, slightly stepped handmade movement of the carved wooden puppets, the camera drifts gently. "
               if look(job) == "puppet" else "")
    mbody, neg = MOTION, NEG
    if look(job) == "puppet":  # kuklada oyma tahta yuz dogru: manken cumlesi ve 'face' yasagi kaldirilir
        mbody = MOTION.replace("Every person keeps a blank smooth faceless mannequin head: no eyes, no mouth, no face ever appears. ",
                               "Every person stays a hand-carved painted wooden puppet with the same carved wooden face; never real human skin. ")
        neg = "real human skin, realistic human face, morphing, distortion, extra limbs, text, letters, logo, watermark, fast motion, camera shake"
    rec.setdefault("clips", {})
    spent = float(rec.get("cost", 0))
    for i, img, why in targets(job, story, timing):
        name = os.path.basename(img)
        clip = img[:-4] + ".mp4"
        if name in rec["clips"]:
            continue
        b = story["beats"][i]
        ok, probs, stop = False, [], False
        for a in range(2):  # sorunlu klip 1 kez yeniden denenir
            try:
                spent += run(img, mprefix + mbody + b["scene"][:900], clip, neg=neg)
                ok, probs = check(clip, per)
            except Exception as e:
                probs = [str(e)[:200]]
                from common import wiro_broke
                stop = wiro_broke(e)
            if ok:
                break
            if os.path.exists(clip):
                os.remove(clip)
            if stop:
                break
        if stop:  # bakiye bitti: klipsiz videoya dusme, kaydetmeden bekle (bakiye yuklenince ayni yerden devam)
            jsave(path, rec)
            from common import wiro_wait
            wiro_wait("; ".join(probs))
        rec["clips"][name] = {"beat": i, "why": why, "ok": ok, "problems": probs}
        rec["cost"] = round(spent, 4)
        jsave(path, rec)
        log(f"klip {name} ({why}): " + ("tamam" if ok else "atlandi: " + "; ".join(probs)[:150]) + f" · toplam ${spent:.2f}")
        if stop:
            log("Wiro klip uretilemiyor (bakiye/hesap), bu videoda klip yok"); break
    rec["done"] = True
    jsave(path, rec)
    n = sum(1 for v in rec["clips"].values() if v["ok"])
    log(f"hareketli klipler: {n} klip eklendi, maliyet ${spent:.2f}")
    return rec


def probe():
    """Ornek gorselden (U2 cadir sahnesi) 1 klip: calisiyor mu, gercek fiyat ne."""
    out = os.path.expanduser("~/samples"); os.makedirs(out, exist_ok=True)
    src = next((p for p in [os.path.join(out, "r3_U2_1.jpg"), os.path.join(out, "r3_U2_0.jpg")] + sorted(glob.glob(os.path.join(out, "*.jpg")))
                if os.path.exists(p)), None)
    if not src:
        sys.exit("~/samples icinde ornek gorsel yok (once sample_styles.py 3)")
    models = sys.argv[2:] or [CFG["model"]]
    for m in models:
        clip = os.path.join(out, "clip_" + re.sub(r"[^a-z0-9]+", "_", m.lower()) + ".mp4")
        print("deneniyor:", m, "<-", os.path.basename(src), flush=True)
        try:
            c = run(src, MOTION + "two men huddled in a dark canvas tent sharing a cup of hot milk by a candle", clip, model=m)
            print(f"TAMAM: {clip}  maliyet: ${c:.3f}")
        except Exception as e:
            print("HATA:", str(e)[:400])


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "probe":
        probe()
    elif len(sys.argv) > 3 and sys.argv[1] == "fetch":
        print("maliyet:", wait(sys.argv[2], sys.argv[3]), "->", sys.argv[3])
    else:
        j = sys.argv[1]
        print(make(j, jload(os.path.join(j, "story.json")), jload(os.path.join(j, "timing.json"))))
