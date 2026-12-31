"""Kurgu/render: her beat'in gorseli derinlik haritasiyla 2.5D kamera hareketine sokulur (ozne hep ortada),
konusmaya gore 2-4 sn'de bir kesme, katmanli kar, kanal imzasi buz gecisleri (bolum degisiminde), bolum kartlari, CTA, kapanis.
Kareler diske yazilmaz, dogrudan ffmpeg'e akar. Cikti: <is>/video.mp4 (sessiz)"""
import math, os, random, subprocess, sys
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from common import CH, E, jload, log
import variety

BRAND = (E("BRAND") or "UNFROZEN HISTORY").upper()
TAGLINE = CH.get("end_tagline") or "TRUE STORIES FROM THE COLDEST MOMENTS IN HISTORY"
CTA_TEXT = CH.get("cta_text") or "SUBSCRIBE  FOR MORE TRUE STORIES"

W, H, FPS = 1920, 1080, 24
BAR = 0
rng = np.random.default_rng(3)
SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"


def ease(t):
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, t)))


def load(img_path, dep_path):
    im = Image.open(img_path).convert("RGB")
    d = Image.open(dep_path).convert("L")
    # sahneyi 1920x1080'i hareket payiyla (%18) kaplayacak boya getir
    s = max(W * 1.22 / im.width, H * 1.22 / im.height)
    sz = (int(im.width * s), int(im.height * s))
    img = np.asarray(im.resize(sz, Image.LANCZOS)).astype(np.float32) / 255
    dep = np.asarray(d.resize(sz, Image.BILINEAR)).astype(np.float32) / 255
    dep = cv2.GaussianBlur(dep, (0, 0), 6)
    dep = cv2.dilate(dep, np.ones((9, 9), np.uint8))  # on plan kenarlarinda yirtilma olmasin
    return img, dep


def grade(img, warm=0.0):
    # Unfrozen paleti: golgeler camgobegi/soguk, isiklar hafif sicak; doygunluk biraz dusuk. grade=neutral kanallarda sadece kontrast.
    if CH.get("grade", "cold") == "neutral":
        return np.clip((img - 0.5) * 1.06 + 0.5 + np.array([warm, warm * 0.3, -warm], np.float32), 0, 1)
    lum = img @ np.array([0.299, 0.587, 0.114], np.float32)
    img = img * 0.85 + lum[..., None] * 0.15
    sh = (1 - lum)[..., None]
    img = img + sh * np.array([-0.03, 0.005, 0.04], np.float32) + lum[..., None] * np.array([0.03 + warm, 0.01, -0.02], np.float32)
    img = (img - 0.5) * 1.08 + 0.5
    return np.clip(img, 0, 1)


def subject(dep):
    """Ana ozne: zeminden 'one cikan' bolge (derinlik - satir medyani). Zemin alt kenarda en yakin oldugu icin
    salt derinlik ozneyi asagi kaydirir; satir medyanini cikarinca ayakta duran insan/hayvan one cikar."""
    h, w = dep.shape
    sal = dep - np.median(dep, axis=1, keepdims=True)
    sal = cv2.GaussianBlur(np.clip(sal, 0, None), (0, 0), 15)
    if sal.max() < 0.04:                      # belirgin ozne yok: resmin ortasi
        return w / 2, h / 2, float(np.median(dep))
    thr = np.percentile(sal, 93)
    m = np.where(sal >= thr, sal, 0)
    ys, xs = np.indices(dep.shape)
    s = m.sum() + 1e-6
    cx, cy = float((xs * m).sum() / s), float((ys * m).sum() / s)
    if not (0.18 * w < cx < 0.82 * w and 0.15 * h < cy < 0.85 * h):  # kenara yapisik "ozne" = vinyet/cerceve, gecersiz
        return w / 2, h / 2, float(np.median(dep))
    return cx, cy, float(np.median(dep[sal >= thr]))


def camera(img, dep, subj, t, move):
    """Ozne hep kadrajin ortasinda; kamera ozneye yaklasir/uzaklasir, arka plan derinlige gore ozneye gore doner (orbit)."""
    h, w = dep.shape
    kind, z0, z1, par, dirn = move
    e = 0.55 * t + 0.45 * ease(t)          # hic durmayan, yumusak hiz
    z = z0 + (z1 - z0) * e
    sw = 2 * e - 1                          # -1 -> +1 yanal salinim (parallax)
    cx, cy, sd = subj
    hw, hh = W / (2 * z), H / (2 * z)
    cx = min(max(cx, hw + 4), w - hw - 4)
    cy = min(max(cy - H * 0.04 / z, hh + 4), h - hh - 4)  # ozne cok hafif yukarida: goz hizasi
    cx += 4 * math.sin(t * 6.3) + 2.5 * math.sin(t * 11.7)
    cy += 3 * math.sin(t * 4.9 + 1)
    gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    sx = cx + (gx - W / 2) / z
    sy = cy + (gy - H / 2) / z
    dd = cv2.remap(dep, sx.astype(np.float32), sy.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    k = dd - sd                              # ozne 0: yerinde kalir; arka plan ters yone akar
    sx = sx - k * par * sw * dirn
    sy = sy - k * par * 0.18 * sw
    zz = (z - z0)
    sx = cx + (sx - cx) / (1 + zz * k * 0.8)
    sy = cy + (sy - cy) / (1 + zz * k * 0.8)
    out = cv2.remap(img, sx.astype(np.float32), sy.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    return out, dd


class Snow:
    def __init__(self, n, size, speed, blur, wind):
        self.p = rng.random((n, 2)).astype(np.float32) * [W, H]
        self.s = (rng.random(n) * 0.6 + 0.7) * size
        self.v = (rng.random(n) * 0.5 + 0.75) * speed
        self.ph = rng.random(n) * 6.28
        self.blur, self.wind = blur, wind

    def draw(self, f):
        lay = np.zeros((H, W), np.float32)
        t = f / FPS
        x = (self.p[:, 0] + t * self.wind * self.v + 25 * np.sin(t * 1.3 + self.ph)) % (W + 40) - 20
        y = (self.p[:, 1] + t * self.v * 60) % (H + 40) - 20
        for xi, yi, si in zip(x, y, self.s):
            cv2.circle(lay, (int(xi), int(yi)), max(1, int(si)), 1.0, -1, cv2.LINE_AA)
        if self.blur:
            lay = cv2.GaussianBlur(lay, (0, 0), self.blur)
        return lay


def frost_tex():
    """Buz kristali dokusu (kanal imzasi): kenarlardan icerı dallanan ince cizgiler + kiragi gurultusu."""
    im = Image.new("L", (W, H), 0)
    dr = ImageDraw.Draw(im)
    for _ in range(380):
        side = rng.integers(4)
        if side == 0: x, y = rng.random() * W, rng.random() * 120
        elif side == 1: x, y = rng.random() * W, H - rng.random() * 120
        elif side == 2: x, y = rng.random() * 160, rng.random() * H
        else: x, y = W - rng.random() * 160, rng.random() * H
        a = math.atan2(H / 2 - y, W / 2 - x) + (rng.random() - 0.5) * 1.6
        L = 20 + rng.random() * 90
        for _ in range(3):
            x2, y2 = x + math.cos(a) * L, y + math.sin(a) * L
            dr.line([(x, y), (x2, y2)], fill=int(70 + rng.random() * 90), width=1)
            for s in (-1, 1):  # yan dallar
                b = a + s * 1.0
                dr.line([(x + (x2 - x) * 0.5, y + (y2 - y) * 0.5), (x + (x2 - x) * 0.5 + math.cos(b) * L * 0.35, y + (y2 - y) * 0.5 + math.sin(b) * L * 0.35)], fill=80, width=1)
            x, y, L, a = x2, y2, L * 0.7, a + (rng.random() - 0.5) * 0.8
    t = np.asarray(im.filter(ImageFilter.GaussianBlur(1.1))).astype(np.float32) / 255
    noise = cv2.GaussianBlur(rng.random((H, W)).astype(np.float32), (0, 0), 2.5)
    return np.clip(t * 1.1 + (noise - 0.4) * 0.35, 0, 1)


FROST = frost_tex()
gx, gy = np.meshgrid(np.linspace(-1, 1, W, dtype=np.float32), np.linspace(-1, 1, H, dtype=np.float32))
EDGE = np.sqrt((gx * 0.9) ** 2 + (gy * 1.0) ** 2)  # merkez 0, koseler ~1.35


def frost(img, amount):
    """amount 0..1: kenarlardan merkeze buz sarar. transition=fade kanallarda karanliga yumusak gecis."""
    if amount <= 0.001:
        return img
    if CH.get("transition", "frost") == "fade":
        return img * (1 - amount * 0.92)
    r = 1.45 - amount * 0.95
    m = np.clip((EDGE - r) / 0.35, 0, 1)
    ice = np.clip(FROST * m * 0.9 + m ** 1.5 * 0.32, 0, 1)[..., None]
    cold = img * (1 - m[..., None] * 0.25) + m[..., None] * np.array([0.05, 0.08, 0.12], np.float32)
    return np.clip(cold + ice * np.array([0.85, 0.93, 1.0], np.float32) * (1 - cold * 0.4), 0, 1)


def text_layer(lines):
    """lines: [(text, font, size, (x,y), anchor, alpha, tracking)]"""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    for txt, font, size, pos, anchor, a, track in lines:
        if a <= 0.01:
            continue
        spaced = (" " * track).join(txt) if track else txt
        # yazi ekrana sigmazsa kuculur (kenarlardan 90 px pay); kenara dayali yazilarda kalan genislige gore
        room = W - 180 if anchor[0] == "m" else (W - pos[0] - 90 if anchor[0] == "l" else pos[0] - 90)
        while True:
            fnt = ImageFont.truetype(font, size)
            if size <= 18 or dr.textlength(spaced, font=fnt) <= room:
                break
            size = int(size * 0.92)
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).text((pos[0] + 3, pos[1] + 3), spaced, font=fnt, fill=(0, 0, 0, int(170 * a)), anchor=anchor)
        im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(4)))
        dr = ImageDraw.Draw(im)
        dr.text(pos, spaced, font=fnt, fill=(240, 245, 250, int(255 * a)), anchor=anchor, stroke_width=max(2, size // 22), stroke_fill=(8, 12, 20, int(230 * a)))
    return np.asarray(im).astype(np.float32) / 255



FROST = frost_tex()
gx, gy = np.meshgrid(np.linspace(-1, 1, W, dtype=np.float32), np.linspace(-1, 1, H, dtype=np.float32))
EDGE = np.sqrt((gx * 0.9) ** 2 + (gy * 1.0) ** 2)
MOVES = [("push", 1.0, 1.14, 80, 1), ("orbit", 1.08, 1.15, 110, -1), ("pull", 1.18, 1.03, 90, 1), ("orbit", 1.06, 1.13, 120, 1),
         ("push", 1.02, 1.16, 90, -1), ("pull", 1.16, 1.02, 100, -1), ("push", 1.20, 1.34, 60, 1)]
SNOW = {"blizzard": (1.6, 2.4), "snow": (1.0, 1.2), "calm": (0.25, 0.3), "night": (0.6, 0.7), "indoor": (0.0, 0.0), "thaw": (0.0, 0.0)}


def CTA_SPOTS_I(rc):
    return variety.CTA_SPOTS.index(rc["cta_at"]) if rc.get("cta_at") in variety.CTA_SPOTS else 0


def hook_lines(style, hook, a):
    if style == "lower_third":
        return [(hook, SERIF_B, 64, (150, H - 150), "ls", a, 1), (BRAND, SERIF_B, 26, (152, H - 96), "ls", a * 0.8, 2)]
    if style == "top":
        return [(hook, SERIF_B, 66, (W // 2, 150), "mm", a, 1), (BRAND, SERIF_B, 26, (W // 2, 215), "mm", a * 0.8, 2)]
    return [(hook, SERIF_B, 78, (W // 2, H // 2 - 20), "mm", a, 1), (BRAND, SERIF_B, 30, (W // 2, H // 2 + 56), "mm", a * 0.8, 2)]


def card_lines(style, b, a):
    t, s = b["card"]["title"].upper(), b["card"].get("sub", "").upper()
    if style == "center_big":
        return [(t, SERIF_B, 66, (W // 2, H // 2 - 10), "mm", a, 2), (s, SERIF_B, 30, (W // 2, H // 2 + 58), "mm", a * 0.85, 1)]
    if style == "top_bar":
        return [(t, SERIF_B, 48, (W // 2, 120), "mm", a, 1), (s, SERIF_B, 28, (W // 2, 172), "mm", a * 0.85, 1)]
    if style == "chapter_number":
        return [(f"CHAPTER {b.get('chapter', '')}", SERIF_B, 28, (W // 2, H // 2 - 78), "mm", a * 0.8, 2),
                (t, SERIF_B, 60, (W // 2, H // 2 - 10), "mm", a, 1), (s, SERIF_B, 28, (W // 2, H // 2 + 52), "mm", a * 0.85, 1)]
    if style == "minimal_right":
        return [(t, SERIF_B, 46, (W - 150, H - 140), "rs", a, 1), (s, SERIF_B, 26, (W - 150, H - 96), "rs", a * 0.85, 1)]
    return [(t, SERIF_B, 54, (150, H - 140), "ls", a, 1), (s, SERIF_B, 32, (152, H - 92), "ls", a * 0.85, 1)]


def end_lines(style, a, t):
    if style == "question":
        return [(BRAND, SERIF_B, 64, (W // 2, H // 2 - 30), "mm", a, 2), ("TELL US IN THE COMMENTS", SERIF_B, 30, (W // 2, H // 2 + 46), "mm", a * 0.85, 1)]
    if style == "next_story":
        return [(BRAND, SERIF_B, 70, (W // 2, H // 2 - 20), "mm", a, 2), ("NEW STORIES EVERY WEEK", SERIF_B, 30, (W // 2, H // 2 + 54), "mm", a * 0.85, 1)]
    if style == "quiet":
        return [(BRAND, SERIF_B, 54, (W // 2, H // 2), "mm", min(1, t / 0.6), 3)]
    return [(BRAND, SERIF_B, 76, (W // 2, H // 2 - 10), "mm", a, 2), (TAGLINE, SERIF_B, 30, (W // 2, H // 2 + 64), "mm", a * 0.85, 0)]


class Clip:
    """Hareketli klip (gorselin yanindaki .mp4): kareler sirayla okunur, 1920x1080'i kaplayacak sekilde buyutulur."""
    def __init__(self, path):
        self.cap = cv2.VideoCapture(path)
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 24
        self.n = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        self.pos, self.last = -1, None

    def get(self, sec):
        idx = min(max(0, self.n - 1), int(sec * self.fps)) if self.n else int(sec * self.fps)
        while self.pos < idx:
            ok, fr = self.cap.read()
            if not ok:
                break
            self.pos += 1; self.last = fr
        if self.last is None:
            return None
        im = cv2.cvtColor(self.last, cv2.COLOR_BGR2RGB)
        h, w = im.shape[:2]
        s = max(W / w, H / h) * 1.03
        im = cv2.resize(im, (int(w * s) + 1, int(h * s) + 1), interpolation=cv2.INTER_CUBIC)
        y, x = (im.shape[0] - H) // 2, (im.shape[1] - W) // 2
        return im[y:y + H, x:x + W].astype(np.float32) / 255


def depth_maps(imgdir, n):
    todo = [f for i in range(n) for f in variety.beat_frames(imgdir, i) if not os.path.exists(f[:-4] + "_d.png")]
    if not todo:
        return
    import torch
    from transformers import pipeline
    torch.set_num_threads(max(1, (os.cpu_count() or 2)))
    p = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device=-1)
    for k, f in enumerate(todo):
        im = Image.open(f).convert("RGB")
        d = np.asarray(p(im)["depth"], dtype=np.float32)
        d = (d - d.min()) / (d.max() - d.min() + 1e-6)
        Image.fromarray((d * 255).astype(np.uint8)).resize(im.size).save(f[:-4] + "_d.png")
        if (k + 1) % 20 == 0:
            log(f"derinlik {k + 1}/{len(todo)}")


def make(job, story, timing):
    out = os.path.join(job, "video.mp4")
    from common import drop_bad_media
    if drop_bad_media(out):
        return out
    imgdir = os.path.join(job, "img")
    beats, ranges = story["beats"], timing["beats"]
    n = min(len(beats), len(ranges))
    depth_maps(imgdir, n)
    total = timing["total"]
    END = 3.0
    nf = int((total + END) * FPS)
    # cekim listesi: beat (cumle) sinirlarinda kesme; uzun beat'lerde ek gorseller sirayla; her gorsel kendi araliginda
    # videonun ritmine gore (tarif: calm/standard/brisk) farkli uzunlukta cekimlere bolunur -> kesmeler esit aralikli olmaz
    rc = variety.recipe(job)
    rr = random.Random(os.path.basename(job.rstrip("/")))
    durs = variety.beat_durations(timing, n)
    arch = jload(os.path.join(job, "archival.json"), {})
    shots, mi = [], rr.randrange(len(MOVES))
    for i in range(n):
        t0, dur = ranges[i][0], durs[i]
        fr = variety.beat_frames(imgdir, i)
        # her gorsel TEK cekim: tek yonlu tek kamera hareketi, sonra yeni gorsel (ayni gorsel ekranda tekrar edilmez)
        for part, (src, (a0, a1)) in enumerate(zip(fr, variety.frame_spans(job, i, t0, dur, len(fr)))):
            shots.append(dict(i=i, src=src, f0=int(a0 * FPS), f1=int(a1 * FPS), move=MOVES[mi % len(MOVES)], part=part,
                              credit=(arch.get(str(i), {}).get("credit") if src.endswith("_a.jpg") else None)))
            mi += 1 + (rr.random() < 0.3)
    shots[0]["f0"] = 0
    card_style, hook_style, end_style = rc.get("card", "lower_left"), rc.get("hook", "center"), rc.get("end", "brand_tagline")
    cta_pos = [((W - 120, 110), "rs"), ((120, 110), "ls"), ((W // 2, H - 90), "ms"), ((W - 120, H - 80), "rs")][CTA_SPOTS_I(rc)]
    shift = float(rc.get("grade_shift", 0.0))
    endf = int(total * FPS)
    chap_start = {i for i, b in enumerate(beats[:n]) if b.get("card")}
    cta = {i for i, b in enumerate(beats[:n]) if "subscribe" in b["text"].lower()}
    FAR, MID, NEAR = Snow(520, 1.3, 1.0, 0, 30), Snow(220, 2.6, 1.7, 0.8, 60), Snow(45, 6.5, 2.8, 3.5, 110)
    grain = [cv2.GaussianBlur(rng.normal(0, 1, (H // 2, W // 2)).astype(np.float32), (0, 0), 0.7) for _ in range(6)]
    hook = (story.get("thumb_hook") or "").upper()
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-c:v", "libx264", "-preset", E("X264_PRESET") or "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", out + ".part.mp4"],
                          stdin=subprocess.PIPE)
    cache_i, img, dep, subj, clip = None, None, None, None, None
    si = 0
    endbase = None
    log(f"render: {len(shots)} cekim, {nf} kare")
    for f in range(nf):
        if f >= endf:  # kapanis karti
            if endbase is None:
                endbase = frost(np.full((H, W, 3), 0.06, np.float32), 1.0) if CH.get("transition", "frost") != "fade" \
                    else np.clip(np.full((H, W, 3), (0.07, 0.10, 0.14), np.float32) * (1.25 - EDGE[..., None] * 0.35), 0, 1)
            t = (f - endf) / (END * FPS)
            a = min(1, t / 0.3)
            tl = text_layer(end_lines(end_style, a, t))
            fr = endbase * 0.75
            fr = fr * (1 - tl[..., 3:]) + tl[..., :3] * tl[..., 3:]
            ff.stdin.write((np.clip(fr, 0, 1) * 255).astype(np.uint8).tobytes())
            continue
        while si < len(shots) - 1 and f >= shots[si + 1]["f0"]:
            si += 1
        sh = shots[si]
        b = beats[sh["i"]]
        if cache_i != (sh["src"], sh["f0"]):
            p = sh["src"]
            clip = Clip(p[:-4] + ".mp4") if os.path.exists(p[:-4] + ".mp4") else None
            if clip is None:
                im0, dp0 = load(p, p[:-4] + "_d.png")
                img, dep, subj = grade(im0, shift), dp0, subject(dp0)
            else:
                img = None
            cache_i = (p, sh["f0"])
        L = max(1, sh["f1"] - sh["f0"])
        t = min(1.0, (f - sh["f0"]) / L)
        cf = clip.get((f - sh["f0"]) / FPS) if clip is not None else None
        if cf is not None:  # hareketli klip: kendi hareketi var, 2.5D kamera yok
            fr, dd = grade(cf, shift), np.full((H, W), 0.5, np.float32)
        else:
            if clip is not None and img is None:
                im0, dp0 = load(p, p[:-4] + "_d.png"); img, dep, subj = grade(im0, shift), dp0, subject(dp0)
            fr, dd = camera(img, dep, subj, t, sh["move"])
        inten, _ = SNOW.get(b.get("weather"), (1.0, 1.0)) if CH.get("snow", True) else (0.0, 0.0)
        if inten > 0:
            far = FAR.draw(f) * (1 - np.clip(dd * 1.3 - 0.2, 0, 1)) * 0.55 * inten
            snow = np.clip(far + MID.draw(f) * 0.7 * inten + NEAR.draw(f) * 0.55 * min(1.5, inten), 0, 1)[..., None]
            fr = fr * (1 - snow * 0.85) + snow * np.array([0.93, 0.96, 1.0], np.float32) * 0.95
        # sicak isik (mum/fener/soba) titremesi: turuncu parlak bolgeler hafifce nefes alir (bedava canlilik)
        if cf is None:
            sm = cv2.resize(fr, (192, 108), interpolation=cv2.INTER_AREA)
            wm = np.clip((sm[..., 0] - sm[..., 2] - 0.18) * 3.0, 0, 1) * np.clip(sm.max(axis=2) * 1.6 - 0.6, 0, 1)
            wm = cv2.resize(cv2.GaussianBlur(wm.astype(np.float32), (0, 0), 2.5), (W, H), interpolation=cv2.INTER_LINEAR)
            fl = 0.07 * math.sin(f * 0.9) + 0.05 * math.sin(f * 2.3 + 1.3) + 0.03 * math.sin(f * 5.1 + 0.4)
            fr = np.clip(fr * (1 + wm[..., None] * fl), 0, 1)
        fr = fr * (0.97 + 0.03 * math.sin(f / FPS * 1.7))
        fr = fr * (1 - np.clip(EDGE - 0.75, 0, 1)[..., None] * 0.45)
        # buz gecisi: bolum degisimlerinde (onceki cekimin sonu + yeni bolumun ilk cekiminin basi) ve kapanista
        fa = 0.0
        nxt = shots[si + 1] if si + 1 < len(shots) else None
        if nxt and nxt["part"] == 0 and nxt["i"] in chap_start and t > 0.8:
            fa = ease((t - 0.8) / 0.2)
        if sh["part"] == 0 and sh["i"] in chap_start and sh["i"] > 0 and t < 0.15:
            fa = max(fa, 1 - ease(t / 0.15))
        if f > endf - 1.2 * FPS:
            fa = max(fa, ease((f - (endf - 1.2 * FPS)) / (1.2 * FPS)))
        fr = frost(fr, min(1, fa))
        lines = []
        sec = f / FPS
        if hook and sec < 4.5 and hook_style != "none":
            a = min(1, sec / 0.5) * min(1, (4.5 - sec) / 0.4)
            lines += hook_lines(hook_style, hook, a)
        if b.get("card") and sh["part"] == 0 and sh["i"] > 0:
            a = min(1, max(0, (t - 0.1) / 0.1)) * min(1, max(0, (0.95 - t) / 0.08)) if L < 4 * FPS else min(1, (f - sh["f0"]) / 10) * min(1, max(0, (3.6 * FPS - (f - sh["f0"])) / 10))
            if a > 0:
                lines += card_lines(card_style, b, a)
        if sh["i"] in cta and not (b.get("card") and sh["part"] == 0):  # bolum karti ile ayni anda ekrana binmesin
            a = min(1, (f - sh["f0"]) / 10) if sh["part"] <= 1 else 1
            lines += [(CTA_TEXT, SERIF_B, 34, cta_pos[0], cta_pos[1], a, 0)]
        if sh.get("credit"):
            a = min(1, (f - sh["f0"]) / 8) * min(1, max(0, (sh["f1"] - f) / 8))
            lines += [("Archival photo: " + sh["credit"], SERIF, 24, (W - 60, H - 46), "rs", a * 0.9, 0)]
        if lines:
            tl = text_layer(lines)
            fr = fr * (1 - tl[..., 3:]) + tl[..., :3] * tl[..., 3:]
        g = cv2.resize(grain[f % 6], (W, H))[..., None] * 0.018
        fr = np.clip(fr + g, 0, 1)
        ff.stdin.write((fr * 255).astype(np.uint8).tobytes())
        if f % (FPS * 60) == 0:
            log(f"render {f / FPS / 60:.0f}/{(total + END) / 60:.0f} dk")
    ff.stdin.close()
    if ff.wait() != 0:
        raise RuntimeError("ffmpeg render hatasi")
    os.replace(out + ".part.mp4", out)
    return out


if __name__ == "__main__":
    j = sys.argv[1]
    make(j, jload(os.path.join(j, "story.json")), jload(os.path.join(j, "timing.json")))
