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


def public_url(path):
    """Hazir uc noktalar gorseli URL olarak ister: once data URI, olmazsa gecici dosya paylasimi (tmpfiles.org, 1 saat)."""
    with open(path, "rb") as f:
        r = requests.post("https://tmpfiles.org/api/v1/upload", files={"file": f}, timeout=120).json()
    u = r["data"]["url"]
    return u.replace("tmpfiles.org/", "tmpfiles.org/dl/", 1)


def clip(img, prompt, out):
    body = {"input": {"prompt": prompt, "image": public_url(img), "num_inference_steps": 30, "duration": 5, "size": "1280*720",
                      "negative_prompt": "real human face, morphing, extra limbs, text, watermark, flicker", "seed": -1}}
    r = requests.post(f"{RUN}/{EP}/run", headers=H(), json=body, timeout=60).json()
    jid = r.get("id")
    if not jid:
        raise RuntimeError("is baslamadi: " + json.dumps(r)[:300])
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
