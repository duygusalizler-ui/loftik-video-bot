"""Bir isin gorsellerinden (video kurgulanmadan da) inceleme tablolari: videodaki sirayla, her karenin uzerinde yaklasik
dakika:saniye ve gorsel adi. 8x6 = 48 kare/tablo. Cikti: ~/samples/<is>_NN.jpg
Kullanim: python sheets.py <is_klasoru>"""
import os, sys
from PIL import Image, ImageDraw, ImageFont
from common import jload
import variety

j = sys.argv[1].rstrip("/")
story, timing = jload(os.path.join(j, "story.json")), jload(os.path.join(j, "timing.json"))
d = os.path.join(j, "img")
items = []
durs = variety.beat_durations(timing, len(story["beats"]))
for i, dur in enumerate(durs):
    t0 = timing["beats"][i][0]
    fr = variety.beat_frames(d, i)
    for f, (a, _) in zip(fr, variety.frame_spans(j, i, t0, dur, len(fr))):
        items.append((a, f))
out = os.path.expanduser("~/samples"); os.makedirs(out, exist_ok=True)
fnt = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 17)
TW, TH, C, R = 320, 180, 8, 6
for n in range(0, len(items), C * R):
    sheet = Image.new("RGB", (TW * C, TH * R))
    for k, (t, f) in enumerate(items[n:n + C * R]):
        try:
            im = Image.open(f).convert("RGB").resize((TW, TH))
        except Exception:
            im = Image.new("RGB", (TW, TH), (80, 0, 0))
        dr = ImageDraw.Draw(im)
        label = f"{int(t // 60):02d}:{int(t % 60):02d} {os.path.basename(f)[:-4]}" + (" [klip]" if os.path.exists(f[:-4] + ".mp4") else "")
        dr.rectangle((0, 0, 8 + int(dr.textlength(label, font=fnt)), 22), fill=(0, 0, 0))
        dr.text((4, 2), label, fill=(255, 230, 0), font=fnt)
        sheet.paste(im, ((k % C) * TW, (k // C) * TH))
    p = os.path.join(out, f"{os.path.basename(j)}_{n // (C * R) + 1:02d}.jpg")
    sheet.save(p, quality=80)
    print(p)
print(len(items), "kare")
