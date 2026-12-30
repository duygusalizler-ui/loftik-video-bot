"""Bitirme: ses miksi (anlatim + tek parca CC-BY muzik ducking + ruzgar) -> final.mp4 (-14 LUFS), kapak, altyazi, YouTube metni.
Cikti: <is>/final.mp4, thumbnail.jpg, subtitles_en.srt, meta.json, youtube.txt"""
import json, os, random, re, subprocess, sys, urllib.request
from common import CH, DATA, E, jload, jsave, log

TRACKS = ["Winter Reflections", "Long Note Four", "Frozen Star", "Lost Frontier", "Eternal Hope", "Heartwarming", "Sad Trio"]


def run(*a):
    subprocess.run(list(a), check=True)


def dur(p):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p], capture_output=True, text=True).stdout)


def music(job, seed):
    hist = jload(os.path.join(DATA, "music.json"), [])
    tracks = CH.get("music_tracks") or TRACKS
    pool = [t for t in tracks if t not in hist[-2:]] or tracks
    for name in random.Random(seed).sample(pool, len(pool)):
        dst = os.path.join(job, "music.mp3")
        try:
            urllib.request.urlretrieve("https://incompetech.com/music/royalty-free/mp3-royaltyfree/" + name.replace(" ", "%20") + ".mp3", dst)
            if os.path.getsize(dst) > 200000:
                jsave(os.path.join(DATA, "music.json"), (hist + [name])[-10:])
                return dst, name
        except Exception as e:
            log("muzik indirilemedi:", name, e)
    return None, None


def ts(t):
    ms = int(round(t * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def srt(beats, ranges):
    out, k = [], 1
    for b, (t0, t1) in zip(beats, ranges):
        words = b["text"].split()
        groups, cur = [], []
        for w in words:
            cur.append(w)
            if len(" ".join(cur)) > 70 or re.search(r"[.!?;:]$", w):
                groups.append(cur); cur = []
        if cur:
            groups.append(cur)
        n = sum(len(g) for g in groups) or 1
        t = t0
        span = max(0.5, t1 - t0 - 0.2)
        for g in groups:
            d = span * len(g) / n
            txt = " ".join(g)
            if len(txt) > 42:
                sp = txt.rfind(" ", 0, len(txt) // 2 + 6)
                txt = txt[:sp] + "\n" + txt[sp + 1:] if sp > 0 else txt
            out.append(f"{k}\n{ts(t)} --> {ts(t + d)}\n{txt}\n"); k += 1; t += d
    return "\n".join(out)


def thumbnail(job, story, idx=1, hook=None, scene=None):
    """Kapak: ozel sahne (Cloudflare) + buyuk yazi. idx 1 = yuklenen kapak; 2-3 = YouTube 'Test ve Karsilastir' icin alternatifler.
    Uretilemezse videodan bir sahne kullanilir."""
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    import images
    beats = story["beats"]
    scene = scene or beats[0]["scene"]
    p = os.path.join(job, "thumb_bg.jpg" if idx == 1 else f"thumb_bg{idx}.jpg")
    if os.path.exists(p):  # yarim/bozuk kalmis dosya (disk dolu, kesilen indirme): sil, yeniden uret
        try:
            Image.open(p).verify()
        except Exception:
            log("bozuk kapak gorseli siliniyor:", os.path.basename(p)); os.remove(p)
    if not os.path.exists(p):
        try:
            vb = images.bible(job, story).get("bible", "")
            images.cf(images.style_for(job) + (f"[Visual identity: {vb}] " if vb else "") + "dramatic close cinematic shot for a documentary thumbnail, " + scene
                      + ", strong contrast, subject on the right third, empty dark space on the left", p, 1344, 768)
            images.soften_faces(p)
        except Exception as e:
            log("kapak gorseli uretilemedi, videodan sahne kullaniliyor:", e)
            p = os.path.join(job, "img", f"b{min(len(beats) - 1, (idx - 1) * len(beats) // 3):03d}.jpg")
    try:
        im = Image.open(p).convert("RGB").resize((1280, 720))
    except Exception:
        log("kapak gorseli acilamadi, videodan sahne kullaniliyor:", os.path.basename(p))
        im = Image.open(os.path.join(job, "img", f"b{min(len(beats) - 1, (idx - 1) * len(beats) // 3):03d}.jpg")).convert("RGB").resize((1280, 720))
    dark = Image.new("RGB", im.size, (5, 10, 18))
    mask = Image.linear_gradient("L").rotate(90).resize(im.size)  # soldan saga koyuluk
    im = Image.composite(im, dark, mask.point(lambda v: min(255, int(v * 1.6))))
    d = ImageDraw.Draw(im)
    words = (hook or story.get("thumb_hook") or story["title"]).upper().split()
    lines, cur = [], ""
    f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 120)
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) > 640 and cur:
            lines.append(cur); cur = w
        else:
            cur = t
    lines.append(cur)
    size = 120 if len(lines) <= 3 else 96
    f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)
    y = 360 - len(lines) * size * 0.55
    for i, ln in enumerate(lines):
        col = (255, 196, 64) if i == len(lines) - 1 else (245, 248, 252)
        d.text((60, y), ln, font=f, fill=col, stroke_width=8, stroke_fill=(5, 8, 14))
        y += size * 1.08
    out = os.path.join(job, "thumbnail.jpg" if idx == 1 else f"thumbnail_{idx}.jpg")
    im.save(out, quality=92)
    return out


def variants(job, story):
    """Test ve Karsilastir icin 3 baslik (metin) + tek kapak. Basliklar arastirma ajaninin dogrulanmis adaylarindan."""
    res = jload(os.path.join(job, "research.json"), {}) or {}
    titles = [story["title"]] + [c["title"] for c in res.get("candidates", []) if c.get("title") and c["title"] != story["title"]]
    if story.get("title_alt") and story["title_alt"] not in titles:
        titles.insert(1, story["title_alt"])
    hooks = [story.get("thumb_hook")] + [c.get("thumb_hook") for c in res.get("candidates", []) if c.get("thumb_hook")]
    hooks = [h for i, h in enumerate(hooks) if h and h not in hooks[:i]]
    thumbs = [os.path.join(job, "thumbnail.jpg")]  # tek kapak: fazladan kapak uretilmez (depolama/kredi)
    return titles[:3], thumbs


def make(job, story, timing):
    final = os.path.join(job, "final.mp4")
    beats, ranges = story["beats"], timing["beats"]
    from common import drop_bad_media
    drop_bad_media(final)
    if not os.path.exists(final):
        video, voice = os.path.join(job, "video.mp4"), os.path.join(job, "voice.wav")
        T = dur(video)
        mus, name = music(job, story["title"])
        story["_music"] = name
        wind = f"anoisesrc=color=brown:amplitude=0.5:seed=7:duration={T:.2f}"
        try:
            import sfx
            fx = sfx.make(job, story, timing, T)
        except Exception as e:
            log("ses efektleri atlandi:", str(e)[:200]); fx = None
        ins = ["-i", video, "-i", voice, "-f", "lavfi", "-i", wind]
        flt = f"[2:a]lowpass=f=650,highpass=f=60,tremolo=f=0.15:d=0.6,volume={0.10 if fx else 0.18}[w];"
        mix = ["[v]", "[w]"]
        if mus:
            ins += ["-i", mus]
            flt += (f"[3:a]aloop=loop=-1:size=2e9,atrim=0:{T:.2f},asetpts=N/SR/TB,volume=-17dB,afade=t=in:d=2,afade=t=out:st={T - 4:.2f}:d=4[m];"
                    f"[1:a]apad=whole_dur={T:.2f},asplit=3[v][sc][sc2];[m][sc]sidechaincompress=threshold=0.03:ratio=4:attack=20:release=400[md];")
            mix.append("[md]")
        else:
            flt += f"[1:a]apad=whole_dur={T:.2f},asplit=2[v][sc2];"
        if fx:
            ins += ["-i", fx]
            flt += (f"[{4 if mus else 3}:a]apad=whole_dur={T:.2f},atrim=0:{T:.2f}[fx0];"
                    f"[fx0][sc2]sidechaincompress=threshold=0.05:ratio=2.5:attack=30:release=500[fx];")
            mix.append("[fx]")
        else:
            flt += "[sc2]anullsink;"
        flt += f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]"
        run("ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", flt, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", final + ".part.mp4")
        os.replace(final + ".part.mp4", final)  # yarim final.mp4 kalmasin
        jsave(os.path.join(job, "story.json"), story)
    open(os.path.join(job, "subtitles_en.srt"), "w", encoding="utf-8").write(srt(beats, ranges))
    thumb = thumbnail(job, story)
    chapters = []
    for b, (t0, _) in zip(beats, ranges):
        if b.get("card"):
            t = 0 if not chapters else t0
            chapters.append(f"{int(t // 60)}:{int(t % 60):02d} {b['card']['title']}")
    desc = [story.get("description", "").strip(), ""] + ([f"Follow us on Facebook: {CH['facebook_url']}", ""] if CH.get("facebook_url") else []) + ["Chapters", *chapters, "", "Sources", *[f"- {s}" for s in story.get("sources", [])], "",
            CH.get("disclosure") or ("Illustrations are AI-generated reconstructions based on historical records; the events, places and dates are real. "
            "Narration uses a synthetic voice.")]
    if story.get("_music"):
        desc += ["", f"Music: \"{story['_music']}\" by Kevin MacLeod (incompetech.com), licensed under Creative Commons: By Attribution 4.0",
                 "https://creativecommons.org/licenses/by/4.0/"]
    import archival
    if archival.description_lines(job):
        desc += ["", archival.description_lines(job)]
    meta = {"title": story["title"][:100], "title_alt": story.get("title_alt", ""), "description": "\n".join(desc)[:4900],
            "tags": story.get("tags", [])[:30], "pinned_comment": story.get("pinned_comment", ""), "thumbnail": thumb,
            "srt": os.path.join(job, "subtitles_en.srt"), "video": final, "minutes": round(dur(final) / 60, 1)}
    jsave(os.path.join(job, "meta.json"), meta)
    titles, thumbs = variants(job, story)
    meta["test_titles"], meta["test_thumbnails"] = titles, thumbs
    jsave(os.path.join(job, "meta.json"), meta)
    open(os.path.join(job, "youtube.txt"), "w", encoding="utf-8").write(
        "TEST & COMPARE (Studio > video > Test ve Karsilastir):\n" + "\n".join(f"  TITLE {chr(65 + i)}: {t}" for i, t in enumerate(titles))
        + "\n" + "\n".join(f"  THUMBNAIL {chr(65 + i)}: {os.path.basename(t)}" for i, t in enumerate(thumbs)) + "\n\n"
        f"TITLE: {meta['title']}\nTITLE B: {meta['title_alt']}\n\n{meta['description']}\n\nTAGS: {', '.join(meta['tags'])}\n\n"
        f"PINNED COMMENT: {meta['pinned_comment']}\n")
    log(f"bitti: {meta['minutes']} dk, {final}")
    return meta


if __name__ == "__main__":
    j = sys.argv[1]
    make(j, jload(os.path.join(j, "story.json")), jload(os.path.join(j, "timing.json")))
