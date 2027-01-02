"""Cesitlilik ('tarif'): YouTube'un 'tekrarlayan / sablon icerik' deseni olusmasin diye her video icin farkli bir tarif secilir.
Anlatim yapisi, acilis turu, baslik kalibi, cizim tarzi, bolum karti tasarimi, acilis yazisi, abone cagrisi yeri, kapanis karti,
kurgu ritmi, arsiv fotografi orani. Son videolarda kullanilanlar tekrar secilmez (kanal hafizasi: DATA/variety.json).
Ayrica onceki senaryolarda tekrar eden kalip cumleler toplanir; yazar bunlari kullanmaz (DATA/phrases.json).
Cikti: <is>/recipe.json"""
import collections, hashlib, math, os, random, re
from common import CH, DATA, jload, jsave, log

STRUCTURES = {
    "chronological": "Tell it in true chronological order, building tension chapter by chapter.",
    "in_medias_res": "Open in the most desperate moment, then jump back to how it began, and return to that moment near the middle.",
    "countdown": "Frame the story as a countdown (days, miles or supplies left) that keeps shrinking toward the outcome.",
    "one_person": "Follow the story mainly through ONE real, documented participant's eyes (only facts about them), widening to the group at key moments.",
    "mystery": "Open with an unanswered question about the outcome; each chapter adds a clue; reveal the full answer near the end.",
    "two_sides": "Alternate between two real groups or places (e.g. the stranded and the rescuers) and bring the lines together at the end.",
    "object": "Build the story around one real object (a boat, a diary, a sledge, a prototype) and return to it in every chapter.",
    "myth_vs_fact": "Start from the popular version of the story, then show what the records really say, chapter by chapter.",
    "turning_points": "Build each chapter around one decision that changed everything, asking the viewer what they would have chosen.",
    "map_journey": "Follow the route place by place like a journey on a map: each chapter is a new place and its distance from safety.",
}
OPENINGS = {
    "scene": "Open with a vivid present-tense scene of one true moment (sound, cold, light), no introduction.",
    "second_person": "Open by putting the viewer inside the moment in the second person ('You are...'), then switch to clear narration.",
    "question": "Open with a short, gripping question that the video will answer.",
    "fact": "Open with the single most surprising verified number or fact of the story, said plainly.",
    "object": "Open on a close-up of one real object from the story and what it meant.",
    "date_place": "Open with only the date and the place, then one sentence of what is about to happen.",
    "outcome_first": "Open by stating the final outcome in one line, then promise to show how it happened.",
    "quote": "Open with a short, real, documented quote from a participant ONLY if it is in the verified facts; otherwise use a vivid scene.",
}
TITLE_PATTERNS = {
    "question": "a direct question (Why / How / What)",
    "claim": "a bold, true statement",
    "number": "starting with a striking true number",
    "how": "starting with 'How'",
    "the_day": "built around one day or moment ('The Day ...', 'The Night ...')",
    "list": "a list or count ('3 Decisions That ...')",
    "what_if": "a 'What if you were ...' framing",
    "place_extreme": "place + extreme condition + human stake",
}
ART_STYLES = {
    "matte": "dark cinematic matte painting, painterly brushwork, moody chiaroscuro",
    "watercolor": "atmospheric watercolor and ink wash illustration, soft bleeding edges, textured paper",
    "engraving": "detailed 19th-century style engraving illustration with fine cross-hatching, subtle color wash",
    "oil": "classical oil painting, visible brush strokes, rich glazes, museum quality",
    "graphic": "graphic novel illustration, bold shapes and clean lines, cinematic framing, limited palette",
    "gouache": "gouache illustration with flat painted planes and soft light, mid-century book illustration feel",
    "charcoal": "charcoal and pastel drawing, dramatic smudged shadows, selective color",
    "cinematic3d": "cinematic stylized 3D render, soft volumetric light, miniature diorama feel",
}
CARD_STYLES = ["lower_left", "center_big", "top_bar", "chapter_number", "minimal_right"]
HOOK_STYLES = ["center", "lower_third", "top", "none"]
END_STYLES = ["brand_tagline", "question", "next_story", "quiet"]
CTA_SPOTS = [0.25, 0.45, 0.65, 0.9]
RHYTHMS = {"calm": (2.6, 3.8), "standard": (2.2, 3.4), "brisk": (1.8, 3.0)}  # bir gorselin ekranda kalma suresi (min, max) sn

PATH = lambda: os.path.join(DATA, "variety.json")


def pick(options, used, rnd, avoid=3):
    keys = list(options)
    recent = used[-avoid:]
    pool = [k for k in keys if k not in recent] or keys
    return rnd.choice(pool)


def recipe(job):
    p = os.path.join(job, "recipe.json")
    r = jload(p)
    if r:
        return r
    hist = jload(PATH(), {})
    rnd = random.Random(int(hashlib.md5(os.path.basename(job).encode()).hexdigest()[:8], 16))
    g = lambda k: hist.get(k, [])
    styles = CH.get("art_styles") or list(ART_STYLES)
    r = {
        "structure": pick(STRUCTURES, g("structure"), rnd, 4),
        "opening": pick(OPENINGS, g("opening"), rnd, 4),
        "title_pattern": pick(TITLE_PATTERNS, g("title_pattern"), rnd, 4),
        "art_style": pick({k: 1 for k in styles}, g("art_style"), rnd, min(3, len(styles) - 1)),
        "second_style": None,
        "card": pick({k: 1 for k in CARD_STYLES}, g("card"), rnd, 2),
        "hook": pick({k: 1 for k in HOOK_STYLES}, g("hook"), rnd, 2),
        "end": pick({k: 1 for k in END_STYLES}, g("end"), rnd, 2),
        "cta_at": rnd.choice(CTA_SPOTS),
        "rhythm": pick(RHYTHMS, g("rhythm"), rnd, 1),
        "archival_share": rnd.choice([0.08, 0.12, 0.18]),
        "chapters": rnd.choice([7, 8, 9, 10, 11, 12]),
        "grade_shift": round(rnd.uniform(-0.03, 0.03), 3),
    }
    # bazi videolarda ikinci bir tarz (ornegin gecmise donuslerde) karisir
    if len(styles) > 1 and rnd.random() < 0.5:
        r["second_style"] = rnd.choice([s for s in styles if s != r["art_style"]])
    for k in ("structure", "opening", "title_pattern", "art_style", "card", "hook", "end", "rhythm"):
        hist.setdefault(k, []).append(r[k]); hist[k] = hist[k][-12:]
    jsave(PATH(), hist)
    jsave(p, r)
    log("tarif:", ", ".join(f"{k}={r[k]}" for k in ("structure", "opening", "title_pattern", "art_style", "card", "rhythm")))
    return r


def style_text(name):
    return ART_STYLES.get(name, ART_STYLES["matte"])


# ---- kalip cumle hafizasi ----
def _ngrams(text, n=4):
    w = re.findall(r"[a-z']+", text.lower())
    return [" ".join(w[i:i + n]) for i in range(len(w) - n + 1)]


def remember_phrases(story):
    p = os.path.join(DATA, "phrases.json")
    c = collections.Counter(jload(p, {}))
    seen = set()
    for b in story.get("beats", []):
        for g in _ngrams(b.get("text", "")):
            if g not in seen:
                c[g] += 1; seen.add(g)
    jsave(p, dict(c.most_common(3000)))


def banned_phrases(limit=40):
    """Birden fazla videoda gecen 4 kelimelik kaliplar (genel baglaclar haric)."""
    c = jload(os.path.join(DATA, "phrases.json"), {})
    common = {"one of the most", "at the end of", "in the middle of", "for the first time", "the rest of the", "at the same time"}
    return [g for g, n in sorted(c.items(), key=lambda x: -x[1]) if n >= 2 and g not in common][:limit]


# ---- bir beat'in ekrandaki gorselleri (sirayla): arsiv fotografi (varsa), ana gorsel, ek gorseller ----
def beat_frames(imgdir, i):
    fs = []
    a = os.path.join(imgdir, f"b{i:03d}_a.jpg")
    if os.path.exists(a):
        fs.append(a)
    fs.append(os.path.join(imgdir, f"b{i:03d}.jpg"))
    k = 2
    while os.path.exists(os.path.join(imgdir, f"b{i:03d}_{k}.jpg")):
        fs.append(os.path.join(imgdir, f"b{i:03d}_{k}.jpg")); k += 1
    return fs


def beat_durations(timing, n):
    """Her beat'in ekranda kalma suresi (bir sonraki beat'in baslangicina kadar)."""
    r = timing["beats"]
    out = []
    for i in range(min(n, len(r))):
        t0, t1 = r[i]
        if i + 1 < len(r):
            t1 = r[i + 1][0]
        out.append(max(0.8, t1 - t0))
    return out


def frames_needed(dur, rc):
    """Bir beat icin kac ayri gorsel: her gorsel tek bir cekim, ekranda rhythm araliginda (~2-4 sn) kalir, hicbiri tekrar kullanilmaz."""
    rmin, rmax = RHYTHMS.get((rc or {}).get("rhythm"), RHYTHMS["standard"])
    m = max(1, math.ceil(dur / rmax))
    if m > 1 and dur / m < rmin:
        m = max(1, int(dur // rmin))
    return m


def frame_spans(job, i, t0, dur, m):
    """Beat icindeki m gorselin ekran araliklari [(s0, s1)]: hafif farkli uzunluklar (esit aralikli kesme olmasin).
    render ve kalite kontrol ayni araliklari kullanir."""
    rr = random.Random(f"{os.path.basename(job.rstrip('/'))}-{i}")
    w = [rr.uniform(0.75, 1.25) for _ in range(m)]
    out, acc = [], 0.0
    for x in w:
        a0 = t0 + dur * acc / sum(w); acc += x
        out.append((a0, t0 + dur * acc / sum(w)))
    return out
