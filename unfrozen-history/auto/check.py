"""Ucretli servislerin tek seferde, en ucuz sekilde kontrolu (uretime baslamadan once):
  1) Wiro ElevenLabs ses (tek kisa cumle)   2) Wiro ses efekti (1 efekt)   3) Wiro Kling klip (5 sn, ~0.3$; 'noclip' ile atlanir)
Ciktilar ~/samples/check_* dosyalarina yazilir. Kullanim: CHANNEL=unfrozen python check.py [noclip]"""
import os, sys, traceback
from common import E

out = os.path.expanduser("~/samples"); os.makedirs(out, exist_ok=True)
res = {}
print("anahtar:", "WIRO_API_KEY", len(E("WIRO_API_KEY") or ""), "karakter, secret", len(E("WIRO_API_SECRET") or ""), "karakter", flush=True)

try:
    import voice
    p = os.path.join(out, "check_voice.mp3")
    voice.wiro("Thirty-two men stood on the ice, and none of them knew what the next morning would bring.", p)
    res["ses (ElevenLabs)"] = f"TAMAM {os.path.getsize(p) // 1024} KB"
except Exception as e:
    res["ses (ElevenLabs)"] = "HATA: " + str(e)[:300]

try:
    import sfx
    p = os.path.join(out, "check_sfx.mp3")
    res["efekt"] = "TAMAM" if sfx.generate("wind_howl", p) else "HATA (log satirina bak)"
except Exception as e:
    res["efekt"] = "HATA: " + str(e)[:300]

if "noclip" not in sys.argv:
    try:
        import motion
        src = os.path.join(out, "r3_U2_1.jpg")
        if not os.path.exists(src):
            raise RuntimeError("ornek gorsel yok: " + src)
        p = os.path.join(out, "check_clip.mp4")
        c = motion.run(src, motion.MOTION + "two men huddled in a dark canvas tent sharing a cup of hot milk by a candle", p)
        res["klip (Kling)"] = f"TAMAM {os.path.getsize(p) // 1024} KB, maliyet ${c:.3f}"
    except Exception as e:
        res["klip (Kling)"] = "HATA: " + str(e)[:400]

print("\n===== SONUC =====")
for k, v in res.items():
    print(f"{k:18}: {v}")
ok = all(v.startswith("TAMAM") for v in res.values())
print("\nHEPSI TAMAM - uretime baslanabilir" if ok else "\nSORUN VAR - ekran goruntusunu gonder")
