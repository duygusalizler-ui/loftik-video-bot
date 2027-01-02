"""Facebook Sayfasina otomatik yukleme (Meta Graph API): uzun video + dikey Reels, ikisi de belirlenen saate planli.
Gereken .env (kanal onekiyle de olur, or. UNFROZEN_FB_PAGE_ID): FB_PAGE_ID, FB_PAGE_TOKEN (sayfa erisim anahtari, suresiz olan).
Anahtar yoksa sessizce atlanir; dosyalar (facebook.txt, final.mp4, facebook_reel.mp4) elle yuklemek icin hazir kalir."""
import os, re, sys, time
from common import CH, E, jload, jsave, log, telegram

V = E("FB_GRAPH_VERSION") or "v21.0"


def _post(url, data=None, files=None, headers=None, timeout=600):
    import requests
    for a in range(4):
        try:
            r = requests.post(url, data=data, files=files, headers=headers, timeout=timeout)
            if r.status_code >= 500:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
            j = r.json()
            if "error" in j:
                raise RuntimeError(f"Facebook hatasi: {j['error'].get('message', '')[:300]}")
            return j
        except RuntimeError as e:
            if "Facebook hatasi" in str(e) or a == 3:
                raise
            log("facebook tekrar deneniyor:", str(e)[:150]); time.sleep(15 * (a + 1))


def _texts(job):
    t = open(os.path.join(job, "facebook.txt"), encoding="utf-8").read()
    long_part, _, reel_part = t.partition("===== 2)")
    title = re.search(r"TITLE: (.*)", long_part).group(1).strip()
    body = long_part.split("\n", 1)[1]
    desc = body.split("TITLE:", 1)[1].split("\n", 1)[1].split("FIRST COMMENT:")[0].strip()
    reel = reel_part.split("=====", 1)[1].strip() if "=====" in reel_part else ""
    return title, desc, reel


def upload_long(page, tok, path, title, desc, when, thumb=None):
    size = os.path.getsize(path)
    url = f"https://graph-video.facebook.com/{V}/{page}/videos"
    s = _post(url, {"upload_phase": "start", "file_size": size, "access_token": tok})
    sid, vid, start, end = s["upload_session_id"], s["video_id"], int(s["start_offset"]), int(s["end_offset"])
    with open(path, "rb") as f:
        while start < end:
            f.seek(start)
            chunk = f.read(end - start)
            r = _post(url, {"upload_phase": "transfer", "upload_session_id": sid, "start_offset": start, "access_token": tok},
                      files={"video_file_chunk": ("chunk", chunk, "application/octet-stream")})
            start, end = int(r["start_offset"]), int(r["end_offset"])
            log(f"facebook video %{int(start * 100 / size)}")
    data = {"upload_phase": "finish", "upload_session_id": sid, "title": title[:250], "description": desc, "access_token": tok}
    if when:
        data.update(published="false", scheduled_publish_time=int(when))
    _post(url, data)
    if thumb and os.path.exists(thumb):
        try:
            with open(thumb, "rb") as f:
                _post(f"https://graph.facebook.com/{V}/{vid}/thumbnails", {"is_preferred": "true", "access_token": tok},
                      files={"source": ("thumb.jpg", f, "image/jpeg")})
        except Exception as e:
            log("facebook kapak eklenemedi:", str(e)[:150])
    return vid


def upload_reel(page, tok, path, desc, when):
    s = _post(f"https://graph.facebook.com/{V}/{page}/video_reels", {"upload_phase": "start", "access_token": tok})
    vid = s["video_id"]
    with open(path, "rb") as f:
        _post(s.get("upload_url") or f"https://rupload.facebook.com/video-upload/{V}/{vid}", data=f.read(),
              headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(os.path.getsize(path))})
    data = {"upload_phase": "finish", "video_id": vid, "description": desc, "access_token": tok}
    data.update({"video_state": "SCHEDULED", "scheduled_publish_time": int(when)} if when else {"video_state": "PUBLISHED"})
    _post(f"https://graph.facebook.com/{V}/{page}/video_reels", data)
    return vid


def make(job, when_ts=None):
    """when_ts: yayin zamani (unix). Reels uzun videodan 1 saat once yayinlanir (izleyiciyi uzun videoya hazirlar)."""
    done = os.path.join(job, "facebook_uploaded.json")
    st = jload(done, {})
    page, tok = E("FB_PAGE_ID"), E("FB_PAGE_TOKEN")
    if not (page and tok):
        log("Facebook anahtarlari yok: elle yukleme icin dosyalar hazir (facebook.txt)")
        return None
    if not os.path.exists(os.path.join(job, "facebook.txt")):
        return None
    title, desc, reel = _texts(job)
    if when_ts and when_ts < time.time() + 20 * 60:
        when_ts = None  # cok yakin/gecmis saat planlanamaz -> hemen yayin
    if "video" not in st:
        vp = os.path.join(job, "facebook_vertical.mp4")
        vp = vp if os.path.exists(vp) else os.path.join(job, "final.mp4")
        th = os.path.join(job, "facebook_cover.jpg")
        th = th if os.path.exists(th) else os.path.join(job, "thumbnail.jpg")
        st["video"] = upload_long(page, tok, vp, title, desc, when_ts, th)
        jsave(done, st); log("facebook uzun video yuklendi:", st["video"])
    rp = os.path.join(job, "facebook_reel.mp4")
    if "reel" not in st and os.path.exists(rp) and reel:
        try:
            rw = when_ts - 3600 if when_ts and when_ts - 3600 > time.time() + 20 * 60 else when_ts
            st["reel"] = upload_reel(page, tok, rp, reel, rw)
            jsave(done, st); log("facebook reels yuklendi:", st["reel"])
        except Exception as e:
            log("facebook reels yuklenemedi (uzun video yuklu):", str(e)[:200])
    telegram(f"{CH.get('name', 'Unfrozen')}: Facebook'a yuklendi/planlandi: {title}")
    return st


if __name__ == "__main__":
    make(sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else None)
