"""Yuklenmis bir videonun aciklamasindaki kaynak listesini (ve istenirse bir cumleyi) duzeltir: YouTube + Facebook + yerel dosyalar.
Kullanim (kanal kodu CHANNEL ile):
  CHANNEL=unseenbyte python fix_sources.py <is_klasoru> --src "Kitap 1" --src "Kitap 2" [--wiki "Makale adi"] [--replace "eski=>yeni"]"""
import argparse, os, re, sys, urllib.parse
from common import CH, E, jload, jsave, log


def rebuild(text, header, sources, replaces):
    lines = text.split("\n")
    out, i = [], 0
    while i < len(lines):
        out.append(lines[i])
        if lines[i].strip().rstrip(":") == header:
            i += 1
            while i < len(lines) and lines[i].startswith("- "):
                i += 1
            out += [f"- {s}" for s in sources]
            continue
        i += 1
    t = "\n".join(out)
    for old, new in replaces:
        t = t.replace(old, new)
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job"); ap.add_argument("--src", action="append", default=[]); ap.add_argument("--wiki")
    ap.add_argument("--replace", action="append", default=[])
    a = ap.parse_args()
    sources = list(a.src)
    if a.wiki:
        sources.append(f"Wikipedia - {a.wiki}: https://{CH.get('language', 'en')}.wikipedia.org/wiki/" + urllib.parse.quote(a.wiki.replace(" ", "_")))
    reps = [tuple(r.split("=>", 1)) for r in a.replace if "=>" in r]
    job = a.job
    st = jload(os.path.join(job, "story.json")); st["sources"] = sources
    for old, new in reps:
        st["description"] = st.get("description", "").replace(old, new)
    jsave(os.path.join(job, "story.json"), st)
    meta = jload(os.path.join(job, "meta.json"))
    meta["description"] = rebuild(meta["description"], "Sources", sources, reps)
    jsave(os.path.join(job, "meta.json"), meta)
    # YouTube
    up = jload(os.path.join(job, "uploaded.json"))
    if up:
        import upload
        yt = upload.service()
        cur = yt.videos().list(part="snippet", id=up["id"]).execute()["items"][0]["snippet"]
        body = {"id": up["id"], "snippet": {"title": cur["title"], "description": meta["description"], "categoryId": cur["categoryId"],
                                            "tags": cur.get("tags", []), "defaultLanguage": cur.get("defaultLanguage", "en"),
                                            "defaultAudioLanguage": cur.get("defaultAudioLanguage", "en")}}
        yt.videos().update(part="snippet", body=body).execute()
        log("YouTube aciklamasi guncellendi:", up["id"])
    # Facebook (uzun video)
    fbp = os.path.join(job, "facebook.txt")
    if os.path.exists(fbp):
        t = rebuild(open(fbp, encoding="utf-8").read(), "Sources", sources, reps)
        open(fbp, "w", encoding="utf-8").write(t)
        fu = jload(os.path.join(job, "facebook_uploaded.json"))
        if fu and fu.get("video") and E("FB_PAGE_TOKEN"):
            import requests, fb_upload
            _, desc, _ = fb_upload._texts(job)
            r = requests.post(f"https://graph.facebook.com/{fb_upload.V}/{fu['video']}", data={"description": desc, "access_token": E("FB_PAGE_TOKEN")}, timeout=60)
            log("Facebook aciklamasi:", "guncellendi" if r.ok else r.text[:200])
    print("TAMAM")


if __name__ == "__main__":
    main()
