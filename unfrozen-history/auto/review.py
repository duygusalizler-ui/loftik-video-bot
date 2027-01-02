"""Hazir olan (yedek) videonun kare tablolarini Telegram'a gonderir: her 3 saniyeden bir kare, ustunde dakika:saniye.
Sorun yoksa bir sey yapmaya gerek yok, video kanalin gununde kendisi yayina girer. Pipeline video hazir olunca otomatik cagirir.
Kullanim: CHANNEL=<kanal> python review.py <is_klasoru>     (elle tekrar gonder)
          CHANNEL=<kanal> python review.py <is_klasoru> 2:36 16:54 ...   (sadece o anlarin buyuk kareleri)
          python review.py test                          (Telegram ayarli mi, deneme mesaji)"""
import datetime as dt, glob, json, os, subprocess, sys
from zoneinfo import ZoneInfo
from common import CH, E, jload, log

DAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
TR = {"MON": "Pazartesi", "TUE": "Salı", "WED": "Çarşamba", "THU": "Perşembe", "FRI": "Cuma", "SAT": "Cumartesi", "SUN": "Pazar"}


def api(method, data=None, files=None):
    import requests
    tok = E("TELEGRAM_BOT_TOKEN")
    r = requests.post(f"https://api.telegram.org/bot{tok}/{method}", data=data, files=files, timeout=120).json()
    if not r.get("ok"):
        raise RuntimeError(f"Telegram {method}: {r.get('description', r)}")
    return r


def ready():
    return bool(E("TELEGRAM_BOT_TOKEN") and E("TELEGRAM_CHAT_ID"))


def next_slot():
    tz = ZoneInfo(CH.get("tz") or "Europe/Istanbul")
    now = dt.datetime.now(tz)
    days = [DAYS.index(d.upper()[:3]) for d in CH.get("days", [])]
    for k in range(1, 8):
        d = now + dt.timedelta(days=k)
        if d.weekday() in days:
            return f"{TR[DAYS[d.weekday()]]} {d.strftime('%d.%m')} {CH.get('publish', '22:00')}"
    return "kanalın bir sonraki günü"


def sheets(job):
    video = os.path.join(job, "final.mp4")
    out = os.path.join(job, "review"); os.makedirs(out, exist_ok=True)
    for f in glob.glob(os.path.join(out, "*.jpg")):
        os.remove(f)
    vf = ("fps=1/3,scale=320:-1,drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:text='%{pts\\:hms}'"
          ":x=5:y=5:fontsize=18:fontcolor=yellow:box=1:boxcolor=black@0.6,tile=8x6")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", video, "-vf", vf, "-q:v", "4", os.path.join(out, "s_%02d.jpg")], check=True)
    return sorted(glob.glob(os.path.join(out, "s_*.jpg")))


def zoom(job, times):
    """Verilen anlarin buyuk kareleri (2x2 tablo, her kare 960 px): tek tek kontrol icin."""
    video = os.path.join(job, "final.mp4")
    out = os.path.join(job, "review"); os.makedirs(out, exist_ok=True)
    for f in glob.glob(os.path.join(out, "z_*.jpg")):
        os.remove(f)
    frames = []
    for n, t in enumerate(times):
        sec = 0.0
        for part in t.split(":"):
            sec = sec * 60 + float(part)
        f = os.path.join(out, f"z_{n:03d}.jpg")
        lbl = t.replace(":", "\\:")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{sec + 0.5:.2f}", "-i", video, "-frames:v", "1", "-vf",
                        "scale=960:-1,drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:text='" + lbl +
                        "':x=10:y=10:fontsize=36:fontcolor=yellow:box=1:boxcolor=black@0.6", "-q:v", "3", f], check=True)
        frames.append(f)
    sheets_out = []
    for k in range(0, len(frames), 4):
        part = frames[k:k + 4]
        o = os.path.join(out, f"z_sheet_{k // 4:02d}.jpg")
        ins = sum((["-i", p] for p in part), [])
        while len(part) < 4:  # eksik kareyi siyahla doldur
            ins += ["-f", "lavfi", "-i", "color=black:s=960x540:d=1"]; part = part + ["x"]
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *ins, "-filter_complex",
                        "[0][1][2][3]xstack=inputs=4:layout=0_0|w0_0|0_h0|w0_h0", "-frames:v", "1", "-q:v", "3", o], check=True)
        sheets_out.append(o)
    return sheets_out


def send(job, times=None, when_text=None, extra=None):
    if not ready():
        log("telegram ayarli degil, inceleme tablolari gonderilmedi"); return False
    story = jload(os.path.join(job, "story.json"), {}) or {}
    files = zoom(job, times) if times else sheets(job)
    cap = (f"🎬 {CH.get('name')} — yeni video hazır\n«{story.get('title', '')}»\n"
           f"Yayın: {when_text or next_slot() + ' (otomatik)'}\n\nKareleri kontrol et. Sorun yoksa bir şey yapma.\n"
           + (f"{extra}\n" if extra else "") +
           f"Hata görürsen dakikasını Claude'a yaz. İş: {os.path.basename(job)}")
    thumb = os.path.join(job, "thumbnail.jpg")
    if os.path.exists(thumb):
        with open(thumb, "rb") as f:
            api("sendPhoto", {"chat_id": E("TELEGRAM_CHAT_ID"), "caption": cap[:1024]}, {"photo": f})
        cap = None
    for n in range(0, len(files), 10):  # Telegram: bir albumde en fazla 10 foto
        part = files[n:n + 10]
        media, fh = [], {}
        for k, p in enumerate(part):
            key = f"f{k}"
            fh[key] = open(p, "rb")
            m = {"type": "document", "media": f"attach://{key}"}  # dosya olarak: Telegram kucultmez, kareler net kalir
            if cap and n == 0 and k == 0:
                m["caption"] = cap[:1024]
            media.append(m)
        try:
            api("sendMediaGroup", {"chat_id": E("TELEGRAM_CHAT_ID"), "media": json.dumps(media)}, fh)
        except RuntimeError:  # bazi istemciler belge albumunu reddederse eski usul foto
            for m in media:
                m["type"] = "photo"
            for f in fh.values():
                f.seek(0)
            api("sendMediaGroup", {"chat_id": E("TELEGRAM_CHAT_ID"), "media": json.dumps(media)}, fh)
        finally:
            for f in fh.values():
                f.close()
    log(f"inceleme: {len(files)} kare tablosu Telegram'a gonderildi")
    return True


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "test":
        print("TELEGRAM_BOT_TOKEN:", len(E("TELEGRAM_BOT_TOKEN") or ""), "karakter, TELEGRAM_CHAT_ID:", len(E("TELEGRAM_CHAT_ID") or ""), "karakter")
        if ready():
            api("sendMessage", {"chat_id": E("TELEGRAM_CHAT_ID"), "text": "✅ Kanal fabrikası: Telegram bağlantısı çalışıyor."})
            print("TAMAM: deneme mesaji gonderildi, telefonuna bak")
        else:
            print("Telegram ayarli degil")
    else:
        send(sys.argv[1].rstrip("/"), sys.argv[2:] or None)
