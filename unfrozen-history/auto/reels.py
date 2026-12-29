"""PawPrint Reel fabrikasi: magaza urunleri icin 12-15 sn dikey Reels uretir, Telegram'a onaya gonderir, onaylananlari
Instagram + Facebook'a gunde en fazla 3 kez (slot saatlerinde) paylasir. YouTube kanallarinin akisina dokunmaz.

Video yapisi (Ahmet Celikbilek dersi + 3 saniye sistemi):
  1) 0-3 sn  kanca/problem : AI ile gercekci gundelik an (urun YOK), tek basit hareket (Wiro Kling, 5 sn klip)
  2) 3-6 sn  tepki/tuhaflik: ayni karakter ve hayvan, tek basit hareket, kucuk tuhaf detay (Wiro Kling)
  3) 6-12 sn urun          : urunun GERCEK fotograflari (CJ), yavas yakinlasma -> urun hep gercegiyle ayni gorunur
  Ustte kanca yazisi (ilk 3 sn), sonda "Comment PAW for the link". Kliplerde ses yok; altta tek parca hafif muzik.
  AI sahnelerde urun ve isik efekti hic gosterilmez (gercegine benzemeyebilir, iade riski).

Ayarlar: reels/<isim>.json (varsayilan pawprint). Anahtarlar .env: PAWPRINT_FB_PAGE_ID, PAWPRINT_FB_PAGE_TOKEN, PAWPRINT_IG_USER_ID
(onek yoksa ortak FB_PAGE_ID/FB_PAGE_TOKEN kullanilir). Wiro ve Cloudflare anahtarlari ortak.
Onay (approval=true): hazir video Telegram'a gelir. Telegram'a "ok <kod>" yaz -> siradaki slotta paylasilir. "iptal <kod>" -> paylasilmaz.
"ok hepsi" -> bekleyen hepsi onaylanir.

Kullanim (CHANNEL gerekmez; REEL=<isim> ile baska magaza):
  python reels.py tick            cron: onaylari oku, saati gelen slotta paylas, kuyruk eksikse 1 video uret
  python reels.py make [urun_id]  hemen 1 video uret (paylasmaz, Telegram'a onaya gonderir)
  python reels.py status          kuyruk, onay bekleyenler, bugunku paylasimlar, harcama
  python reels.py approve <kod>   elle onay   |  python reels.py reject <kod>
  python reels.py post <kod>      onayli videoyu simdi paylas (slot beklemeden)
  python reels.py whoami          Sayfaya bagli Instagram hesap kimligini yazar (PAWPRINT_IG_USER_ID icin)
  python reels.py probe           Cloudflare gorsel + 1 Wiro klip denemesi, gercek fiyat (~/samples/)"""
import datetime as dt, fcntl, glob, json, os, random, re, subprocess, sys, time
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
NAME = os.environ.get("REEL") or "pawprint"
CFG = json.load(open(os.path.join(ROOT, "reels", NAME + ".json"), encoding="utf-8"))

from common import E, download, gemini, jload, jsave, log  # noqa: E402

_pre = NAME.upper() + "_"
for _k, _v in list(os.environ.items()):
    if _k.startswith(_pre) and _v:
        os.environ[_k[len(_pre):]] = _v

DATA = os.path.expanduser(CFG.get("data_dir") or f"~/factory-data/{NAME}")
JOBS = os.path.join(DATA, "jobs")
STATE = os.path.join(DATA, "state.json")
os.makedirs(JOBS, exist_ok=True)
TZ = ZoneInfo(CFG.get("tz") or "America/New_York")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
W, H, FPS = 1080, 1920, 30
MCFG = {"model": "klingai/kling-v2-5-turbo", "mode": "std", **(CFG.get("motion") or {})}
CTA = f"Comment {CFG.get('cta_word', 'PAW')} for the link"

PLAN = """You are a short-form social media expert making an organic Instagram/TikTok Reel (12-15 seconds, vertical) for the pet store
"{name}". Audience: {audience}
Product (shown later ONLY from its real photos, never in your scenes): {what}. Price {price}, {shipping}.
Problem it solves: {problem}
Character for this video: {character}
Angle to use: {angle}

You write ONLY the first two AI shots; the video then cuts to real product photos with the call to action.
Shot 1 (0-3 s, hook/problem): a realistic everyday moment that shows the problem instantly, without words.
Shot 2 (3-6 s, reaction): the same person and the same pet, a relatable funny or emotional reaction. Put ONE small odd detail in the
scene that people will comment on (for example a sock on a lamp, a slipper in the fruit bowl). Never mention the product.
Rules for each shot:
- "image": an English prompt for a photorealistic vertical smartphone photo: who, where, light, camera angle. Real-looking people and
  animals, natural home light, one pet (never two animals touching), no text, no screens with writing, no product, no projector,
  no glowing light on the floor, no logos.
- "motion": ONE slow, simple, natural movement for a 5-second clip (e.g. "the dog slowly lifts its head and sighs", "she lowers her mug
  and laughs softly"). Never running, jumping, chasing, spinning, playing fetch, animals touching, or fast camera moves.
- "hook": on-screen text for the first 3 seconds, max 7 words, curiosity, no price, no emojis, natural American English.
  Do NOT reuse or closely copy these recent hooks: {recent}
- "caption": 70-110 words, natural American English, speaks to the problem, explains how the product helps (only true facts from the
  product line above, no fake claims, no fake reviews), states the price {price} and {shipping} openly, says the link is in the bio,
  and ends with: "Comment {cta} and we'll send you the link". Then 3-5 hashtags.
- Turkish translations for the owner: "hook_tr", "caption_tr".
Return ONLY JSON: {{"angle": "...", "hook": "...", "hook_tr": "...", "oddity": "...",
"shots": [{{"image": "...", "motion": "..."}}, {{"image": "...", "motion": "..."}}], "caption": "...", "caption_tr": "..."}}"""

ANGLES = [
    "rainy or snowy day, the pet is bored and restless indoors",
    "the owner comes home exhausted and the pet wants to play right now",
    "a senior pet who seems to have lost his spark",
    "the pet destroyed something out of boredom (a pillow, a shoe)",
    "a gift idea for someone who treats their pet like family",
    "a lazy Sunday, the pet staring at the owner hoping for attention",
]

ASK = """You check a photo for a social media video. It should show: "{scene}".
List only CLEAR defects:
- "anatomy": an animal or person with extra, missing or merged legs, paws, heads, eyes or fingers, a melted or deformed face or body
- "text": readable text, letters, logos or watermarks
- "glitch": warped, smeared, doubled or broken areas
- "product": a projector, gadget or glowing light pattern on the floor
If nothing is clearly wrong return an empty list. Return ONLY JSON: {{"defects": [{{"type": "anatomy", "detail": "..."}}]}}"""
NEG = ("text, letters, logo, watermark, extra legs, extra paws, merged animals, deformed face, morphing, distortion, fast motion, "
       "running, jumping, camera shake, glowing lights on floor, projector, cartoon")


# ---------------------------------------------------------------- yardimcilar
def state():
    return jload(STATE, {}) or {}


def save_state(s):
    jsave(STATE, s)


def today():
    return dt.datetime.now(TZ).strftime("%Y-%m-%d")


def spent_today():
    return float(state().get("spent", {}).get(today(), 0))


def add_spent(c):
    s = state()
    s.setdefault("spent", {})[today()] = round(float(s.get("spent", {}).get(today(), 0)) + float(c or 0), 4)
    save_state(s)


def jobs():
    return sorted(j for j in glob.glob(os.path.join(JOBS, "*")) if os.path.isdir(j))


def flag(j, name):
    return os.path.exists(os.path.join(j, name))


def touch(j, name, txt=""):
    open(os.path.join(j, name), "w").write(txt)


def code(j):
    return os.path.basename(j)


def status_of(j):
    for f in ("POSTED", "REJECTED", "FAILED", "APPROVED", "READY"):
        if flag(j, f):
            return f
    return "URETIMDE"


def ff(args):
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True)


def dur(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except Exception:
        return 0.0


# ---------------------------------------------------------------- plan
def make_plan(job, product):
    p = os.path.join(job, "plan.json")
    if os.path.exists(p):
        return jload(p)
    recent = [jload(os.path.join(j, "plan.json"), {}).get("hook", "") for j in jobs()[-20:]]
    s = state()
    k = int(s.get("rot", 0))
    s["rot"] = k + 1
    save_state(s)
    chars = CFG.get("characters") or ["a pet owner and their dog"]
    character = chars[k % len(chars)]
    angle = ANGLES[(k // len(chars) + k) % len(ANGLES)]
    pl = gemini("Return only JSON.", PLAN.format(name=CFG["name"], audience=CFG.get("audience", ""), what=product["what"],
                price=product["price"], shipping=product.get("shipping", ""), problem=product.get("problem", ""),
                character=character, angle=angle, recent="; ".join(h for h in recent if h) or "none", cta=CFG.get("cta_word", "PAW")), 0.9)
    if len(pl.get("shots", [])) < 2 or not pl.get("hook"):
        raise RuntimeError("plan eksik geldi: " + json.dumps(pl)[:300])
    pl.update(product=product["id"], character=character, created=time.time())
    jsave(p, pl)
    log(f"reel plan: {pl['hook']} ({angle})")
    return pl


# ---------------------------------------------------------------- gorsel + klip
def check_img(path, scene):
    import qc
    res = qc.vision(path, ASK.format(scene=scene[:300]))
    return [f"{d.get('type')}: {d.get('detail', '')}" for d in res.get("defects", []) if isinstance(d, dict)
            and d.get("type") in ("anatomy", "text", "glitch", "product")]


def scene_image(job, i, prompt):
    import images
    out = os.path.join(job, f"s{i}.jpg")
    if os.path.exists(out):
        return out
    full = prompt + " Photorealistic vertical smartphone photo, natural light, sharp focus, realistic animal anatomy, no text, no logos."
    last = []
    for a in range(3):
        images.cf(full, out, w=768, h=1344)
        last = check_img(out, prompt)
        if not last:
            return out
        log(f"gorsel {i} sorunlu ({a + 1}/3): {'; '.join(last)[:150]}")
        os.remove(out)
    raise RuntimeError(f"gorsel {i} 3 denemede duzgun cikmadi: {last}")


def wiro_clip(img, prompt, out):
    import requests, motion
    tf = out + ".task"
    tid = open(tf).read().strip() if os.path.exists(tf) else None
    if not tid:
        data = {"prompt": prompt[:2000], "negativePrompt": NEG, "duration": "5", "mode": MCFG["mode"], "ratio": "9:16"}
        with open(img, "rb") as f:
            r = requests.post(f"https://api.wiro.ai/v1/Run/{MCFG['model']}", headers=motion.headers(), data=data,
                              files={"inputImage": (os.path.basename(img), f, "image/jpeg")}, timeout=120)
        try:
            j = r.json()
        except Exception:
            j = {"raw": r.text[:300]}
        tid = j.get("taskid")
        if not tid:
            raise RuntimeError(f"Wiro klip baslamadi (HTTP {r.status_code}): {json.dumps(j)[:300]}")
        open(tf, "w").write(str(tid))
    cost = motion.wait(str(tid), out)
    os.remove(tf)
    return cost


def check_clip(clip, scene):
    fdir = clip[:-4] + "_qc"
    os.makedirs(fdir, exist_ok=True)
    for k, t in enumerate((0.8, 2.4, 4.0)):
        f = os.path.join(fdir, f"{k}.jpg")
        ff(["-ss", str(t), "-i", clip, "-frames:v", "1", "-q:v", "3", f])
        if not os.path.exists(f):
            return ["kare alinamadi"]
        p = check_img(f, scene)
        if p:
            return p
    return []


def scene_clip(job, i, shot):
    """Gorselden 5 sn klip. Sorunluysa 1 kez yeniden denenir; yine sorunluysa (ya da bakiye yoksa) fotograf yavas yakinlasma olur."""
    out = os.path.join(job, f"c{i}.mp4")
    rec = jload(os.path.join(job, "clips.json"), {}) or {}
    if str(i) in rec:
        return out if rec[str(i)] == "clip" else None
    img = scene_image(job, i, shot["image"])
    res = "still"
    if E("WIRO_API_KEY") and spent_today() < float(CFG.get("daily_budget_usd", 2.5)):
        for a in range(2):
            try:
                add_spent(wiro_clip(img, shot["motion"] + ". Slow, natural, realistic movement only. Keep the exact scene, people and animal.", out))
                probs = check_clip(out, shot["image"])
            except Exception as e:
                probs = [str(e)[:200]]
                if any(k in str(e).lower() for k in ("balance", "insufficient", "credit", "baslamadi")):
                    break
            if not probs:
                res = "clip"
                break
            log(f"klip {i} sorunlu ({a + 1}/2): {'; '.join(probs)[:150]}")
            if os.path.exists(out):
                os.remove(out)
    rec[str(i)] = res
    jsave(os.path.join(job, "clips.json"), rec)
    return out if res == "clip" else None


# ---------------------------------------------------------------- kurgu
def seg_from_clip(clip, d, out):
    ff(["-i", clip, "-t", f"{d:.2f}", "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},format=yuv420p",
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", out])


def seg_from_still(img, d, out, zoom_in=True):
    """Fotograf: arka plan ayni fotografin bulanik hali (dikeye doldurur), onde fotograf, yavas yakinlasma."""
    n = int(d * FPS)
    z = "min(1+0.0012*on,1.12)" if zoom_in else "max(1.12-0.0012*on,1)"
    vf = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:5,eq=brightness=-0.05[bg];"
          f"[0:v]scale={W - 60}:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,"
          f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS},format=yuv420p[v]")
    ff(["-i", img, "-filter_complex", vf, "-map", "[v]", "-frames:v", str(n), "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "19", out])


def wrap(t, n=20):
    words, lines, cur = t.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n and cur:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines[:3]


def esc(t):
    return t.replace("\\", "\\\\").replace("'", "\u2019").replace(":", "\\:").replace("%", "\\%")


def music(job):
    """Tek parca hafif muzik (Wiro ElevenLabs). Kutuphanede en fazla 4 varyant; yoksa muziksiz."""
    lib = os.path.join(DATA, "music")
    os.makedirs(lib, exist_ok=True)
    have = sorted(glob.glob(os.path.join(lib, "*.mp3")))
    if len(have) < 4 and E("WIRO_API_KEY"):
        import sfx
        sfx.VOCAB["reel_music"] = ("gentle warm acoustic background music, soft ukulele and light piano, cozy and happy, steady rhythm", 22, True)
        p = os.path.join(lib, f"m{len(have) + 1}.mp3")
        if sfx.generate("reel_music", p):
            have.append(p)
    return random.Random(code(job)).choice(have) if have else None


def render(job, pl, product):
    out = os.path.join(job, "final.mp4")
    if os.path.exists(out):
        return out
    rnd = random.Random(code(job))
    d1, d2 = rnd.uniform(3.0, 3.6), rnd.uniform(2.6, 3.3)
    d3, d4 = rnd.uniform(2.6, 3.2), rnd.uniform(3.0, 3.6)
    segs = []
    for i, (shot, d) in enumerate(zip(pl["shots"][:2], (d1, d2)), 1):
        clip = scene_clip(job, i, shot)
        s = os.path.join(job, f"seg{i}.mp4")
        if clip:
            seg_from_clip(clip, d, s)
        else:
            seg_from_still(os.path.join(job, f"s{i}.jpg"), d, s, zoom_in=i == 1)
        segs.append(s)
    photos = product.get("photos") or []
    if not photos:
        raise RuntimeError("urunun fotografi yok (reels/<isim>.json -> photos)")
    pick = rnd.sample(photos, min(2, len(photos))) if len(photos) > 1 else photos * 2
    for k, (url, d) in enumerate(zip(pick, (d3, d4)), 3):
        ph = os.path.join(job, f"p{k}.jpg")
        if not os.path.exists(ph):
            download(url, ph)
        s = os.path.join(job, f"seg{k}.mp4")
        seg_from_still(ph, d, s, zoom_in=k == 3)
        segs.append(s)
    lst = os.path.join(job, "segs.txt")
    open(lst, "w").write("".join(f"file '{s}'\n" for s in segs))
    raw = os.path.join(job, "raw.mp4")
    ff(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", raw])
    total = dur(raw)
    # yazilar: telefonun guvenli alani (ust %16-35, sag butonlardan uzak)
    draws = []
    for n, line in enumerate(wrap(pl["hook"])):
        draws.append(f"drawtext=fontfile={FONT}:text='{esc(line)}':fontsize=66:fontcolor=white:borderw=6:bordercolor=black@0.85:"
                     f"x=(w-text_w)/2-30:y=h*0.17+{n * 84}:enable='lt(t,{d1:.2f})'")
    cs = max(total - d4, 0)
    draws.append(f"drawtext=fontfile={FONT}:text='{esc(CTA)}':fontsize=54:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=22:"
                 f"x=(w-text_w)/2-30:y=h*0.20:enable='gte(t,{cs:.2f})'")
    m = music(job)
    tmp = out + ".tmp.mp4"
    if m:
        ff(["-i", raw, "-i", m, "-filter_complex",
            f"[0:v]{','.join(draws)}[v];[1:a]atrim=0:{total:.2f},asetpts=N/SR/TB,volume=0.35,afade=t=in:d=0.6,"
            f"afade=t=out:st={max(total - 1.2, 0):.2f}:d=1.2[a]", "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "19", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", tmp])
    else:
        ff(["-i", raw, "-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=r=44100:cl=stereo", "-filter_complex", f"[0:v]{','.join(draws)}[v]",
            "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-c:a", "aac", "-shortest",
            "-movflags", "+faststart", tmp])
    os.replace(tmp, out)
    log(f"reel hazir: {out} ({total:.1f} sn)")
    return out


# ---------------------------------------------------------------- telegram
def tg_ready():
    return bool(E("TELEGRAM_BOT_TOKEN") and E("TELEGRAM_CHAT_ID"))


def send_review(job, pl):
    if not tg_ready():
        log("telegram ayarli degil: video onay icin gonderilemedi (reels.py approve <kod> ile elle onaylanabilir)")
        return
    import review
    c = code(job)
    cap = (f"🐾 {CFG['name']} — yeni Reel ({c})\nKanca: {pl['hook']}\n(TR: {pl.get('hook_tr', '')})\n\n"
           + (f"Onay: ok {c}    İptal: iptal {c}" if CFG.get("approval", True) else "Onay kapalı: sıradaki slotta otomatik paylaşılır."))
    with open(os.path.join(job, "final.mp4"), "rb") as f:
        review.api("sendVideo", {"chat_id": E("TELEGRAM_CHAT_ID"), "caption": cap[:1024], "supports_streaming": "true"}, {"video": f})
    txt = f"Açıklama ({c}):\n\n{pl['caption']}\n\n— Türkçesi —\n{pl.get('caption_tr', '')}"
    review.api("sendMessage", {"chat_id": E("TELEGRAM_CHAT_ID"), "text": txt[:4000]})


def read_approvals():
    if not tg_ready():
        return
    import review
    s = state()
    try:
        r = review.api("getUpdates", {"offset": int(s.get("tg_offset", 0)), "timeout": 0, "allowed_updates": json.dumps(["message"])})
    except Exception as e:
        log("telegram okunamadi:", str(e)[:150])
        return
    pending = {code(j): j for j in jobs() if status_of(j) == "READY"}
    for u in r.get("result", []):
        s["tg_offset"] = u["update_id"] + 1
        msg = u.get("message") or {}
        if str((msg.get("chat") or {}).get("id")) != str(E("TELEGRAM_CHAT_ID")):
            continue
        m = re.match(r"^\s*(ok|onay|evet|iptal|sil|hayir|hayır)\s+(\S+)", (msg.get("text") or "").lower())
        if not m:
            continue
        verb, target = m.groups()
        keys = list(pending) if target in ("hepsi", "all") else [target]
        for k in keys:
            if k in pending:
                touch(pending[k], "APPROVED" if verb in ("ok", "onay", "evet") else "REJECTED", str(time.time()))
                log(f"reel {k}: {'onaylandi' if verb in ('ok', 'onay', 'evet') else 'iptal edildi'}")
                review.api("sendMessage", {"chat_id": E("TELEGRAM_CHAT_ID"),
                                           "text": f"{k}: " + ("onaylandı, sıradaki slotta paylaşılacak ✅" if verb in ("ok", "onay", "evet") else "iptal edildi")})
    save_state(s)


# ---------------------------------------------------------------- paylasim
V = E("FB_GRAPH_VERSION") or "v21.0"


def ig_post(path, caption):
    import requests
    ig, tok = E("IG_USER_ID"), E("IG_ACCESS_TOKEN") or E("FB_PAGE_TOKEN")
    if not (ig and tok):
        raise RuntimeError("IG_USER_ID / FB_PAGE_TOKEN yok (.env: PAWPRINT_IG_USER_ID)")
    g = f"https://graph.facebook.com/{V}"
    r = requests.post(f"{g}/{ig}/media", data={"media_type": "REELS", "upload_type": "resumable", "caption": caption,
                                               "share_to_feed": "true", "access_token": tok}, timeout=120).json()
    if "id" not in r:
        raise RuntimeError(f"Instagram kapsayici acilamadi: {json.dumps(r)[:300]}")
    cid, uri = r["id"], r.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{V}/{r['id']}"
    with open(path, "rb") as f:
        u = requests.post(uri, data=f.read(), headers={"Authorization": f"OAuth {tok}", "offset": "0",
                                                       "file_size": str(os.path.getsize(path))}, timeout=600).json()
    if not u.get("success", True):
        raise RuntimeError(f"Instagram yukleme hatasi: {json.dumps(u)[:300]}")
    for _ in range(60):
        st = requests.get(f"{g}/{cid}", params={"fields": "status_code,status", "access_token": tok}, timeout=60).json()
        if st.get("status_code") == "FINISHED":
            break
        if st.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram isleme hatasi: {json.dumps(st)[:300]}")
        time.sleep(10)
    p = requests.post(f"{g}/{ig}/media_publish", data={"creation_id": cid, "access_token": tok}, timeout=120).json()
    if "id" not in p:
        raise RuntimeError(f"Instagram yayinlanamadi: {json.dumps(p)[:300]}")
    return p["id"]


def post(job):
    import fb_upload
    from common import telegram
    pl = jload(os.path.join(job, "plan.json"), {})
    path = os.path.join(job, "final.mp4")
    done = jload(os.path.join(job, "posted.json"), {}) or {}
    errs = []
    for plat in CFG.get("platforms", ["instagram", "facebook"]):
        if plat in done:
            continue
        try:
            if plat == "instagram":
                done[plat] = ig_post(path, pl["caption"])
            elif plat == "facebook":
                page, tok = E("FB_PAGE_ID"), E("FB_PAGE_TOKEN")
                if not (page and tok):
                    raise RuntimeError("FB_PAGE_ID / FB_PAGE_TOKEN yok")
                done[plat] = fb_upload.upload_reel(page, tok, path, pl["caption"], None)
            log(f"reel {code(job)} {plat}'da paylasildi: {done[plat]}")
        except Exception as e:
            errs.append(f"{plat}: {str(e)[:200]}")
            log(f"reel {code(job)} {plat} hatasi:", str(e)[:200])
        jsave(os.path.join(job, "posted.json"), done)
    if done:
        touch(job, "POSTED", json.dumps(done))
    telegram(f"🐾 {CFG['name']} Reel {code(job)}: " + (f"paylaşıldı ({', '.join(done)})" if done else "paylaşılamadı")
             + (("\nSorun: " + " | ".join(errs)) if errs else ""))
    return done


def due_slot():
    """Saati gelmis (son 3 saat icinde) ve bugun kullanilmamis slot."""
    now = dt.datetime.now(TZ)
    used = state().get("slots", {}).get(today(), [])
    if len(used) >= int(CFG.get("max_per_day", 3)):
        return None
    for sl in CFG.get("slots", []):
        hh, mm = map(int, sl.split(":"))
        t = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if sl not in used and t <= now < t + dt.timedelta(hours=3):
            return sl
    return None


def use_slot(sl):
    s = state()
    s.setdefault("slots", {}).setdefault(today(), []).append(sl)
    s["slots"] = {k: v for k, v in s["slots"].items() if k >= (dt.datetime.now(TZ) - dt.timedelta(days=14)).strftime("%Y-%m-%d")}
    save_state(s)


def try_post():
    sl = due_slot()
    if not sl:
        return
    want = "APPROVED" if CFG.get("approval", True) else "READY"
    q = [j for j in jobs() if status_of(j) == want]
    if not q:
        if [j for j in jobs() if status_of(j) == "READY"]:
            log(f"slot {sl}: onay bekleyen video var, onaylanan yok (Telegram'a 'ok <kod>' yaz)")
        return
    use_slot(sl)
    post(q[0])


# ---------------------------------------------------------------- uretim
def produce(product_id=None):
    prods = [p for p in CFG.get("products", []) if p.get("photos")]
    if product_id:
        prods = [p for p in prods if p["id"] == product_id]
    if not prods:
        raise RuntimeError("uretilecek urun yok (photos dolu bir urun lazim)")
    job = next((j for j in jobs() if status_of(j) == "URETIMDE"), None)
    if not job:
        job = os.path.join(JOBS, dt.datetime.now(TZ).strftime("%Y%m%d-%H%M"))
        os.makedirs(job, exist_ok=True)
        jsave(os.path.join(job, "meta.json"), {"product": prods[len(jobs()) % len(prods)]["id"]})
    meta = jload(os.path.join(job, "meta.json"), {}) or {}
    product = next((p for p in prods if p["id"] == meta.get("product")), prods[0])
    try:
        pl = make_plan(job, product)
        render(job, pl, product)
        touch(job, "READY", str(time.time()))
        send_review(job, pl)
        return job
    except Exception as e:
        n = int((jload(os.path.join(job, "meta.json"), {}) or {}).get("tries", 0)) + 1
        meta["tries"] = n
        jsave(os.path.join(job, "meta.json"), meta)
        log(f"reel uretim hatasi ({n}/3): {str(e)[:300]}")
        if n >= 3:
            touch(job, "FAILED", str(e)[:500])
            from common import telegram
            telegram(f"🐾 {CFG['name']}: Reel {code(job)} üretilemedi: {str(e)[:300]}")
        raise


def queue_size():
    return sum(1 for j in jobs() if status_of(j) in ("READY", "APPROVED"))


def main_lock():
    """YouTube fabrikasiyla ayni anda agir is yapilmasin: ortak kilit bos degilse uretim bu tura atlanir."""
    f = open("/tmp/unfrozen.lock", "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def tick():
    if not CFG.get("enabled", True):
        return
    read_approvals()
    try_post()
    if queue_size() >= int(CFG.get("queue_target", 6)) or spent_today() >= float(CFG.get("daily_budget_usd", 2.5)):
        return
    lk = main_lock()
    if not lk:
        log("fabrika mesgul, reel uretimi sonraki tura")
        return
    try:
        produce()
    except Exception:
        pass
    finally:
        lk.close()


def status():
    s = state()
    print(f"== {CFG['name']}  slotlar {', '.join(CFG.get('slots', []))} ({CFG.get('tz')})  onay={'acik' if CFG.get('approval', True) else 'kapali'}")
    print(f"   bugun paylasilan slotlar: {', '.join(s.get('slots', {}).get(today(), [])) or '-'}   bugunku Wiro harcamasi: ${spent_today():.2f}"
          f" / ${float(CFG.get('daily_budget_usd', 2.5)):.2f}")
    print(f"   kuyruk (hazir+onayli): {queue_size()} / hedef {CFG.get('queue_target', 6)}")
    for j in jobs()[-12:]:
        pl = jload(os.path.join(j, "plan.json"), {}) or {}
        print(f"   {code(j)}  {status_of(j):9}  {pl.get('hook', '')[:60]}")


def whoami():
    import requests
    page, tok = E("FB_PAGE_ID"), E("FB_PAGE_TOKEN")
    r = requests.get(f"https://graph.facebook.com/{V}/{page}", params={"fields": "name,instagram_business_account{id,username}",
                                                                      "access_token": tok}, timeout=60).json()
    print(json.dumps(r, indent=1))
    ig = (r.get("instagram_business_account") or {}).get("id")
    if ig:
        print(f"\n.env'ye yaz:  {NAME.upper()}_IG_USER_ID={ig}")


def probe():
    import images
    out = os.path.expanduser("~/samples")
    os.makedirs(out, exist_ok=True)
    img = os.path.join(out, "reel_probe.jpg")
    prompt = ("Photorealistic vertical smartphone photo of a bored golden retriever lying on a living room rug on a rainy afternoon, "
              "chin on the floor, looking up at the camera, natural window light, no text")
    images.cf(prompt, img, w=768, h=1344)
    print("gorsel:", img, "sorunlar:", check_img(img, prompt) or "yok")
    clip = os.path.join(out, "reel_probe.mp4")
    c = wiro_clip(img, "the dog slowly lifts its head and sighs. Slow, natural, realistic movement only.", clip)
    print(f"klip: {clip}  maliyet: ${c:.3f}  sorunlar: {check_clip(clip, prompt) or 'yok'}")


if __name__ == "__main__":
    a = sys.argv[1:] or ["tick"]
    if a[0] == "tick":
        tick()
    elif a[0] == "make":
        j = produce(a[1] if len(a) > 1 else None)
        print("hazir:", os.path.join(j, "final.mp4"))
    elif a[0] == "status":
        status()
    elif a[0] in ("approve", "reject") and len(a) > 1:
        touch(os.path.join(JOBS, a[1]), "APPROVED" if a[0] == "approve" else "REJECTED", str(time.time()))
        print(a[1], "->", "onaylandi" if a[0] == "approve" else "iptal")
    elif a[0] == "post" and len(a) > 1:
        print(post(os.path.join(JOBS, a[1])))
    elif a[0] == "whoami":
        whoami()
    elif a[0] == "probe":
        probe()
    else:
        print(__doc__)
