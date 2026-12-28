"""Haftalik topluluk gonderisi (kanal basina haftada 1, video olmayan bir gunde).
Facebook: Sayfaya fotografli gonderi otomatik atilir (Graph API /photos).
YouTube: Topluluk gonderisi icin resmi API yok -> ayni metin + gorsel DATA/community/ klasorune hazirlanir, Telegram'a haber verilir
(istersen YouTube Studio > Olustur > Gonderi ile 1 dakikada elle atarsin; atmasan da bir sey bozulmaz).
Icerik: son yayinlanan videonun (dogrulanmis) anlatim metninden; yeni bilgi uydurulmaz. Gorsel: o videonun kalite kontrolden gecmis bir sahnesi.
Kanal ayari: post_day (varsayilan SUN), post_time (18:00), social (true/false)."""
import datetime as dt, glob, os, random, shutil, sys, time
from zoneinfo import ZoneInfo
from common import CH, DATA, E, gemini, jload, jsave, log, telegram

DAYS = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}
KINDS = {
    "moment": "Retell ONE gripping moment from the story in 3-4 short sentences, present tense, then ask what the reader would have done.",
    "did_you_know": "Start with 'Did you know?' and share ONE surprising detail from the story in 2-3 short sentences, then ask a simple question.",
    "debate": "Describe ONE hard decision someone faced in the story in 2-3 sentences, then ask readers which choice they would make and why.",
    "object": "Write about ONE real object, place or machine from the story and why it mattered, in 3 short sentences, then ask a question.",
    "recap": "Invite readers to this week's video: 2-3 short sentences on what the story is about and why it is worth watching (no spoilers of the ending), then a question.",
    "next_up": "Tease the NEXT video coming soon on the page (title and topic given below): 2-3 short sentences that make people curious, no spoilers, no exact date; then ask what they already know about it.",
    "vote": "Ask the community which of these true stories they would most like to see on the channel (list them as A, B, C with one short line each, using only the given topic names); invite answers in the comments. Do not promise which one will be made.",
}
PROMPT = """You write a weekly community post for the page "{name}" ({niche}). Audience: {audience}.
Type: {kind}
Use ONLY facts stated in the narration below: no new names, numbers, dates or quotes. Plain, warm words. Max 70 words.
No links. End with: "{tail}" and then 2-3 relevant hashtags.
Also pick the narration line number that best matches the post (for the picture).
Return JSON: {{"post": "...", "line": 12}}"""


def published_jobs():
    out = []
    for j in sorted(glob.glob(os.path.join(DATA, "jobs", "*"))):
        up = jload(os.path.join(j, "uploaded.json"))
        if not up or not os.path.exists(os.path.join(j, "story.json")) or os.path.exists(os.path.join(j, "hidden.json")):
            continue
        pa = up.get("publish_at")
        if pa and dt.datetime.fromisoformat(pa.replace("Z", "+00:00")).timestamp() > time.time():
            continue  # henuz yayinda degil
        out.append(j)
    return out


def clean_image(job, i, n):
    q = (jload(os.path.join(job, "qc.json"), {}) or {}).get("scenes2", {})
    for d in range(n):
        for k in (i + d, i - d):
            p = os.path.join(job, "img", f"b{k:03d}.jpg")
            if 0 <= k < n and os.path.exists(p) and not q.get(f"b{k:03d}", {}).get("final_problems"):
                return p
    return None


def fb_photo(img, msg):
    import requests
    page, tok = E("FB_PAGE_ID"), E("FB_PAGE_TOKEN")
    if not (page and tok):
        return None
    v = E("FB_GRAPH_VERSION") or "v21.0"
    with open(img, "rb") as f:
        r = requests.post(f"https://graph.facebook.com/{v}/{page}/photos", data={"message": msg, "access_token": tok},
                          files={"source": f}, timeout=300).json()
    if "error" in r:
        raise RuntimeError("Facebook gonderi hatasi: " + r["error"].get("message", "")[:200])
    return r.get("post_id") or r.get("id")


def due(now):
    if not CH.get("social", True):
        return False
    if now.weekday() != DAYS[(CH.get("post_day") or "SUN").upper()[:3]]:
        return False
    h, m = map(int, (CH.get("post_time") or "18:00").split(":"))
    if now < now.replace(hour=h, minute=m, second=0, microsecond=0):
        return False
    st = jload(os.path.join(DATA, "social.json"), {}) or {}
    return st.get("last_day") != now.strftime("%Y%m%d")


def make(force=False):
    now = dt.datetime.now(ZoneInfo(CH.get("tz") or "Europe/Istanbul"))
    if not force and not due(now):
        return None
    st = jload(os.path.join(DATA, "social.json"), {}) or {}
    jobs = published_jobs()
    if not jobs:
        log("topluluk gonderisi: yayinda video yok, atlandi"); return None
    used = st.get("used", [])
    job = next((j for j in reversed(jobs) if os.path.basename(j) not in used[-3:]), jobs[-1])
    story = jload(os.path.join(job, "story.json"))
    beats = story["beats"]
    # kanal ve o haftaki video ile ilgili cesitli gonderiler: video ani, biliyor muydunuz, tartisma, nesne, bu haftanin videosu,
    # siradaki video (hazir yedekten), siradaki konu oylamasi. Son 3 gonderide kullanilan tip tekrar edilmez.
    extra, nxt, opts = "", None, []
    for j in sorted(glob.glob(os.path.join(DATA, "jobs", "*"))):
        if os.path.exists(os.path.join(j, "READY")):
            nxt = jload(os.path.join(j, "story.json"))
    try:
        from research import candidates
        opts = [c["topic"] for c in candidates([])][:3]
    except Exception:
        opts = []
    kinds = [k for k in KINDS if (k != "next_up" or nxt) and (k != "vote" or len(opts) >= 3)]
    recent = [h.get("kind") for h in st.get("history", [])[-3:]]
    kind = random.choice([k for k in kinds if k not in recent] or kinds)
    if kind == "next_up":
        extra = f"\nNEXT VIDEO: {nxt['title']} (topic: {nxt.get('topic', '')})"
    elif kind == "vote":
        extra = "\nTOPIC OPTIONS:\n" + "\n".join(f"- {o}" for o in opts)
    tail = CH.get("post_tail") or ("The full story is on our page." if CH.get("facebook", True) else "Full story on our channel.")
    narr = "\n".join(f"{i}: {b['text']}" for i, b in enumerate(beats))
    out = gemini(PROMPT.format(name=CH.get("name", "Unfrozen History"), niche=CH.get("niche", "true history stories"),
                               audience=CH.get("audience", "adults who love history"), kind=KINDS[kind], tail=tail),
                 f"THIS WEEK'S VIDEO: {story['title']}{extra}\nNARRATION:\n{narr[:24000]}", 0.6)
    text = (out.get("post") or "").strip()
    if not text or " kill" in " " + text.lower():
        raise RuntimeError("gonderi metni uygun degil")
    try:
        line = int(out.get("line", len(beats) // 2))
    except Exception:
        line = len(beats) // 2
    img = clean_image(job, max(0, min(line, len(beats) - 1)), len(beats))
    if not img:
        raise RuntimeError("temiz gorsel bulunamadi")
    d = os.path.join(DATA, "community", now.strftime("%Y%m%d")); os.makedirs(d, exist_ok=True)
    shutil.copy(img, os.path.join(d, "image.jpg"))
    open(os.path.join(d, "post.txt"), "w", encoding="utf-8").write(text + "\n")
    fb = None
    if CH.get("facebook", True) and (E("FACEBOOK") or "yes") != "no":
        try:
            fb = fb_photo(img, text)
        except Exception as e:
            log("facebook gonderisi atilamadi:", str(e)[:200]); telegram(f"{CH.get('name')}: Facebook haftalik gonderi hatasi: {str(e)[:150]}")
    st.setdefault("history", []).append({"day": now.strftime("%Y%m%d"), "job": os.path.basename(job), "kind": kind, "facebook": fb})
    st["history"] = st["history"][-30:]
    st["used"] = (used + [os.path.basename(job)])[-10:]
    st["last_day"] = now.strftime("%Y%m%d")
    jsave(os.path.join(DATA, "social.json"), st)
    msg = (f"{CH.get('name')}: haftalik gonderi " + ("Facebook'ta yayinlandi. " if fb else "hazirlandi. ")
           + f"YouTube Topluluk icin metin+gorsel: {d} (YouTube'da API yok, istersen Studio > Olustur > Gonderi ile elle at).")
    log(msg); telegram(msg + "\n\n" + text)
    return {"facebook": fb, "dir": d, "text": text}


if __name__ == "__main__":
    print(make(force="--force" in sys.argv))
