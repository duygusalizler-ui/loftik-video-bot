"""Runpod denemesi.
  python runpod_probe.py          -> anahtar calisiyor mu, bakiye ne (bedava)
  python runpod_probe.py test     -> 2 klip (1 kukla + 1 manken) Wan 2.2 I2V hazir uc noktasiyla, ~$0.60; klipler Telegram'a gider
Anahtar .env: RUNPOD_API_KEY (ekrana yazilmaz)."""
import base64, json, os, sys, time
import requests
from common import E, download, log

API = "https://api.runpod.io/v2"
RUN = "https://api.runpod.ai/v2"
EP = os.environ.get("RUNPOD_I2V_EP") or "wan-2-2-i2v-720"


def H():
    k = E("RUNPOD_API_KEY")
    if not k:
        sys.exit("RUNPOD_API_KEY yok (.env)")
    return {"Authorization": f"Bearer {k}", "Content-Type": "application/json"}


def balance():
    r = requests.get(f"{API}/billing/balance", headers=H(), timeout=30)
    print("bakiye:", r.status_code, r.text[:200])
    r = requests.get(f"{API}/serverless", headers=H(), timeout=30)
    print("uc noktalar:", r.status_code, r.text[:200])


def _is_image(u):
    try:
        r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=30, stream=True, allow_redirects=True)
        ok = r.ok and r.headers.get("Content-Type", "").startswith("image/")
        r.close()
        return ok
    except Exception:
        return False


def public_url(path):
    """Hazir uc noktalar gorseli dogrudan dosya URL'si olarak ister. Birkac gecici paylasim denenir; donen adresin gercekten
    gorsel oldugu (web sayfasi olmadigi) kontrol edilir. Gorseller yapay zeka cizimi, kisisel veri yok."""
    tries = []
    try:
        with open(path, "rb") as f:
            u = requests.post("https://tmpfiles.org/api/v1/upload", files={"file": f}, timeout=120).json()["data"]["url"]
        u = u.replace("http://", "https://").replace("tmpfiles.org/", "tmpfiles.org/dl/", 1)
        tries.append(u)
    except Exception as e:
        log("tmpfiles:", str(e)[:100])
    try:
        with open(path, "rb") as f:
            u = requests.post("https://catbox.moe/user/api.php", data={"reqtype": "fileupload"}, files={"fileToUpload": f}, timeout=120).text.strip()
        if u.startswith("http"):
            tries.append(u)
    except Exception as e:
        log("catbox:", str(e)[:100])
    try:
        with open(path, "rb") as f:
            u = requests.post("https://0x0.st", files={"file": f}, headers={"User-Agent": "kanal-fabrikasi/1.0"}, timeout=120).text.strip()
        if u.startswith("http"):
            tries.append(u)
    except Exception as e:
        log("0x0:", str(e)[:100])
    for u in tries:
        if _is_image(u):
            return u
    raise RuntimeError("gorsel icin dogrudan dosya adresi alinamadi: " + ", ".join(tries))


def clip(img, prompt, out):
    """Once gorsel dogrudan (base64 data URI) gonderilir; uc nokta kabul etmezse gecici dosya adresiyle tekrar denenir."""
    data = "data:image/jpeg;base64," + base64.b64encode(open(img, "rb").read()).decode()
    for n, src in enumerate((data, None)):
        try:
            return _clip(src or public_url(img), prompt, out)
        except RuntimeError as e:
            low = str(e).lower()
            if n == 0 and any(k in low for k in ("link", "url", "media file", "image", "invalid", "base64")):
                log("uc nokta base64 gorseli kabul etmedi, gecici dosya adresi deneniyor:", str(e)[:160])
                continue
            raise


def start(image, prompt, neg="real human face, morphing, extra limbs, text, watermark, flicker"):
    body = {"input": {"prompt": prompt[:2400], "image": image, "num_inference_steps": 30, "duration": 5, "size": "1280*720",
                      "negative_prompt": neg, "seed": -1}}
    r = requests.post(f"{RUN}/{EP}/run", headers=H(), json=body, timeout=60).json()
    jid = r.get("id")
    if not jid:
        raise RuntimeError("Runpod is baslamadi: " + json.dumps(r)[:300])
    return jid


def wait(jid, out, timeout=1500):
    """Isi bekler, videoyu indirir, ucreti dondurur. Sonuc Runpod'da 30 dk saklanir: yarida kalan is ayni numarayla tekrar okunur."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        time.sleep(8)
        s = requests.get(f"{RUN}/{EP}/status/{jid}", headers=H(), timeout=60).json()
        st = s.get("status")
        if st == "COMPLETED":
            o = s.get("output") or {}
            download(o.get("result") or o.get("video_url") or o.get("url"), out)
            return float(o.get("cost") or 0.3)
        if st in ("FAILED", "CANCELLED", "TIMED_OUT"):
            raise RuntimeError(f"Runpod klip {st}: " + json.dumps(s)[:300])
        if st is None and s.get("error"):
            raise RuntimeError("Runpod: " + json.dumps(s)[:300])
    raise RuntimeError(f"Runpod klip zaman asimi (is {jid})")


def _clip(image, prompt, out):
    jid = start(image, prompt)
    t0 = time.time()
    while True:
        time.sleep(8)
        s = requests.get(f"{RUN}/{EP}/status/{jid}", headers=H(), timeout=60).json()
        st = s.get("status")
        if st == "COMPLETED":
            o = s.get("output") or {}
            url = o.get("result") or o.get("video_url") or o.get("url")
            download(url, out)
            log(f"klip hazir ({int(time.time() - t0)} sn), ucret: {o.get('cost')}")
            return o.get("cost")
        if st in ("FAILED", "CANCELLED", "TIMED_OUT"):
            raise RuntimeError(f"klip {st}: " + json.dumps(s)[:300])


def test():
    import images, review
    out = os.path.expanduser("~/samples"); os.makedirs(out, exist_ok=True)
    pairs = [("puppet2_R2_0.jpg", "Stop-motion puppet animation: the carved wooden polar explorer slowly lifts the tin cup and breathes out steam, "
              "the candle flame flickers, snow drifts outside the tent, slight handheld camera push-in."),
             (None, "A faceless white mannequin in a hoodie types on a glowing CRT computer in a dark 1983 office, screen light flickers, "
              "slow camera dolly to the side.")]
    if not os.path.exists(os.path.join(out, "rp_mannequin.jpg")):
        images.cf("cinematic digital painting, deep teal shadows and warm amber CRT glow, a faceless white mannequin with a blank smooth head "
                  "in a dark hoodie typing on a glowing CRT computer in a 1983 office, no text, no logos", os.path.join(out, "rp_mannequin.jpg"))
    total = 0.0
    for n, (src, pr) in enumerate(pairs):
        img = os.path.join(out, src or "rp_mannequin.jpg")
        if not os.path.exists(img):
            print("gorsel yok, once: sample_styles.py kukla2 ->", img); continue
        dst = os.path.join(out, f"rp_clip{n}.mp4")
        c = clip(img, pr, dst)
        total += float(c or 0)
        try:
            with open(dst, "rb") as f:
                review.api("sendVideo", {"chat_id": E("TELEGRAM_CHAT_ID"), "caption": f"Runpod {EP} deneme {n + 1}: {'kukla' if src else 'manken'}"},
                           {"video": f})
        except Exception as e:
            print("telegram:", e)
    print(f"TAMAM: toplam ucret ~${total:.2f}")


if __name__ == "__main__":
    test() if "test" in sys.argv[1:] else balance()
