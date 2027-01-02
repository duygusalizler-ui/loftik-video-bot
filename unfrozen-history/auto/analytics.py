"""Kanal analizi (YouTube Analytics API, kanalin kendi izniyle): her video icin izlenme, izlenme suresi, videonun yuzde kaci izlendi,
ortalama izleme suresi, abone kazanci, begeni/yorum. Arastirma ajani bunlarla ogrenir (sadece tiklanmaya degil, izlenip bitirilmeye gore).
Izin yoksa bos liste doner; ajan herkese acik izlenmelerle devam eder."""
import datetime as dt
from common import E, log


def creds():
    from google.oauth2.credentials import Credentials
    return Credentials(None, refresh_token=E("YT_REFRESH_TOKEN"), token_uri="https://oauth2.googleapis.com/token",
                       client_id=E("YT_CLIENT_ID"), client_secret=E("YT_CLIENT_SECRET"))


def videos(days=365, limit=40):
    if not (E("YT_REFRESH_TOKEN") and E("YT_CLIENT_ID")):
        return []
    try:
        from googleapiclient.discovery import build
        c = creds()
        ya = build("youtubeAnalytics", "v2", credentials=c, cache_discovery=False)
        end = dt.date.today(); start = end - dt.timedelta(days=days)
        r = ya.reports().query(ids="channel==MINE", startDate=str(start), endDate=str(end), dimensions="video",
                               metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes,comments",
                               sort="-views", maxResults=limit).execute()
        rows = r.get("rows", [])
        if not rows:
            return []
        yt = build("youtube", "v3", credentials=c, cache_discovery=False)
        ids = [x[0] for x in rows]
        titles = {}
        for i in range(0, len(ids), 50):
            for it in yt.videos().list(part="snippet,contentDetails", id=",".join(ids[i:i + 50])).execute().get("items", []):
                titles[it["id"]] = (it["snippet"]["title"], it["contentDetails"].get("duration", ""))
        out = []
        for vid, views, mins, avd, avp, subs, likes, com in rows:
            t, d = titles.get(vid, ("?", ""))
            out.append({"id": vid, "title": t, "length": d, "views": int(views), "minutes_watched": int(mins), "avg_view_sec": int(avd),
                        "avg_view_pct": round(float(avp), 1), "subs_gained": int(subs), "likes": int(likes), "comments": int(com)})
        return out
    except Exception as e:
        log("kanal analizi alinamadi (izin/anahtar):", str(e)[:200])
        return []


def fmt(rows, n=25):
    return "\n".join(f"- {r['title']} | {r['views']} views | watched {r['avg_view_pct']}% (avg {r['avg_view_sec'] // 60}:{r['avg_view_sec'] % 60:02d})"
                     f" | +{r['subs_gained']} subs | {r['likes']} likes | {r['comments']} comments" for r in rows[:n])
