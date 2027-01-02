"""Ses: Wiro ElevenLabs (yoksa edge-tts) -> voice.wav, sonra faster-whisper ile kelime zamani -> her beat'in baslangic/bitisi.
Cikti: <is>/voice.wav, <is>/timing.json  {"beats": [[t0, t1], ...], "total": sn}"""
import asyncio, hashlib, hmac, os, re, subprocess, sys, time, urllib.request
from common import E, jload, jsave, log, wiro_broke, wiro_wait

CHUNK = 2200
URL_RE = re.compile(r"https?://[^\s\"']+\.(?:mp3|wav|m4a|ogg)", re.I)


def wiro(text, out):
    import requests
    key, sec = E("WIRO_API_KEY"), E("WIRO_API_SECRET")
    h = {"Content-Type": "application/json", "x-api-key": key}
    if sec:
        n = str(int(time.time() * 1000))
        h.update({"x-signature": hmac.new(key.encode(), (sec + n).encode(), hashlib.sha256).hexdigest(), "x-nonce": n})
    body = {"prompt": text, "model": E("TTS_MODEL") or "eleven_multilingual_v2", "voice": E("TTS_VOICE") or "pqHfZKP75CvOlQylNhV4",
            "outputFormat": "mp3_44100_128"}
    r = requests.post("https://api.wiro.ai/v1/Run/elevenlabs/text-to-speech/sync", headers=h, json=body, timeout=300)
    r.raise_for_status()
    urls = URL_RE.findall(r.text)
    if not urls:
        raise RuntimeError("Wiro ses linki yok: " + r.text[:300])
    from common import download
    download(urls[0], out)
    if os.path.getsize(out) < 20000:
        raise RuntimeError("ses parcasi cok kucuk")


def edge(text, out):
    import edge_tts
    asyncio.run(edge_tts.Communicate(text, E("EDGE_VOICE") or "en-US-GuyNeural", rate="-6%", pitch="-5Hz").save(out))


def chunks(beats):
    out, cur = [], ""
    for b in beats:
        t = b["text"]
        if cur and len(cur) + len(t) + 1 > CHUNK:
            out.append(cur); cur = t
        else:
            cur = (cur + " " + t).strip()
    return out + ([cur] if cur else [])


def norm(w):
    return re.sub(r"[^a-z0-9]", "", w.lower())


def make(job, story, allow_wiro=True):
    wav, tpath = os.path.join(job, "voice.wav"), os.path.join(job, "timing.json")
    if os.path.exists(tpath):
        return jload(tpath)
    parts, how = chunks(story["beats"]), "wiro"
    pdir = os.path.join(job, "voice_parts"); os.makedirs(pdir, exist_ok=True)
    files = []
    use_wiro = allow_wiro and bool(E("WIRO_API_KEY"))
    for i, text in enumerate(parts):
        p = os.path.join(pdir, f"p{i:03d}.mp3")
        if not (os.path.exists(p) and os.path.getsize(p) > 20000):
            ok = False
            if use_wiro:
                for a in range(3):
                    try:
                        wiro(text, p); ok = True; break
                    except Exception as e:
                        log(f"wiro parca {i} deneme {a + 1}: {str(e)[:150]}")
                        if wiro_broke(e):  # bakiye bitti: ucuz sese dusme, bakiye yuklenince devam
                            wiro_wait(e)
                        time.sleep(10 * (a + 1))
            if not ok:
                if use_wiro:  # ses karismasin: hepsini edge ile bastan
                    log("UYARI: Wiro calismadi, tum ses edge-tts ile uretiliyor")
                    for f in os.listdir(pdir): os.remove(os.path.join(pdir, f))
                    use_wiro, how = False, "edge"
                    return make(job, story, allow_wiro=False)
                edge(text, p); how = "edge"
        files.append(p)
        log(f"ses parca {i + 1}/{len(parts)}")
    lst = os.path.join(pdir, "list.txt")
    gap = os.path.join(pdir, "gap.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "0.35", gap], check=True)
    wavs = []
    for f in files:
        w = f[:-4] + ".wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f, "-ar", "44100", "-ac", "1", w], check=True)
        wavs += [w, gap]
    open(lst, "w").write("".join(f"file '{w}'\n" for w in wavs[:-1]))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", wav], check=True)
    # kelime zamani
    from faster_whisper import WhisperModel
    m = WhisperModel(E("WHISPER_MODEL") or "base.en", device="cpu", compute_type="int8", cpu_threads=2)
    # sesi ffmpeg ile kendimiz cozeriz (faster-whisper'in PyAV surum uyumsuzlugundan bagimsiz)
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", wav, "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                         capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, dtype=np.float32)
    segs, info = m.transcribe(audio, word_timestamps=True, vad_filter=False, beam_size=1)
    ws = [(norm(w.word), w.start, w.end) for s in segs for w in s.words if norm(w.word)]
    total = len(audio) / 16000.0
    # beat'leri kelime sirasiyla hizala (sayilar yaziyla oldugu icin kelime sayilari yakin; kucuk kaymalar tolere edilir)
    times, wi = [], 0
    for b in story["beats"]:
        bw = [norm(x) for x in b["text"].split() if norm(x)]
        if not bw:
            continue
        # beat'in ilk kelimesini yakin bir pencerede ara (kayma duzeltme)
        best = wi
        for k in range(max(0, wi - 6), min(len(ws), wi + 12)):
            if ws[k][0] == bw[0] and (k + 1 >= len(ws) or len(bw) < 2 or ws[k + 1][0] == bw[1]):
                best = k; break
        s = ws[min(best, len(ws) - 1)][1] if ws else 0
        wi = min(len(ws), best + len(bw))
        times.append(s)
    times[0] = 0.0
    ranges = [[times[i], times[i + 1] if i + 1 < len(times) else total + 0.8] for i in range(len(times))]
    for r in ranges:  # bozuk hizalamaya karsi: en az 1.2 sn
        if r[1] - r[0] < 1.2:
            r[1] = r[0] + 1.2
    data = {"beats": ranges, "total": total + 0.8, "voice": how, "words": len(ws)}
    jsave(tpath, data)
    log(f"ses hazir ({how}): {total / 60:.1f} dk, {len(ws)} kelime")
    return data


if __name__ == "__main__":
    make(sys.argv[1], jload(os.path.join(sys.argv[1], "story.json")))
