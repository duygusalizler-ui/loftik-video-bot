"""Unfrozen History otomatik belgesel hatti - ortak ayarlar.
Anahtarlar sunucudaki .env dosyasindan okunur (git'e girmez). Hicbir anahtar loga yazilmaz."""
import json, os, sys, time, urllib.error, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("UF_DATA") or os.path.join(os.path.expanduser("~"), "unfrozen-data")
os.makedirs(DATA, exist_ok=True)


class QuotaWait(Exception):
    """Bedava gunluk kota bitti: hata sayilmaz, kota yenilenince kaldigi yerden devam edilir."""


def load_env():
    p = os.path.join(ROOT, ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()


def load_channel():
    """CHANNEL=<id> ise: channels/<id>.json ayarlarini ve .env'deki <ID>_ ile baslayan anahtarlari (or. UNFROZEN_YT_REFRESH_TOKEN)
    o kanala ozel olarak etkinlestirir. Kanal yoksa eski tek-kanal davranisi (Unfrozen) aynen devam eder."""
    cid = os.environ.get("CHANNEL")
    if not cid:
        return {}
    ch = json.load(open(os.path.join(ROOT, "channels", cid + ".json"), encoding="utf-8"))
    pre = cid.upper() + "_"
    for k, v in list(os.environ.items()):
        if k.startswith(pre) and v:
            os.environ[k[len(pre):]] = v
    for k, env in (("target_min", "TARGET_MIN"), ("brand", "BRAND"), ("tz", "PUBLISH_TZ"), ("language", "LANG_CODE")):
        if ch.get(k) is not None:
            os.environ.setdefault(env, str(ch[k]))
    return ch


CH = load_channel()
E = os.environ.get


def log(*a):
    print(time.strftime("[%Y-%m-%d %H:%M:%S]"), *a, flush=True)


def jload(path, default=None):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def jsave(path, obj):
    tmp = path + ".tmp"
    json.dump(obj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def http_json(url, body=None, headers=None, timeout=300):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def telegram(text):
    tok, chat = E("TELEGRAM_BOT_TOKEN"), E("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return
    try:
        q = urllib.parse.urlencode({"chat_id": chat, "text": text[:4000]}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", q, timeout=30)
    except Exception as e:
        log("telegram gonderilemedi:", e)


def _gemini(system, prompt, temperature=0.7, max_tokens=30000):
    """Gemini REST (SDK yok). JSON cikti dondurur. Anahtar turu ne olursa olsun calisan adresi kendisi bulur:
    AI Studio (header), AI Studio (?key=), Vertex express (?key=). Calisan yol hatirlanir."""
    key = (E("GEMINI_API_KEY") or "").strip().strip('"').strip("'")
    if not key:
        raise RuntimeError("GEMINI_API_KEY yok")
    model = E("GEMINI_MODEL") or "gemini-3.5-flash"
    gl = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    vx = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"
    routes = [(gl, {"x-goog-api-key": key}), (gl + "?key=" + key, {}), (vx + "?key=" + key, {})]
    if key.startswith("AQ."):
        routes = [routes[2], routes[0], routes[1]]
    global _ROUTE
    try:
        _ROUTE
    except NameError:
        _ROUTE = None
    if _ROUTE is not None:
        routes = [routes[_ROUTE]] + [r for i, r in enumerate(routes) if i != _ROUTE]
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens, "responseMimeType": "application/json"}}
    last = None
    for a in range(4):
        auth_errors = []
        for ri, (url, hdr) in enumerate(routes):
            try:
                d = http_json(url, body, headers=hdr, timeout=400)
                txt = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"]).strip()
                if txt.startswith("```"):
                    txt = txt.split("```")[1].removeprefix("json")
                if _ROUTE is None:
                    _ROUTE = [r for r in [(gl, {"x-goog-api-key": key}), (gl + "?key=" + key, {}), (vx + "?key=" + key, {})]].index((url, hdr))
                return json.JSONDecoder().raw_decode(txt[txt.find("{"):] if "{" in txt else txt)[0]
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="ignore")[:300]
                if e.code in (400, 401, 403, 404):
                    auth_errors.append(f"{url.split('/v1')[0]} -> HTTP {e.code}: {msg[:160]}")
                    continue  # sonraki adresi dene
                last = e
                log(f"gemini HTTP {e.code}: {msg[:200]}")
                break
            except Exception as e:
                last = e
                log(f"gemini hata: {str(e)[:200]}")
                break
        else:
            raise RuntimeError("Gemini anahtari hicbir adreste kabul edilmedi. .env'deki GEMINI_API_KEY'i kontrol et.\n" + "\n".join(auth_errors))
        time.sleep(10 * (a + 1))
    raise RuntimeError(f"Gemini calismadi: {last}")


def _parse_json(txt):
    txt = (txt or "").strip()
    if txt.startswith("```"):
        txt = txt.split("```")[1].removeprefix("json")
    return json.JSONDecoder().raw_decode(txt[txt.find("{"):] if "{" in txt else txt)[0]


def _cloudflare_llm(system, prompt, temperature=0.7, max_tokens=12000):
    """Yedek yazar: Cloudflare Workers AI (bedava kota) - gpt-oss-120b."""
    acc, tok = E("CF_ACCOUNT_ID"), E("CF_API_TOKEN")
    model = E("CF_TEXT_MODEL") or "@cf/openai/gpt-oss-120b"
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model}"
    body = {"messages": [{"role": "system", "content": system + "\nReturn ONLY valid JSON, no markdown."},
                         {"role": "user", "content": prompt}], "max_tokens": max_tokens, "temperature": temperature}
    last = None
    for a in range(4):
        try:
            d = http_json(url, body, headers={"Authorization": f"Bearer {tok}"}, timeout=400)
            r = d.get("result", {})
            txt = r["choices"][0]["message"]["content"] if "choices" in r else r.get("response")
            if isinstance(txt, dict):
                return txt
            return _parse_json(txt)
        except Exception as e:
            last = e
            msg = e.read().decode(errors="ignore")[:200] if hasattr(e, "read") else str(e)[:200]
            log(f"cloudflare yazar deneme {a + 1}/4: {msg}")
            if getattr(e, "code", None) == 429 and a >= 1:
                raise QuotaWait("Cloudflare gunluk yazi kotasi bitti")
            time.sleep(10 * (a + 1))
    raise RuntimeError(f"Cloudflare yazar calismadi: {last}")


_PROVIDER = None


def gemini(system, prompt, temperature=0.7, max_tokens=30000):
    """Senaryo yazari: once Gemini; anahtar yok/reddedildiyse Cloudflare (gpt-oss-120b) ile devam eder."""
    global _PROVIDER
    pref = (E("LLM_PROVIDER") or "auto").lower()
    if pref == "cloudflare" or _PROVIDER == "cf":
        return _cloudflare_llm(system, prompt, temperature, min(max_tokens, 12000))
    try:
        return _gemini(system, prompt, temperature, max_tokens)
    except RuntimeError as e:
        if "anahtar" in str(e).lower() or "GEMINI_API_KEY yok" in str(e):
            log("Gemini kullanilamiyor, Cloudflare yazara geciliyor:", str(e).splitlines()[0][:120])
            _PROVIDER = "cf"
            return _cloudflare_llm(system, prompt, temperature, min(max_tokens, 12000))
        raise


def past_videos():
    """Kanalin yaptigi/yapmakta oldugu videolar: history.json + yayina hazir bekleyen (yedek) ve uretimdeki isler.
    Konu tekrari kontrolu bunu kullanir, yedekteki video da 'yapilmis' sayilir."""
    import glob
    out = list(jload(os.path.join(DATA, "history.json"), []))
    seen = {h.get("job") for h in out}
    for j in sorted(glob.glob(os.path.join(DATA, "jobs", "*"))):
        b = os.path.basename(j)
        if b in seen or (os.path.exists(os.path.join(j, "DONE")) and open(os.path.join(j, "DONE")).read().strip() == "failed"):
            continue
        st = jload(os.path.join(j, "story.json")) or {}
        rs = jload(os.path.join(j, "research.json")) or {}
        t = st.get("title") or rs.get("title")
        tp = st.get("topic") or (rs.get("topic") or {}).get("topic")
        if t or tp:
            out.append({"title": t or "", "topic": tp or "", "job": b})
    return out


def download(url, out, timeout=300):
    """Dosya indir (Wiro/CDN Python'un varsayilan kimligini 403 ile reddedebiliyor: tarayici kimligi ile)."""
    import requests
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
                                   "Accept": "*/*"}, timeout=timeout, stream=True)
    r.raise_for_status()
    with open(out, "wb") as f:
        for ch in r.iter_content(1 << 16):
            f.write(ch)
    return out



def media_ok(p):
    """Video/ses dosyasi saglam mi (yarim kalmis render ya da disk dolu iken yazilmis dosya degil)."""
    import subprocess
    if not os.path.exists(p) or os.path.getsize(p) < 1000:
        return False
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p], capture_output=True, text=True)
    try:
        return float(r.stdout.strip()) > 1.0
    except ValueError:
        return False


def drop_bad_media(p):
    """Bozuk dosyayi silip yeniden uretilmesini saglar. Saglamsa True."""
    if os.path.exists(p) and not media_ok(p):
        log("bozuk dosya siliniyor, yeniden uretilecek:", p)
        os.remove(p)
    return os.path.exists(p)


BROKE = ("balance", "insufficient", "credit", "fund", "payment required", "not enough")


def wiro_broke(err):
    """Wiro bakiyesi bitti mi (hata metninden). Bittiyse is durdurulur, bakiye yuklenince kaldigi yerden devam eder."""
    return any(k in str(err).lower() for k in BROKE)


def wiro_wait(err):
    """Bakiye bitti: bir kez Telegram uyarisi, sonra QuotaWait (hata sayilmaz, her turda tekrar denenir)."""
    flag = os.path.join(os.environ.get("UF_DATA") or os.path.expanduser("~/unfrozen-data"), "wiro_broke.flag")
    if not os.path.exists(flag) or time.time() - os.path.getmtime(flag) > 6 * 3600:
        open(flag, "w").write(str(err)[:300])
        telegram("⚠️ Wiro ya da Runpod bakiyesi bitti: ses/klip üretimi durdu. Bakiye yüklenince fabrika kaldığı yerden devam eder "
                 "(ucuz sese ya da klipsiz videoya düşmez).")
    raise QuotaWait("Wiro bakiyesi bitti: " + str(err)[:200])


def look(job):
    """Videonun gorunum tarzi, ise kilitli (bir video icinde tarz karismasin): 'puppet' (oyma tahta kukla) ya da 'mannequin'.
    Gorseli cizilmeye baslamis eski isler manken kalir; yeni isler kanalin 'look' ayarini alir."""
    if not job:
        return CH.get("look") or "mannequin"
    p = os.path.join(job, "look.json")
    d = jload(p)
    if d and d.get("look"):
        return d["look"]
    import glob as _g
    old = bool(_g.glob(os.path.join(job, "img", "b*.jpg")))
    lk = "mannequin" if old else (CH.get("look") or "mannequin")
    try:
        jsave(p, {"look": lk})
    except Exception:
        pass
    return lk
