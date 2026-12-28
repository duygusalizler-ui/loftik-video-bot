"""Arastirma ajani (her videodan once): kanal ne ogrendi, rakipler ne izletiyor, hangi konu, hangi baslik/kapak, hangi kaynaklar.
1) Kendi kanalin videolari ve izlenmeleri + nisteki en cok izlenen rakip videolar (YouTube'un acik sayfalari, API anahtari gerekmez)
2) Strateji: ogrenimleri gunceller (tekrar etmeden, en fazla 12 madde), siradaki konuyu secer, yeni konu fikirleri ekler
3) Kaynak: Wikipedia makalesinden dogrulanmis bilgi listesi (elle yazilmis facts listesiyle birlesir)
4) Paket: 5 baslik/kapak adayi -> en iyisi; rakip basliklarini kopyalamaz (benzerlik kontrolu)
Cikti: <is>/research.json ; kanal hafizasi: DATA/learnings.json, DATA/suggested_topics.json"""
import difflib, json, os, re, sys, urllib.parse, urllib.request
from common import CH, DATA, ROOT, E, gemini, jload, jsave, log
import yt

WIKI_UA = {"User-Agent": "UnfrozenHistoryResearch/1.0 (https://github.com/duygusalizler-ui/loftik-video-bot; documentary fact research)"}

STRATEGY = """You are the growth strategist of the YouTube channel "{name}". Niche: {niche}. Audience: {audience}.
You receive: the channel's own videos with views, the most viewed videos in the niche, the channel's current LEARNINGS,
and a numbered list of CANDIDATE topics. Goal: long-form documentaries that get many views and long watch time, without copying anyone.
1) Update LEARNINGS: at most 12 short, concrete, non-repeating rules (merge duplicates, drop weak or outdated ones, keep proven ones).
   Base them only on evidence (what got views on this channel and in the niche: topics, title patterns, angles, storytelling).
   If OWN CHANNEL ANALYTICS is given, weigh "% watched" and "subscribers gained" more than raw views.
   The video length is fixed by the channel ({minutes} minutes): never write rules about video length.
2) Pick the ONE candidate most likely to get the most views now (index). Prefer candidates marked facts=yes.
   NEVER pick a candidate whose event is already covered by one of the OWN VIDEOS (same event under another title counts).
3) Suggest up to 5 NEW topic ideas in the niche that are proven by competitor views but not yet covered by the OWN VIDEOS or the candidates
   (real, well documented events).
Return JSON: {{"learnings": ["..."], "pick": 0, "why": "...", "new_topics": [{{"topic": "Event name, place, years", "hint": "key facts", "why": "..."}}]}}"""

EXTRACT = """From the SOURCE TEXT only, extract 25-40 short factual statements useful for a documentary about: {topic}.
Each statement must be directly supported by the text: dates, places, numbers, distances, temperatures, names and roles, the order of events.
Do not add anything from memory. Do not include disputed claims unless the text marks them as disputed (then say so).
Return JSON: {{"facts": ["..."]}}"""

PACKAGE = """You are the packaging expert (title + thumbnail) for the YouTube channel "{name}" ({niche}). Audience: {audience}.
Video topic: {topic}. You get verified facts, the channel's LEARNINGS, and the most viewed videos about this topic and in the niche.
Study why those titles worked (curiosity, stakes, numbers, "what if you were there", place + extreme cold), then create something
ORIGINAL for us: never copy or lightly reword a competitor title. Only promise what the facts support (no false claims).
Write 5 candidates. Each: "title" (50-70 characters, plain words a 60-year-old clicks), "thumb_hook" (2-4 WORDS, big text on the
thumbnail, different from the title), "score" (1-10 predicted click appeal), "angle" (the unique storytelling angle of the video:
whose eyes, which moment opens it, what question carries it). Then choose the best.
Return JSON: {{"candidates": [{{"title": "...", "thumb_hook": "...", "score": 8, "angle": "..."}}], "best": 0, "alt": 1}}"""


VERIFY = """You are a strict fact-checker for YouTube titles. For each numbered candidate (title + thumbnail text), decide if EVERY claim
and implication is supported by the VERIFIED FACTS. Reject if it states or implies something false or unsupported (wrong cause, wrong date,
a number used with the wrong meaning, an invented secret, warning, lie, villain or prototype), or if it is misleading clickbait.
Curiosity and drama are fine when true. Return ONLY JSON: {"ok": [indices of acceptable candidates], "why": {"index": "reason if rejected"}}"""


def wiki(topic, lang="en", limit=16000):
    try:
        base = f"https://{lang}.wikipedia.org/w/api.php?"
        q = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": topic, "format": "json", "srlimit": 1})
        hit = json.load(urllib.request.urlopen(urllib.request.Request(base + q, headers=WIKI_UA), timeout=30))["query"]["search"]
        if not hit:
            return "", ""
        title = hit[0]["title"]
        q = urllib.parse.urlencode({"action": "query", "prop": "extracts", "explaintext": 1, "titles": title, "format": "json", "redirects": 1})
        pages = json.load(urllib.request.urlopen(urllib.request.Request(base + q, headers=WIKI_UA), timeout=30))["query"]["pages"]
        txt = next(iter(pages.values())).get("extract", "")
        txt = re.split(r"\n== (See also|References|Notes|Further reading|External links|Bibliography|Sources) ==", txt)[0]
        return title, txt[:limit]
    except Exception as e:
        log("wikipedia okunamadi:", str(e)[:150])
        return "", ""


def fmt(vs, n=15):
    return "\n".join(f"- {v['views']:,} views | {v.get('age', '')} | {v['title']}" for v in vs[:n]) or "- (no data)"


def unsupported_numbers(title, facts):
    """Basliktaki sayilar (yil, derece, mil, kisi...) bilgi listesinde geciyor mu? Gecmeyenleri dondurur."""
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
             "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
             "eighty": 80, "ninety": 90, "hundred": 100}
    txt = " ".join(facts).lower().replace(",", "")
    have = set(re.findall(r"\d+(?:\.\d+)?", txt)) | {str(v) for k, v in words.items() if re.search(rf"\b{k}\b", txt)}
    return [n for n in re.findall(r"\d+(?:\.\d+)?", title.replace(",", "")) if n not in have]


def too_similar(title, others, lim=0.72):
    t = title.lower()
    return any(difflib.SequenceMatcher(None, t, o.lower()).ratio() > lim for o in others)


GENERIC = {"winter", "winters", "siege", "expedition", "history", "survival", "survive", "survived", "retreat", "blizzard", "great",
           "party", "frozen", "march", "story", "storm", "storms", "battle", "война", "rescue", "trapped", "coldest", "deadly", "video",
           "game", "games", "console", "computer", "secret", "hidden", "nightmare", "people", "years", "their", "about", "without",
           "single", "where", "which", "there", "first", "last", "world", "nintendo", "sega", "sony", "atari", "north", "south"}


def key_tokens(text):
    """Konunun ayirt edici kelimeleri (ozel adlar, yer adlari, yillar)."""
    toks = re.findall(r"[A-Za-z][A-Za-z'\-]{3,}|\b1[5-9]\d\d\b|\b20\d\d\b", text)
    return {t.lower().strip("'").removesuffix("'s") for t in toks if t.lower() not in GENERIC and (t[0].isupper() or t.isdigit())}


def already_covered(topic, titles):
    """Kanalda bu olay zaten islenmis mi: ozel ad/yer eslesmesi (en az bir ayirt edici kelime + yil ya da iki kelime)."""
    k = key_tokens(topic)
    for t in titles:
        tl = t.lower()
        hit = [w for w in k if re.search(r"\b" + re.escape(w), tl)]
        if len([w for w in hit if not w.isdigit()]) >= 1 and (len(hit) >= 2 or any(len(w) >= 6 for w in hit)):
            return t
    return None


SAME = """Is the TOPIC the same historical event, person or story as any of the EXISTING VIDEO TITLES (even if worded differently,
e.g. 'Great Frost of 1709' = 'How a French Village Survived the Coldest Winter in 500 Years (1709)')? Different events in the same
war or region are NOT the same. Return ONLY JSON: {"same": true or false, "title": "matching title or empty"}"""


def same_event(topic, titles):
    if not titles:
        return None
    try:
        r = gemini(SAME, f"TOPIC: {topic}\nEXISTING VIDEO TITLES:\n" + "\n".join(f"- {t}" for t in titles[:60]), temperature=0)
        return r.get("title") or "yes" if r.get("same") else None
    except Exception as e:
        log("ayni konu kontrolu yapilamadi:", str(e)[:120])
        return None


def candidates(own_titles=()):
    hist = jload(os.path.join(DATA, "history.json"), [])
    done = {h["topic"].lower() for h in hist}
    base = jload(os.path.join(DATA, "topics.json")) or jload(os.path.join(ROOT, CH.get("topics", "topics.json")), [])
    sugg = jload(os.path.join(DATA, "suggested_topics.json"), [])
    titles = list(own_titles) + [h.get("title", "") for h in hist]
    seen, out = set(), []
    for t in base + sugg:
        k = t["topic"].lower()
        if k in done or k in seen:
            continue
        dup = already_covered(t["topic"], titles)
        if dup:
            log(f"konu atlandi, kanalda zaten var: {t['topic']}  <->  {dup}")
            continue
        seen.add(k); out.append(t)
    return out


def make(job):
    path = os.path.join(job, "research.json")
    if os.path.exists(path):
        return jload(path)
    name, niche, aud = CH.get("name", "Unfrozen History"), CH.get("niche", "winter survival history"), CH.get("audience", "men 55+")
    lang = CH.get("language", "en")
    own = yt.channel_videos(CH["youtube_channel_id"]) if CH.get("youtube_channel_id") else []
    comp, seen = [], set()
    for q in CH.get("competitor_queries", []):
        for v in yt.search(q)[:12]:
            if v["id"] not in seen and v["id"] not in {o["id"] for o in own}:
                seen.add(v["id"]); comp.append(v)
    comp.sort(key=lambda v: -v["views"])
    log(f"arastirma: kendi kanal {len(own)} video, rakip {len(comp)} video")
    learn = jload(os.path.join(DATA, "learnings.json"), [])
    import analytics
    deep = analytics.videos()
    if deep:
        log(f"arastirma: kanal analizi {len(deep)} video (izlenme yuzdesi, sure, abone)")
    cands = candidates([o["title"] for o in own])
    if not cands:
        raise RuntimeError("islenecek konu kalmadi (topics.json / suggested_topics.json)")
    clist = "\n".join(f"{i}: {c['topic']} (facts={'yes' if c.get('facts') else 'no'})" for i, c in enumerate(cands[:30]))
    st = gemini(STRATEGY.format(name=name, niche=niche, audience=aud, minutes=E("TARGET_MIN") or 20),
                f"OWN VIDEOS (newest first):\n{fmt(own, 30)}\n\n"
                + (f"OWN CHANNEL ANALYTICS (most important: % watched and subscribers gained show what truly works):\n{analytics.fmt(deep)}\n\n" if deep else "")
                + f"MOST VIEWED IN THE NICHE:\n{fmt(comp, 25)}\n\nLEARNINGS:\n"
                + ("\n".join(f"- {x}" for x in learn) or "- (none yet)") + f"\n\nCANDIDATES:\n{clist}", temperature=0.4)
    if st.get("learnings"):
        jsave(os.path.join(DATA, "learnings.json"), [str(x) for x in st["learnings"]][:12])
    sugg = jload(os.path.join(DATA, "suggested_topics.json"), [])
    known = {c["topic"].lower() for c in cands} | {h["topic"].lower() for h in jload(os.path.join(DATA, "history.json"), [])}
    for t in st.get("new_topics", [])[:5]:
        if isinstance(t, dict) and t.get("topic") and t["topic"].lower() not in known \
                and not already_covered(t["topic"], [o["title"] for o in own] + [c["topic"] for c in cands]):
            sugg.append({"topic": t["topic"], "hint": t.get("hint", ""), "why": t.get("why", "")}); known.add(t["topic"].lower())
    jsave(os.path.join(DATA, "suggested_topics.json"), sugg[-40:])
    # konu: secilen once; kaynak (elle facts ya da Wikipedia) yoksa sonrakine gec -> sifir hata
    order = [int(st.get("pick", 0))] if str(st.get("pick", "0")).isdigit() and int(st.get("pick", 0)) < len(cands) else []
    order += [i for i in range(len(cands)) if i not in order]
    topic, wtitle, wtext = None, "", ""
    titles_all = [o["title"] for o in own] + [h.get("title", "") for h in jload(os.path.join(DATA, "history.json"), [])]
    for i in order[:8]:
        c = dict(cands[i])
        dup = same_event(c["topic"], titles_all)
        if dup:
            log(f"konu atlandi (yapay zeka kontrolu: kanalda zaten var): {c['topic']}  <->  {dup}")
            continue
        wtitle, wtext = wiki(c["topic"], lang)
        if c.get("facts") or len(wtext) >= 3000:
            if not c.get("facts"):  # ajanin kendi onerdigi konu: ad ve not kaynaktan gelsin, model hafizasindan degil
                c["topic"], c["hint"] = wtitle, ""
            topic = c; break
        log("kaynak yetersiz, konu atlandi:", c["topic"])
    if not topic:
        raise RuntimeError("dogrulanabilir kaynagi olan konu bulunamadi")
    facts = list(topic.get("facts") or [])
    if len(wtext) >= 3000:
        ex = gemini(EXTRACT.format(topic=topic["topic"]), f"SOURCE TEXT (Wikipedia: {wtitle}):\n{wtext}", temperature=0.1)
        facts += [str(f) for f in ex.get("facts", [])][:40]
    topic["facts"] = facts
    log(f"konu: {topic['topic']} · {len(facts)} dogrulanmis bilgi" + (f" (Wikipedia: {wtitle})" if wtitle else ""))
    import variety
    rc = variety.recipe(job)
    recent = [o["title"] for o in own[:8]] + [h.get("title", "") for h in jload(os.path.join(DATA, "history.json"), [])[-8:]]
    pattern_note = (f"\n\nTITLE PATTERN for this video: {variety.TITLE_PATTERNS[rc['title_pattern']]}. At least 3 of the 5 candidates must use it."
                    "\nRECENT TITLES OF THIS CHANNEL (never start the same way, never reuse their structure or signature words):\n"
                    + "\n".join(f"- {t}" for t in recent if t))
    tcomp = yt.search(topic["topic"])[:12]
    others = [v["title"] for v in tcomp + comp]
    pk = {}
    for attempt in range(3):
        pk = gemini(PACKAGE.format(name=name, niche=niche, audience=aud, topic=topic["topic"]),
                    "VERIFIED FACTS:\n" + "\n".join(f"- {f}" for f in facts[:45]) + "\n\nLEARNINGS:\n" + ("\n".join(f"- {x}" for x in st.get("learnings", learn)) or "- none")
                    + f"\n\nMOST VIEWED ABOUT THIS TOPIC:\n{fmt(tcomp, 12)}\n\nMOST VIEWED IN THE NICHE:\n{fmt(comp, 12)}" + pattern_note, temperature=0.8)
        cs = [c for c in pk.get("candidates", []) if isinstance(c, dict) and c.get("title") and not too_similar(c["title"], others)
              and not unsupported_numbers(c["title"] + " " + str(c.get("thumb_hook", "")), facts)
              and not any(" ".join(c["title"].lower().split()[:2]) == " ".join(r.lower().split()[:2]) for r in recent if r)
              and not too_similar(c["title"], recent, 0.6)]
        if cs:  # anlam kontrolu: dogru sayi yanlis anlamla kullanilmasin, uydurma iddia olmasin
            lst = "\n".join(f"{i}: {c['title']} | thumbnail: {c.get('thumb_hook', '')}" for i, c in enumerate(cs))
            v = gemini(VERIFY, "VERIFIED FACTS:\n" + "\n".join(f"- {f}" for f in facts[:45]) + f"\n\nCANDIDATES:\n{lst}", temperature=0.1)
            okk = {int(i) for i in v.get("ok", []) if str(i).isdigit()}
            for i, c in enumerate(cs):
                if i not in okk:
                    log(f"baslik elendi: \"{c['title']}\" ({str(v.get('why', {}).get(str(i), ''))[:100]})")
            cs = [c for i, c in enumerate(cs) if i in okk]
        if cs:
            break
    else:
        cs = pk.get("candidates", []) or [{"title": topic["topic"], "thumb_hook": "TRAPPED IN ICE", "angle": ""}]
    cs.sort(key=lambda c: -float(c.get("score", 0) or 0))
    best = cs[0]
    alt = cs[1] if len(cs) > 1 else best
    res = {"topic": topic, "title": best["title"][:100], "title_alt": alt["title"][:100], "thumb_hook": best.get("thumb_hook", ""),
           "angle": best.get("angle", ""), "why": st.get("why", ""), "learnings": st.get("learnings", learn), "wiki": wtitle,
           "candidates": cs, "competitors_topic": tcomp[:10], "competitors_niche": comp[:15], "own": own[:20]}
    jsave(path, res)
    log(f"paket: \"{res['title']}\" / kapak: {res['thumb_hook']}")
    return res


if __name__ == "__main__":
    make(sys.argv[1])
