"""Ses efektleri: her sahneye uygun efekt (dalga, ruzgar, ates, buz catlamasi, kar ustunde adim, halat, gemi cani, kopekler...).
- Efektler ElevenLabs Sound Effects (Wiro uzerinden, mevcut WIRO_API_KEY) ile BIR KEZ uretilip kutuphaneye konur; sonraki videolar
  ayni kutuphaneyi kullanir (maliyet cok dusuk). Kutuphane: ~/factory-data/sfx/<ad>_<n>.mp3 (tum kanallar ortak).
- Senaryo yazari degil ayri bir ajan, sahne metnine bakip her beat icin en fazla 2 efekt secer (sadece listedeki seslerden).
- Efektler anlatimin altinda, dusuk seviyede, yumusak giris/cikisla tek bir sfx.wav izine yerlestirilir; finish.py bunu miksler.
Anahtar yoksa ya da bir efekt uretilemezse sessizce atlanir (video yine cikar)."""
import os, random, subprocess, sys
from common import CH, E, gemini, jload, jsave, log

LIB = os.path.expanduser(E("SFX_DIR") or "~/factory-data/sfx")
SR = 48000
# ad: (ElevenLabs tarifi, sure sn, ortam mi)
VOCAB = {
    "wind_howl": ("cold wind howling across an open frozen plain, no music", 10, True),
    "blizzard": ("violent blizzard, roaring wind and driven snow hissing, no music", 10, True),
    "waves_storm": ("stormy ocean, huge waves crashing, spray, deep rumble, no music", 10, True),
    "waves_calm": ("gentle cold sea waves lapping against rocks and ice, no music", 10, True),
    "fire_crackle": ("small campfire crackling and popping in the cold night, no music", 10, True),
    "night_quiet": ("very quiet frozen night ambience, faint distant wind, no music", 10, True),
    "harbor": ("old wooden harbor ambience, water lapping, ropes and timber creaking, distant gulls, no music", 10, True),
    "camp_crowd": ("low murmur of a group of men talking quietly outdoors in the cold, no clear words, no music", 8, True),
    "interior_room": ("quiet old room tone, faint clock ticking, wood settling, no music", 8, True),
    "ice_crack": ("thick sea ice cracking and groaning loudly", 5, False),
    "ship_creak": ("wooden ship hull creaking and groaning under pressure", 6, False),
    "footsteps_snow": ("slow heavy footsteps crunching through deep snow", 5, False),
    "footsteps_wood": ("heavy boots walking on wooden planks", 4, False),
    "rope_strain": ("thick ship rope straining and creaking under load", 4, False),
    "sail_flap": ("canvas sail flapping hard in strong wind", 5, False),
    "ship_bell": ("old ship bell ringing twice in the wind", 4, False),
    "oars": ("wooden oars rowing a small boat through choppy water", 6, False),
    "sled_dogs": ("sled dogs panting and running, sled runners hissing on snow", 6, False),
    "dog_bark": ("a few huskies barking in the distance", 4, False),
    "horse_wagon": ("horses snorting and a wooden wagon creaking on a frozen trail", 6, False),
    "axe_chop": ("axe chopping frozen wood", 4, False),
    "metal_tools": ("metal pots and tools clinking in the cold", 3, False),
    "pen_writing": ("pen scratching on paper by candlelight", 4, False),
    "door_wood": ("heavy wooden door opening and closing", 3, False),
    "steam_ship": ("old steamship engine chugging and a deep steam whistle", 6, False),
    "train": ("old steam train passing, wheels clattering, whistle", 6, False),
    "thunder": ("distant rolling thunder", 5, False),
    "cannon_distant": ("distant cannon fire rumbling across a winter battlefield, far away", 5, False),
    "rifle_distant": ("a few distant rifle shots echoing in a snowy forest, far away", 4, False),
    "heartbeat": ("slow tense heartbeat, low", 5, False),
    "water_splash": ("heavy splash into icy water", 3, False),
}
PICK = """You are the sound designer of a documentary. For each numbered narration line (with what is on screen), choose the sound
effects that a viewer would naturally hear in that scene, ONLY from this list: {keys}.
Rules: at most 2 per line, many lines can have none (do not overload), ambience sounds (wind_howl, blizzard, waves_storm, waves_calm,
fire_crackle, night_quiet, harbor, camp_crowd, interior_room) set the mood of the place, the others are short moments that match an action
in that line. Never choose a sound that does not fit the period or place. Return ONLY JSON: {{"sfx": {{"12": ["waves_storm", "rope_strain"]}}}}"""


def generate(key, out):
    import requests, re, urllib.request, hashlib, hmac, time
    prompt, d, loop = VOCAB[key]
    k, sec = E("WIRO_API_KEY"), E("WIRO_API_SECRET")
    h = {"Content-Type": "application/json", "x-api-key": k}
    if sec:
        n = str(int(time.time() * 1000))
        h.update({"x-signature": hmac.new(k.encode(), (sec + n).encode(), hashlib.sha256).hexdigest(), "x-nonce": n})
    body = {"prompt": prompt, "duration": d, "outputFormat": "mp3_44100_128", "loop": "true" if loop else "false"}
    last = None
    for url in ("https://api.wiro.ai/v1/Run/elevenlabs/sound-effects-v3/sync", "https://api.wiro.ai/v1/Run/elevenlabs/sound-effects-v3"):
        try:
            r = requests.post(url, headers=h, json=body, timeout=300)
            urls = re.findall(r"https?://[^\s\"']+\.(?:mp3|wav)", r.text)
            if r.ok and urls:
                from common import download
                download(urls[0], out)
                if os.path.getsize(out) > 8000:
                    return True
            last = r.text[:200]
        except Exception as e:
            last = str(e)[:200]
    log(f"efekt uretilemedi ({key}): {last}")
    return False


def sample(key, seed):
    """Kutuphaneden bir varyant (yoksa uretir). En fazla 2 varyant."""
    os.makedirs(LIB, exist_ok=True)
    have = sorted(f for f in os.listdir(LIB) if f.startswith(key + "_") and f.endswith(".mp3"))
    if len(have) < 2 and E("WIRO_API_KEY"):
        p = os.path.join(LIB, f"{key}_{len(have) + 1}.mp3")
        if generate(key, p):
            have.append(os.path.basename(p))
    return os.path.join(LIB, random.Random(seed).choice(have)) if have else None


def load(p):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).copy()


def make(job, story, timing, total_sec):
    out = os.path.join(job, "sfx.wav")
    if os.path.exists(out):
        return out
    if (E("SFX") or "yes") == "no" or not E("WIRO_API_KEY"):
        return None
    import numpy as np
    plan_p = os.path.join(job, "sfx.json")
    plan = jload(plan_p)
    beats, ranges = story["beats"], timing["beats"]
    if not plan:
        plan = {}
        for s in range(0, len(beats), 60):
            lines = "\n".join(f"{i}: {beats[i]['text']} || on screen: {beats[i]['scene'][:160]}" for i in range(s, min(len(beats), s + 60)))
            res = gemini(PICK.format(keys=", ".join(VOCAB)), lines, temperature=0.3).get("sfx", {})
            for k, v in res.items():
                if str(k).isdigit() and isinstance(v, list):
                    plan[str(k)] = [x for x in v if x in VOCAB][:2]
        jsave(plan_p, plan)
    track = np.zeros(int((total_sec + 1) * SR), np.float32)
    cache, placed = {}, 0
    for i, (t0, t1) in enumerate(ranges):
        for j, key in enumerate(plan.get(str(i), [])):
            p = sample(key, f"{story.get('title', '')}{i}{j}")
            if not p:
                continue
            if p not in cache:
                cache[p] = load(p)
            a = cache[p]
            amb = VOCAB[key][2]
            dur = max(1.0, (t1 - t0) + (0.8 if amb else 0.3))
            n = min(len(a), int(dur * SR)) if amb else len(a)
            if amb and len(a) < int(dur * SR):  # ortam sesi beat boyunca doner
                a = np.tile(a, int(dur * SR) // max(1, len(a)) + 1)
                n = int(dur * SR)
            seg = a[:n].copy()
            f = min(int(0.6 * SR), n // 3)
            if f > 0:
                seg[:f] *= np.linspace(0, 1, f); seg[-f:] *= np.linspace(1, 0, f)
            gain = 0.22 if amb else 0.35  # anlatimin altinda
            st = int((t0 + (0 if amb else 0.15)) * SR)
            e = min(len(track), st + n)
            if st < e:
                track[st:e] += seg[:e - st] * gain
                placed += 1
    if not placed:
        return None
    track = np.clip(track, -0.95, 0.95)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", out], input=track.tobytes(), check=True)
    log(f"ses efektleri: {placed} efekt yerlestirildi ({len(set(k for v in plan.values() for k in v))} farkli ses)")
    return out


if __name__ == "__main__":
    j = sys.argv[1]
    st, tm = jload(os.path.join(j, "story.json")), jload(os.path.join(j, "timing.json"))
    make(j, st, tm, tm["total"])
