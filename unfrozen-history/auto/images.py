"""Gorseller: her beat icin Cloudflare Workers AI (FLUX.2 klein, bedava kota) ile 'Buz ve kor' tarzinda sahne.
Kota dolarsa ertesi gun (UTC) kaldigi yerden devam eder. Yuz gorunurse yumusatilir; kenardaki imza/yazi icin %3 kirpilir.
Cikti: <is>/img/bNNN.jpg"""
import base64, json, os, subprocess, sys, time
from common import CH, E, QuotaWait, jload, log

STYLE = ("dark cinematic matte painting, limited palette of icy blue, steel grey and white, with a single warm glowing "
         "ember-orange light source when it fits the scene, painterly brushwork, moody chiaroscuro, historically accurate, "
         "people seen from behind or in silhouette with faces hidden, main subject in the center of the frame, "
         "no text, no letters, no signature, no watermark, no frame. Scene: ")
WEATHER = {"blizzard": "heavy blizzard, swirling snow", "snow": "falling snow", "calm": "still cold air", "night": "night, moonlight",
           "indoor": "interior, dim warm light", "thaw": "late spring thaw, melting snow, no falling snow"}


if CH.get("image_style"):
    STYLE = CH["image_style"].rstrip() + " Scene: "


PERIOD = ", " + (CH.get("period_hint") or "period-accurate details for the true time and place of the story")


class QuotaDone(QuotaWait):
    pass


def cf(prompt, out, w=1344, h=768):
    acc, tok = E("CF_ACCOUNT_ID"), E("CF_API_TOKEN")
    if not (acc and tok):
        sys.exit("HATA: .env icinde CF_ACCOUNT_ID / CF_API_TOKEN yok")
    model = E("CF_IMAGE_MODEL") or "@cf/black-forest-labs/flux-2-klein-4b"
    r = subprocess.run(["curl", "-s", "-m", "200", "-X", "POST", "-H", f"Authorization: Bearer {tok}",
                        f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model}",
                        "--form-string", f"prompt={prompt}", "-F", f"width={w}", "-F", f"height={h}"], capture_output=True, text=True)
    try:
        d = json.loads(r.stdout)
    except Exception:
        raise RuntimeError("cloudflare yaniti okunamadi: " + r.stdout[:200])
    if not d.get("success", True) or "result" not in d or not d["result"].get("image"):
        msg = json.dumps(d.get("errors"))[:300]
        if any(k in msg.lower() for k in ("quota", "neuron", "limit", "capacity", "3036", "4006")):
            raise QuotaDone(msg)
        raise RuntimeError("cloudflare hata: " + msg)
    open(out, "wb").write(base64.b64decode(d["result"]["image"]))


def soften_faces(path):
    """Yuz gorunmesin: algilanan yuzleri cevredeki renkle yumusatir (kanal kurali: yuzsuz insanlar)."""
    import cv2
    im = cv2.imread(path)
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    try:
        cas = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        faces = cas.detectMultiScale(g, 1.1, 6, minSize=(28, 28))
    except AttributeError:  # opencv 5'te klasik yuz bulucu yok (requirements opencv<5 sabitler)
        faces = []
    h, w = g.shape
    # kenar kirpma (imza/yazi) -> tekrar boyutlandir
    m = int(min(h, w) * 0.03)
    for (x, y, fw, fh) in faces:
        x0, y0, x1, y1 = max(0, x - fw // 5), max(0, y - fh // 5), min(w, x + fw * 6 // 5), min(h, y + fh * 6 // 5)
        roi = im[y0:y1, x0:x1]
        im[y0:y1, x0:x1] = cv2.GaussianBlur(roi, (0, 0), max(6, fw / 5))
    im = cv2.resize(im[m:h - m, m:w - m], (w, h), interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(path, im, [cv2.IMWRITE_JPEG_QUALITY, 94])
    return len(faces)


def make(job, story):
    d = os.path.join(job, "img"); os.makedirs(d, exist_ok=True)
    beats = story["beats"]
    todo = [i for i in range(len(beats)) if not os.path.exists(os.path.join(d, f"b{i:03d}.jpg"))]
    log(f"gorseller: {len(beats) - len(todo)}/{len(beats)} hazir, {len(todo)} uretilecek")
    for n, i in enumerate(todo):
        b = beats[i]
        prompt = STYLE + b["scene"] + ", " + WEATHER.get(b.get("weather"), "") + PERIOD
        out = os.path.join(d, f"b{i:03d}.jpg")
        for a in range(4):
            try:
                cf(prompt, out); break
            except QuotaDone as e:
                log("Cloudflare gunluk kota doldu, yarin (UTC) devam edilecek:", e)
                raise
            except Exception as e:
                log(f"gorsel {i} deneme {a + 1}: {str(e)[:150]}"); time.sleep(8 * (a + 1))
        else:
            raise RuntimeError(f"gorsel {i} uretilemedi")
        nf = soften_faces(out)
        if (n + 1) % 10 == 0 or nf:
            log(f"gorsel {n + 1}/{len(todo)}" + (f" ({nf} yuz yumusatildi)" if nf else ""))
    return d


if __name__ == "__main__":
    make(sys.argv[1], jload(os.path.join(sys.argv[1], "story.json")))
