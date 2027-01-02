"""Topluluk: video yayina girer girmez kanal adina tartisma baslatan bir yorum atar (YouTube commentThreads.insert).
YouTube API yorum sabitlemeye (pin) izin vermiyor: yorum atilinca Telegram/log haber verir, sabitleme Studio'dan tek tikla yapilir.
Fabrika bunu her 15 dakikada bir, uretimden bagimsiz calistirir (factory.py comments)."""
import datetime as dt, os, sys, time
from common import CH, E, jload, jsave, log, telegram


def text_for(story):
    q = (story.get("pinned_comment") or "").strip()
    if not q:
        q = "What would you have done in their place?"
    return f"{q} Tell us in the comments, we read every one. 👇"


def due(job):
    """Yorum zamani geldi mi: video yuklenmis, yorum atilmamis, yayin saati gecmis."""
    up = jload(os.path.join(job, "uploaded.json"))
    if not up or os.path.exists(os.path.join(job, "comment.json")) or os.path.exists(os.path.join(job, "hidden.json")):
        return None
    pa = up.get("publish_at")
    if pa and dt.datetime.fromisoformat(pa).timestamp() > time.time() + 60:
        return None
    return up


def post(job):
    up = due(job)
    if not up:
        return None
    story = jload(os.path.join(job, "story.json"), {})
    import upload
    yt = upload.service()
    body = {"snippet": {"videoId": up["id"], "topLevelComment": {"snippet": {"textOriginal": text_for(story)}}}}
    r = yt.commentThreads().insert(part="snippet", body=body).execute()
    info = {"comment_id": r["id"], "video": up["id"], "time": time.time()}
    jsave(os.path.join(job, "comment.json"), info)
    msg = (f"{CH.get('name', 'Unfrozen')}: yayindaki videoya tartisma yorumu atildi. Sabitlemek icin: YouTube Studio > Yorumlar > "
           f"yorumun yanindaki uc nokta > Sabitle. https://youtu.be/{up['id']}")
    log(msg); telegram(msg)
    return info


if __name__ == "__main__":
    print(post(sys.argv[1]))
