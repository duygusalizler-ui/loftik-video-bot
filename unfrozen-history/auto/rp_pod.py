"""Kendi Runpod GPU makinemiz (pod) ile Wan 2.2 hareketli klip.
  python rp_pod.py plan      -> RTX 4090 stogu ve fiyati olan veri merkezleri (bedava)
  python rp_pod.py setup     -> 4090 makinesi acar (topluluk bulutu ~$0.34/saat), modelleri indirir (~10-20 dk). Makine acik kalir.
  python rp_pod.py status    -> makine durumu, inen modeller
  python rp_pod.py test      -> 480p ve 720p birer klip: gercek sure ve ucret, Telegram'a (kukla gorseli)
  python rp_pod.py auto      -> hepsi tek seferde: ac, bekle, dene, kapat (arka planda calistir)
  python rp_pod.py logs      -> makinedeki kurulum/ComfyUI kayitlari (sorun olursa)
  python rp_pod.py stop      -> makineyi KAPATIR ve siler (para islemez)
Guvenlik: her makine en fazla 3 saat acik kalir (stopAt), sonra Runpod kendisi kapatir.
Durum: ~/factory-data/runpod.json (disk ve makine numarasi)."""
import datetime as dt, json, os, sys, time, uuid
import requests
from common import E, download, jload, jsave, log

API = "https://api.runpod.io/v2"
GPU = os.environ.get("RP_GPU") or "NVIDIA GeForce RTX 4090"
IMAGE = "pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime"
BOOT = ("https://raw.githubusercontent.com/duygusalizler-ui/loftik-video-bot/claude/unfrozen-history-pipeline-o8j1pc/"
        "unfrozen-history/auto/runpod/bootstrap.sh")
STATE = os.path.expanduser("~/factory-data/runpod.json")
MODELS = {"diffusion_models": ["wan2.2_i2v_high_noise_14B_fp8_scaled.safetensors", "wan2.2_i2v_low_noise_14B_fp8_scaled.safetensors"],
          "loras": ["wan2.2_i2v_lightx2v_4steps_lora_v1_high_noise.safetensors", "wan2.2_i2v_lightx2v_4steps_lora_v1_low_noise.safetensors"],
          "text_encoders": ["umt5_xxl_fp8_e4m3fn_scaled.safetensors"], "vae": ["wan_2.1_vae.safetensors"]}


def H():
    k = E("RUNPOD_API_KEY")
    if not k:
        sys.exit("RUNPOD_API_KEY yok (.env)")
    return {"Authorization": f"Bearer {k}", "Content-Type": "application/json"}


def api(method, path, **kw):
    hdr = {**H(), **kw.pop("headers", {})}
    r = requests.request(method, API + path, headers=hdr, timeout=60, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"Runpod {method} {path}: {r.status_code} {r.text[:400]}")
    return r.json() if r.text.strip() else {}


def st():
    return jload(STATE, {}) or {}


CANDS = ["NVIDIA GeForce RTX 4090", "NVIDIA GeForce RTX 5090", "NVIDIA RTX A6000", "NVIDIA A40", "NVIDIA L40S", "NVIDIA L40",
         "NVIDIA RTX 6000 Ada Generation", "NVIDIA RTX A5000"]


def plan(quiet=False):
    """24 GB+ GPU'lar: guvenli bulut saatlik fiyati ve stok olan (kalici disk destekli) veri merkezleri. Ucuz ve stoklu olan once."""
    d = api("GET", "/catalog/datacenters", params={"include": "GPU_AVAILABILITY"})
    g = {x.get("id"): x for x in api("GET", "/catalog/gpus", params={"include": "AVAILABILITY", "product": "POD"}).get("gpus", [])}
    rank = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}
    rows = []
    for gid in CANDS:
        info = g.get(gid)
        if not info:
            continue
        pr = (info.get("price") or {}).get("secure")
        mem = info.get("memory")
        for dc in d.get("dataCenters", []):
            av = next((x.get("availability") for x in dc.get("gpuAvailability", []) if x.get("id") == gid), None)
            if pr and av and av != "NONE" and dc.get("networkVolumeTypes"):
                rows.append((-rank.get(av, 0) * 0 + (pr or 9), -rank.get(av, 0), gid, mem, pr, dc["id"], av,
                             (dc.get("networkVolumePrice") or {}).get("standardPerGbMonth")))
    rows.sort(key=lambda r: (r[0] - 0.15 * (-r[1]), r[1]))
    if not quiet:
        for r in rows[:12]:
            print(f"  {r[2]:32} {str(r[3]) + 'GB':6} ${r[4]}/saat  {r[5]:10} stok {r[6]:6} disk ${r[7]}/GB-ay")
    return [(r[2], r[5]) for r in rows]


def pod_get(pid):
    return api("GET", f"/pods/{pid}")


# 48 GB kartlar once (14B Wan rahat sigar, daha hizli); sonra 32/24 GB kartlar (--lowvram ile)
FALLBACK = ["NVIDIA A40", "NVIDIA RTX A6000", "NVIDIA L40S", "NVIDIA L40", "NVIDIA GeForce RTX 5090", "NVIDIA GeForce RTX 4090"]


def pick_image():
    """Runpod'un kendi PyTorch imaji (makinelerde genelde onbellekte: saniyeler icinde acilir; curl/git hazir).
    Docker Hub'dan gercekten var olan en yeni CUDA 12.8 etiketi secilir; bulunamazsa resmi pytorch imaji."""
    try:
        r = requests.get("https://hub.docker.com/v2/repositories/runpod/pytorch/tags",
                         params={"page_size": 100, "ordering": "last_updated", "name": "cuda12.8"}, timeout=30).json()
        tags = [t["name"] for t in r.get("results", []) if "cuda12.8" in t["name"] and "py3.1" in t["name"] and "devel" in t["name"]]
        if tags:
            return "runpod/pytorch:" + tags[0]
    except Exception as e:
        log("docker hub okunamadi:", str(e)[:100])
    return "pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime"


def start_pod(gpu, cloud="COMMUNITY", hours=3, name="kanal-fabrikasi-wan"):
    """Kalici disk yok: modeller her acilista makinenin kendi diskine iner (Runpod'un hizli agi ile ~5-15 dk).
    Boylece hangi veri merkezinde kart varsa orada, ucuz topluluk bulutunda acilabilir ve aylik disk ucreti olmaz."""
    stop_at = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    img = pick_image()
    print("imaj:", img)
    body = {"name": name, "image": img, "gpu": {"id": gpu, "count": 1, "minCudaVersion": "12.8"}, "cloud": cloud,
            "disk": 80, "ports": ["8188/http", "8889/http"], "entrypoint": ["bash", "-c"],
            "cmd": ["(curl -fsSL " + BOOT + " -o /boot.sh || python3 -c \"import urllib.request as u; open('/boot.sh','wb').write(u.urlopen('"
                    + BOOT + "').read())\") && bash /boot.sh > /boot.out 2>&1; sleep infinity"], "stopAt": stop_at,
            "restarts": {"policy": "NEVER"}}
    p = api("POST", "/pods", json=body, headers={"Idempotency-Key": str(uuid.uuid4())})
    return p["id"]


def setup():
    s = st()
    if s.get("pod"):
        print("zaten bir makine var:", s["pod"], "(once: rp_pod.py stop)"); return
    order = ([os.environ["RP_GPU"]] if os.environ.get("RP_GPU") else []) + [g for g in FALLBACK if g != os.environ.get("RP_GPU")]
    for cloud in ("COMMUNITY", "SECURE"):
        for g in order:
            try:
                pid = start_pod(g, cloud)
            except RuntimeError as e:
                print(f"  {g} ({cloud}) acilamadi: {str(e)[:120]}")
                if " 402" in str(e):
                    sys.exit("bakiye yetersiz")
                continue
            s.update(pod=pid, started=time.time(), gpu=g, cloud=cloud); jsave(STATE, s)
            print(f"makine acildi: {pid} ({g}, {cloud}) - modeller iniyor (~10-20 dk). Durum: rp_pod.py status")
            return
    sys.exit("hicbir kart acilamadi, sonra tekrar dene")


def url(pid):
    return f"https://{pid}-8188.proxy.runpod.net"


def models_ready(pid):
    try:
        have = {k: set(requests.get(url(pid) + f"/models/{k}", timeout=20).json()) for k in MODELS}
    except Exception:
        return None
    return {k: [m for m in v if m not in have[k]] for k, v in MODELS.items()}


def logs(n=40):
    """Makinedeki kurulum ve ComfyUI kayitlarinin son satirlari (8889 portu)."""
    pid = st().get("pod")
    if not pid:
        print("acik makine yok"); return
    # Runpod'un kendi kayitlari (imaj indirme, konteyner baslangici): makine icindeki kayit penceresi acilmadan once de gorunur
    for path in (f"/pods/{pid}/logs", f"/pods/{pid}/logs?type=system", f"/pods/{pid}/logs?type=container"):
        try:
            r = requests.get(API + path, headers=H(), timeout=30)
            print(f"===== runpod {path.split('/')[-1]} ({r.status_code}) =====")
            if r.ok:
                try:
                    d = r.json()
                    lines = d if isinstance(d, list) else (d.get("logs") or d.get("lines") or d.get("data") or [json.dumps(d)[:1500]])
                    print("\n".join(str(x.get("message", x) if isinstance(x, dict) else x) for x in lines[-n:]))
                except ValueError:
                    print("\n".join(r.text.splitlines()[-n:]))
            else:
                print(r.text[:200])
        except Exception as e:
            print("runpod kayitlari okunamadi:", e)
    for f in ("boot.log", "comfy.log"):
        try:
            r = requests.get(f"https://{pid}-8889.proxy.runpod.net/{f}", timeout=30)
            print(f"===== {f} ({r.status_code}) =====")
            print("\n".join(r.text.splitlines()[-n:]) if r.ok else r.text[:200])
        except Exception as e:
            print(f, "okunamadi:", e)


def status():
    s = st()
    print("durum dosyasi:", s)
    if not s.get("pod"):
        print("acik makine yok"); return
    p = pod_get(s["pod"])
    print("makine:", p.get("status"), "| gpu:", (p.get("gpu") or {}).get("id"), "| saatlik:", p.get("cost"),
          "| acik:", int((time.time() - s.get("started", time.time())) / 60), "dk")
    print("baslatma komutu:", p.get("entrypoint"), str(p.get("cmd") or p.get("args"))[:90], "| baslama:", p.get("startedAt"))
    if p.get("status") in ("EXITED", "ERROR", "TERMINATED"):
        print("UYARI: makine durmus (kurulum betigi hata verdi). rp_pod.py stop ile sil, Claude'a haber ver."); return
    miss = models_ready(s["pod"])
    if miss is None:
        mins = (time.time() - s.get("started", time.time())) / 60
        print("ComfyUI henuz acilmadi (kurulum suruyor)" + (" - 20 dk gecti, 'logs' ile bak; kayit yoksa makine takilmis olabilir"
                                                           if mins > 20 else ""))
    else:
        left = [m for v in miss.values() for m in v]
        print("eksik modeller:", left or "YOK - hazir")


def stop():
    s = st()
    if not s.get("pod"):
        print("acik makine yok"); return
    try:
        api("DELETE", f"/pods/{s['pod']}")
    except RuntimeError as e:
        if "404" not in str(e):
            raise
    mins = int((time.time() - s.get("started", time.time())) / 60)
    s.pop("pod", None); s.pop("started", None); jsave(STATE, s)
    print(f"makine kapatildi ({mins} dk acik kaldi).")


def workflow(img_name, prompt, neg, w, h, seed, length=81):
    D, L = MODELS["diffusion_models"], MODELS["loras"]
    return {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": D[0], "weight_dtype": "default"}},
        "2": {"class_type": "UNETLoader", "inputs": {"unet_name": D[1], "weight_dtype": "default"}},
        "3": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": L[0], "strength_model": 1.0}},
        "4": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["2", 0], "lora_name": L[1], "strength_model": 1.0}},
        "5": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["3", 0], "shift": 5.0}},
        "6": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["4", 0], "shift": 5.0}},
        "7": {"class_type": "CLIPLoader", "inputs": {"clip_name": MODELS["text_encoders"][0], "type": "wan", "device": "default"}},
        "8": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["7", 0]}},
        "9": {"class_type": "CLIPTextEncode", "inputs": {"text": neg, "clip": ["7", 0]}},
        "10": {"class_type": "VAELoader", "inputs": {"vae_name": MODELS["vae"][0]}},
        "11": {"class_type": "LoadImage", "inputs": {"image": img_name}},
        "12": {"class_type": "WanImageToVideo", "inputs": {"positive": ["8", 0], "negative": ["9", 0], "vae": ["10", 0], "start_image": ["11", 0],
                                                         "width": w, "height": h, "length": length, "batch_size": 1}},
        "13": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["5", 0], "add_noise": "enable", "noise_seed": seed, "steps": 4, "cfg": 1.0,
                                                           "sampler_name": "euler", "scheduler": "simple", "positive": ["12", 0], "negative": ["12", 1],
                                                           "latent_image": ["12", 2], "start_at_step": 0, "end_at_step": 2,
                                                           "return_with_leftover_noise": "enable"}},
        "14": {"class_type": "KSamplerAdvanced", "inputs": {"model": ["6", 0], "add_noise": "disable", "noise_seed": seed, "steps": 4, "cfg": 1.0,
                                                           "sampler_name": "euler", "scheduler": "simple", "positive": ["12", 0], "negative": ["12", 1],
                                                           "latent_image": ["13", 0], "start_at_step": 2, "end_at_step": 10000,
                                                           "return_with_leftover_noise": "disable"}},
        "15": {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["10", 0]}},
        "16": {"class_type": "CreateVideo", "inputs": {"images": ["15", 0], "fps": 16}},
        "17": {"class_type": "SaveVideo", "inputs": {"video": ["16", 0], "filename_prefix": "klip", "format": "mp4", "codec": "h264"}},
    }


def clip(pid, img, prompt, out, w=832, h=480, length=81, neg="real human skin, realistic face, morphing, distortion, extra limbs, text, watermark, fast motion"):
    """Tek klip: gorseli yukle, is gonder, bitmesini bekle, mp4'u indir. Saniye cinsinden sureyi dondurur."""
    base = url(pid)
    with open(img, "rb") as f:
        up = requests.post(base + "/upload/image", files={"image": (os.path.basename(img), f, "image/jpeg")},
                           data={"overwrite": "true"}, timeout=120).json()
    t0 = time.time()
    r = requests.post(base + "/prompt", json={"prompt": workflow(up["name"], prompt, neg, w, h, int(time.time()) % 2**31, length)}, timeout=60).json()
    if "prompt_id" not in r:
        raise RuntimeError("ComfyUI isi kabul etmedi: " + json.dumps(r)[:600])
    pid_ = r["prompt_id"]
    while time.time() - t0 < 1800:
        time.sleep(5)
        hst = requests.get(base + f"/history/{pid_}", timeout=60).json().get(pid_)
        if not hst:
            continue
        if hst.get("status", {}).get("status_str") == "error":
            raise RuntimeError("ComfyUI hata: " + json.dumps(hst.get("status"))[:600])
        for o in (hst.get("outputs") or {}).values():
            for v in [x for k in ("videos", "images", "gifs") for x in (o.get(k) or [])]:
                if str(v.get("filename", "")).endswith(".mp4"):
                    q = f"/view?filename={v['filename']}&subfolder={v.get('subfolder', '')}&type={v.get('type', 'output')}"
                    download(base + q, out)
                    return time.time() - t0
    raise RuntimeError("klip 30 dk icinde bitmedi")


def test():
    s = st()
    if not s.get("pod"):
        sys.exit("acik makine yok: once rp_pod.py setup")
    miss = models_ready(s["pod"])
    if miss is None or any(miss.values()):
        sys.exit(f"modeller henuz hazir degil: {miss}")
    p = pod_get(s["pod"])
    hourly = float(p.get("cost") or 0.69)
    out = os.path.expanduser("~/samples")
    img = os.path.join(out, "puppet2_R2_0.jpg")
    pr = ("Stop-motion puppet animation: the carved wooden polar explorer slowly lifts the tin cup and breathes out, the candle flame flickers, "
          "snow drifts outside the tent, slight camera push-in. He stays a carved wooden puppet with the same carved face.")
    for w, h, tag in ((832, 480, "480p"), (1280, 720, "720p")):
        dst = os.path.join(out, f"pod_{tag}.mp4")
        try:
            sec = clip(s["pod"], img, pr, dst, w, h)
        except Exception as e:
            print(f"{tag} klip hatasi: {str(e)[:300]}")
            try:
                from common import telegram
                telegram(f"Kendi GPU {tag} deneme hatasi: {str(e)[:200]}")
            except Exception:
                pass
            continue
        cost = sec / 3600 * hourly
        msg = f"Kendi GPU ({str(s.get('gpu', GPU)).replace('NVIDIA ', '').replace('GeForce ', '')}) {tag}: {sec:.0f} sn, klip basi ~${cost:.3f}; tam video (~252 klip) ~${cost * 252:.1f}"
        print(msg)
        try:
            import review
            with open(dst, "rb") as f:
                review.api("sendVideo", {"chat_id": E("TELEGRAM_CHAT_ID"), "caption": msg}, {"video": f})
        except Exception as e:
            print("telegram:", e)
    print("Deneme bitti. Makineyi kapatmayi unutma: rp_pod.py stop")


def auto():
    """Tek komut: makine ac -> modeller inene kadar bekle (en fazla 90 dk) -> deneme klipleri -> makineyi kapat -> Telegram."""
    from common import telegram
    try:
        if not st().get("pod"):
            setup()
        for _ in range(90):
            pid = st().get("pod")
            p = pod_get(pid)
            if p.get("status") in ("EXITED", "ERROR", "TERMINATED"):
                raise RuntimeError("makine durdu: " + str(p.get("status")))
            miss = models_ready(pid)
            if miss is not None and not any(miss.values()):
                break
            time.sleep(60)
        else:
            raise RuntimeError("90 dk icinde modeller hazir olmadi")
        test()
    except BaseException as e:
        log("auto hata:", e)
        telegram(f"Runpod denemesi yarida kaldi: {str(e)[:200]}")
    finally:
        stop()
        telegram("Runpod denemesi bitti, makine kapatildi.")


if __name__ == "__main__":
    cmd = (sys.argv[1:] or ["status"])[0]
    {"plan": plan, "setup": setup, "status": status, "test": test, "stop": stop, "logs": logs, "auto": auto}.get(cmd, status)()
