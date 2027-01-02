"""Facebook surumu. FB_MODE (varsayilan 'poster'):
  poster  : TAM uzun video yatay (final.mp4, ek isleme yok) + dikey, yazisiz, hikaye anlatan kapak -> facebook_cover.jpg
            (Facebook yatay uzun videoyu da Reels akisinda oynatiyor; patlayan ornek boyle; fragman yuklenmez)
  vertical: tam uzun videonun dikey (9:16, bulanik dolgulu) hali -> facebook_vertical.mp4 + dikey kapak
  classic : yatay uzun video (final.mp4) + ~55 sn dikey fragman (facebook_reel.mp4)
Metin: facebook.txt"""
import os, re, subprocess, sys
from common import CH, E, jload, log

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
REEL_MAX = float(E("FB_REEL_SEC") or 55)
BRAND = (E("BRAND") or CH.get("name") or "UNFROZEN HISTORY").upper().replace("'", "").replace(":", "")


def hashtags(tags, n=5):
    out = []
    for t in [re.sub(r"[^A-Za-z0-9]", "", CH.get("name", "Unfrozen History"))] + list(tags or []):
        h = re.sub(r"[^A-Za-z0-9]", "", "".join(w[:1].upper() + w[1:] for w in str(t).split()))
        if 3 <= len(h) <= 30 and h.lower() not in {o.lower() for o in out}:
            out.append(h)
        if len(out) >= n:
            break
    return " ".join("#" + h for h in out)


def reel(job, story, timing):
    """Ilk cumlelerden ~55 sn dikey fragman: ustte/altta bulanik dolgu, ortada 16:9 video, sonda 'tamami sayfamizda'."""
    src, out = os.path.join(job, "final.mp4"), os.path.join(job, "facebook_reel.mp4")
    if os.path.exists(out):
        return out
    end = 0.0
    for b, (t0, t1) in zip(story["beats"], timing["beats"]):
        if t1 + 0.4 > REEL_MAX:
            break
        if re.search(r"[.!?]\"?$", b["text"].strip()):
            end = t1 + 0.4
    end = end if end >= 20 else REEL_MAX
    f0 = max(0.0, end - 4.5)
    vf = (f"[0:v]split=2[a][b];[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:2,eq=brightness=-0.12[bg];"
          f"[b]scale=1080:-2[fg];[bg][fg]overlay=0:(H-h)/2,"
          f"drawtext=fontfile={FONT}:text='FULL STORY ON OUR PAGE':fontsize=64:fontcolor=0xFFC440:borderw=6:bordercolor=0x05080E:"
          f"x=(w-tw)/2:y=h*0.76:enable='gte(t,{f0:.2f})',"
          f"drawtext=fontfile={FONT}:text='{BRAND}':fontsize=52:fontcolor=white:borderw=5:bordercolor=0x05080E:"
          f"x=(w-tw)/2:y=h*0.17[v]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-t", f"{end:.2f}", "-i", src, "-filter_complex", vf, "-map", "[v]", "-map", "0:a",
                    "-af", f"afade=t=out:st={end - 1.2:.2f}:d=1.2", "-c:v", "libx264", "-preset", E("X264_PRESET") or "veryfast",
                    "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out], check=True)
    log(f"facebook reels: {end:.0f} sn")
    return out


MODE = (E("FB_MODE") or CH.get("facebook_mode") or "poster").lower()

COVER = """You are the art director of a documentary page on Facebook. Design ONE vertical cover picture (9:16) that tells the whole
story in a single frozen moment, like a movie poster without text: a dramatic, true moment from the story. Put the story's KEY OBJECT
(the thing the conflict turns on: e.g. the last sack of flour, a cracked rudder, a secret prototype on a desk, a diary page) large and
sharp in the center foreground, with the people reacting around it, so viewers instantly ask "what happened here?". Use only true facts below. People are seen from behind, in silhouette
or with faces hidden (hood, shadow, distance). No text, no letters. Return ONLY JSON: {{"scene": "detailed visual description, max 70 words"}}
TITLE: {title}
FACTS:
{facts}"""


def vertical(job):
    """Tam uzun videonun dikey hali: ortada 16:9 video, ust/alt bulanik dolgu, ustte kanal adi. Ses kopyalanir (yeniden kodlanmaz)."""
    src, out = os.path.join(job, "final.mp4"), os.path.join(job, "facebook_vertical.mp4")
    if os.path.exists(out):
        return out
    vf = ("[0:v]split=2[a][b];[a]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,boxblur=10:2,scale=1080:1920,"
          "eq=brightness=-0.14[bg];[b]scale=1080:-2[fg];[bg][fg]overlay=0:(H-h)/2,"
          f"drawtext=fontfile={FONT}:text='{BRAND}':fontsize=54:fontcolor=white:borderw=5:bordercolor=0x05080E:x=(w-tw)/2:y=h*0.13[v]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-filter_complex", vf, "-map", "[v]", "-map", "0:a", "-c:v", "libx264",
                    "-preset", E("X264_PRESET") or "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "copy",
                    "-movflags", "+faststart", out + ".part.mp4"], check=True)
    os.replace(out + ".part.mp4", out)
    log("facebook dikey tam video hazir")
    return out


def cover(job, story):
    out = os.path.join(job, "facebook_cover.jpg")
    if os.path.exists(out):
        return out
    import images
    from common import gemini
    facts = "\n".join(f"- {f}" for f in (story.get("facts") or [])[:25]) or "\n".join(f"- {b['text']}" for b in story["beats"][:20])
    sc = gemini(COVER.format(title=story.get("title", ""), facts=facts), "Design it now.", temperature=0.7).get("scene") \
        or story["beats"][0]["scene"]
    vb = images.bible(job, story).get("bible", "")
    images.cf(images.style_for(job) + (f"[Visual identity: {vb}] " if vb else "") + "vertical movie-poster composition, " + str(sc), out, 768, 1344)
    images.soften_faces(out)
    log("facebook dikey kapak hazir")
    return out


def make(job, story, timing, meta):
    tags = hashtags(story.get("tags"))
    music = (f"Music: \"{story['_music']}\" by Kevin MacLeod (incompetech.com), licensed under CC BY 4.0") if story.get("_music") else ""
    disclosure = CH.get("disclosure") or ("Illustrations are AI-generated reconstructions based on historical records; the events, places and dates are real. "
                                          "Narration uses a synthetic voice.")
    long_desc = "\n".join(x for x in [
        story.get("description", "").strip(), "",
        CH.get("follow_line") or "Follow the page for a new true winter survival story every week.",
        (f"Watch all episodes on YouTube: {CH['youtube_url']}" if CH.get("youtube_url") else None), "",
        "Sources:", *[f"- {s}" for s in story.get("sources", [])], "",
        disclosure, music, (__import__("archival").description_lines(job) or None), "", tags] if x is not None)
    hook = (story.get("description") or story["title"]).strip().split("\n")[0]
    reel_desc = f"{hook}\n\nWatch the full {round(meta.get('minutes') or 20)}-minute story on our page.\n\n{disclosure}\n{music}\n\n{tags}".replace("\n\n\n", "\n\n")
    rp = None
    if MODE in ("vertical", "poster"):
        vp = vertical(job) if MODE == "vertical" else os.path.join(job, "final.mp4")
        cv = None
        try:
            cv = cover(job, story)
        except Exception as e:
            log("facebook kapagi yapilamadi (YouTube kapagi kullanilacak):", str(e)[:150])
        txt = (f"===== 1) UZUN VIDEO  (dosya: {os.path.basename(vp)}, kapak: {os.path.basename(cv) if cv else 'thumbnail.jpg'}) =====\n\n"
               f"TITLE: {story['title'][:250]}\n\n{long_desc}\n\nFIRST COMMENT: {story.get('pinned_comment', '')}\n")
        open(os.path.join(job, "facebook.txt"), "w", encoding="utf-8").write(txt)
        log("facebook metni hazir (dikey tam video)")
        return vp
    try:
        rp = reel(job, story, timing)
    except Exception as e:
        log("facebook reels yapilamadi (uzun video yine hazir):", e)
    txt = (f"===== 1) UZUN VIDEO  (dosya: final.mp4, kapak: thumbnail.jpg) =====\n\nTITLE: {story['title'][:250]}\n\n{long_desc}\n\n"
           f"FIRST COMMENT: {story.get('pinned_comment', '')}\n\n"
           f"===== 2) REELS  (dosya: facebook_reel.mp4) =====\n\n{reel_desc if rp else '(Reels bu sefer olusmadi)'}\n")
    open(os.path.join(job, "facebook.txt"), "w", encoding="utf-8").write(txt)
    log("facebook metni hazir")
    return rp


if __name__ == "__main__":
    j = sys.argv[1]
    make(j, jload(os.path.join(j, "story.json")), jload(os.path.join(j, "timing.json")), jload(os.path.join(j, "meta.json"), {}))
