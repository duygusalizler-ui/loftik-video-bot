"""Planli (henuz yayina girmemis) videolari yayindan cek: YouTube'da planlama kaldirilir, video GIZLI kalir; Facebook'ta planli
video/reel yayina girmeyecek sekilde taslaga alinir. Is klasorune hidden.json yazilir (yorum ve haftalik gonderi o videoyu atlar).
Kullanim: CHANNEL=<kanal> python hide.py            (o kanalin yayina girmemis tum videolari)
          CHANNEL=<kanal> python hide.py <is_klasoru>"""
import datetime as dt, glob, os, sys, time
from common import CH, DATA, E, jload, jsave, log

V = E("FB_GRAPH_VERSION") or "v21.0"


def future(job):
    up = jload(os.path.join(job, "uploaded.json")) or {}
    pa = up.get("publish_at")
    return bool(up) and (not pa or dt.datetime.fromisoformat(pa.replace("Z", "+00:00")).timestamp() > time.time())


def youtube(job):
    up = jload(os.path.join(job, "uploaded.json")) or {}
    if not up.get("id"):
        return "youtube kaydi yok"
    import upload
    yt = upload.service()
    v = yt.videos().list(part="status", id=up["id"]).execute().get("items", [])
    if not v:
        return "youtube'da video bulunamadi"
    st = v[0]["status"]
    body = {"id": up["id"], "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": st.get("selfDeclaredMadeForKids", False),
                                       "embeddable": st.get("embeddable", True), "license": st.get("license", "youtube"),
                                       "publicStatsViewable": st.get("publicStatsViewable", True)}}
    if "containsSyntheticMedia" in st:
        body["status"]["containsSyntheticMedia"] = st["containsSyntheticMedia"]
    # planli videoda publishAt sadece "private" iken durur: once "unlisted" (planlama silinir), hemen ardindan tekrar "private"
    body["status"]["privacyStatus"] = "unlisted"
    yt.videos().update(part="status", body=body).execute()
    body["status"]["privacyStatus"] = "private"
    yt.videos().update(part="status", body=body).execute()
    chk = yt.videos().list(part="status", id=up["id"]).execute()["items"][0]["status"]
    return f"youtube {up['id']}: {chk.get('privacyStatus')}" + (" (planlama HALA VAR!)" if chk.get("publishAt") else ", planlama kaldirildi")


def facebook(job):
    import requests
    fb = jload(os.path.join(job, "facebook_uploaded.json")) or {}
    tok = E("FB_PAGE_TOKEN")
    if not fb or not tok:
        return ["facebook kaydi yok"]
    out = []
    for kind in ("video", "reel"):
        vid = fb.get(kind)
        if not vid:
            continue
        tried = []
        far = int(time.time() + int(E("HIDE_DAYS") or 28) * 86400)  # planlamayi kaldirmanin API yolu yok: ~4 hafta sonraya ertelenir (sonra Business Suite'ten silinebilir)
        for data in ({"published": "false", "scheduled_publish_time": far}, {"scheduled_publish_time": far}, {"video_state": "DRAFT"}):
            r = requests.post(f"https://graph.facebook.com/{V}/{vid}", data={**data, "access_token": tok}, timeout=60).json()
            tried.append(r.get("error", {}).get("message", "ok")[:120])
            if "error" not in r:
                break
        g = requests.get(f"https://graph.facebook.com/{V}/{vid}", params={"fields": "published,scheduled_publish_time", "access_token": tok},
                         timeout=60).json()
        out.append(f"facebook {kind} {vid}: yayinda={g.get('published')} planli={g.get('scheduled_publish_time', '-')} ({' / '.join(tried)})")
    return out


def main():
    jobs = sys.argv[1:] or [j for j in sorted(glob.glob(os.path.join(DATA, "jobs", "*"))) if future(j)]
    if not jobs:
        print(CH.get("name"), ": yayina girmemis planli video yok")
    for j in jobs:
        print("==", CH.get("name"), os.path.basename(j))
        try:
            print("  ", youtube(j))
        except Exception as e:
            print("   youtube HATA:", str(e)[:300])
        try:
            for x in facebook(j):
                print("  ", x)
        except Exception as e:
            print("   facebook HATA:", str(e)[:300])
        jsave(os.path.join(j, "hidden.json"), {"time": time.time()})


if __name__ == "__main__":
    main()
