"""Unfrozen History otomatik belgesel hatti - ortak ayarlar.
Anahtarlar sunucudaki .env dosyasindan okunur (git'e girmez). Hicbir anahtar loga yazilmaz."""
import json, os, sys, time, urllib.error, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("UF_DATA") or os.path.join(os.path.expanduser("~"), "unfrozen-data")
os.makedirs(DATA, exist_ok=True)


def load_env():
    p = os.path.join(ROOT, ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()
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


def gemini(system, prompt, temperature=0.7, max_tokens=30000):
    """Gemini REST (SDK yok). JSON cikti dondurur."""
    key = E("GEMINI_API_KEY")
    if not key:
        sys.exit("HATA: .env icinde GEMINI_API_KEY yok")
    model = E("GEMINI_MODEL") or "gemini-3.5-flash"
    key = key.strip()
    if key.startswith("AQ."):  # Vertex AI "express mode" anahtari (AQ. ile baslar): farkli adres
        url, hdr = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent?key={key}", {}
    else:                      # Google AI Studio anahtari (AIza...)
        url, hdr = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {"x-goog-api-key": key}
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens, "responseMimeType": "application/json"}}
    last = None
    for a in range(4):
        try:
            d = http_json(url, body, headers=hdr, timeout=400)
            txt = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"]).strip()
            if txt.startswith("```"):
                txt = txt.split("```")[1].removeprefix("json")
            return json.JSONDecoder().raw_decode(txt[txt.find("{"):] if "{" in txt else txt)[0]
        except urllib.error.HTTPError as e:
            last = e
            msg = e.read().decode(errors="ignore")[:400]
            log(f"gemini deneme {a + 1}/4 basarisiz: HTTP {e.code} {msg}")
            if e.code in (400, 401, 403):  # anahtar/izin sorunu: tekrar denemek anlamsiz
                raise RuntimeError(f"Gemini anahtari reddedildi (HTTP {e.code}). .env'deki GEMINI_API_KEY'i kontrol et: {msg[:200]}")
        except Exception as e:
            last = e
            log(f"gemini deneme {a + 1}/4 basarisiz: {str(e)[:200]}")
            time.sleep(10 * (a + 1))
    raise RuntimeError(f"Gemini calismadi: {last}")
