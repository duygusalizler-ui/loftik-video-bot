"""Gorseller: her beat icin Cloudflare Workers AI (FLUX.2 klein, bedava kota) ile 'Buz ve kor' tarzinda sahne.
Kota dolarsa ertesi gun (UTC) kaldigi yerden devam eder. Yuz gorunurse yumusatilir; kenardaki imza/yazi icin %3 kirpilir.
Cikti: <is>/img/bNNN.jpg"""
import base64, json, math, os, re, subprocess, sys, time
import variety
from common import CH, E, QuotaWait, gemini, jload, jsave, log

STYLE = ("dark cinematic matte painting, painterly brushwork, moody chiaroscuro, limited palette of icy blue, steel grey and white, "
         "with a single warm glowing ember-orange light source when it fits the scene, historically accurate, "
         "people seen from behind or in silhouette with faces hidden, main subject in the center of the frame, "
         "no text, no letters, no signature, no watermark, no frame. Scene: ")
WEATHER = {"blizzard": "heavy blizzard, swirling snow", "snow": "falling snow", "calm": "still cold air", "night": "night, moonlight",
           "indoor": "interior, dim warm light", "thaw": "late spring thaw, melting snow, no falling snow"}


if CH.get("image_style"):
    STYLE = CH["image_style"].rstrip() + " Scene: "
_fig = ""
if CH.get("figures"):  # kanal imzasi: yuzsuz manken figurler (yuzler hic gorunmez ama insanlar onden de gorunebilir)
    STYLE = re.sub(r"people seen from behind or in silhouette with faces hidden, ", "", STYLE)
    _fig = (CH["figures"].rstrip(". ") + "; every person is fully clothed in heavy period clothing; no realistic human faces, no statues with faces"
            "; babies and children are also smooth faceless mannequins, never a real baby face; never two heads on one body"
            "; no route lines, no arrows, no glowing lines drawn on the ground; no signs, newspapers, posters or labels with writing"
            "; no maps, charts, diagrams or chalkboards; everyday objects at their real size (a thermometer is small, on a wall)"
            "; fire only inside a fireplace, stove, lantern or candle, never on a floor, table or in a barn"
            + ("; snowy winter setting" if CH.get("snow", True) else ""))
    STYLE = STYLE.replace(" Scene: ", " " + _fig + ". Scene: ") if " Scene: " in STYLE else STYLE + _fig


MEDIUM = CH.get("image_medium") or "dark cinematic matte painting, painterly brushwork, moody chiaroscuro"


def style_for(job, b=None):
    """Bu videonun cizim tarzi (tarif): kanal paleti ayni kalir, cizim teknigi videodan videoya degisir.
    Ikinci tarz varsa sadece acilis bolumunde kullanilir (prolog gibi)."""
    from common import look
    if job and look(job) == "puppet" and CH.get("puppet"):
        return ("cinematic stop-motion film still of a handmade miniature set, " + CH["puppet"] + ", cold icy blue and steel grey light "
                "with one single warm ember-orange lantern or candle glow, real snow and frost, shallow depth of field, grim serious mood, "
                "no text, no letters, no watermark, no frame. Scene: ")
    rc = variety.recipe(job) if job else None
    if not rc:
        return STYLE
    name = rc["second_style"] if (rc.get("second_style") and b and b.get("chapter") == 1) else rc["art_style"]
    if name == "native" or (name == "matte" and not CH.get("image_medium")):
        return STYLE
    med = variety.style_text(name)
    return STYLE.replace(MEDIUM, med, 1) if MEDIUM in STYLE else med + ", " + STYLE


PERIOD = ", " + (CH.get("period_hint") or "period-accurate details for the true time and place of the story")


class QuotaDone(QuotaWait):
    pass


SENSITIVE = re.compile(r"\b(dead|death|died|dying|die|corpses?|bod(y|ies)|bodies|frozen to death|lifeless|killed?|kills?|blood\w*|bloody|"
                       r"wounds?|naked|nude|bare|undress\w*|baby|babies|infants?|newborns?|child(ren)?|kids?|girls?|boys?|"
                       r"grave\w*|coffins?|funeral|suffocat\w*|frostbit\w*|amputat\w*|limbs?|skin|pigs?)\b", re.I)


def cf(prompt, out, w=1344, h=768):
    """Gorsel uretir. Cloudflare guvenlik filtresi istemi reddederse (3030 'flagged') ayni istemi tekrar denemek
    bosuna: once hassas kelimeler yumusatilir, olmazsa ayni anin kimsesiz sakin detay cekimi istenir."""
    tries = [prompt]
    soft = SENSITIVE.sub(lambda m: "travellers" if m.group(0).lower().startswith(("child", "kid", "girl", "boy")) else "", prompt)
    soft = re.sub(r"\s{2,}", " ", soft)
    tries.append(soft)
    if "SCENE: " in soft:  # uzun bolumlu istem: sadece sahne satiri sakin detay cekimine cevrilir, kurallar kalir
        tries.append(re.sub(r"SCENE: [^\n]*", lambda m: "SCENE: a quiet still-life detail, nobody in frame, peaceful mood, of: " + m.group(0)[7:300], soft, 1))
    else:
        head, _, scene = soft.partition(" Scene: ")
        tries.append((head + " Scene: " if scene else "") + "a quiet still-life detail, nobody in frame, peaceful mood, of: " + (scene or soft)[-500:])
    for n, p in enumerate(tries):
        try:
            try:
                return _cf(p, out, w, h)
            except RuntimeError as e:  # uzun istem siniri asilirsa: sahne + yasaklar + insanlar korunarak kisaltilir
                if not any(k in str(e).lower() for k in ("length", "too long", "maxlength", "too many", "token")):
                    raise
                log("istem cok uzun bulundu, kisaltilarak tekrar deneniyor")
                return _cf(p[:1900], out, w, h)
        except RuntimeError as e:
            if "flagged" not in str(e).lower() and "3030" not in str(e):
                raise
            log(f"gorsel istemi guvenlik filtresine takildi, yumusatilmis istem deneniyor ({n + 1}/{len(tries)})")
    raise RuntimeError("cloudflare hata: istem guvenlik filtresine takildi (yumusatilmis halleri de)")


def _cf(prompt, out, w=1344, h=768):
    acc, tok = E("CF_ACCOUNT_ID"), E("CF_API_TOKEN")
    if not (acc and tok):
        sys.exit("HATA: .env icinde CF_ACCOUNT_ID / CF_API_TOKEN yok")
    model = E("CF_IMAGE_MODEL") or "@cf/black-forest-labs/flux-2-klein-4b"
    r = subprocess.run(["curl", "-s", "-m", "200", "-X", "POST", "-H", f"Authorization: Bearer {tok}",
                        f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model}",
                        "--form-string", f"prompt={prompt}", "-F", f"width={w}", "-F", f"height={h}"], capture_output=True, text=True)
    try:
        d = json.loads(r.stdout)
    except Exception:
        raise RuntimeError("cloudflare yaniti okunamadi: " + r.stdout[:200])
    if not d.get("success", True) or "result" not in d or not d["result"].get("image"):
        msg = json.dumps(d.get("errors"))[:300]
        if any(k in msg.lower() for k in ("quota", "neuron", "limit", "capacity", "3036", "4006")):
            raise QuotaDone(msg)
        raise RuntimeError("cloudflare hata: " + msg)
    data = base64.b64decode(d["result"]["image"])
    if not (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:4] == b"RIFF"):
        raise RuntimeError("cloudflare gorsel degil dondurdu: " + repr(data[:40]))
    tmp = out + ".part"
    open(tmp, "wb").write(data)
    os.replace(tmp, out)  # yarim dosya kalmasin


def soften_faces(path):
    """Kenardaki imza/yazi ihtimaline karsi %3 kirpma. (Eski yuz bulaniklastirma kaldirildi: yanlis yerleri gri kare yapiyordu;
    gorunen yuz artik kalite kontrol ajaninin isi: yuz gorunen sahne yeniden uretilir.)"""
    import cv2
    im = cv2.imread(path)
    h, w = im.shape[:2]
    m = int(min(h, w) * 0.03)
    im = cv2.resize(im[m:h - m, m:w - m], (w, h), interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(path, im, [cv2.IMWRITE_JPEG_QUALITY, 94])
    return 0


BIBLE = """You are the art director of a documentary. From the title, verified facts and sample scenes, write the VISUAL IDENTITY that every
illustration of this video must follow, in one compact English paragraph (max 90 words): exact period and year range, exact place and
landscape, the exact vehicles/ships/buildings of the story with their real look (e.g. "wooden three-masted barquentine with one funnel"),
clothing and equipment of the people, and a short "never show:" list of things from other eras or places that must not appear.
Return ONLY JSON: {"bible": "...", "period": "short period + place, e.g. 1914-1916 Antarctica and South Georgia"}"""


def bible(job, story):
    """Videonun gorsel kimligi (donem, yer, araclar, kiyafet, asla gosterme listesi). Bir kez uretilir, her sahneye eklenir."""
    p = os.path.join(job, "visual_bible.json")
    b = jload(p)
    if b:
        return b
    try:
        facts = "\n".join(f"- {f}" for f in (story.get("facts") or [])[:30])
        scenes = "\n".join(f"- {x['scene'][:160]}" for x in story["beats"][::max(1, len(story["beats"]) // 12)][:12])
        b = gemini(BIBLE, f"TITLE: {story.get('title')}\nTOPIC: {story.get('topic')}\nFACTS:\n{facts}\nSAMPLE SCENES:\n{scenes}", temperature=0.2)
        b = {"bible": str(b.get("bible", ""))[:700], "period": str(b.get("period", ""))[:120]}
    except Exception as e:
        log("gorsel kimlik uretilemedi:", str(e)[:150]); b = {"bible": "", "period": ""}
    jsave(p, b)
    log("gorsel kimlik:", b["period"])
    return b


BANNED_OBJ = [  # senaryo bu nesneleri isterse model kurala ragmen ciziyor: istemde zararsiz karsiliklariyla degistir
    (r"\b(weather |route |hand-drawn |old )?(maps?|charts?|diagrams?)( with [^,.;]*(arrows?|lines?|routes?)[^,.;]*)?", "papers and a lantern on a desk"),
    (r"\b(chalk|black)boards?( [^,.;]*)?", "a plain wooden wall"),
    (r"\b(giant |large |huge |tall )?thermometers?( [^,.;]*)?", "frost on a window pane"),
    (r"\b(sign(post)?s?|placards?|posters?|newspapers?|headlines?)( (with|reading|saying) [^,.;]*)?", "weathered wooden boards"),
    (r"\b(grave markers?|crosses with names|headstones?|tombstones?|(wooden |grave |simple |makeshift )?cross(es)?|graves?|cemetery|graveyard)\b", "a snowy field with a wooden fence"),
    (r"\b(isobars?|plotted [^,.;]*|weather (lines|fronts? drawn)[^,.;]*)", "papers on a desk"),
    (r"\b(fire ?pits?|bonfires?|open fires? (on|in) the (floor|barn|ground)|fire on the (floor|ground)|fire in the barn)\b", "a cast-iron stove"),
    (r"\barrows?\b", ""),
    (r"\b(a |the )?(company |brand )?logos?\b[^,.;]*", ""),
    (r"\b(with (the )?(names?|words?|dates?|numbers?)|reading|labell?ed|inscribed|that says|saying|showing -?\d+)\b[^,.;]*", ""),
]


def clean_scene(t):
    for pat, rep in BANNED_OBJ:
        t = re.sub(pat, rep, t, flags=re.I)
    return re.sub(r"\s{2,}", " ", t)


def _medium(job, b):
    """Cizim teknigi + palet (kanal tarzi; kural listesi ayri yazildigi icin buradan cikarilir)."""
    st = style_for(job, b)
    if CH.get("figures"):
        st = st.replace(" " + _fig + ".", "").replace(_fig, "")
    st = re.sub(r"\s*Scene:\s*$", "", st).strip().rstrip(",.")
    st = re.sub(r",?\s*no text, no letters, no signature, no watermark, no frame", "", st)
    return st


def detailed(job, story, b, shot=""):
    """Uzun, bolumlu istem: once sahne, hemen ardindan kesin yasaklar (model istemin basini daha cok dikkate alir),
    sonra insanlar, donem/yer, isik, nesneler, kamera ve tarz. Yasaklar parantez icinde tek tek yazilir."""
    vb = (bible(job, story).get("bible") or "")[:450]
    per = bible(job, story).get("period") or story.get("topic", "")
    snow = CH.get("snow", True)
    wx = WEATHER.get(b.get("weather"), "") if snow else ""
    scene = clean_scene(b["scene"])
    fig = CH.get("figures")
    from common import look
    pup = look(job) == "puppet" and CH.get("puppet")
    L = [f"SCENE: {shot}{scene}" + (f", {wx}" if wx else "") + ".",
         "STRICTLY AVOID (never draw any of these, not even small or in the background): "
         "(1) any text, letters, numbers, writing, signs, labels, newspapers, posters, book pages with readable words, names carved on wood or crosses, "
         "logos, brand names, readable text or code on screens; "
         "(2) maps, charts, diagrams, arrows, route lines, glowing lines on the ground; "
         "(3) chalkboards or blackboards; "
         + ("(4) real human skin, photographic or realistic human faces (every face must be hand-carved painted wood); "
            "(5) naked, bare-chested or partly clothed bodies; " if pup else
            "(4) real human faces with eyes, nose or mouth on anyone, including babies, children, statues and paintings; "
            "(5) naked, bare-chested or partly clothed bodies; " if fig else
            "(4) clear front-facing human faces; (5) naked or partly clothed bodies; ")
         + "(6) open fire on a floor, table, bed, in a barn, next to hay or inside a box (fire only inside a fireplace, an iron stove, a lantern or a candle); "
         "(7) giant or floating objects (a thermometer, clock, lantern, bottle or chest bigger than a person or hanging in the air); "
         "(8) two heads on one body, extra arms, legs or fingers, melted or twisted hands, deformed animals; "
         f"(9) anything that did not exist yet in {per} (plastic, modern cars, phones, modern clothing) and anything from another era; "
         + ("(10) summer, green grass, green leaves or flowers; " if snow else "")
         + "(11) frames, borders, watermark, signature, collage, split screen, duplicated people.",
         ("PEOPLE: " + CH["puppet"].rstrip(". ") + ". Every person, including children and tiny distant figures, is the same kind of carved "
          "wooden puppet. Everyone is fully dressed in " + (CH.get("clothing") or "heavy period clothing (wool coats, fur hats, scarves, gloves, boots).")
          + " One head per body, natural believable poses.") if pup else
         ("PEOPLE: " + fig.rstrip(". ") + ". Every person, including babies, children and tiny distant figures, has the same smooth blank "
          "faceless mannequin head. Everyone is fully dressed in " + (CH.get("clothing") or ("heavy period clothing (wool coats, fur hats, scarves, "
          "gloves, boots). Hands have five fingers inside gloves." if snow else "period-correct everyday clothing. Hands have five fingers."))
          + " Natural, believable poses; one head per body.") if fig else
         "PEOPLE: seen from behind, in silhouette or from a distance, faces hidden by hoods, hats or shadow; fully dressed in period clothing.",
         f"TIME AND PLACE: {per}." + (f" {vb}" if vb else ""),
         "LIGHT AND COLOUR: " + (CH.get("light") or "") + ("" if CH.get("light") else "") + ("" if CH.get("light") else ("cold icy blue, steel grey and white, with one single warm ember-orange light (lantern, candle or stove glow) "
                                 "as the focal point; soft volumetric light, deep shadows." if snow else
                                 "moody cinematic light with one warm focal light source, deep shadows.")),
         "OBJECTS: only objects that really existed in that year and place, each at its true real-life size; a thermometer is small and "
         "hangs on a wall; animals have correct anatomy and natural proportions.",
         "CAMERA: cinematic 16:9 film still, one clear main subject, rule of thirds, strong depth with foreground and background, sharp focus on the subject.",
         ("STYLE: cinematic stop-motion film still of a detailed handmade miniature set, real snow and frost, shallow depth of field, "
          "film grain, historically accurate, grim and serious mood." if pup else
          "STYLE: " + _medium(job, b) + ", historically accurate, documentary realism, detailed textures.")]
    return "\n".join(L)


def prompt_for(job, story, b):
    return detailed(job, story, b)


EXTRA_SHOT = ["A different shot of the same moment: a close detail (hands, tools, objects, textures) of: ",
              "A different shot of the same moment: a wide establishing view of the surroundings of: ",
              "A different shot of the same moment, seen from another angle: ",
              "A different shot of the same moment: a low angle looking up, strong foreground element, of: ",
              "A different shot of the same moment: a high angle looking down on the whole scene of: ",
              "A different shot of the same moment: an over-the-shoulder view from behind one figure of: ",
              "A different shot of the same moment: a quiet still-life of the key object, nobody in frame, from: "]


def prompt_k(job, story, i, k=1):
    """k=1 ana gorsel, k>=2 ayni anin farkli cekimi (yakin detay / genis plan / baska aci)."""
    b = story["beats"][i]
    return detailed(job, story, b, EXTRA_SHOT[(i * 3 + k) % len(EXTRA_SHOT)] if k > 1 else "")


def frame_k(path):
    """'.../b012_2.jpg' -> (12, 2); '.../b012.jpg' -> (12, 1); arsiv '_a' -> (12, 0)"""
    n = os.path.basename(path)[1:-4]
    if n.endswith("_a"):
        return int(n[:-2]), 0
    p = n.split("_")
    return int(p[0]), int(p[1]) if len(p) > 1 else 1


def extras(job, story):
    """Ek gorseller (bNNN_2.jpg, _3...): her gorsel tek cekim, ~2-4 sn ekranda; ayni gorsel tekrar kullanilmaz."""
    timing = jload(os.path.join(job, "timing.json"))
    if not timing:
        return []
    rc = variety.recipe(job)
    out = []
    for i, dur in enumerate(variety.beat_durations(timing, len(story["beats"]))):
        need = variety.frames_needed(dur, rc)
        for k in range(2, need + 1):
            out.append((i, k))
    return out


def make(job, story):
    d = os.path.join(job, "img"); os.makedirs(d, exist_ok=True)
    beats = story["beats"]
    want = [(i, 1) for i in range(len(beats))] + extras(job, story)
    name = lambda i, k: os.path.join(d, f"b{i:03d}.jpg" if k == 1 else f"b{i:03d}_{k}.jpg")
    todo = [(i, k) for i, k in want if not os.path.exists(name(i, k))]
    log(f"gorseller: {len(want) - len(todo)}/{len(want)} hazir, {len(todo)} uretilecek")
    for n, (i, k) in enumerate(todo):
        prompt = prompt_k(job, story, i, k)
        out = name(i, k)
        for a in range(4):
            try:
                cf(prompt, out); break
            except QuotaDone as e:
                log("Cloudflare gunluk kota doldu, yarin (UTC) devam edilecek:", e)
                raise
            except Exception as e:
                log(f"gorsel {i} deneme {a + 1}: {str(e)[:150]}"); time.sleep(8 * (a + 1))
        else:
            raise RuntimeError(f"gorsel {i} uretilemedi")
        nf = soften_faces(out)
        if (n + 1) % 10 == 0 or nf:
            log(f"gorsel {n + 1}/{len(todo)}" + (f" ({nf} yuz yumusatildi)" if nf else ""))
    return d


if __name__ == "__main__":
    make(sys.argv[1], jload(os.path.join(sys.argv[1], "story.json")))
