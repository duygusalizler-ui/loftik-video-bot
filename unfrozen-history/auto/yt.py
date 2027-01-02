"""YouTube'un herkese acik sayfalarindan veri (API anahtari gerekmez): arama sonuclari ve kanal videolari, izlenme sayilariyla.
Sayfa yapisi degisirse bos liste doner; sistem bunsuz da calismaya devam eder."""
import json, re, urllib.parse, urllib.request

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "en-US,en;q=0.9"}


def _initial(url):
    s = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40).read().decode("utf-8", "ignore")
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", s)
    return json.loads(m.group(1)) if m else {}


def _walk(o, f):
    if isinstance(o, dict):
        f(o)
        for v in o.values():
            _walk(v, f)
    elif isinstance(o, list):
        for v in o:
            _walk(v, f)


def num(t):
    """'1.2M views' / '12,345 views' / '845' -> int"""
    m = re.search(r"([\d.,]+)\s*([KMB])?", str(t or "").replace("\u00a0", " "))
    if not m:
        return 0
    n = float(m.group(1).replace(",", "")) if m.group(2) else float(m.group(1).replace(",", "").replace(".", ""))
    return int(n * {"K": 1e3, "M": 1e6, "B": 1e9}.get(m.group(2) or "", 1))


def _texts(o):
    out = []
    _walk(o, lambda d: out.append(d["content"]) if isinstance(d.get("content"), str) else None)
    return out


def _collect(d):
    rows = []

    def f(x):
        if "videoRenderer" in x:
            v = x["videoRenderer"]
            rows.append({"id": v.get("videoId"), "title": "".join(r.get("text", "") for r in v.get("title", {}).get("runs", [])),
                         "views": num((v.get("viewCountText") or {}).get("simpleText") or ""),
                         "age": (v.get("publishedTimeText") or {}).get("simpleText", ""),
                         "length": (v.get("lengthText") or {}).get("simpleText", ""),
                         "channel": "".join(r.get("text", "") for r in (v.get("ownerText") or {}).get("runs", []))})
        elif "lockupViewModel" in x:
            v = x["lockupViewModel"]
            t = _texts(v.get("metadata", {}))
            if not t:
                return
            views = next((num(z) for z in t[1:] if re.search(r"view", z, re.I) or re.fullmatch(r"[\d.,]+[KMB]?", z.strip())), 0)
            age = next((z for z in t[1:] if re.search(r"ago", z)), "")
            rows.append({"id": v.get("contentId"), "title": t[0], "views": views, "age": age, "length": "", "channel": ""})
    _walk(d, f)
    seen, out = set(), []
    for r in rows:
        if r["title"] and r["id"] not in seen:
            seen.add(r["id"]); out.append(r)
    return out


def search(query, by_views=True, limit=20):
    sp = "&sp=CAMSAhAB" if by_views else "&sp=EgIQAQ%3D%3D"
    try:
        return _collect(_initial("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query) + sp))[:limit]
    except Exception:
        return []


def channel_videos(channel_id, limit=30):
    try:
        return _collect(_initial(f"https://www.youtube.com/channel/{channel_id}/videos"))[:limit]
    except Exception:
        return []


if __name__ == "__main__":
    import sys
    for r in (channel_videos(sys.argv[2]) if sys.argv[1] == "channel" else search(sys.argv[1])):
        print(f"{r['views']:>10} | {r['age']:>12} | {r['length']:>8} | {r['channel'][:20]:20} | {r['title'][:80]}")
