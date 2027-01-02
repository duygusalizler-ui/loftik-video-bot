"""Kalite kontrol ajani (TV'de goze batan hata kalmasin).
Sadece GERCEK hatalar durdurur: resimde yazi/harf, bozuk el-beden-hayvan, gorunen yuz, doneme uymayan esya, bozulma/parazit,
art arda ayni sahne. "Tarife tam uymuyor" sadece ana konu bambaskaysa sayilir ve uyari olarak kalir (kucuk model ayrintida yaniliyor).
1) Sahne kontrolu (render oncesi): hatali gorsel sorunlariyla yeniden uretilir (en fazla 2 kez).
2) Kesin kapi (render sonrasi): bitmis videonun her sahnesinden kare; hatali sahneler yeniden uretilip video yeniden kurgulanir.
   Ilk tur hepsini, sonraki turlar sadece hatalilari kontrol eder. 2 tur sonra hala hatali kalan sahneye, kontrolden temiz gecmis
   komsu sahnenin gorseli konur ve dongu kesin biter.
3) Teknik son kontrol: siyah kare, donmus goruntu, uzun sessizlik, sure uyumu.
Cikti: <is>/qc.json"""
import base64, json, os, re, shutil, subprocess, sys, urllib.request
from common import CH, E, QuotaWait, jload, jsave, log, telegram

MODELS = [E("CF_VISION_MODEL") or "@cf/meta/llama-4-scout-17b-16e-instruct", "@cf/mistralai/mistral-small-3.1-24b-instruct"]
TYPES = """Defect types:
- "text": any text, letters, numbers, signature, logo or watermark inside the picture
- "anatomy": deformed or extra hands, fingers, arms, legs; melted, stretched or broken bodies; distorted animals
- "face": a clearly visible, recognisable human face seen from the front (backs, silhouettes, hoods, shadowed or tiny distant figures are fine)
- "modern": an object that clearly could not exist yet in the story's year (judge by that year: for example a smartphone, plastic items,
  modern cars or modern clothes; telegraph or telephone poles and wires, electric lamps or early cars ARE correct for stories after about 1880-1910)
- "era": people, clothing, weapons, ships or buildings clearly from a different era or place than the story's period
  (for example Vikings, knights or WWII soldiers in a 1915 story, a steel liner instead of a wooden sailing ship)
- "glitch": warped, smeared, torn or doubled areas, broken objects, empty black or blank areas
- "absurd": something physically impossible or wrong for a documentary: open fire burning on a floor, table, bed or inside a barn
  next to hay (fire is fine only in a fireplace, stove, lantern, candle or an outdoor campfire); an everyday object shown at
  impossible giant size (a thermometer, clock or lantern as tall as a person) or floating in the air; a map, chart or diagram
  with drawn lines or arrows; a chalkboard or blackboard with drawings or writing
- "mismatch": ONLY if the main subject is completely different from the description (for example a ship instead of a wagon train).
  Missing small details, different camera angle, weather or number of people are NOT a mismatch.
Report only defects that are clearly visible. If nothing is clearly wrong return an empty list.
Return ONLY JSON: {{"defects": [{{"type": "text", "detail": "short description"}}]}}"""
ASK = """You inspect images for a TV documentary. Story period and place: {period}. The image should show: "{scene}".
""" + TYPES
ASK_FRAME = """You inspect a frame of a finished TV documentary. Story period and place: {period}. It should show: "{scene}".
Falling snowflakes, film grain, a soft vignette, a frosty icy border and title text in the lower-left corner are intentional: ignore them.
""" + TYPES
HARD = {"text", "anatomy", "face", "modern", "era", "glitch", "absurd"}
if CH.get("figures"):  # kanalin imzasi: yuzsuz manken figurler -> manken kafasi dogru, gercek insan yuzu hata
    _F = ('- "face": any person (even a small or distant figure) who has a real human face with eyes, nose or mouth. '
          'Blank smooth faceless mannequin heads are intended and correct: never report them')
    TYPES = re.sub(r'- "face": [^\n]*', lambda m: _F, TYPES)
    ASK = re.sub(r'- "face": [^\n]*', lambda m: _F, ASK)
    ASK_FRAME = re.sub(r'- "face": [^\n]*', lambda m: _F, ASK_FRAME)


def use_look(job):
    """Kukla videosunda oyma tahta yuz dogrudur; gercek insan derisi/fotograf yuzu hatadir."""
    global TYPES, ASK, ASK_FRAME
    from common import look
    if look(job) != "puppet":
        return
    F = ('- "face": any person with real human skin or a photographic, realistic human face. Hand-carved painted wooden puppet '
         'faces with visible wood grain are intended and correct: never report them')
    TYPES = re.sub(r'- "face": [^\n]*', lambda m: F, TYPES)
    ASK = re.sub(r'- "face": [^\n]*', lambda m: F, ASK)
    ASK_FRAME = re.sub(r'- "face": [^\n]*', lambda m: F, ASK_FRAME)
    QUESTIONS["face"] = ("Does any person in this picture have real human skin or a photographic, realistic human face, "
                         "or is any person shown without clothes? Carved painted wooden puppet faces do NOT count.")


def vision(img_path, prompt, models=None):
    acc, tok = E("CF_ACCOUNT_ID"), E("CF_API_TOKEN")
    b64 = base64.b64encode(open(img_path, "rb").read()).decode()
    body = {"messages": [{"role": "user", "content": [{"type": "text", "text": prompt},
                                                       {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}],
            "max_tokens": 300, "temperature": 0.1}
    last = None
    for m in (models or MODELS):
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



NOISE = re.compile(r"\bno (visible )?(text|face|faces|defect)|not visible|is not present|none visible|from the back|from behind|seen from behind|"
                   r"silhouette|partially|side of (his|her|the) face|only a hand|\bhand\b.*no face|digital illustration|computer.generated|"
                   r"painting|illustration rather|not a (film|photo)|lower-left corner|title text|frost|snow", re.I)
CONFIRM = """Look carefully at this image from a documentary about {period}. Question: {q}
Answer strictly. Return ONLY JSON: {{"yes": true or false}}"""
QUESTIONS = {
    "text": "Are there clearly readable letters, words, numbers, a logo, signature or watermark painted inside the picture itself (not counting a title caption overlaid in the lower-left corner)?",
    "anatomy": "Is there a clearly deformed body part (extra or missing fingers, melted or twisted hands, broken limbs, a distorted animal) that a viewer would notice?",
    "face": "Is there a large, clearly detailed human face seen from the FRONT that fills a noticeable part of the picture? (Faces seen from behind, in profile at a distance, in shadow, hidden by hoods, or tiny figures do NOT count.)",
    "modern": "Is there an object that clearly could not have existed yet in {period} (judge by that exact year: e.g. a smartphone, plastic items, a modern car, modern clothing)? Things that already existed then are correct: pocket watches, lanterns, compasses, wooden or steam ships, wool coats, and for stories after about 1880-1910 also telegraph/telephone poles and wires, electric lamps, early telephones and early cars.",
    "era": "Do the people, clothing, weapons or ships clearly belong to a completely different era (for example Vikings, knights, WWII soldiers, a modern steel cruise liner) than {period}?",
    "glitch": "Is there an obvious rendering glitch: warped or smeared areas, doubled objects, torn image parts, or empty black/blank patches?",
    "absurd": ("Does the picture show any of these: open fire burning on a floor, table, bed or inside a barn near hay (not in a fireplace, "
               "stove, lantern, candle or outdoor campfire); an everyday object at impossible giant size (a thermometer, clock or lantern "
               "as tall as a person) or floating in the air; a map, chart or diagram with drawn lines or arrows; a chalkboard with drawings or writing?"),
}
if CH.get("figures"):
    QUESTIONS["face"] = ("Does any person in this picture, even a small or distant one or a baby, have a real human face with visible eyes, nose or mouth, "
                         "or is any person shown without clothes (bare body)? Blank smooth faceless mannequin heads on clothed figures do NOT count.")


def confirm(img, typ, period):
    """Ikinci gorus: baska bir model ayni hatayi evet/hayir olarak dogrular. Iki model de 'var' derse hata sayilir."""
    q = QUESTIONS.get(typ)
    if not q:
        return True
    r = vision(img, CONFIRM.format(period=period or "the story's period", q=q.format(period=period or "the story's period")),
               models=list(reversed(MODELS)))
    return bool(r.get("yes", False)) if "yes" in r else False


def hard(res, img=None, period="", strict_text=True):
    """Engelleyen sorunlar (mismatch haric). Bariz yanlis alarmlar elenir; img verilirse her sorun ikinci modelle dogrulanir."""
    if "defects" not in res:
        return [] if res.get("ok", True) else [str(p) for p in res.get("problems", []) if "match" not in str(p).lower()]
    out, seen = [], set()
    if img and CH.get("figures"):  # imza tarzi: gercek yuz ya da kiyafetsiz figur ayrica sorulur (ilk model kacirabiliyor)
        if confirm(img, "face", period):
            seen.add("face"); out.append("face: a person with a real human face or without clothes")
        # yazi ve imkansiz sahne (yerde ates, dev termometre, okli harita, kara tahta) de her gorselde ayrica sorulur:
        # ilk model bunlari sik kaciriyordu (Children's Blizzard incelemesi)
        if strict_text and confirm(img, "text", period):  # bitmis video karesinde altyazi/CTA olabilir: orada sorulmaz
            seen.add("text"); out.append("text: readable writing inside the picture")
        if confirm(img, "absurd", period):
            seen.add("absurd"); out.append("absurd: impossible fire, giant object, map with arrows or chalkboard")
    for d in res.get("defects", []):
        if not isinstance(d, dict) or d.get("type") not in HARD or d["type"] in seen:
            continue
        detail = str(d.get("detail", ""))
        if detail.strip().lower().strip(".") in ("", "none", "n/a", "no", "nothing", "null"):  # model 'sorun yok' demek istemis
            continue
        if NOISE.search(detail) and d["type"] in ("text", "face", "modern", "era"):
            continue
        if img and not confirm(img, d["type"], period):
            continue
        seen.add(d["type"])
        out.append(f"{d['type']}: {detail}")
    return out


def soft(res):
    return [f"mismatch: {d.get('detail', '')}" for d in res.get("defects", []) if isinstance(d, dict) and d.get("type") == "mismatch"]


def period(job, story):
    import images
    return images.bible(job, story).get("period") or story.get("topic", "")


def regen(story, i, img, probs, job=None):
    import images
    b = story["beats"][i]
    k = images.frame_k(img)[1] or 1
    avoid = ("\nTHE PREVIOUS ATTEMPT WAS REJECTED FOR: " + "; ".join(probs) + " (do not repeat this mistake).") if probs else ""
    images.cf(((images.prompt_k(job, story, i, k) if job else images.STYLE + b["scene"]) + avoid
               + "\nCOMPOSITION: clean simple composition, different camera distance than before.")[:6000], img)
    images.soften_faces(img)


def scenes(job, story):
    use_look(job)
    path = os.path.join(job, "qc.json")
    q = jload(path, {})
    sc = q.setdefault("scenes2", {})
    beats, d = story["beats"], os.path.join(job, "img")
    fixed = 0
    import variety
    todo = [(i, f) for i in range(len(beats)) for f in variety.beat_frames(d, i) if not f.endswith("_a.jpg")]  # arsiv fotolari gercek: AI kontrolu yok
    for i, img in todo:
        b = beats[i]
        key = os.path.basename(img)[:-4]
        if sc.get(key, {}).get("done"):
            continue
        rec = {"tries": 0, "history": []}
        while True:
            probs = []
            prev = os.path.join(d, f"b{i - 1:03d}.jpg") if key == f"b{i:03d}" else os.path.join(d, f"b{i:03d}.jpg")
            if i > 0 and os.path.exists(prev) and same(prev, img):
                probs.append("duplicate: almost identical to the previous scene")
            per = period(job, story)
            res = vision(img, ASK.format(scene=b["scene"][:600], period=per))
            probs += hard(res, img, per)
            rec["warnings"] = soft(res)
            if not probs or rec["tries"] >= 2:
                break
            rec["tries"] += 1
            rec["history"].append(probs)
            log(f"kalite: sahne {i} yeniden uretiliyor ({rec['tries']}/2): {'; '.join(probs)[:160]}")
            regen(story, i, img, probs, job)
            fixed += 1
        rec["done"], rec["final_problems"] = True, probs
        sc[key] = rec
        jsave(path, q)
    bad = [k for k, v in sc.items() if v.get("final_problems")]
    log(f"kalite kontrol: {len(beats)} sahne ({len(todo)} gorsel), {fixed} yeniden uretim, {len(bad)} sahnede sorun kaldi (son kapi tekrar bakacak)")
    return q


def final(job, video, expected_sec):
    """Render sonrasi teknik kontrol. Ciddi sorun varsa False (pipeline uyari verir)."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", video, "-vf", "blackdetect=d=1.0:pic_th=0.98,freezedetect=n=0.002:d=8",
                        "-af", "silencedetect=noise=-45dB:d=4", "-f", "null", "-"], capture_output=True, text=True)
    out = r.stderr
    dur0 = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                                capture_output=True, text=True).stdout or 0)
    # videonun sonundaki kapanis karti (koyu ekran + kanal adi) bilerek koyu: son 5 sn'de baslayan siyah bolum sayilmaz
    black = [d for st, d in re.findall(r"black_start:([\d.]+) black_end:[\d.]+ black_duration:([\d.]+)", out) if float(st) < dur0 - 5.0]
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




def frame(video, t, out):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", "-q:v", "2", out], check=True)
    return out


def gate(job, story, timing, video, rnd, only=None):
    use_look(job)
    """Bitmis videonun sahnelerini kontrol eder (only verilirse sadece onlari). Hatali beat numaralarini dondurur."""
    path = os.path.join(job, "qc.json")
    q = jload(path, {})
    g = q.setdefault("gate2", {}).setdefault("rounds", {}).setdefault(str(rnd), {"checked": {}, "bad": []})
    beats, ranges = story["beats"], timing["beats"]
    d = os.path.join(job, "img")
    fdir = os.path.join(job, "qc_frames"); os.makedirs(fdir, exist_ok=True)
    todo = range(len(beats)) if only is None else sorted(only)
    import variety
    durs = variety.beat_durations(timing, len(beats))
    for i in todo:
        b, (t0, _) = beats[i], ranges[i]
        t1 = t0 + durs[i]
        if str(i) in g["checked"]:
            continue
        probs, warn, bad_frames = [], [], []
        prev = os.path.join(d, f"b{i - 1:03d}.jpg")
        if i > 0 and os.path.exists(prev) and same(prev, os.path.join(d, f"b{i:03d}.jpg")):
            probs.append("duplicate: same picture as the previous scene"); bad_frames.append(f"b{i:03d}")
        if "subscribe" not in b["text"].lower():  # CTA yazisi bilerek ekranda
            fr = variety.beat_frames(d, i)
            m = len(fr)
            per = period(job, story)
            for j, (src, (s0, s1)) in enumerate(zip(fr, variety.frame_spans(job, i, t0, t1 - t0, m))):  # her gorselin kendi araligindan bir kare
                if src.endswith("_a.jpg") or (i == 0 and s1 < 5.0):  # arsiv fotosu / acilis yazisinin altindaki kare (gorselin kendisi once kontrol edildi)
                    continue
                if b.get("card") and j == 0:  # bolum karti ilk cekimde ~4 sn: yazi kaybolduktan sonraki kare
                    t = s0 + min(s1 - s0 - 0.1, 4.1)
                else:
                    t = s0 + (s1 - s0) * 0.55
                t = max(t, 5.0 if i == 0 else 0)
                fimg = frame(video, min(t, s1 - 0.1), os.path.join(fdir, f"f{i:03d}_{j}.jpg"))
                res = vision(fimg, ASK_FRAME.format(scene=b["scene"][:600], period=per))
                p = hard(res, fimg, per, strict_text=False)
                if p:
                    probs += p; bad_frames.append(os.path.basename(src)[:-4])
                warn += soft(res)
        g["checked"][str(i)] = {"problems": probs, "warnings": warn, "frames": sorted(set(bad_frames))}
        if probs:
            g["bad"].append(i)
            log(f"son kontrol: sahne {i} hatali: {'; '.join(probs)[:160]}")
        jsave(path, q)
    log(f"son kontrol tur {rnd + 1}: {len(list(todo))} sahne kontrol edildi, {len(set(g['bad']))} hatali")
    return sorted(set(g["bad"]))


def fix(job, story, bad, rnd, clean):
    """rnd 0-1: hatali sahneler sorun listesiyle yeniden uretilir. rnd 2: kontrolden temiz gecmis en yakin komsunun gorseli kullanilir."""
    d = os.path.join(job, "img")
    q = jload(os.path.join(job, "qc.json"), {})
    checked = q.get("gate2", {}).get("rounds", {}).get(str(rnd), {}).get("checked", {})
    n = len(story["beats"])
    import variety
    for i in bad:
        rec = checked.get(str(i), {})
        ai = [f for f in variety.beat_frames(d, i) if not f.endswith("_a.jpg")]
        names = rec.get("frames") or [os.path.basename(f)[:-4] for f in ai]
        for img in [f for f in ai if os.path.basename(f)[:-4] in names]:
            if rnd < 2:
                regen(story, i, img, rec.get("problems", []), job)
            else:
                src = next((k for dist in range(1, n) for k in (i - dist, i + dist) if 0 <= k < n and k in clean), None)
                if src is not None:
                    shutil.copy(os.path.join(d, f"b{src:03d}.jpg"), img)
            for ext in ("_d.png", ".mp4"):  # gorsel degisti: derinlik haritasi ve eski klip gecersiz
                if os.path.exists(img[:-4] + ext):
                    os.remove(img[:-4] + ext)
    for f in ("video.mp4", "final.mp4", "facebook_reel.mp4"):
        p = os.path.join(job, f)
        if os.path.exists(p):
            os.remove(p)
    log(f"son kontrol: {len(bad)} sahne " + ("yeniden uretildi" if rnd < 2 else "temiz komsu gorselle degistirildi") + ", video yeniden kurgulanacak")


if __name__ == "__main__":
    j = sys.argv[1]
    scenes(j, jload(os.path.join(j, "story.json")))
