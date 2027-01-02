"""Gercek arsiv fotograflari: konunun Wikipedia makalesindeki SADECE telifsiz (Public domain / CC0) fotograflar,
anlatimda tam o seyin gectigi beat'lere yerlestirilir (tarif: beat'lerin ~%8-18'i). Hepsi AI degil -> kanal 'AI slop' gorunmez.
Her foto: lisans kontrolu (Commons extmetadata), guvenlik kontrolu (nefret sembolu / kan-vahset yok), LLM ile beat eslestirme.
Ekranda kucuk kaynak yazisi, aciklamada liste. Hata olursa video arsivsiz devam eder (zorunlu degil).
Cikti: <is>/img/bNNN_a.jpg, <is>/archival.json  {"12": {"credit": "...", "title": "...", "url": "...", "license": "..."}}"""
import io, json, os, re, sys, urllib.parse, urllib.request
from common import CH, gemini, jload, jsave, log
import variety

UA = {"User-Agent": "UnfrozenHistoryResearch/1.0 (https://github.com/duygusalizler-ui/loftik-video-bot; archival photos)"}
SKIP_NAME = re.compile(r"logo|icon|flag|map|coat.of.arms|seal|signature|symbol|diagram|chart|graph|stamp|poster|banner|commons-|wiki|"
                       r"edit-|question_book|ambox|padlock|\.svg|\.gif|cover|screenshot|box.?art", re.I)
FREE = re.compile(r"public domain|^pd\b|^pd-|cc0", re.I)
TAGS = re.compile(r"<[^>]+>")

MATCH = """You place REAL archival photographs into a documentary. Below are numbered narration beats and numbered photos
(file name, description, date). Pick at most {k} pairs where the photo shows EXACTLY what that beat talks about
(the same real ship, place, person, group, object or event and the same time). Never force a match: no pair is better than a loose one.
Spread the pairs across the video, never two neighbouring beats, never beat 0. Each photo at most once.
Return JSON: {{"pairs": [{{"beat": 12, "photo": 3, "why": "short reason"}}]}}"""

SAFE = """You check a historical photograph before it is shown in a documentary for a general audience.
Answer JSON only: {"hate_symbol": true/false (swastika, Nazi flag, SS runes or similar), "gore": true/false (corpses, blood, wounds),
"text_heavy": true/false (mostly a document, newspaper, poster or sign), "describe": "one short sentence"}"""


def api(params):
    q = urllib.parse.urlencode({**params, "format": "json"})
    return json.load(urllib.request.urlopen(urllib.request.Request("https://en.wikipedia.org/w/api.php?" + q, headers=UA), timeout=40))


def photos(title):
    r = api({"action": "query", "titles": title, "redirects": 1, "generator": "images", "gimlimit": 80,
             "prop": "imageinfo", "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 1920})
    out = []
    for p in (r.get("query", {}).get("pages") or {}).values():
        ii = (p.get("imageinfo") or [{}])[0]
        name = p.get("title", "")
        md = {k: TAGS.sub("", str(v.get("value", ""))).strip() for k, v in (ii.get("extmetadata") or {}).items()}
        lic = md.get("LicenseShortName", "") or md.get("License", "")
        if ii.get("mime") != "image/jpeg" or SKIP_NAME.search(name):
            continue
        if not FREE.search(lic):  # sadece Public domain / CC0
            continue
        if ii.get("width", 0) < 700 or ii.get("height", 0) < 450:
            continue
        out.append({"name": name, "url": ii.get("thumburl") or ii.get("url"), "page": ii.get("descriptionurl", ""),
                    "desc": md.get("ImageDescription", "")[:300], "date": md.get("DateTimeOriginal", "")[:40],
                    "author": re.sub(r"\s+", " ", md.get("Artist", ""))[:80], "license": lic})
    return out


def fit(raw, out):
    """Fotograf 1344x768 kareye: bulanik dolgu uzerine ortalanir (kesilmez)."""
    from PIL import Image, ImageFilter
    im = Image.open(io.BytesIO(raw)).convert("RGB")
    W, H = 1344, 768
    bg = im.resize((W, int(im.height * W / im.width)) if im.width / im.height < W / H else (int(im.width * H / im.height), H))
    bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2, (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
    bg = bg.filter(ImageFilter.GaussianBlur(28)).point(lambda v: int(v * 0.55))
    s = min(W / im.width, H / im.height)
    fg = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.LANCZOS)
    bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    bg.save(out, quality=92)


def make(job, story):
    path = os.path.join(job, "archival.json")
    if os.path.exists(path) or not CH.get("archival", True):
        return jload(path, {})
    res = jload(os.path.join(job, "research.json")) or {}
    title = res.get("wiki")
    if not title:
        import research
        title = research.wiki(story.get("topic", ""), limit=10)[0]
    if not title:
        jsave(path, {}); return {}
    rc = variety.recipe(job)
    beats = story["beats"]
    k = max(1, round(len(beats) * float(rc.get("archival_share", 0.1))))
    try:
        ph = photos(title)
    except Exception as e:
        log("arsiv fotolari alinamadi:", str(e)[:150]); return {}  # kaydetmez: bir sonraki turda tekrar dener
    log(f"arsiv: '{title}' makalesinde {len(ph)} telifsiz fotograf")
    if not ph:
        jsave(path, {}); return {}
    bl = "\n".join(f"{i}: {b['text'][:160]}" for i, b in enumerate(beats))
    pl = "\n".join(f"{j}: {p['name']} | {p['desc'][:200]} | {p['date']}" for j, p in enumerate(ph))
    try:
        pairs = gemini(MATCH.format(k=k), f"BEATS:\n{bl}\n\nPHOTOS:\n{pl}", 0.2).get("pairs", [])
    except Exception as e:
        log("arsiv eslestirme hatasi:", str(e)[:150]); return {}
    import qc
    d = os.path.join(job, "img")
    out, used, taken = {}, set(), set()
    for pr in pairs:
        try:
            i, j = int(pr["beat"]), int(pr["photo"])
        except Exception:
            continue
        if not (0 < i < len(beats)) or not (0 <= j < len(ph)) or j in used or {i - 1, i, i + 1} & taken \
                or "subscribe" in beats[i]["text"].lower() or len(out) >= k:
            continue
        p, f = ph[j], os.path.join(d, f"b{i:03d}_a.jpg")
        try:
            raw = urllib.request.urlopen(urllib.request.Request(p["url"], headers=UA), timeout=60).read()
            fit(raw, f)
        except Exception as e:
            log("arsiv indirilemedi:", p["name"], str(e)[:100]); continue
        chk = qc.vision(f, SAFE)
        if chk.get("unchecked") or chk.get("hate_symbol") or chk.get("gore") or chk.get("text_heavy"):
            os.remove(f); log("arsiv elendi:", p["name"], chk); continue
        who = p["author"] if p["author"] and len(p["author"]) < 50 and "unknown" not in p["author"].lower() else ""
        yr = (re.search(r"1[5-9]\d\d|20[0-2]\d", p["date"]) or [""])[0]
        out[str(i)] = {"credit": ", ".join(x for x in (who, yr) if x) + (" · " if (who or yr) else "") + "Public domain",
                       "title": p["name"].replace("File:", ""), "url": p["page"], "license": p["license"], "why": pr.get("why", "")}
        used.add(j); taken.add(i)
    jsave(path, out)
    log(f"arsiv: {len(out)} gercek fotograf videoya yerlesti")
    return out


def description_lines(job):
    a = jload(os.path.join(job, "archival.json"), {})
    if not a:
        return ""
    rows = [f"- {v['title']} ({v['license']}): {v['url']}" for _, v in sorted(a.items(), key=lambda x: int(x[0]))]
    return "Archival photos (public domain, via Wikimedia Commons):\n" + "\n".join(rows)


if __name__ == "__main__":
    j = sys.argv[1]
    print(make(j, jload(os.path.join(j, "story.json"))))
