"""YouTube yukleme: video + kapak + altyazi. Mod (.env PUBLISH_MODE):
  schedule (varsayilan) = gizli yuklenir, siradaki yayin saatine planlanir (en az MIN_LEAD_H saat sonra) -> arada izleyip durdurabilirsin
  private = sadece gizli yukler, yayini sen acarsin ; public = hemen yayinlar
Gereken .env: YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN (get_token.py ile alinir)."""
import datetime as dt, os, sys
from zoneinfo import ZoneInfo
from common import CH, E, jload, jsave, log, telegram

DAYS = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5, "SUN": 6}


def service():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    c = Credentials(None, refresh_token=E("YT_REFRESH_TOKEN"), token_uri="https://oauth2.googleapis.com/token",
                    client_id=E("YT_CLIENT_ID"), client_secret=E("YT_CLIENT_SECRET"))
    return build("youtube", "v3", credentials=c, cache_discovery=False)


def next_slot():
    tz = ZoneInfo(E("PUBLISH_TZ") or "Europe/Istanbul")
    now = dt.datetime.now(tz)
    lead = dt.timedelta(hours=float(E("MIN_LEAD_H") or 20))
    slots = []
    for s in (E("PUBLISH_SLOTS") or "TUE 22:00,FRI 22:00").split(","):
        d, hm = s.strip().split()
        h, m = map(int, hm.split(":"))
        for k in range(0, 15):
            day = now + dt.timedelta(days=k)
            if day.weekday() == DAYS[d.upper()[:3]]:
                cand = day.replace(hour=h, minute=m, second=0, microsecond=0)
                if cand >= now + lead:
                    slots.append(cand); break
    return min(slots)


def make(job, meta, when_ts=None):
    done = os.path.join(job, "uploaded.json")
    if os.path.exists(done):
        return jload(done)
    if not (E("YT_REFRESH_TOKEN") and E("YT_CLIENT_ID")):
        log("YouTube anahtarlari yok: video yuklenmedi (sunucuda hazir bekliyor)")
        telegram(f"{CH.get('name', 'Unfrozen')}: video hazir ama YouTube anahtari yok, yuklenmedi.\n{meta['title']}")
        return None
    from googleapiclient.http import MediaFileUpload
    yt = service()
    mode = (E("PUBLISH_MODE") or "schedule").lower()
    status = {"privacyStatus": "public" if mode == "public" else "private", "selfDeclaredMadeForKids": False,
              "containsSyntheticMedia": (E("SYNTHETIC_MEDIA") or "false").lower() == "true"}
    when = None
    if mode == "schedule":
        when = dt.datetime.fromtimestamp(when_ts, ZoneInfo(E("PUBLISH_TZ") or "Europe/Istanbul")) if when_ts else next_slot()
        status["publishAt"] = when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    body = {"snippet": {"title": meta["title"], "description": meta["description"], "tags": meta["tags"], "categoryId": str(CH.get("youtube_category", "27")),
                        "defaultLanguage": CH.get("language", "en"), "defaultAudioLanguage": CH.get("language", "en")}, "status": status}
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(meta["video"], chunksize=8 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        st, resp = req.next_chunk()
        if st:
            log(f"yukleniyor %{int(st.progress() * 100)}")
    vid = resp["id"]
    for what, fn in (("kapak", lambda: yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(meta["thumbnail"])).execute()),
                     ("altyazi", lambda: yt.captions().insert(part="snippet", body={"snippet": {"videoId": vid, "language": CH.get("language", "en"), "name": "Subtitles"}},
                                                               media_body=MediaFileUpload(meta["srt"], mimetype="application/octet-stream")).execute())):
        try:
            fn()
        except Exception as e:
            log(f"{what} eklenemedi:", str(e)[:200])
    info = {"id": vid, "url": f"https://youtu.be/{vid}", "mode": mode, "publish_at": when.isoformat() if when else None}
    jsave(done, info)
    msg = f"{CH.get('name', 'Unfrozen')} yeni video yüklendi: {meta['title']}\n{info['url']}\n" + (
        f"Yayın: {when.strftime('%d.%m %H:%M')} (o saate kadar gizli; durdurmak için YouTube Studio'dan planlamayı kaldır)" if when else f"Durum: {status['privacyStatus']}")
    telegram(msg)
    log(msg)
    return info


if __name__ == "__main__":
    j = sys.argv[1]
    make(j, jload(os.path.join(j, "meta.json")))
