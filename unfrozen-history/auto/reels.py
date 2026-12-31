"""PawPrint Reel fabrikasi: magaza urunleri icin 12-15 sn dikey Reels uretir, Telegram'a onaya gonderir, onaylananlari
Instagram + Facebook'a gunde en fazla 3 kez (slot saatlerinde) paylasir. YouTube kanallarinin akisina dokunmaz.

Video yapisi (Ahmet Celikbilek tarzi hizli kurgu, sabit gorsel YOK):
  - 5 AI klip (Wiro Kling, 5 sn): kanca/problem, sahip, tuhaflik, hayvan bir seyi fark eder, sevinc. Ayni kisi, ayni hayvan, ayni oda
    (ilk sahip karesi digerlerine referans).
  - Kontrol ajani her klibi 0.25 sn arayla kare kare izler (Cloudflare gorme modeli + ani sicrama olcumu). Bozuk kareler atilir,
    temiz yerlerden 0.6-1.0 sn kesitler alinir. Temiz yeri yetmeyen klip 1 kez yeniden uretilir.
  - Araya urunun GERCEK videosundan (CJ) hareket eden isik kesitleri girer; son kesitte "Comment PAW for the link".
  - Biten video da bastan sona kare kare kontrol edilir; hatali kesit cikarilip kurgu yenilenir (en fazla 3 tur).
  Kanca yazisi dil kontrolunden gecer. AI sahnelerde urun/isik hic cizilmez. Tek parca hafif muzik.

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
  python reels.py probe           Cloudflare gorsel + 1 Wiro klip denemesi, gercek fiyat (~/samples/)
  python reels.py library [kopek] [kedi]  urun wow klibi kutuphanesi (varsayilan 5 kopek + 3 kedi, bir kez ~$1.7)
  python reels.py probe2 [n]      gercek urun fotografindan tek klip + ajan kontrolu, Telegram'a gonderir (~$0.21)"""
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

PLAN = """You are a short-form social media expert making an organic Instagram/TikTok Reel (about 12 seconds, vertical, fast cuts like a
viral pet video) for the pet store "{name}". Audience: {audience}
Product (never drawn by AI; real footage of its moving light is cut in later): {what}. Price {price}, {shipping}.
Problem it solves: {problem}
Character for this video: {character}
Pet rule: {pet_rule}
Angle to use: {angle}

Write 3 AI shots of ONE continuous little story: the SAME person, the SAME pet, the SAME room, the same day. After them the editor cuts
to real clips of the product with a golden retriever playing with its light. The editor uses the best 0.6-1.0 seconds of each
5-second clip, so every shot must start with clear action from its first second. People and pets must DO something visible, never
stand still and stare at the camera.
Roles, in this order:
 1 "hook"    : close-up of the pet showing the problem instantly and clearly (sighing with its chin on the floor at a rainy window,
               dragging a chewed pillow, pushing a toy at the owner's feet), pet only
 2 "owner"   : the person with the pet, a clear relatable action (rubs her tired eyes on the couch while the dog nudges her hand,
               holds up a torn pillow and laughs in disbelief). Put ONE small odd detail in the room people will comment on
               (a sock on the lamp, a slipper in the fruit bowl)
 3 "notice"  : the pet suddenly perks up, ears up, head turning, eyes following something moving on the floor OUTSIDE the frame
Rules for each shot:
- "image": an English prompt for a photorealistic vertical smartphone photo: who, where, light, camera distance. Describe the person and the
  pet with the SAME exact words in every shot (age, hair, clothes, breed, color). Natural home light, one pet, nothing touching the pet's
  face, no text, no screens, no logos, NO projector, NO gadget, NO glowing light or light pattern anywhere in the picture.
- "motion": ONE small natural movement for a 5-second clip that starts right away (e.g. "the dog slowly lifts its head and its ears perk up",
  "she covers her mouth and laughs"). Never running, jumping, chasing, spinning, animals touching people's faces, or fast camera moves.
- On-screen story text, 3 short lines that tell the story even with the sound off, matching THIS angle and these shots
  (problem -> funny turn -> solution), each 3-7 words, complete natural sentences a real American pet owner would write, no price,
  no emojis:
  "hook" (problem, first 2 s, curiosity; e.g. "My dog was bored out of his mind"),
  "turn" (the funny or emotional moment; e.g. "He started eating my pillows"),
  "solution" (when the product appears; e.g. "Now he chases these every night").
  Do NOT reuse or closely copy these recent hooks: {recent}
- "caption": 70-110 words, natural American English, speaks to the problem, explains how the product helps (only true facts from the
  product line above, no fake claims, no fake reviews), states the price {price} and {shipping} openly, says the link is in the bio,
  and ends with: "Comment {cta} and we'll send you the link". Then 3-5 hashtags.
- Turkish translations for the owner: "hook_tr", "caption_tr".
Return ONLY JSON: {{"angle": "...", "hook": "...", "hook_tr": "...", "turn": "...", "turn_tr": "...", "solution": "...",
"solution_tr": "...", "oddity": "...", "shots": [{{"role": "hook", "image": "...", "motion": "..."}}, ... 3 shots],
"caption": "...", "caption_tr": "..."}}"""

HOOK_CHECK = """You are an American social media editor. Check this on-screen Reel hook: "{hook}"
It must be a complete, grammatical, natural sentence (3-7 words) that a real American pet owner would write, with a clear meaning.
If it is good return it unchanged. If it is awkward, broken or unclear, rewrite it with the same idea.
Return ONLY JSON: {{"ok": true or false, "hook": "final hook", "hook_tr": "Turkish translation"}}"""

FALLBACK_HOOKS = [("My dog hates rainy days", "Köpeğim yağmurlu günlerden nefret ediyor"),
                  ("He was so bored. Until this", "Çok sıkılmıştı. Ta ki bu gelene kadar"),
                  ("Rainy day? Not anymore", "Yağmurlu gün mü? Artık sorun değil"),
                  ("Grandma found the cure for boredom", "Nine can sıkıntısının çaresini buldu"),
                  ("Every bored pet needs this", "Sıkılan her evcil hayvanın buna ihtiyacı var")]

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
- "product": a projector, gadget or glowing light pattern
If nothing is clearly wrong return an empty list. Return ONLY JSON: {{"defects": [{{"type": "anatomy", "detail": "..."}}]}}"""

ASK_GRID = """This picture is a 2x2 grid of 4 consecutive frames from a short AI video, 0.25 seconds apart, numbered
1 = top-left, 2 = top-right, 3 = bottom-left, 4 = bottom-right. The video should show: "{scene}".
Check EVERY frame carefully, like a strict video editor, for CLEAR defects that a viewer would notice:
- "anatomy": extra, missing, merged or melting legs, paws, tails, heads, eyes, ears, hands or fingers; a face that is deformed or morphing
- "morph": a person or animal changing shape, size, breed, color or identity between frames; objects appearing or melting
- "duplicate": two copies of the same animal or person, or a second animal appearing that should not be there
- "text": readable text, letters, logos or watermarks
- "glitch": smeared, warped, doubled, blurry-smudged or broken areas
- "product": a projector, gadget or glowing light pattern
Ignore normal motion blur and small changes in pose. Return ONLY JSON:
{{"bad": [frame numbers with defects], "defects": [{{"frame": 2, "type": "anatomy", "detail": "..."}}]}}"""

NEG = ("text, letters, logo, watermark, extra legs, extra paws, extra tail, merged animals, deformed face, morphing, melting, distortion, "
       "fast motion, running, jumping, camera shake, glowing lights, light pattern, projector, cartoon, slow start")
ASK_GRID_P = """This picture is a 2x2 grid of 4 consecutive frames from a short video, 0.25 seconds apart, numbered
1 = top-left, 2 = top-right, 3 = bottom-left, 4 = bottom-right. It shows {qc_desc}
Check EVERY frame carefully, like a strict video editor, for CLEAR defects a viewer would notice:
- "anatomy": the pet with extra, missing, merged or melting legs, paws, tails, heads, eyes or ears; a deformed face
- "morph": {qc_obj} changing shape, size or color, growing extra parts or melting; the pet changing breed, species or size;
  objects appearing or melting
- "duplicate": two pets or two copies of the same animal
- "text": readable text, letters, logos or watermarks
- "glitch": smeared, warped, doubled or broken areas
Ignore motion blur and intended product motion. Return ONLY JSON:
{{"bad": [frame numbers with defects], "defects": [{{"frame": 2, "type": "anatomy", "detail": "..."}}]}}"""
ASK_FINAL = """This picture is a 2x2 grid of 4 frames from a finished fast-cut pet video, 0.25 seconds apart, numbered 1 = top-left,
2 = top-right, 3 = bottom-left, 4 = bottom-right. Frames may come from DIFFERENT shots (hard cuts): that is intended, never report it.
{final_note}
Check EVERY frame on its own, like a strict video editor, for CLEAR defects a viewer would notice:
- "anatomy": extra, missing, merged or melting legs, paws, tails, heads, eyes, ears, hands or fingers; a deformed face
- "text": readable text, letters, logos or watermarks
- "glitch": smeared, warped, doubled or broken areas
Ignore motion blur. Return ONLY JSON: {{"bad": [frame numbers with defects], "defects": [{{"frame": 2, "type": "anatomy", "detail": "..."}}]}}"""
STEP = 0.25  # QC ajaninin kare araligi (sn)
P_DEFAULT = {  # urun bazli metinler; urun json'unda ayni anahtar varsa o kullanilir (varsayilan: PawChase)
    "qc_desc": "a puppy-shaped toy projector on a white base in the foreground projecting glowing rings and light squirrels on a "
               "carpet, and a pet. The glowing light shapes are intended.",
    "qc_obj": "the projector",
    "final_note": "Glowing rings and little light animals on a gray floor are the real product footage and are intended.",
    "keep": "Keep the projector exactly the same shape and color, it does not move.",
    "story": "then cuts to real clips of the product with a {pet} playing with its light.\nThe story: the pet is bored and restless at "
             "home (the problem), then the product fixes it.",
    "hook_ex": '"My dog was bored out of his mind", "He gave me this look every single day"',
    "sol_ex": '"Now he chases these every night"',
    "score_desc": "a puppy-shaped projector toy that projects glowing light shapes on the floor for pets to chase",
    "wow": "pet + light",
}


def pt(product, key):
    return (product or {}).get(key) or P_DEFAULT[key]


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
def fix_hook(hook):
    """Kanca dil/anlam kontrolunden gecer; olmazsa hazir listeden secilir."""
    h = (hook or "").strip().strip('"')
    try:
        r = gemini("Return only JSON.", HOOK_CHECK.format(hook=h), 0.2)
        nh = (r.get("hook") or "").strip().strip('"')
        if nh and 2 <= len(nh.split()) <= 8:
            return nh, r.get("hook_tr") or "", bool(r.get("ok", True))
    except Exception as e:
        log("kanca kontrolu calismadi:", str(e)[:150])
    return None, None, False


STOCK_PLAN = """You are a short-form social media expert making an organic Instagram Reel (about 10 seconds, vertical, fast cuts) for the
pet store "{name}". Audience: {audience}
Product: {what}. Price {price}, {shipping}.
The video opens with REAL stock footage, {story}
Clip A (first 3-4 s) shows: "{desc1}". Clip B (next 2 s) shows: "{desc2}".
Write on-screen story text that never
contradicts what these clips show (never describe an action that is not in the clip), 3 lines,
each 3-7 words, complete natural sentences a real American pet owner would write, no price, no emojis:
  "hook" (over clip A: a strong scroll-stopping curiosity line about the problem, e.g. {hook_ex}),
  "turn" (over clip B, the funny or emotional moment), "solution" (when the product appears,
  about the pet, not the brand name, e.g. {sol_ex}).
Do NOT reuse or closely copy these recent hooks: {recent}
"caption": 70-110 words, natural American English, speaks to the problem, explains how the product helps (only true facts from the
product line above, no fake claims, no fake reviews), states the price {price} and {shipping} openly, says the link is in the bio,
and ends with: "Comment {cta} and we'll send you the link". Then 3-5 hashtags.
Turkish translations for the owner: "hook_tr", "turn_tr", "solution_tr", "caption_tr".
Return ONLY JSON: {{"hook": "...", "hook_tr": "...", "turn": "...", "turn_tr": "...", "solution": "...", "solution_tr": "...",
"caption": "...", "caption_tr": "..."}}"""
STOCK_Q = {"problem": ["bored {q} lying on floor at home", "{q} lying on rug indoors", "{q} looking out window at home",
                       "sad {q} on couch", "{q} lying on sofa bored", "{q} resting head on floor indoors", "{q} waiting at home"],
           "reaction": ["{q} playing indoors", "{q} playing with toy at home", "excited {q} living room", "{q} tilting head indoors",
                        "{q} jumping at home", "playful {q} on carpet", "{q} running in house"]}
OUTDOOR = re.compile(r"\b(beach|ocean|sea|wave|waves|park|patio|garden|yard|grass|field|outdoor|outdoors|outside|snow|forest|"
                     r"lake|river|street|walk|walking|leash|mountain|sand|car|boat|pool|trail|meadow|road|sunset|deck|stroller|bike|cafe|"
                     r"restaurant|store|shop|vet|bath|bathtub|groom|grooming|costume|christmas|halloween)\b", re.I)
ACTIVE = re.compile(r"\b(play|plays|playing|playful|run|runs|running|jump|jumping|fetch|chasing|happy|excited|zoomies)\b", re.I)
SPECIES = {"cat": re.compile(r"\b(cat|cats|kitten|kittens|kitty|tabby)\b", re.I),
           "dog": re.compile(r"\b(dog|dogs|puppy|puppies|pup|retriever|corgi|chihuahua|labrador)\b", re.I)}


def stock_ok(slug, q, kind):
    """Video aciklamasi hikayeye uyuyor mu: dogru tur var, diger tur yok, tek hayvan, ev ici; problem sahnesi sakin."""
    sp = "cat" if SPECIES["cat"].search(q) else "dog"
    other = "dog" if sp == "cat" else "cat"
    if not SPECIES[sp].search(slug) or SPECIES[other].search(slug) or OUTDOOR.search(slug):
        return False
    if re.search(r"\b(two|three|dogs|cats|puppies|kittens|group|family|people|children|kids)\b", slug, re.I):
        return False
    if kind == "problem" and ACTIVE.search(slug):
        return False
    return True


def pexels(query):
    import requests
    r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": E("PEXELS_API_KEY")},
                     params={"query": query, "orientation": "portrait", "per_page": 30}, timeout=60)
    r.raise_for_status()
    return r.json().get("videos") or []


def stock_pick(job, n, kind, q, rnd, sq=None):
    """Pexels'ten (ucretsiz, ticari kullanima acik) dikey gercek video secer; daha once kullanilanlari atlar."""
    s = state()
    used = set(s.get("stock_used", []))
    queries = [x.format(q=q) for x in ((sq or {}).get(kind) or STOCK_Q[kind])]
    rnd.shuffle(queries)
    for qq in queries:
        try:
            vids = pexels(qq)
        except Exception as e:
            log("pexels arama hatasi:", str(e)[:150])
            continue
        vids = [v for v in vids if str(v.get("id")) not in used and 4 <= (v.get("duration") or 0) <= 40]
        rnd.shuffle(vids)
        for v in vids:
            files = [f for f in v.get("video_files") or [] if (f.get("height") or 0) > (f.get("width") or 0) >= 700
                     and (f.get("height") or 0) <= 2000 and str(f.get("link", "")).startswith("https")]
            if not files:
                continue
            slug0 = re.sub(r"[-/]+", " ", re.sub(r"^.*/video/|-?\d+/?$", "", v.get("url", ""))).strip()
            if not slug0 or not stock_ok(slug0, q, kind):
                used.add(str(v["id"]))
                continue
            f = sorted(files, key=lambda f: abs((f.get("height") or 0) - 1920))[0]
            raw = os.path.join(job, f"stock{n}_src.mp4")
            download(f["link"], raw)
            out = os.path.join(job, f"c{n}.mp4")
            ff(["-i", raw, "-t", "12", "-vf", "scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,fps=30,format=yuv420p",
                "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", out])
            os.remove(raw)
            try:
                import qc
                fr = os.path.join(job, f"stock{n}_chk.jpg")
                ff(["-ss", "1.5", "-i", out, "-frames:v", "1", "-q:v", "3", fr])
                chk = qc.vision(fr, "Look at this video frame. Is the scene INDOORS inside a home (room, couch, bed, floor, kitchen)? "
                                    "Is there exactly one animal and is it a " + ("cat" if SPECIES["cat"].search(q) else "dog") +
                                    "? Return ONLY JSON: {\"indoor\": true or false, \"one_animal\": true or false, \"right_animal\": true or false}")
                if chk.get("indoor") is False or chk.get("one_animal") is False or chk.get("right_animal") is False:
                    log(f"stok video elendi (dis mekan / hayvan uymuyor): {slug0}")
                    used.add(str(v["id"]))
                    os.remove(out)
                    continue
            except Exception as e:
                log("stok kare kontrolu atlandi:", str(e)[:100])
            slug = re.sub(r"[-/]+", " ", re.sub(r"^.*/video/|-?\d+/?$", "", v.get("url", ""))).strip() or qq
            if OUTDOOR.search(slug):
                used.add(str(v["id"]))
                continue
            used.add(str(v["id"]))
            s = state()
            s["stock_used"] = sorted(used)[-500:]
            save_state(s)
            log(f"stok video {n}: {slug} (pexels {v['id']}, {v.get('user', {}).get('name', '')})")
            return {"role": "hook" if kind == "problem" else "owner", "stock": v["id"], "image": slug, "query": qq,
                    "credit": v.get("user", {}).get("name", "")}
    raise RuntimeError(f"pexels'te uygun video bulunamadi: {q} {kind}")


LIB = os.path.join(DATA, "library")


def lib_index():
    return jload(os.path.join(LIB, "lib.json"), []) or []


def build_library(n_dog=5, n_cat=3, product_id=None):
    """Urun wow klibi kutuphanesi (bir kez): farkli renk/hareket, kare kare kontrol edilmis. Reels buradan secer, her video icin yeni
    urun klibi uretilmez."""
    os.makedirs(LIB, exist_ok=True)
    idx = lib_index()
    prod = next((p for p in CFG["products"] if p["id"] == product_id), CFG["products"][0])
    ps = prod.get("product_shots") or []
    if not ps:
        raise RuntimeError(f"{prod['id']}: product_shots (gercek urun fotograflari + hareket) eksik")
    lc = prod.get("lib") or {}
    if lc:  # urunun kendi kutuphane tarifi: hareketler, ek cumle, ilk kare (urun fotografi referansli uretilmis gorsel)
        return build_library_custom(prod, lc, n_dog, n_cat)
    dog_moves = [sh["motion"] for sh in ps] + [
        "The golden retriever crouches playfully with its front legs down and tail wagging, watching the flat glowing light shapes "
        "drift across the carpet, then pounces softly onto one with both front paws. Static camera",
        "The golden retriever walks forward following a flat glowing light squirrel shape with its nose, tail wagging happily. "
        "Slow gentle camera push-in toward the projector"]
    cat_moves = ["The fluffy orange tabby cat walks into the frame from the left side, sniffs a flat glowing light squirrel shape and "
                 "gently pats it with its front paw",
                 "The fluffy orange tabby cat crouches low with its tail twitching, watching a drifting flat glowing light shape, then "
                 "pounces softly onto it with both front paws",
                 "The fluffy orange tabby cat steps in from the right and follows the drifting flat glowing light shapes with its head, "
                 "batting at one with its paw"]
    plan = [("dog", ps[k % len(ps)]["photo"], dog_moves[k % len(dog_moves)]) for k in range(n_dog)]
    plan += [("cat", ps[(k + 1) % len(ps)]["photo"], cat_moves[k % len(cat_moves)]) for k in range(n_cat)]
    have = {(e["pet"], e["motion"]) for e in idx if e.get("product", "pawchase") == prod["id"]}
    for k, (pet, photo, mv) in enumerate(plan):
        if (pet, mv) in have:
            continue
        lm = {"model": "klingai/kling-v3", "mode": "pro", **(CFG.get("library_motion") or {})}
        lib_spent = sum(float(e.get("cost", 0)) for e in idx if e.get("product", "pawchase") == prod["id"])
        if lib_spent >= float(CFG.get("library_budget_usd", 15)):
            log(f"kutuphane butcesi doldu (${lib_spent:.2f})")
            break
        name = f"{prod['id']}_{pet}{len([e for e in idx if e['pet'] == pet and e.get('product', 'pawchase') == prod['id']]) + 1:02d}"
        img = product_frame(photo, os.path.join(LIB, name + ".jpg"), nodog=(pet == "cat"), size="1080:1920")
        full = mv + (". The light squirrels and rings drift slowly and stay flat glowing light outlines, never real animals"
                     ". The movement starts immediately. Slow, natural, realistic movement only. Keep the projector exactly the "
                     "same shape and color, it does not move.")
        ok = None
        for a in range(2):
            out = os.path.join(LIB, f"{name}.mp4")
            try:
                cost = wiro_clip(img, full, out, lm["model"], lm["mode"])
                add_spent(cost)
                log(f"kutuphane {name}: {lm['model']} {lm['mode']} klip ucreti ${cost:.3f}")
                if cost > float(CFG.get("library_max_clip_usd", 2.0)):
                    log("klip ucreti beklenenden yuksek, kutuphane durduruldu (library_max_clip_usd)")
                    idx.append({"file": "", "pet": "", "motion": "", "cost": cost, "skip": True})
                    jsave(os.path.join(LIB, "lib.json"), idx)
                    return idx
            except RuntimeError as e:
                log(f"kutuphane {name}: {str(e)[:150]}")
                continue
            qi = inspect(out, "", out[:-4] + "_qc", product=True)
            w = windows(qi["good"], n=3)
            log(f"kutuphane {name}: {sum(qi['good'])}/{qi['n']} kare temiz, pencere {w}")
            if len(w) >= 2:
                ok = {"file": out, "pet": pet, "photo": photo, "motion": mv, "wins": w, "used": 0, "product": prod["id"],
                      "cost": cost, "model": lm["model"] + ":" + lm["mode"]}
                break
            os.remove(out)
        if ok:
            idx.append(ok)
            jsave(os.path.join(LIB, "lib.json"), idx)
            import shutil
            shutil.rmtree(out[:-4] + "_qc", ignore_errors=True)
    log(f"kutuphane: {len([e for e in idx if e['pet'] == 'dog'])} kopek, {len([e for e in idx if e['pet'] == 'cat'])} kedi klibi")
    return idx


def build_library_custom(prod, lc, n_dog, n_cat):
    idx = lib_index()
    lm = {"model": "klingai/kling-v3", "mode": "pro", **(CFG.get("library_motion") or {})}
    plan = []
    for pet, n in (("dog", n_dog), ("cat", n_cat)):
        mv = lc.get(pet) or []
        fr = lc.get(pet + "_frames") or []
        if not mv or not fr:
            continue
        plan += [(pet, fr[k % len(fr)], mv[k % len(mv)], k) for k in range(n)]
    have = {(e["pet"], e["motion"]) for e in idx if e.get("product") == prod["id"]}
    for pet, fr, mv, k in plan:
        if (pet, mv) in have:
            continue
        spent = sum(float(e.get("cost", 0)) for e in idx if e.get("product") == prod["id"])
        if spent >= float(CFG.get("library_budget_usd", 15)):
            log(f"kutuphane butcesi doldu ({prod['id']} ${spent:.2f})")
            break
        name = f"{prod['id']}_{pet}{len([e for e in idx if e['pet'] == pet and e.get('product') == prod['id']]) + 1:02d}"
        img = os.path.join(LIB, name + ".jpg")
        if not os.path.exists(img):
            ref = os.path.join(LIB, name + "_ref.jpg")
            download(fr["photo"], ref)
            for a in range(3):
                used_ref = cf_image(fr["prompt"] + " Photorealistic vertical smartphone photo, cozy warm home light, sharp focus, "
                                    "realistic anatomy, exactly one animal, no text, no logos.", img, ref=ref, seed=1000 + k * 7 + a)
                probs = check_img(img, fr["prompt"], allow_product=True)
                log(f"kutuphane {name}: ilk kare {'referansli' if used_ref else 'referanssiz'}, sorunlar: {probs or 'yok'}")
                if not probs:
                    break
                os.remove(img)
            if not os.path.exists(img):
                continue
        full = mv + ". " + lc.get("suffix", "") + " The movement starts immediately. Slow, natural, realistic movement only."
        ok = None
        for a in range(2):
            out = os.path.join(LIB, f"{name}.mp4")
            try:
                cost = wiro_clip(img, full, out, lm["model"], lm["mode"])
                add_spent(cost)
                log(f"kutuphane {name}: {lm['model']} {lm['mode']} klip ucreti ${cost:.3f}")
                if cost > float(CFG.get("library_max_clip_usd", 2.0)):
                    log("klip ucreti beklenenden yuksek, kutuphane durduruldu (library_max_clip_usd)")
                    idx.append({"file": "", "pet": "", "motion": "", "cost": cost, "skip": True, "product": prod["id"]})
                    jsave(os.path.join(LIB, "lib.json"), idx)
                    return idx
            except RuntimeError as e:
                log(f"kutuphane {name}: {str(e)[:150]}")
                continue
            qi = inspect(out, "", out[:-4] + "_qc", product=True, prod=prod)
            w = windows(qi["good"], n=3)
            log(f"kutuphane {name}: {sum(qi['good'])}/{qi['n']} kare temiz, pencere {w}")
            if len(w) >= 2:
                ok = {"file": out, "pet": pet, "photo": fr["photo"], "motion": mv, "wins": w, "used": 0, "product": prod["id"],
                      "cost": cost, "model": lm["model"] + ":" + lm["mode"]}
                break
            os.remove(out)
        if ok:
            idx.append(ok)
            jsave(os.path.join(LIB, "lib.json"), idx)
            import shutil
            shutil.rmtree(out[:-4] + "_qc", ignore_errors=True)
    n = [e for e in idx if e.get("product") == prod["id"] and e.get("file")]
    log(f"kutuphane {prod['id']}: {len([e for e in n if e['pet'] == 'dog'])} kopek, {len([e for e in n if e['pet'] == 'cat'])} kedi klibi")
    return idx


def lib_pick(pet_kind, n=2, product_id="pawchase"):
    idx = [e for e in lib_index() if e["pet"] == pet_kind and e.get("product", "pawchase") == product_id and os.path.exists(e["file"])]
    if len(idx) < n:
        return None
    last = set(state().get("lib_last", []))
    idx.sort(key=lambda e: (e["file"] in last, e.get("used", 0), random.random()))
    pick = idx[:n]
    allx = lib_index()
    for e in allx:
        if e["file"] in {p["file"] for p in pick}:
            e["used"] = e.get("used", 0) + 1
    jsave(os.path.join(LIB, "lib.json"), allx)
    s = state()
    s["lib_last"] = [p["file"] for p in pick]
    save_state(s)
    return pick


def make_plan(job, product):
    p = os.path.join(job, "plan.json")
    if os.path.exists(p):
        return jload(p)
    recent = [jload(os.path.join(j, "plan.json"), {}).get("hook", "") for j in jobs()[-20:]]
    s = state()
    k = int(s.get("rot", 0))
    s["rot"] = k + 1
    save_state(s)
    chars = product.get("characters") or CFG.get("characters") or ["a pet owner and their dog"]
    ch = chars[k % len(chars)]
    character = ch["desc"] if isinstance(ch, dict) else ch
    pet = ch.get("pet", "golden retriever") if isinstance(ch, dict) else "golden retriever"
    angle = ANGLES[(k // len(chars) + k) % len(ANGLES)]
    pl = None
    stock = bool(E("PEXELS_API_KEY") and CFG.get("stock"))
    if stock:
        rnd = random.Random(code(job))
        q = ch.get("query", pet) if isinstance(ch, dict) else pet
        sq = product.get("stock_q")
        sa, sb = stock_pick(job, 1, "problem", q, rnd, sq), stock_pick(job, 2, "reaction", q, rnd, sq)
        pl = gemini("Return only JSON.", STOCK_PLAN.format(name=CFG["name"], audience=product.get("audience") or CFG.get("audience", ""),
                    what=product["what"], story=pt(product, "story").format(pet=pet), hook_ex=pt(product, "hook_ex"),
                    sol_ex=pt(product, "sol_ex"),
                    price=product["price"], shipping=product.get("shipping", ""), pet=pet, desc1=sa["image"], desc2=sb["image"],
                    recent="; ".join(h for h in recent if h) or "none", cta=CFG.get("cta_word", "PAW")), 0.8)
        if not (pl.get("hook") and pl.get("caption")):
            raise RuntimeError("stok plan eksik: " + json.dumps(pl)[:300])
        pl["shots"] = [sa, sb]
        angle = f"stok: {sa['image']} / {sb['image']}"
    for a in range(0 if stock else 2):
        pl = gemini("Return only JSON.", PLAN.format(name=CFG["name"], audience=CFG.get("audience", ""), what=product["what"],
                    price=product["price"], shipping=product.get("shipping", ""), problem=product.get("problem", ""),
                    character=character, pet_rule=CFG.get("pet_rule", ""), angle=angle, recent="; ".join(h for h in recent if h) or "none",
                    cta=CFG.get("cta_word", "PAW")), 0.9)
        if len(pl.get("shots", [])) >= 3 and pl.get("hook") and pl.get("caption"):
            break
        log(f"plan eksik ({a + 1}/2): {json.dumps(pl)[:200]}")
    if len(pl.get("shots", [])) < (2 if stock else 3):
        raise RuntimeError("plan eksik geldi: " + json.dumps(pl)[:300])
    nh, ntr, ok = fix_hook(pl["hook"])
    if nh:
        if nh != pl["hook"]:
            log(f"kanca duzeltildi: {pl['hook']!r} -> {nh!r}")
            pl["hook"], pl["hook_tr"] = nh, ntr or pl.get("hook_tr", "")
    else:
        fh = FALLBACK_HOOKS[k % len(FALLBACK_HOOKS)]
        log(f"kanca kontrol edilemedi, hazir kanca: {fh[0]}")
        pl["hook"], pl["hook_tr"] = fh
    for key in ("turn", "solution"):
        t, ttr, _ = fix_hook(pl.get(key) or "")
        if t:
            pl[key], pl[key + "_tr"] = t, ttr or pl.get(key + "_tr", "")
    pl["shots"] = [sh for sh in pl["shots"] if sh.get("role") in ("hook", "owner", "notice")][:3]
    ps = product.get("product_shots") or []
    if len(ps) < 2:
        raise RuntimeError("urunun product_shots listesi eksik (en az 2 gercek fotograf + hareket)")
    pick = [ps[(k + n) % len(ps)] for n in (0, 1)]
    if pick[0] is pick[1]:
        pick[1] = ps[(k + 2) % len(ps)]
    kind = "cat" if re.search(r"\bcat\b|kitten", pet, re.I) else "dog"
    libp = lib_pick(kind, product_id=product["id"])
    if libp:
        for n, e in enumerate(libp, 1):
            pl["shots"].append({"role": f"product{n}", "lib": e["file"], "wins": e["wins"], "pet": e["pet"],
                                "image": "real product clip from library"})
        pl.update(product=product["id"], character=character, created=time.time())
        jsave(p, pl)
        log(f"reel plan: {pl['hook']} ({angle}) + kutuphaneden {len(libp)} urun klibi")
        return pl
    if product.get("lib"):
        raise RuntimeError(f"{product['id']}: {kind} kutuphane klibi yok (reels.py library ... {product['id']})")
    golden = "golden" in pet.lower()
    pet_moves = ["The {pet} walks into the frame from the left side, sniffs a flat glowing light squirrel shape on the carpet and "
                 "gently pats it with its front paw",
                 "The {pet} trots in from the right side, crouches playfully with its front legs down and its tail up, watching the "
                 "flat glowing light shapes drift across the carpet",
                 "The {pet} steps in from the left, follows a drifting flat glowing light shape with its head and pounces softly "
                 "onto it with both front paws"]
    for n, sh in enumerate(pick, 1):
        if golden:
            mv = sh["motion"]
        else:
            mv = (pet_moves[(k + n) % len(pet_moves)].format(pet=pet) + ". The light squirrels and rings drift slowly across the "
                  "carpet and stay flat glowing light outlines, never real animals. Static camera")
        pl["shots"].append({"role": f"product{n}", "photo": sh["photo"], "motion": mv, "nodog": not golden, "pet": pet,
                            "image": f"real product photo: puppy-shaped projector with glowing light shapes and a {pet}"})
    pl.update(product=product["id"], character=character, created=time.time())
    jsave(p, pl)
    log(f"reel plan: {pl['hook']} ({angle})")
    return pl


# ---------------------------------------------------------------- gorsel
def cf_image(prompt, out, ref=None, seed=None):
    """Cloudflare FLUX.2 klein. ref verilirse ayni kisi/hayvan/oda icin referans gorsel olarak gonderilir (desteklenmezse referanssiz)."""
    acc, tok = E("CF_ACCOUNT_ID"), E("CF_API_TOKEN")
    model = E("CF_IMAGE_MODEL") or "@cf/black-forest-labs/flux-2-klein-4b"
    base = ["curl", "-s", "-m", "200", "-X", "POST", "-H", f"Authorization: Bearer {tok}",
            f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model}",
            "--form-string", f"prompt={prompt}", "-F", "width=768", "-F", "height=1344"]
    if seed is not None:
        base += ["-F", f"seed={int(seed)}"]
    tries = [base + ["-F", f"input_image_0=@{ref};type=image/jpeg"], base] if ref else [base]
    last = ""
    for cmd in tries:
        r = subprocess.run(cmd, capture_output=True, text=True)
        try:
            d = json.loads(r.stdout)
        except Exception:
            last = r.stdout[:200]
            continue
        img = (d.get("result") or {}).get("image")
        if d.get("success", True) and img:
            import base64
            open(out, "wb").write(base64.b64decode(img))
            return bool(ref) and cmd is tries[0]
        last = json.dumps(d.get("errors"))[:300]
        if any(k in last.lower() for k in ("quota", "neuron", "4006")):
            import images
            raise images.QuotaDone(last)
    raise RuntimeError("cloudflare gorsel hatasi: " + last)


def product_frame(url, out, nodog=False, size="720:1280"):
    """Gercek urun fotografi -> dikey ilk kare (kare fotografin ortasi; urun ortada altta, kose filigrani disarida kalir).
    nodog: fotograftaki golden ustte kalir; alt %70 kirpilir, boylece hikayenin hayvani klipte kendisi girer."""
    if os.path.exists(out):
        return out
    raw = out + ".src"
    download(url, raw)
    crop = ("crop=ih*0.71*9/16:ih*0.71:(iw-ih*0.71*9/16)/2:ih*0.29" if nodog else "crop=ih*9/16:ih:(iw-ih*9/16)/2:0")
    ff(["-i", raw, "-vf", f"{crop},scale={size}:flags=lanczos", "-q:v", "2", out])
    os.remove(raw)
    return out


def check_img(path, scene, allow_product=False):
    import qc
    res = qc.vision(path, ASK.format(scene=scene[:300]))
    types = ("anatomy", "text", "glitch") if allow_product else ("anatomy", "text", "glitch", "product")
    return [f"{d.get('type')}: {d.get('detail', '')}" for d in res.get("defects", []) if isinstance(d, dict)
            and d.get("type") in types]


def scene_image(job, i, shot, anchor=None):
    out = os.path.join(job, f"s{i}.jpg")
    if os.path.exists(out):
        return out
    full = (shot["image"] + " Photorealistic vertical smartphone photo, natural light, sharp focus, realistic anatomy, "
            "no text, no logos, no gadgets, no glowing lights.")
    if anchor:
        full = ("Same person, same pet and same room as the reference photo (identical face, hair, clothes, breed, fur color). New shot: "
                + full)
    seed = int(code(job).replace("-", "")[-6:]) + i
    last = []
    for a in range(3):
        cf_image(full, out, ref=anchor, seed=seed + a * 97)
        last = check_img(out, shot["image"])
        if not last:
            return out
        log(f"gorsel {i} sorunlu ({a + 1}/3): {'; '.join(last)[:150]}")
        os.remove(out)
    raise RuntimeError(f"gorsel {i} 3 denemede duzgun cikmadi: {last}")


# ---------------------------------------------------------------- klip
def wiro_clip(img, prompt, out, model=None, mode=None):
    import requests, motion
    model, mode = model or MCFG["model"], mode or MCFG["mode"]
    tf = out + ".task"
    tid = open(tf).read().strip() if os.path.exists(tf) else None
    if not tid:
        if "kling-v3" in model:  # V3: negatif alan yok, oran gorselden gelir, ses kapali
            data = {"prompt": (prompt + " Avoid: " + NEG)[:2400], "duration": "5", "mode": mode, "sound": "off", "ratio": "9:16"}
        else:
            data = {"prompt": prompt[:2000], "negativePrompt": NEG, "duration": "5", "mode": mode, "ratio": "9:16"}
        with open(img, "rb") as f:
            r = requests.post(f"https://api.wiro.ai/v1/Run/{model}", headers=motion.headers(), data=data,
                              files={"inputImage": (os.path.basename(img), f, "image/jpeg")}, timeout=120)
        try:
            j = r.json()
        except Exception:
            j = {"raw": r.text[:300]}
        tid = j.get("taskid")
        if not tid:
            raise RuntimeError(f"Wiro klip baslamadi (HTTP {r.status_code}): {json.dumps(j)[:300]}")
        open(tf, "w").write(str(tid))
    try:
        cost = motion.wait(str(tid), out)
    except RuntimeError as e:
        if os.path.exists(tf):
            os.remove(tf)  # bitmis ama video vermemis is: numara silinir, sonraki denemede yeni is acilir
        raise RuntimeError(f"klip cikmadi, yeniden denenecek: {str(e)[:150]}")
    if os.path.exists(tf):
        os.remove(tf)
    return cost


# ---------------------------------------------------------------- kare kare kontrol ajani
def frames(video, fdir, step=STEP, w=384):
    os.makedirs(fdir, exist_ok=True)
    for f in glob.glob(os.path.join(fdir, "*.jpg")):
        os.remove(f)
    ff(["-i", video, "-vf", f"fps={1 / step:.3f},scale={w}:-2", "-q:v", "3", os.path.join(fdir, "f%04d.jpg")])
    return sorted(glob.glob(os.path.join(fdir, "f*.jpg")))


def jumps(fl):
    """Ani goruntu sicramasi (bicim degistirme/kopma): ardisik kare farki medyanin cok ustundeyse o kare supheli."""
    try:
        import cv2, numpy as np
        g = [cv2.resize(cv2.imread(f, cv2.IMREAD_GRAYSCALE), (64, 112)).astype("float32") for f in fl]
        d = [float(np.mean(np.abs(g[k] - g[k - 1]))) for k in range(1, len(g))]
        if len(d) < 4:
            return set()
        med = sorted(d)[len(d) // 2] + 1.0
        return {k for k in range(1, len(g)) if d[k - 1] > max(4 * med, 18)}
    except Exception as e:
        log("sicrama kontrolu atlandi:", str(e)[:100])
        return set()


def inspect(video, scene, fdir, final=False, product=False, prod=None):
    """Ajan: videoyu 0.25 sn arayla kare kare izler. Doner: her karenin iyi/kotu listesi + bulunan hatalar."""
    import qc
    fl = frames(video, fdir)
    bad, notes, unchecked = (set() if final else set(jumps(fl))), [], 0
    for n in sorted(bad):
        notes.append(f"{n * STEP:.2f}s ani sicrama")
    for g in range(0, len(fl), 4):
        grp = fl[g:g + 4]
        while len(grp) < 4:
            grp = grp + [grp[-1]]
        grid = os.path.join(fdir, f"grid{g // 4:03d}.jpg")
        ff(["-i", grp[0], "-i", grp[1], "-i", grp[2], "-i", grp[3], "-filter_complex",
            "[0:v][1:v]hstack[a];[2:v][3:v]hstack[b];[a][b]vstack", "-q:v", "3", grid])
        res = qc.vision(grid, ASK_FINAL.format(final_note=pt(prod, "final_note")) if final else
                        ASK_GRID_P.format(qc_desc=pt(prod, "qc_desc"), qc_obj=pt(prod, "qc_obj")) if product
                        else ASK_GRID.format(scene=scene[:300]))
        if res.get("unchecked"):
            unchecked += 1
        for b in res.get("bad") or []:
            try:
                k = g + int(b) - 1
            except Exception:
                continue
            if 0 <= k < len(fl):
                bad.add(k)
        for d in res.get("defects") or []:
            if isinstance(d, dict):
                notes.append(f"{(g + int(d.get('frame', 1) or 1) - 1) * STEP:.2f}s {d.get('type')}: {str(d.get('detail', ''))[:60]}")
    if final and bad:  # pano kucuk: suphelenilen kare buyuk boyutta tek basina yeniden bakilir, sadece dogrulanan hata sayilir
        conf = set()
        for k in sorted(bad)[:12]:
            big = os.path.join(fdir, f"big{k:04d}.jpg")
            ff(["-ss", f"{k * STEP:.2f}", "-i", video, "-frames:v", "1", "-vf", "scale=720:-2", "-q:v", "2", big])
            r = qc.vision(big, ASK.format(scene="a frame of a pet video") + "\n" + pt(prod, "final_note") + " Never report the product.")
            if any(isinstance(d, dict) and d.get("type") in ("anatomy", "text", "glitch") for d in r.get("defects", [])):
                conf.add(k)
        notes = [n for n in notes if any(abs(float(n.split("s ")[0]) - k * STEP) < 0.01 for k in conf)]
        bad = conf
    good = [k not in bad for k in range(len(fl))]
    return {"good": good, "notes": notes, "unchecked": unchecked, "n": len(fl)}


def windows(good, lo=0.6, hi=1.0, n=2):
    """Temiz karelerden en iyi n pencere (sn). Klibin bastaki kismi tercih edilir (AI ilerledikce bozulur)."""
    runs, s = [], None
    for k, g in enumerate(good + [False]):
        if g and s is None:
            s = k
        elif not g and s is not None:
            runs.append((s, k))
            s = None
    out = []
    for a, b in runs:
        t0, t1 = a * STEP + 0.05, b * STEP - 0.05
        while t1 - t0 >= lo and len(out) < n * 3:
            ln = min(hi, t1 - t0)
            out.append((round(t0, 2), round(ln, 2)))
            t0 += ln + 0.3
    out.sort(key=lambda w: (w[0] > 3.0, -w[1], w[0]))
    pick = []
    for w in out:
        if all(abs(w[0] - p[0]) >= 0.9 for p in pick):
            pick.append(w)
        if len(pick) >= n:
            break
    return sorted(pick)


def scene_clip(job, i, shot, img):
    """5 sn klip + ajan kontrolu. Temiz pencere yoksa 1 kez yeniden uretilir. Sabit gorsele dusulmez."""
    out = os.path.join(job, f"c{i}.mp4")
    rec = jload(os.path.join(job, "clips.json"), {}) or {}
    if str(i) in rec:
        return rec[str(i)]
    info = {"wins": [], "notes": []}
    for a in range(2):
        if not os.path.exists(out):
            if spent_today() >= float(CFG.get("daily_budget_usd", 5)):
                raise RuntimeError(f"gunluk butce doldu (${spent_today():.2f})")
            keep = (pt(CUR.get("product"), "keep") if shot.get("role", "").startswith("product")
                    else "Keep the exact same people, animal and room.")
            try:
                add_spent(wiro_clip(img, shot["motion"] + ". The movement starts immediately. Slow, natural, realistic movement only. " + keep, out))
            except RuntimeError as e:
                if "yeniden denenecek" in str(e) and a == 0:
                    log(f"klip {i}: {str(e)[:150]}")
                    continue
                raise
        qi = inspect(out, shot["image"], out[:-4] + "_qc", product=shot.get("role", "").startswith("product"), prod=CUR.get("product"))
        wins = windows(qi["good"], n=3 if shot.get("role", "").startswith("product") else 2)
        info = {"wins": wins, "notes": qi["notes"][:12], "unchecked": qi["unchecked"], "try": a + 1}
        log(f"klip {i} ({shot.get('role')}): {sum(qi['good'])}/{qi['n']} kare temiz, pencere {wins}")
        if wins and sum(w[1] for w in wins) >= 0.9:
            break
        log(f"klip {i} kullanilamaz ({a + 1}/2): {'; '.join(qi['notes'])[:200]}")
        os.rename(out, out[:-4] + f"_red{a}.mp4")
        info["wins"] = []
    rec[str(i)] = info
    jsave(os.path.join(job, "clips.json"), rec)
    return info


# ---------------------------------------------------------------- gercek urun videosu
def real_clips(product):
    vids = []
    lib = os.path.join(DATA, "real")
    os.makedirs(lib, exist_ok=True)
    for n, url in enumerate(product.get("real_videos") or []):
        p = os.path.join(lib, f"{product['id']}_{n}.mp4")
        if not os.path.exists(p):
            try:
                download(url, p)
            except Exception as e:
                log("gercek video indirilemedi:", str(e)[:120])
                continue
        if dur(p) > 1.5:
            vids.append(p)
    return vids


def real_windows(vids, rnd, n=2):
    out = []
    for _ in range(n * 4):
        if not vids or len(out) >= n:
            break
        v = rnd.choice(vids)
        d = dur(v)
        ln = round(rnd.uniform(0.9, 1.3), 2)
        t = round(rnd.uniform(0.3, max(0.31, d - ln - 0.3)), 2)
        if all(abs(t - o[1]) > 1.2 or o[0] != v for o in out):
            out.append((v, t, ln))
    return out


# ---------------------------------------------------------------- kurgu
def cut(src, t0, ln, out, speed=1.0):
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setpts=PTS/{speed},fps={FPS},"
          "eq=saturation=1.06:contrast=1.03,format=yuv420p")
    ff(["-ss", f"{t0:.2f}", "-i", src, "-t", f"{ln * speed:.2f}", "-vf", vf, "-an", "-frames:v", str(int(ln * FPS)),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", out])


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
        sfx.VOCAB["reel_music"] = ("upbeat playful pet video background music, light pizzicato and soft claps, happy, steady rhythm", 22, True)
        p = os.path.join(lib, f"m{len(have) + 1}.mp3")
        if sfx.generate("reel_music", p):
            have.append(p)
    return random.Random(code(job)).choice(have) if have else None


def timeline(pl, info, reals, rnd):
    """Hikaye sirasi: kanca -> sahip -> tuhaflik -> fark etme -> GERCEK isik -> sevinc -> GERCEK isik (CTA). Her kesit 0.6-1.0 sn."""
    by = {}
    for i, shot in enumerate(pl["shots"], 1):
        for t0, ln in info.get(str(i), {}).get("wins", []):
            by.setdefault(shot.get("role") or str(i), []).append((os.path.join("c%d.mp4" % i), t0, ln, shot.get("role")))
    order = ["hook", "hook", "owner", "notice", "owner", "product1", "product2", "product1", "product2"]
    seq, used = [], set()
    ri = 0
    for role in order:
        if role == "REAL":
            if ri < len(reals):
                v, t, ln = reals[ri]
                seq.append((v, t, ln, "real"))
                ri += 1
            continue
        for c in by.get(role, []):
            if c not in used:
                seq.append(c)
                used.add(c)
                break
    for role in ["product1", "product2", "product1", "product2", "owner", "hook"]:  # 9.5 sn'ye tamamla, hikaye sirasi bozulmadan
        if sum(x[2] for x in seq) >= 9.5:
            break
        c = next((c for c in by.get(role, []) if c not in used), None)
        if not c:
            continue
        used.add(c)
        if role.startswith("product"):
            seq.insert(len(seq) - 1, c)
        else:
            fp = next((k for k, x in enumerate(seq) if (x[3] or "").startswith("product")), len(seq))
            seq.insert(fp, c)
    if seq and seq[-1][3] == "real":
        v, t, ln, r = seq[-1]
        seq[-1] = (v, max(0.2, t - 0.6), min(2.2, ln + 1.0), r)  # CTA icin son kesit uzun
    return seq


def render(job, pl, product):
    out = os.path.join(job, "final.mp4")
    if os.path.exists(out):
        return out
    rnd = random.Random(code(job))
    info, anchor = {}, None
    order = sorted(range(1, len(pl["shots"]) + 1), key=lambda i: pl["shots"][i - 1].get("role") != "owner")
    for i in order:  # once sahip+hayvan karesi (referans), digerleri onunla ayni kisi/oda
        if pl["shots"][i - 1].get("stock") or pl["shots"][i - 1].get("lib"):
            continue
        if pl["shots"][i - 1].get("photo"):
            product_frame(pl["shots"][i - 1]["photo"], os.path.join(job, f"s{i}.jpg"), pl["shots"][i - 1].get("nodog", False))
            continue
        img = scene_image(job, i, pl["shots"][i - 1], anchor)
        if anchor is None and pl["shots"][i - 1].get("role") == "owner":
            anchor = img
    for i, shot in enumerate(pl["shots"], 1):
        if shot.get("lib"):
            import shutil
            dst = os.path.join(job, f"c{i}.mp4")
            if not os.path.exists(dst):
                shutil.copy(shot["lib"], dst)
            info[str(i)] = {"wins": [tuple(w) for w in shot["wins"]], "lib": True}
            continue
        if shot.get("stock"):
            rec = jload(os.path.join(job, "clips.json"), {}) or {}
            if str(i) not in rec:
                qi = inspect(os.path.join(job, f"c{i}.mp4"), shot["image"], os.path.join(job, f"c{i}_qc"))
                rec[str(i)] = {"wins": windows(qi["good"], n=3), "notes": qi["notes"][:12], "stock": True}
                log(f"stok klip {i}: {sum(qi['good'])}/{qi['n']} kare temiz, pencere {rec[str(i)]['wins']}")
                jsave(os.path.join(job, "clips.json"), rec)
            info[str(i)] = rec[str(i)]
            continue
        info[str(i)] = scene_clip(job, i, shot, os.path.join(job, f"s{i}.jpg"))
    reals = []  # dusuk kaliteli kopeksiz tedarikci videosu artik kullanilmiyor; urun gercek fotograftan uretilen kliplerle gosteriliyor
    for rnd_fix in range(4):
        seq = timeline(pl, info, reals, rnd)
        total = sum(s[2] for s in seq)
        if total < 6.0 or len(seq) < 5:
            raise RuntimeError(f"temiz kesit yetmedi ({len(seq)} kesit, {total:.1f} sn): klipler cok hatali")
        segs = []
        for n, (src, t0, ln, role) in enumerate(seq):
            s = os.path.join(job, f"cut{n:02d}.mp4")
            cut(src if os.path.isabs(src) else os.path.join(job, src), t0, ln, s)
            segs.append(s)
        lst = os.path.join(job, "segs.txt")
        open(lst, "w").write("".join(f"file '{s}'\n" for s in segs))
        raw = os.path.join(job, "raw.mp4")
        ff(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", raw])
        # son kontrol: biten videoyu (yazisiz) ajan bastan sona kare kare izler; hatali kesit havuzdan cikarilir, kurgu yenilenir
        qi = inspect(raw, "a short pet video: " + pl["shots"][0]["image"][:150], os.path.join(job, "final_qc"), final=True, prod=product)
        bounds, acc = [], 0.0
        for src, t0, ln, role in seq:
            bounds.append((acc, acc + ln, src, t0, role))
            acc += ln
        badcuts = set()
        for k, g in enumerate(qi["good"]):
            if not g:
                t = k * STEP
                for b0, b1, src, t0, role in bounds:
                    if b0 <= t < b1 and role != "real" and not str(role).startswith("product"):
                        badcuts.add((src, t0))
        jsave(os.path.join(job, "qc.json"), {"round": rnd_fix + 1, "notes": qi["notes"][:20], "bad_cuts": sorted(map(list, badcuts)),
                                              "cuts": [[s[0], s[1], s[2], s[3]] for s in seq]})
        if not badcuts:
            break
        log(f"son kontrol tur {rnd_fix + 1}: {len(badcuts)} hatali kesit cikariliyor: {'; '.join(qi['notes'])[:200]}")
        for i in info:
            src = f"c{i}.mp4"
            info[i]["wins"] = [w for w in info[i].get("wins", []) if (src, w[0]) not in badcuts]
    else:
        raise RuntimeError("son kontrolde 4 turda hatasiz kurgu cikmadi")
    total = dur(raw)
    # ekran yazisi (sessiz izleyen icin hikaye): problem -> donus -> cozum -> CTA, her biri kendi kesitlerinde
    marks, acc = [], 0.0
    for src, t0, ln, role in seq:
        marks.append((acc, acc + ln, role or ""))
        acc += ln
    p_start = next((m0 for m0, m1, r in marks if r.startswith("product")), total * 0.55)
    o_start = next((m0 for m0, m1, r in marks if r not in ("hook",)), min(2.0, p_start))
    cta_start = max(marks[-2][0] if len(marks) > 1 else 0, total - 2.4)
    lines = [(pl["hook"], 0.0, o_start), (pl.get("turn") or "", o_start, p_start), (pl.get("solution") or "", p_start, cta_start)]
    draws = []
    for txt, a0, a1 in lines:
        if not txt or a1 - a0 < 0.5:
            continue
        for n, line in enumerate(wrap(txt)):
            draws.append(f"drawtext=fontfile={FONT}:text='{esc(line)}':fontsize=64:fontcolor=white:borderw=6:bordercolor=black@0.85:"
                         f"x=(w-text_w)/2-30:y=h*0.17+{n * 82}:enable='between(t,{a0:.2f},{a1 - 0.02:.2f})'")
    draws.append(f"drawtext=fontfile={FONT}:text='{esc(CTA)}':fontsize=54:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=22:"
                 f"x=(w-text_w)/2-30:y=h*0.20:enable='gte(t,{cta_start:.2f})'")
    m = music(job)
    tmp = out + ".tmp.mp4"
    if m:
        ff(["-i", raw, "-i", m, "-filter_complex",
            f"[0:v]{','.join(draws)}[v];[1:a]atrim=0:{total:.2f},asetpts=N/SR/TB,volume=0.35,afade=t=in:d=0.4,"
            f"afade=t=out:st={max(total - 1.0, 0):.2f}:d=1.0[a]", "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "19", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", tmp])
    else:
        ff(["-i", raw, "-f", "lavfi", "-t", f"{total:.2f}", "-i", "anullsrc=r=44100:cl=stereo", "-filter_complex", f"[0:v]{','.join(draws)}[v]",
            "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-c:a", "aac", "-shortest",
            "-movflags", "+faststart", tmp])
    os.replace(tmp, out)
    log(f"reel hazir: {out} ({total:.1f} sn, {len(seq)} kesit)")
    return out


# ---------------------------------------------------------------- viral puan
SCORE = """You are a viral short-form video strategist for pet products on Instagram Reels and TikTok (US audience, 35-65, pet owners
with money to spend). The picture is a contact sheet of 12 frames, left to right, top to bottom, from a {sec:.0f}-second vertical Reel.
On-screen story text: 1) "{hook}" 2) "{turn}" 3) "{solution}" then "Comment PAW for the link".
Product: {pdesc}. Price {price}.
Score strictly and honestly, like a professional who has seen thousands of viral and failed pet Reels. Most average videos score 40-60.
Criteria (0-10 each): "stop" = first frame stops the scroll; "problem" = the problem is instantly clear without sound;
"wow" = the product's wow moment ({wow}) is clearly visible; "story" = the text lines tell a natural, curious little story;
"comment" = something makes people comment or tag a friend; "pace" = fast varied cuts, no boring frames; "trust" = looks real,
nothing fake or broken; "cta" = clear ending that drives action.
Return ONLY JSON: {{"stop": n, "problem": n, "wow": n, "story": n, "comment": n, "pace": n, "trust": n, "cta": n,
"best": "the strongest point in Turkish, one short sentence", "fix": "the single most important improvement in Turkish, one short sentence"}}"""
KEYS = ("stop", "problem", "wow", "story", "comment", "pace", "trust", "cta")


def viral_score(job, pl, product):
    """Tahmini viral puan (0-100): biten videodan 12 karelik pano + hikaye yazilari gorme modeline puanlatilir."""
    import qc
    f = os.path.join(job, "final.mp4")
    d = dur(f)
    sheet = os.path.join(job, "score.jpg")
    ff(["-i", f, "-vf", f"fps={12 / max(d, 1):.4f},scale=270:-2,tile=4x3", "-frames:v", "1", "-q:v", "3", sheet])
    res = qc.vision(sheet, SCORE.format(sec=d, hook=pl.get("hook", ""), turn=pl.get("turn", ""), solution=pl.get("solution", ""),
                                        price=product.get("price", ""), pdesc=pt(product, "score_desc"), wow=pt(product, "wow")))
    vals = []
    for k in KEYS:
        try:
            vals.append(max(0, min(10, float(res.get(k)))))
        except Exception:
            pass
    if len(vals) < 5:
        return None
    sc = {"score": round(sum(vals) / len(vals) * 10), **{k: res.get(k) for k in KEYS}, "best": res.get("best", ""), "fix": res.get("fix", "")}
    jsave(os.path.join(job, "score.json"), sc)
    log(f"viral puan {code(job)}: {sc['score']}/100")
    return sc


# ---------------------------------------------------------------- telegram
def tg_ready():
    return bool(E("TELEGRAM_BOT_TOKEN") and E("TELEGRAM_CHAT_ID"))


def send_review(job, pl):
    if not tg_ready():
        log("telegram ayarli degil: video onay icin gonderilemedi (reels.py approve <kod> ile elle onaylanabilir)")
        return
    import review
    c = code(job)
    sc = jload(os.path.join(job, "score.json"), None)
    puan = f" · puan {sc['score']}" if sc else ""
    k = c.split("-")[-1]
    cap = f"🐾 {k}{puan}\nok {k}   |   iptal {k}"
    with open(os.path.join(job, "final.mp4"), "rb") as f:
        review.api("sendVideo", {"chat_id": E("TELEGRAM_CHAT_ID"), "caption": cap[:1024], "supports_streaming": "true"}, {"video": f})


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
        keys = (list(pending) if target in ("hepsi", "all")
                else [p for p in pending if p == target or p.split("-")[-1] == target])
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
        if sl not in used and t <= now < t + dt.timedelta(hours=3, minutes=50):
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
        s = state()
        key = f"{today()} {sl}"
        if s.get("warned_slot") != key and tg_ready():
            n = len([j for j in jobs() if status_of(j) == "READY"])
            from common import telegram
            telegram(f"⚠️ {CFG['name']}: {sl} paylaşım saati geldi ama onaylı video yok. Onay bekleyen: {n}. "
                     f"'ok hepsi' yazarsan hemen paylaşılır.")
            s["warned_slot"] = key
            save_state(s)
        log(f"slot {sl}: onayli video yok")
        return
    use_slot(sl)
    post(q[0])


# ---------------------------------------------------------------- uretim
_PLOCK = None


def produce_lock():
    """Ayni anda tek uretim: cron ile elle 'make' ayni isi birlikte yapmasin (cift ucret / silinen dosya)."""
    global _PLOCK
    if _PLOCK:
        return
    f = open("/tmp/reels-produce.lock", "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise RuntimeError("baska bir uretim zaten calisiyor (sunucu kendi basladi); bitince Telegram'a gelecek")
    _PLOCK = f


CUR = {}


def produce(product_id=None):
    produce_lock()
    prods = list(CFG.get("products", []))
    if product_id:
        prods = [p for p in prods if p["id"] == product_id]
    if not product_id:  # kendi kutuphanesi olmasi gereken urun, kutuphanesi hazir olana kadar siraya girmez
        prods = [p for p in prods if not p.get("lib") or len([e for e in lib_index() if e.get("product") == p["id"]
                                                               and os.path.exists(e.get("file") or "")]) >= 2]
    if not prods:
        raise RuntimeError("uretilecek urun yok (reels/<isim>.json -> products)")
    job = next((j for j in jobs() if status_of(j) == "URETIMDE"), None)
    if not job:
        job = os.path.join(JOBS, dt.datetime.now(TZ).strftime("%Y%m%d-%H%M"))
        if os.path.exists(job):
            job += dt.datetime.now(TZ).strftime("%S")
        os.makedirs(job, exist_ok=True)
        jsave(os.path.join(job, "meta.json"), {"product": prods[len(jobs()) % len(prods)]["id"]})
    old = jload(os.path.join(job, "plan.json"), {}) or {}
    if old and not any(str(sh.get("role", "")).startswith("product") for sh in old.get("shots", [])):
        touch(job, "FAILED", "eski surum plani (urun klibi yok), yeni isle baslaniyor")
        log(f"reel {code(job)}: eski surum yarim is kapatildi")
        job = os.path.join(JOBS, dt.datetime.now(TZ).strftime("%Y%m%d-%H%M"))
        if os.path.exists(job):
            job += dt.datetime.now(TZ).strftime("%S")
        os.makedirs(job, exist_ok=True)
        jsave(os.path.join(job, "meta.json"), {"product": prods[len(jobs()) % len(prods)]["id"]})
    meta = jload(os.path.join(job, "meta.json"), {}) or {}
    product = next((p for p in prods if p["id"] == meta.get("product")), prods[0])
    CUR["product"] = product
    try:
        pl = make_plan(job, product)
        render(job, pl, product)
        try:
            viral_score(job, pl, product)
        except Exception as e:
            log("viral puan hesaplanamadi:", str(e)[:150])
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


def cleanup():
    """Disk dolmasin: biten islerin ara dosyalari silinir (paylasilan/iptal/hatali: sadece plan ve final kalir;
    hazir/onayli: final + klipler kalir, kareler ve kesitler gider)."""
    import shutil
    for j in jobs():
        st = status_of(j)
        if st == "URETIMDE":
            continue
        for f in glob.glob(os.path.join(j, "*")):
            b = os.path.basename(f)
            keep = b in ("plan.json", "meta.json", "final.mp4", "qc.json", "clips.json", "posted.json", "score.json") or b.isupper()
            if st in ("READY", "APPROVED", "FAILED") and (re.match(r"c\d+\.mp4$", b) or re.match(r"s\d+\.jpg$", b)):
                keep = True
            if st in ("POSTED", "REJECTED", "FAILED") and b == "final.mp4" and st != "POSTED":
                keep = False
            if not keep:
                shutil.rmtree(f, ignore_errors=True) if os.path.isdir(f) else os.remove(f)


def remind_low():
    """Onayli stok 3'un altina dusunce (6 saatte bir en fazla) Telegram hatirlatmasi."""
    if not (CFG.get("approval", True) and tg_ready()):
        return
    appr = len([j for j in jobs() if status_of(j) == "APPROVED"])
    ready = len([j for j in jobs() if status_of(j) == "READY"])
    s = state()
    if appr < 3 and ready and time.time() - float(s.get("reminded", 0)) > 6 * 3600:
        from common import telegram
        codes = ", ".join(code(j).split("-")[-1] for j in jobs() if status_of(j) == "READY")
        telegram(f"🐾 {CFG['name']}: onaylı video stoğu {appr}. Onay bekleyen videolar: {codes} "
                 f"(videoları yukarıda). Hepsini onaylamak için: ok hepsi")
        s["reminded"] = time.time()
        save_state(s)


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
    try:
        remind_low()
    except Exception as e:
        log("hatirlatma atlandi:", str(e)[:100])
    try:
        cleanup()
    except Exception as e:
        log("temizlik atlandi:", str(e)[:120])
    if queue_size() >= int(CFG.get("queue_target", 6)):
        return
    free = bool(E("PEXELS_API_KEY") and CFG.get("stock")) and len([e for e in lib_index() if e.get("file")]) >= 2
    if not free and spent_today() >= float(CFG.get("daily_budget_usd", 2.5)):
        return  # ucretli (AI klipli) uretimde gunluk butce siniri; stok + kutuphane uretimi ucretsiz, sinir yok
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
    qi = inspect(clip, prompt, clip[:-4] + "_qc")
    print(f"klip: {clip}  maliyet: ${c:.3f}  temiz kare: {sum(qi['good'])}/{qi['n']}  pencereler: {windows(qi['good'])}")
    print("ajan notlari:", "; ".join(qi["notes"]) or "yok")


def probe2(idx=0):
    """Tek urun klibi testi: gercek urun fotografindan 5 sn klip, ajan kontrolu, Telegram'a gonderir (~$0.21)."""
    prod = CFG["products"][0]
    sh = (prod.get("product_shots") or [])[int(idx)]
    out = os.path.expanduser("~/samples")
    os.makedirs(out, exist_ok=True)
    img = product_frame(sh["photo"], os.path.join(out, f"product_probe{idx}.jpg"))
    clip = os.path.join(out, f"product_probe{idx}.mp4")
    if os.path.exists(clip):
        os.remove(clip)
    c = wiro_clip(img, sh["motion"] + ". The movement starts immediately. Slow, natural, realistic movement only. "
                  "Keep the projector exactly the same shape and color, it does not move.", clip)
    add_spent(c)
    qi = inspect(clip, "", clip[:-4] + "_qc", product=True)
    msg = (f"PawPrint urun klibi testi {idx}: maliyet ${c:.3f}, temiz kare {sum(qi['good'])}/{qi['n']}, pencereler {windows(qi['good'])}\n"
           f"ajan: {'; '.join(qi['notes'])[:600] or 'hata yok'}")
    print(msg)
    if tg_ready():
        import review
        with open(clip, "rb") as f:
            review.api("sendVideo", {"chat_id": E("TELEGRAM_CHAT_ID"), "caption": msg[:1000], "supports_streaming": "true"}, {"video": f})


if __name__ == "__main__":
    a = sys.argv[1:] or ["tick"]
    if a[0] == "tick":
        tick()
    elif a[0] == "redo":
        jj = os.path.join(JOBS, a[1])
        for f in ("FAILED", "final.mp4", "raw.mp4", "qc.json", "score.json"):
            if os.path.exists(os.path.join(jj, f)):
                os.remove(os.path.join(jj, f))
        m = jload(os.path.join(jj, "meta.json"), {}) or {}
        m["tries"] = 0
        jsave(os.path.join(jj, "meta.json"), m)
        print("yeniden kurgulaniyor (mevcut kliplerle, yeni ucret yok):", a[1])
        j = produce(None)
        print("hazir:", os.path.join(j, "final.mp4"))
    elif a[0] == "library":
        build_library(int(a[1]) if len(a) > 1 else 5, int(a[2]) if len(a) > 2 else 3, a[3] if len(a) > 3 else None)
    elif a[0] == "score":
        jj = os.path.join(JOBS, a[1])
        print(json.dumps(viral_score(jj, jload(os.path.join(jj, "plan.json")), CFG["products"][0]), ensure_ascii=False, indent=1))
    elif a[0] == "probe2":
        probe2(a[1] if len(a) > 1 else 0)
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
