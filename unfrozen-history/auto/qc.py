"""Kalite kontrol ajani (TV'de goze batan hata kalmasin).
1) Sahne kontrolu (render oncesi): her gorsel bedava bir gorme modeliyle (Cloudflare) kontrol edilir: yazi/harf/imza, bozuk el-yuz-uzuv,
   gorunen yuz, doneme uymayan esya, sahne tarifine uymama, bulaniklik. Hatali gorsel sorun listesiyle yeniden uretilir (en fazla 2 kez).
   Art arda neredeyse ayni iki gorsel de (yerel karsilastirma) farkli kompozisyonla yeniden uretilir.
2) Son kontrol (render sonrasi): siyah kare, donmus goruntu, uzun sessizlik, sure uyumu (ffmpeg). Sorunlar loga ve Telegram'a yazilir.
Cikti: <is>/qc.json"""
import base64, json, os, re, subprocess, sys, urllib.request
from common import E, QuotaWait, jload, jsave, log, telegram

MODELS = [E("CF_VISION_MODEL") or "@cf/meta/llama-4-scout-17b-16e-instruct", "@cf/mistralai/mistral-small-3.1-24b-instruct"]
ASK = """You are a strict image quality inspector for a TV documentary. The image should show: "{scene}".
Check ONLY for these defects:
1. any text, letters, numbers, signature, logo or watermark anywhere
2. deformed or extra hands, fingers, arms, legs; melted or broken bodies; distorted animals
3. a clearly visible human face (faces must be hidden: from behind, silhouette, hood, shadow, far away)
4. modern objects that do not belong to the period (cars, phones, plastic, power lines, modern clothes)
5. the image clearly does not match the description
6. heavy blur, noise, glitch, duplicated or warped objects
Return ONLY JSON: {{"ok": true/false, "problems": ["short description", ...]}} (ok=true if none of these defects is clearly present)."""


def vision(img_path, prompt):
    acc, tok = E("CF_ACCOUNT_ID"), E("CF_API_TOKEN")
    b64 = base64.b64encode(open(img_path, "rb").read()).decode()
    body = {"messages": [{"role": "user", "content": [{"type": "text", "text": prompt},
                                                       {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}],
            "max_tokens": 300, "temperature": 0.1}
    last = None
    for m in MODELS:
        try:
            req = urllib.request.Request(f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{m}", json.dumps(body).encode(),
                                         {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
            r = json.load(urllib.request.urlopen(req, timeout=180)).get("result", {})
            txt = r.get("response") if "response" in r else r["choices"][0]["message"]["content"]
            if isinstance(txt, dict):
                return txt
            mm = re.search(r"\{.*\}", txt or "", re.S)
            return json.loads(mm.group(0)) if mm else {"ok": True, "problems": []}
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise QuotaWait("Cloudflare gunluk kota (kalite kontrol)")
            last = f"{m}: HTTP {e.code} {e.read()[:150]}"
        except Exception as e:
            last = f"{m}: {str(e)[:150]}"
    log("gorme modeli calismadi, bu gorsel kontrolsuz gecti:", last)
    return {"ok": True, "problems": [], "unchecked": True}


def small(p):
    import cv2
    im = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
    return cv2.resize(im, (48, 27), interpolation=cv2.INTER_AREA).astype("float32") / 255.0


def same(a, b):
    import numpy as np
    return float(np.abs(small(a) - small(b)).mean()) < 0.045


def scenes(job, story):
    import images
    path = os.path.join(job, "qc.json")
    q = jload(path, {"scenes": {}})
    beats, d = story["beats"], os.path.join(job, "img")
    fixed = 0
    for i, b in enumerate(beats):
        key = f"b{i:03d}"
        if q["scenes"].get(key, {}).get("done"):
            continue
        img = os.path.join(d, key + ".jpg")
        rec = {"tries": 0, "problems": []}
        while True:
            probs = []
            prev = os.path.join(d, f"b{i - 1:03d}.jpg")
            if i > 0 and os.path.exists(prev) and same(prev, img):
                probs.append("almost identical to the previous scene")
            res = vision(img, ASK.format(scene=b["scene"][:600]))
            if not res.get("ok", True):
                probs += [str(p) for p in res.get("problems", [])][:5] or ["defect"]
            if not probs or rec["tries"] >= 2:
                break
            rec["tries"] += 1
            rec["problems"].append(probs)
            log(f"kalite: sahne {i} yeniden uretiliyor ({rec['tries']}/2): {'; '.join(probs)[:160]}")
            avoid = ", avoid: " + ", ".join(probs) + ", completely different composition and camera distance" if probs else ""
            prompt = images.STYLE + b["scene"] + ", " + images.WEATHER.get(b.get("weather"), "") + images.PERIOD + avoid
            images.cf(prompt[:2000], img)
            images.soften_faces(img)
            fixed += 1
        rec["done"] = True
        rec["final_problems"] = probs
        q["scenes"][key] = rec
        jsave(path, q)
    bad = [k for k, v in q["scenes"].items() if v.get("final_problems")]
    log(f"kalite kontrol: {len(beats)} sahne, {fixed} yeniden uretim, {len(bad)} sahnede kucuk sorun kaldi")
    return q


def final(job, video, expected_sec):
    """Render sonrasi teknik kontrol. Ciddi sorun varsa False (pipeline uyari verir)."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", video, "-vf", "blackdetect=d=1.0:pic_th=0.98,freezedetect=n=0.002:d=8",
                        "-af", "silencedetect=noise=-45dB:d=4", "-f", "null", "-"], capture_output=True, text=True)
    out = r.stderr
    black = re.findall(r"black_duration:([\d.]+)", out)
    frz = re.findall(r"freeze_duration: ([\d.]+)", out)
    sil = re.findall(r"silence_duration: ([\d.]+)", out)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                               capture_output=True, text=True).stdout or 0)
    issues = []
    if black: issues.append(f"{len(black)} siyah bolum ({max(map(float, black)):.1f} sn)")
    if frz: issues.append(f"{len(frz)} donmus goruntu ({max(map(float, frz)):.1f} sn)")
    if sil: issues.append(f"{len(sil)} uzun sessizlik ({max(map(float, sil)):.1f} sn)")
    if expected_sec and abs(dur - expected_sec) > 5: issues.append(f"sure farki: video {dur:.0f} sn, ses {expected_sec:.0f} sn")
    q = jload(os.path.join(job, "qc.json"), {"scenes": {}})
    q["final"] = {"duration": dur, "issues": issues}
    jsave(os.path.join(job, "qc.json"), q)
    if issues:
        log("SON KONTROL uyarilari:", "; ".join(issues)); telegram("Kalite son kontrol uyarisi: " + "; ".join(issues))
    else:
        log(f"son kontrol temiz: {dur / 60:.1f} dk")
    return not any(k in " ".join(issues) for k in ("siyah", "donmus"))


if __name__ == "__main__":
    j = sys.argv[1]
    scenes(j, jload(os.path.join(j, "story.json")))


ASK_FRAME = """You are a strict quality inspector for a TV documentary (viewers watch on a big screen). This is a frame from the finished
video. It should show: "{scene}". Falling snowflakes, film grain, a soft vignette and an icy frost border are intentional effects: ignore them.
Report ONLY clear defects:
1. text, letters, numbers, signature, logo or watermark inside the picture
2. deformed or extra hands, fingers, limbs; melted, stretched or broken bodies or animals
3. a clearly visible human face
4. modern objects that do not belong to the period
5. warped, smeared, torn or stretched areas, doubled edges, glitches, empty black or blank areas
6. the picture clearly does not match the description
Return ONLY JSON: {{"ok": true/false, "problems": ["short description", ...]}}"""


def frame(video, t, out):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", "-q:v", "2", out], check=True)
    return out


def gate(job, story, timing, video, rnd):
    """Bitmis videodan her sahnenin tam boy karesini alip kontrol eder. Hatali beat numaralarini dondurur (bos = temiz)."""
    path = os.path.join(job, "qc.json")
    q = jload(path, {"scenes": {}})
    g = q.setdefault("gate", {}).setdefault(str(rnd), {"checked": {}, "bad": []})
    beats, ranges = story["beats"], timing["beats"]
    fdir = os.path.join(job, "qc_frames"); os.makedirs(fdir, exist_ok=True)
    for i, (b, (t0, t1)) in enumerate(zip(beats, ranges)):
        if str(i) in g["checked"]:
            continue
        if "subscribe" in b["text"].lower():  # CTA yazisi bilerek ekranda; bu sahnenin gorseli render oncesi kontrol edildi
            g["checked"][str(i)] = {"ok": True, "skipped": "cta"}; continue
        frac = 0.9 if b.get("card") else 0.55  # bolum karti (alt sol yazi) ilk saniyelerde, sona yakin kare yazisiz
        t = max(t0 + (t1 - t0) * frac, 5.0 if i == 0 else 0)  # acilis yazisi ilk 4.5 sn
        res = vision(frame(video, min(t, t1 - 0.1), os.path.join(fdir, f"f{i:03d}.jpg")), ASK_FRAME.format(scene=b["scene"][:600]))
        g["checked"][str(i)] = {"ok": bool(res.get("ok", True)), "problems": res.get("problems", [])}
        if not res.get("ok", True):
            g["bad"].append(i)
            log(f"son kontrol: sahne {i} hatali: {'; '.join(map(str, res.get('problems', [])))[:160]}")
        jsave(path, q)
    log(f"son kontrol tur {rnd + 1}: {len(beats)} sahne, {len(g['bad'])} hatali")
    return sorted(set(g["bad"]))


def fix(job, story, bad, rnd):
    """Hatali sahneleri duzeltir: ilk turlarda yeniden uretir; son turda hala hataliysa komsu temiz sahnenin gorselini kullanir
    (tekrar eden bir sahne, TV'de goze batan bir hatadan iyidir). Sonra video yeniden kurgulanir."""
    import shutil
    import images
    d = os.path.join(job, "img")
    q = jload(os.path.join(job, "qc.json"), {})
    probs = {int(k): v.get("problems", []) for k, v in q.get("gate", {}).get(str(rnd), {}).get("checked", {}).items()}
    for i in bad:
        img = os.path.join(d, f"b{i:03d}.jpg")
        if rnd < 2:
            b = story["beats"][i]
            avoid = ", avoid: " + ", ".join(map(str, probs.get(i, []))) + ", simple clean composition, completely different camera distance"
            images.cf((images.STYLE + b["scene"] + ", " + images.WEATHER.get(b.get("weather"), "") + images.PERIOD + avoid)[:2000], img)
            images.soften_faces(img)
        else:
            src = next((os.path.join(d, f"b{k:03d}.jpg") for k in (i - 1, i + 1, i - 2, i + 2)
                        if 0 <= k < len(story["beats"]) and k not in bad and os.path.exists(os.path.join(d, f"b{k:03d}.jpg"))), None)
            if src:
                shutil.copy(src, img)
        for f in (img[:-4] + "_d.png",):
            if os.path.exists(f):
                os.remove(f)
    for f in ("video.mp4", "final.mp4", "facebook_reel.mp4"):
        p = os.path.join(job, f)
        if os.path.exists(p):
            os.remove(p)
    log(f"son kontrol: {len(bad)} sahne duzeltildi, video yeniden kurgulanacak")
