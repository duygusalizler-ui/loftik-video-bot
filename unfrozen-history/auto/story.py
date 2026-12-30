"""Senaryo: konu -> bolum plani -> her bolumun metni + sahne tarifleri -> tarih denetcisi.
Cikti: <is>/story.json  {title, title_alt, thumb_hook, description, tags, pinned_comment, sources, beats:[...]}
beat: {text, scene, weather, chapter, card?}
"""
import os, re, sys
import variety
from common import CH, DATA, ROOT, E, gemini, jload, jsave, log

WPM = 140  # anlatim hizi (kelime/dk)

STYLE_RULES = """CHANNEL: "Unfrozen History" - true stories of people who survived the coldest moments in history
(winter wars, polar expeditions, blizzards, frozen sieges, shipwrecks in ice, gold rushes, famines).
AUDIENCE: men 55+, USA/UK/Canada, watching on TV. They love real history told plainly and vividly.
FORMAT: a documentary narrated to the viewer: clear third-person history, with the viewer pulled close at key moments.
Every video uses its own structure and opening (given below); never reuse a stock opening formula. Calm, warm, confident narrator voice. Short spoken sentences. Past or present tense, consistent.
ACCURACY (red lines): only well documented facts (dates, places, numbers, distances, prices, temperatures).
Strict chronology: every real event in its true order and season. Never invent a named person, officer or quote. Never add vehicles, animals, objects or travel that could not be there at that place and season;
if unsure, stay general ("a rescuer", "one survivor later wrote"). Same number said twice must match.
No gore in detail, respectful about death, no hate symbols, no politics of today. Numbers written as words for the voice."""

if CH.get("style_rules"):
    STYLE_RULES = CH["style_rules"]

SCENE_RULES = CH.get("scene_rules") or """For EVERY beat also write "scene": a concrete visual description for an illustrator of exactly what is on screen during that sentence:
place, period-correct clothing, objects, weather, light, action, camera distance (wide / medium / close detail).
People are always seen from behind, in silhouette, far away, or with faces hidden by hoods/scarves/shadow. Never a visible face.""" + ("" if not CH.get("figures") else """
(Channel look: every person is drawn as a faceless mannequin with a blank smooth head, so people MAY face the camera; show emotion through
posture, hands and body language.)""") + """
Never modern objects. Never text or signs in the image: no newspapers, posters, signposts with words, maps of any kind, chalkboards, grave markers with names or route lines. Fire only in a fireplace, stove, lantern or candle, never on a floor, table or in a barn. Objects at their real size (no giant thermometers or clocks). Vary the scenes: wide landscapes, close details (hands, tools, food, boots,
fire, maps on a table), groups, single figures, interiors. Two beats in a row must not show the same picture.
"weather": one of blizzard, snow, calm, night, indoor, thaw (true season of that moment)."""

OUTLINE = STYLE_RULES + """
TASK: plan a {minutes}-minute documentary (about {words} words) on the topic. About {chapters} chapters. The real events keep their true order and dates.
STRUCTURE for this video: {structure}
RETENTION (plan these in): the opening chapter ends its hook with a short flash-forward of 3-4 true turning points still to come
(no ending revealed) and one open question the video will answer; introduce the key real people early with one vivid true detail each;
plant 1-2 true lines or dates early ("remember this...") and pay them off later; the last chapter goes beyond the obvious ending
(what happened afterwards, a lesser-known consequence, a modern discovery) if the facts support it.
OPENING for this video: {opening}
Return JSON: {{"title": "50-70 chars, curiosity, plain words a 60-year-old would click",
"title_alt": "a different title for A/B", "thumb_hook": "2-4 WORDS for the thumbnail",
"description": "3 short paragraphs (hook, what you will see, question for comments)", "tags": ["15-20 tags"],
"pinned_comment": "one short question (max 20 words, no links) that starts a friendly debate among viewers, e.g. what would you have done",
"chapters": [{{"title": "...", "sub": "Place, Month Year", "summary": "what happens, key facts with dates", "words": 300}}]}}"""

CHAPTER = STYLE_RULES + """
TASK: write chapter {n} of {total} of the documentary "{title}". Chapter: "{ctitle}" ({csub}). Plan: {summary}
{facts}
Previous chapter ended with: "{prev}". Write about {words} words, split into beats. Each beat = 1-3 sentences (10-35 words).
{extra}
{scene_rules}
Return JSON: {{"beats": [{{"text": "...", "scene": "...", "weather": "snow"}}]}}"""

FACTCHECK = """You are a strict but fair history fact-checker for a documentary. Numbered narration lines follow.
{facts}
Report ONLY clear factual errors: a wrong date/place/number/distance/price/temperature, an event out of true chronological order,
an internal contradiction, a named person with the wrong role/place/time or who did not exist, an invented quote, an anachronism,
a detail that was physically impossible at that time, place and season (vehicles, animals, objects or travel that could not be there).
Do NOT report style, wording, tone, vagueness, or lines that are already correct or safely general. Do not rephrase correct lines.
For each real error give a corrected replacement for the WHOLE line (same length, numbers as words) that is safely true
(prefer general over guessing). Return JSON: {"issues": [{"line": 12, "problem": "...", "fix": "full corrected line"}]}
Empty list if none."""

FACTS_HEAD = """VERIFIED FACTS (ground truth, checked by a human editor). Every specific date, number, distance, temperature, place and named
person in the narration must come from this list. If a detail is not in the list, tell it in general words without a number, date
or name. Never contradict this list."""

FC_FACTS = """Use the VERIFIED FACTS as ground truth, NOT your memory. Report a line if it contradicts them, or if it states a specific
date, number, named person or quote that the facts do not support (fix: say it in general words). Do NOT change a line that agrees
with the facts."""


def facts_block(t):
    fs = t.get("facts") or []
    return (FACTS_HEAD + "\n" + "\n".join(f"- {f}" for f in fs)) if fs else ""


def pick_topic():
    from common import past_videos
    hist = past_videos()
    done = {h.get("topic", "").lower() for h in hist}
    topics = jload(os.path.join(DATA, "topics.json")) or jload(os.path.join(ROOT, CH.get("topics", "topics.json")), [])
    # sifir hata: dogrulanmis bilgi listesi (facts) olan konular once; listesiz konu sadece ALLOW_NO_FACTS=yes ise
    titles = [h.get("title", "") + " " + h.get("topic", "") for h in hist]
    try:
        from research import already_covered
    except Exception:
        already_covered = lambda t, ts: False
    left = [t for t in topics if t["topic"].lower() not in done and not already_covered(t["topic"], titles)]
    for t in left:
        if t.get("facts"):
            return t
    if left and (E("ALLOW_NO_FACTS") or "no") == "yes":
        return left[0]
    if left:
        sys.exit("HATA: dogrulanmis bilgi listesi (facts) olan konu kalmadi; topics.json'a facts ekle")
    sys.exit("HATA: islenmemis konu kalmadi (topics.json)")


def words(s):
    return len(s.split())


def fact_check(beats, facts=""):
    """En fazla 5 tur. Her duzeltme 'daha guvenli' metindir; son turun duzeltmeleri de uygulanir ve kabul edilir
    (denetci kendi duzelttigi satirlari tekrar tekrar degistirip donmesin diye ayni satir en fazla 2 kez degisir)."""
    log_, touched = [], {}
    for rnd in range(1, 6):
        issues_all = []
        for start in range(0, len(beats), 60):  # uzun metin parca parca denetlenir
            chunk = "\n".join(f"{i}: {beats[i]['text']}" for i in range(start, min(len(beats), start + 60)))
            sysmsg = FACTCHECK.replace("{facts}", (facts + "\n" + FC_FACTS) if facts else "")
            res = gemini(sysmsg, chunk, temperature=0.1).get("issues", [])
            for x in res:
                if isinstance(x, dict) and isinstance(x.get("line"), int) and 0 <= x["line"] < len(beats) and str(x.get("fix", "")).strip():
                    fix = " ".join(str(x["fix"]).split())
                    if fix != beats[x["line"]]["text"] and touched.get(x["line"], 0) < 2:
                        issues_all.append((x["line"], x.get("problem", ""), fix))
        log(f"tarih denetimi tur {rnd}: {len(issues_all)} duzeltme")
        for i, prob, fix in issues_all:
            log(f"  satir {i}: {str(prob)[:140]}")
            log_.append({"round": rnd, "line": i, "problem": prob, "old": beats[i]["text"], "new": fix})
            beats[i]["text"] = fix
            touched[i] = touched.get(i, 0) + 1
        if not issues_all:
            return log_
    log("tarih denetimi 5 turda tamamen durulmadi; son duzeltmeler uygulandi")
    return log_


def verified_sources(t, res):
    """Kaynaklar yapay zekaya yazdirilmaz: sadece elle dogrulanmis kitaplar (topics.json 'sources') + arastirmada kullanilan Wikipedia makalesi."""
    import urllib.parse
    out = list(t.get("sources") or [])
    w = (res or {}).get("wiki")
    if w:
        out.append(f"Wikipedia - {w}: https://{CH.get('language', 'en')}.wikipedia.org/wiki/" + urllib.parse.quote(w.replace(" ", "_")))
    return out


def check_description(desc, facts):
    """Aciklama da tarih denetiminden gecer (paragraf paragraf)."""
    paras = [p for p in str(desc).split("\n") if p.strip()]
    if not paras:
        return desc
    fake = [{"text": p} for p in paras]
    fact_check(fake, facts)
    return "\n\n".join(b["text"] for b in fake)


def make(job):
    path = os.path.join(job, "story.json")
    if os.path.exists(path):
        return jload(path)
    res = jload(os.path.join(job, "research.json"))  # arastirma ajani konu/baslik/aci/kaynak secti mi
    t = res["topic"] if res else pick_topic()
    minutes = int(E("TARGET_MIN") or 20)
    log("konu:", t["topic"], f"({minutes} dk)")
    fb = facts_block(t)
    rc = variety.recipe(job)
    banned = variety.banned_phrases()
    ban_txt = ("\nNever use these phrases (already used in earlier videos): " + "; ".join(banned)) if banned else ""
    extra_plan = ""
    if res:
        extra_plan = (f"\nThe title is already chosen: \"{res['title']}\" (thumbnail text: \"{res['thumb_hook']}\"). The video must deliver"
                      f" exactly what this title promises, early and clearly.\nStorytelling angle: {res.get('angle', '')}\n"
                      "CHANNEL LEARNINGS (follow them):\n" + "\n".join(f"- {x}" for x in res.get("learnings", [])))
    plan = gemini(OUTLINE.format(minutes=minutes, words=minutes * WPM, chapters=rc["chapters"],
                                 structure=variety.STRUCTURES[rc["structure"]], opening=variety.OPENINGS[rc["opening"]]), f"Topic: {t['topic']}\n{t.get('hint', '')}\n{fb}{extra_plan}")
    if res:
        plan.update(title=res["title"], title_alt=res["title_alt"], thumb_hook=res["thumb_hook"] or plan.get("thumb_hook"))
    chs = plan["chapters"]
    tw = sum(max(150, int(c.get("words", 300))) for c in chs)
    scale = minutes * WPM / tw
    beats, prev = [], "(start of the video)"
    cta_at = min(len(chs), max(2, round(len(chs) * rc["cta_at"])))
    ask_at = max(2, round(len(chs) * 0.4))
    if ask_at == cta_at:
        ask_at = max(2, cta_at - 1) if cta_at > 2 else min(len(chs), cta_at + 1)
    for n, c in enumerate(chs, 1):
        extra = [f"Story structure: {variety.STRUCTURES[rc['structure']]}",
                 "Keep the viewer: end the chapter on a small open question or turn that pulls into the next one; once in the video, briefly "
                 "put the viewer in the place ('imagine you are there...'); pay off any line planted earlier when its moment comes. "
                 "Only verified facts, no invented quotes."]
        if n == 1:
            extra.append(f"Opening: {variety.OPENINGS[rc['opening']]} Within the first 30 seconds promise what the viewer will see.")
        if n == ask_at:
            extra.append("Include one beat that asks the viewer a simple question to answer in the comments.")
        if n == cta_at:
            extra.append("Include one natural beat that invites the viewer to subscribe (use the word subscribe) for more stories like this, in your own fresh words "
                         "(never use the word kill, never beg).")
        if n == len(chs):
            extra.append("End with a quiet reflective closing line, in fresh words.")
        extra.append(ban_txt)
        cw = int(max(150, int(c.get("words", 300))) * scale)
        out = gemini(CHAPTER.format(n=n, total=len(chs), title=plan["title"], ctitle=c["title"], csub=c.get("sub", ""),
                                    summary=c.get("summary", ""), facts=fb, scene_rules=SCENE_RULES, prev=prev, words=cw, extra=" ".join(extra)), "Write it now.")
        bs = [b for b in out.get("beats", []) if str(b.get("text", "")).strip() and str(b.get("scene", "")).strip()]
        if not bs:
            raise RuntimeError(f"bolum {n} bos geldi")
        for j, b in enumerate(bs):
            b["text"] = " ".join(b["text"].split())
            b["weather"] = b.get("weather") if b.get("weather") in ("blizzard", "snow", "calm", "night", "indoor", "thaw") else "snow"
            b["chapter"] = n
            if j == 0:
                b["card"] = {"title": c["title"], "sub": c.get("sub", "")}
        beats += bs
        prev = bs[-1]["text"]
        log(f"bolum {n}/{len(chs)}: {len(bs)} beat, {sum(words(b['text']) for b in bs)} kelime")
    fc = fact_check(beats, fb)
    total = sum(words(b["text"]) for b in beats)
    if total < minutes * WPM * 0.7:
        raise RuntimeError(f"metin cok kisa ({total} kelime)")
    if any(" kill" in " " + b["text"].lower() for b in beats if "subscribe" in b["text"].lower()):
        raise RuntimeError("CTA'da yasak kelime")
    story = {k: plan.get(k) for k in ("title", "title_alt", "thumb_hook", "description", "tags", "pinned_comment")}
    story["sources"] = verified_sources(t, res)
    story["description"] = check_description(story.get("description", ""), fb)
    story.update(topic=t["topic"], beats=beats, fact_check=fc, words=total, chapters=[{"title": c["title"], "sub": c.get("sub", "")} for c in chs])
    variety.remember_phrases(story)
    jsave(path, story)
    log(f"senaryo hazir: {story['title']} · {len(beats)} beat · {total} kelime (~{total / WPM:.1f} dk)")
    return story


if __name__ == "__main__":
    make(sys.argv[1])
